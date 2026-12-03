from __future__ import annotations

from pathlib import Path

from helpers import TestRuntime

from adaptive_local.models import LocalModel
from adaptive_local.resources.actions import ActionExecutor
from adaptive_local.resources.controller import ResourceController
from adaptive_local.resources.feedback import FeedbackCoordinator
from adaptive_local.resources.schemas import (
    Metric,
    MetricStatus,
    PsiSample,
    ResourcePolicy,
    ResourceSnapshot,
)
from adaptive_local.resources.session import ManagedRuntimeSession, RequestState, SessionRequest
from adaptive_local.runtimes.base import GenerationRequest


def _snapshot(now: float, pressure: float) -> ResourceSnapshot:
    metric = Metric(value=100, status=MetricStatus.MEASURED, source="test")
    psi = PsiSample(some_avg10=pressure, status=MetricStatus.MEASURED, source="test")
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


def _coordinator(clock: list[float]):
    runtime = TestRuntime()
    session = ManagedRuntimeSession(
        runtime,
        LocalModel("test", Path("model.gguf")),
        ResourcePolicy(
            enabled=True,
            safety_reserve_bytes=0,
            minimum_dwell_seconds=0,
            consecutive_enter_samples=1,
            consecutive_exit_samples=1,
            recovery_stabilization_seconds=0,
            action_cooldown_seconds=10,
        ),
        available_bytes=100,
    )
    session.start()
    controller = ResourceController(session.policy)
    return FeedbackCoordinator(
        controller, ActionExecutor(session), session, clock=lambda: clock[0]
    ), session


def test_coordinator_reconciles_and_critical_bypasses_cooldown():
    clock = [1.0]
    coordinator, session = _coordinator(clock)
    coordinator.observe(_snapshot(1, 6))
    assert session.snapshot()["background_deferred"] is True
    clock[0] = 2
    coordinator.observe(_snapshot(2, 40))
    assert session.snapshot()["reject_new"] is True
    assert coordinator.status()["effective_state"] == "critical"
    session.shutdown()


def test_coordinator_disable_is_sticky_and_tick_fails_closed():
    clock = [1.0]
    coordinator, session = _coordinator(clock)
    coordinator.observe(_snapshot(1, 16))
    assert session.snapshot()["reject_new"] is True
    coordinator.disable()
    assert session.snapshot()["reject_new"] is False
    assert session.snapshot()["lifecycle_disabled"] is True
    clock[0] = 20
    coordinator.tick()
    assert session.snapshot()["telemetry_healthy"] is False
    coordinator.observe(_snapshot(20, 40))
    # Disable removes controller policy only; telemetry fail-closed protection remains.
    assert session.snapshot()["reject_new"] is True
    session.shutdown()


def test_coordinator_rejects_duplicate_and_future_telemetry():
    clock = [1.0]
    coordinator, session = _coordinator(clock)
    coordinator.observe(_snapshot(1, 0))
    assert session.snapshot()["telemetry_healthy"] is True
    coordinator.observe(_snapshot(1, 0))
    assert session.snapshot()["telemetry_healthy"] is False
    clock[0] = 2
    coordinator.observe(_snapshot(3, 0))
    assert session.snapshot()["telemetry_healthy"] is False
    session.shutdown()


def _wait_for_state(session: ManagedRuntimeSession, request_id: str, state: RequestState) -> None:
    """Bound deterministic adapter hand-offs without relying on arbitrary sleeps."""
    import time

    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        request = session.status(request_id)
        if request is not None and request.state == state:
            return
        time.sleep(0.005)
    raise AssertionError(f"{request_id} did not reach {state.value}")


def test_production_feedback_chain_defers_then_recovers_background_work():
    """Acceptance trace through the real coordinator, controller, executor and session.

    The adapter is intentionally instrumented with a gate: the foreground request stays
    active while policy moves through every pressure state, so this proves that controls
    restrict future work rather than interrupting an already admitted foreground call.
    """
    clock = [1.0]
    runtime = TestRuntime()
    policy = ResourcePolicy(
        enabled=True,
        safety_reserve_bytes=0,
        max_pending=4,
        minimum_dwell_seconds=0,
        consecutive_enter_samples=2,
        consecutive_exit_samples=2,
        recovery_stabilization_seconds=0,
        action_cooldown_seconds=0,
        max_telemetry_age_seconds=30,
    )
    session = ManagedRuntimeSession(
        runtime, LocalModel("test", Path("model.gguf")), policy, available_bytes=100
    )
    session.start()
    coordinator = FeedbackCoordinator(
        ResourceController(policy), ActionExecutor(session), session, clock=lambda: clock[0]
    )

    def observe(at: float, pressure: float):
        clock[0] = at
        return coordinator.observe(_snapshot(at, pressure))

    # NORMAL, then a one-sample elevated spike that must not change policy.
    assert observe(1, 0) is None
    assert observe(2, 6) is None
    assert session.controller_restrictions() == (False, False, False)
    assert observe(3, 0) is None

    foreground = SessionRequest("foreground", GenerationRequest("foreground"), 10)
    assert session.submit(foreground) == RequestState.ADMITTED
    _wait_for_state(session, "foreground", RequestState.RUNNING)
    assert runtime.calls == ["foreground"]

    # Sustained pressure enters ELEVATED.  Background work is admitted with its
    # reservation but is held by the production scheduler.
    assert observe(4, 6) is None
    elevated = observe(5, 6)
    assert elevated is not None and elevated.current_state.value == "elevated"
    assert session.controller_restrictions() == (True, False, False)
    background = SessionRequest("background", GenerationRequest("background"), 10, background=True)
    assert session.submit(background) == RequestState.DEFERRED
    assert session.snapshot()["reserved_bytes"] == 20

    # HIGH stops future admissions/scheduling; CRITICAL keeps those restrictions.
    assert observe(6, 16) is None
    high = observe(7, 16)
    assert high is not None and high.current_state.value == "high"
    assert session.controller_restrictions() == (True, True, True)
    assert (
        session.submit(SessionRequest("blocked", GenerationRequest("blocked"), 10))
        == RequestState.REJECTED
    )
    critical = observe(8, 40)
    assert critical is not None and critical.current_state.value == "critical"
    assert session.controller_restrictions() == (True, True, True)

    # Recovery is intentionally restrictive until stable normal telemetry arrives.
    recovery = observe(9, 0)
    assert recovery is not None and recovery.current_state.value == "recovery"
    assert session.controller_restrictions() == (True, True, True)
    assert observe(10, 0) is None
    normal = observe(11, 0)
    assert normal is not None and normal.current_state.value == "normal"
    assert session.controller_restrictions() == (False, False, False)

    runtime.gate.set()
    _wait_for_state(session, "foreground", RequestState.COMPLETED)
    _wait_for_state(session, "background", RequestState.COMPLETED)
    assert runtime.calls == ["foreground", "background"]
    assert session.snapshot()["reserved_bytes"] == 0
    session.shutdown()
    assert runtime.loaded is False
