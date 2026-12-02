"""Phase 5B acceptance coverage for failure handling and concurrent lifecycle calls."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from adaptive_local.models import LocalModel
from adaptive_local.resources.actions import (
    ActionExecutor,
    ActionResult,
    ActionStatus,
    action_for_controller_state,
)
from adaptive_local.resources.controller import ResourceController
from adaptive_local.resources.feedback import FeedbackCoordinator
from adaptive_local.resources.schemas import (
    ControllerState,
    Metric,
    MetricStatus,
    PsiSample,
    ResourcePolicy,
    ResourceSnapshot,
)
from adaptive_local.resources.session import ManagedRuntimeSession, RequestState, SessionRequest
from adaptive_local.runtimes.base import GenerationRequest
from tests.test_resource_session import TestRuntime


def _snapshot(now: float, pressure: float) -> ResourceSnapshot:
    metric = Metric(value=100, status=MetricStatus.MEASURED, source="acceptance")
    psi = PsiSample(some_avg10=pressure, status=MetricStatus.MEASURED, source="acceptance")
    return ResourceSnapshot(
        monotonic_seconds=now,
        cpu_percent=metric,
        available_ram_bytes=metric,
        swap_used_bytes=metric,
        load_average_1m=metric,
        cpu_psi=psi,
        memory_psi=psi,
        io_psi=psi,
        process_rss_bytes=metric,
        process_cpu_percent=metric,
    )


def _wait(session: ManagedRuntimeSession, request_id: str, state: RequestState) -> None:
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        request = session.status(request_id)
        if request is not None and request.state == state:
            return
        time.sleep(0.005)
    raise AssertionError(f"{request_id} did not reach {state.value}")


def _fixture(*, stabilization: float = 0, cooldown: float = 10):
    clock = [1.0]
    runtime = TestRuntime()
    policy = ResourcePolicy(
        enabled=True,
        safety_reserve_bytes=0,
        minimum_dwell_seconds=0,
        consecutive_enter_samples=1,
        consecutive_exit_samples=1,
        recovery_stabilization_seconds=stabilization,
        action_cooldown_seconds=cooldown,
        max_telemetry_age_seconds=60,
        max_transitions_per_window=20,
    )
    session = ManagedRuntimeSession(
        runtime, LocalModel("test", Path("model.gguf")), policy, available_bytes=100
    )
    session.start()
    executor = ActionExecutor(session)
    coordinator = FeedbackCoordinator(
        ResourceController(policy), executor, session, clock=lambda: clock[0]
    )
    return clock, session, executor, coordinator


def _fail_once(executor: ActionExecutor, state: ControllerState) -> list[int]:
    """Inject one executor boundary failure while retaining the production executor."""
    original = executor.reconcile_controller_state
    calls = [0]

    def injected(target: ControllerState, reason: str) -> ActionResult:
        if target == state and calls[0] == 0:
            calls[0] += 1
            return ActionResult(
                action=action_for_controller_state(target),
                status=ActionStatus.FAILED,
                reason=reason,
                failure="injected action failure",
            )
        if target == state:
            calls[0] += 1
        return original(target, reason)

    executor.reconcile_controller_state = injected  # type: ignore[method-assign]
    return calls


def test_escalation_failure_fails_closed_and_retries_are_rate_limited():
    clock, session, executor, coordinator = _fixture(cooldown=10)
    try:
        coordinator.observe(_snapshot(1, 0))
        calls = _fail_once(executor, ControllerState.CRITICAL)
        clock[0] = 2
        assert coordinator.observe(_snapshot(2, 40)) is not None
        assert any(item.get("result") == "failed" for item in coordinator.status()["diagnostics"])
        assert session.controller_restrictions() == (True, True, True)
        assert coordinator.status()["desired_state"] == "critical"
        assert coordinator.status()["effective_state"] == "critical"
        assert coordinator.status()["last_failure"] == "injected action failure"

        # Critical pressure bypasses a successful-action cooldown, but never spins
        # repeated failed actions; the direct fail-closed state protects the session.
        clock[0] = 3
        assert coordinator.observe(_snapshot(3, 40)) is None
        assert calls == [1]
        assert any(item.get("kind") == "cooldown" for item in coordinator.status()["diagnostics"])

        clock[0] = 13
        # The controller emits no transition for a repeated CRITICAL observation,
        # but the coordinator still retries the previously failed reconciliation.
        assert coordinator.observe(_snapshot(13, 40)) is None
        assert calls == [2]
        assert coordinator.status()["last_failure"] is None
    finally:
        session.shutdown()


def test_recovery_restoration_failure_preserves_restrictions_until_a_retry_succeeds():
    clock, session, executor, coordinator = _fixture(stabilization=10, cooldown=0)
    try:
        coordinator.observe(_snapshot(1, 16))
        assert session.controller_restrictions() == (True, True, True)
        calls = _fail_once(executor, ControllerState.RECOVERY)
        clock[0] = 2
        assert coordinator.observe(_snapshot(2, 0)) is not None
        assert any(item.get("result") == "failed" for item in coordinator.status()["diagnostics"])
        assert coordinator.status()["desired_state"] == "recovery"
        assert coordinator.status()["effective_state"] == "high"
        assert session.controller_restrictions() == (True, True, True)

        clock[0] = 3
        assert coordinator.observe(_snapshot(3, 0)) is None
        assert calls == [2]
        assert coordinator.status()["effective_state"] == "recovery"
        assert session.controller_restrictions() == (True, True, True)
    finally:
        session.shutdown()


def test_manual_disable_restoration_failure_is_truthful_and_retryable():
    clock, session, executor, coordinator = _fixture(cooldown=10)
    try:
        coordinator.observe(_snapshot(1, 16))
        assert session.controller_restrictions() == (True, True, True)
        calls = _fail_once(executor, ControllerState.DISABLED)
        failed = coordinator.disable()
        assert failed is not None and failed.status == ActionStatus.FAILED
        assert coordinator.status()["desired_state"] == "disabled"
        assert coordinator.status()["effective_state"] == "high"
        assert session.controller_restrictions() == (True, True, True)
        assert coordinator.status()["last_failure"] == "injected action failure"

        restored = coordinator.disable()
        assert restored is not None and restored.status == ActionStatus.REVERTED
        assert calls == [2]
        assert coordinator.status()["effective_state"] == "disabled"
        assert session.controller_restrictions() == (False, False, False)
    finally:
        session.shutdown()


def _block_action(executor: ActionExecutor, target: ControllerState):
    entered = threading.Event()
    release = threading.Barrier(2)
    original = executor.reconcile_controller_state

    def blocked(state: ControllerState, reason: str) -> ActionResult:
        if state == target:
            entered.set()
            release.wait(timeout=1)
        return original(state, reason)

    executor.reconcile_controller_state = blocked  # type: ignore[method-assign]
    return entered, release


def test_disable_racing_observation_and_action_leaves_no_stale_autonomous_state():
    clock, session, executor, coordinator = _fixture(cooldown=0)
    try:
        coordinator.observe(_snapshot(1, 0))
        entered, release = _block_action(executor, ControllerState.HIGH)
        clock[0] = 2
        start = threading.Barrier(2)
        observed = threading.Thread(
            target=lambda: (start.wait(timeout=1), coordinator.observe(_snapshot(2, 16)))
        )
        observed.start()
        start.wait(timeout=1)
        assert entered.wait(1)

        disable_result: list[ActionResult | None] = []
        disabling = threading.Thread(target=lambda: disable_result.append(coordinator.disable()))
        disabling.start()
        # The coordinator lock makes disable wait for the in-flight autonomous action.
        assert disabling.is_alive()
        release.wait(timeout=1)
        observed.join(1)
        disabling.join(1)
        assert not observed.is_alive() and not disabling.is_alive()
        assert disable_result[0] is not None
        assert coordinator.status()["effective_state"] == "disabled"
        assert session.controller_restrictions() == (False, False, False)
    finally:
        session.shutdown()


def test_disable_racing_recovery_cannot_reapply_restrictions_after_disable():
    clock, session, executor, coordinator = _fixture(cooldown=0)
    try:
        coordinator.observe(_snapshot(1, 16))
        assert session.controller_restrictions() == (True, True, True)
        entered, release = _block_action(executor, ControllerState.RECOVERY)
        clock[0] = 2
        start = threading.Barrier(2)
        recovering = threading.Thread(
            target=lambda: (start.wait(timeout=1), coordinator.observe(_snapshot(2, 0)))
        )
        recovering.start()
        start.wait(timeout=1)
        assert entered.wait(1)
        disabling = threading.Thread(target=coordinator.disable)
        disabling.start()
        assert disabling.is_alive()
        release.wait(timeout=1)
        recovering.join(1)
        disabling.join(1)
        assert coordinator.status()["desired_state"] == "disabled"
        assert coordinator.status()["effective_state"] == "disabled"
        assert session.controller_restrictions() == (False, False, False)
    finally:
        session.shutdown()


class _CancelRaceRuntime(TestRuntime):
    def __init__(self):
        super().__init__()
        self.cancel_entered = threading.Event()
        self.allow_cancel_return = threading.Event()

    def cancel(self):
        self.cancel_entered.set()
        assert self.allow_cancel_return.wait(1)
        return False


def _cancel_race_session():
    runtime = _CancelRaceRuntime()
    session = ManagedRuntimeSession(
        runtime,
        LocalModel("test", Path("model.gguf")),
        ResourcePolicy(safety_reserve_bytes=0, max_telemetry_age_seconds=60),
        available_bytes=100,
    )
    session.start()
    return session, runtime


def test_late_cancellation_failure_cannot_overwrite_terminal_state_or_next_request():
    session, runtime = _cancel_race_session()
    try:
        assert (
            session.submit(SessionRequest("first", GenerationRequest("first"), 1))
            == RequestState.ADMITTED
        )
        _wait(session, "first", RequestState.RUNNING)
        outcome: list[bool] = []
        cancelling = threading.Thread(target=lambda: outcome.append(session.cancel("first")))
        cancelling.start()
        assert runtime.cancel_entered.wait(1)

        runtime.gate.set()
        _wait(session, "first", RequestState.CANCELLED)
        # A later request is independently scheduled before the old cancel result returns.
        runtime.gate.clear()
        assert (
            session.submit(SessionRequest("second", GenerationRequest("second"), 1))
            == RequestState.ADMITTED
        )
        _wait(session, "second", RequestState.RUNNING)
        runtime.allow_cancel_return.set()
        cancelling.join(1)
        assert outcome == [False]
        assert session.status("first").state == RequestState.CANCELLED
        runtime.gate.set()
        _wait(session, "second", RequestState.COMPLETED)
        assert session.snapshot()["reserved_bytes"] == 0
    finally:
        session.shutdown()


class _UncooperativeRuntime(TestRuntime):
    def __init__(self):
        super().__init__()
        self.unload_calls = 0

    def cancel(self):
        return False

    def unload(self):
        self.unload_calls += 1
        super().unload()


def test_shutdown_never_unloads_runtime_while_generation_remains_active():
    runtime = _UncooperativeRuntime()
    session = ManagedRuntimeSession(
        runtime,
        LocalModel("test", Path("model.gguf")),
        ResourcePolicy(safety_reserve_bytes=0, max_telemetry_age_seconds=60),
        available_bytes=100,
    )
    session.start()
    try:
        assert (
            session.submit(SessionRequest("active", GenerationRequest("x"), 1))
            == RequestState.ADMITTED
        )
        _wait(session, "active", RequestState.RUNNING)
        with pytest.raises(RuntimeError, match="worker did not stop"):
            session.shutdown(timeout=0.01)
        assert runtime.unload_calls == 0
        runtime.gate.set()
        _wait(session, "active", RequestState.COMPLETED)
        session.shutdown()
        assert runtime.unload_calls == 1
    finally:
        runtime.gate.set()
        if runtime.unload_calls == 0:
            session.shutdown()
