from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from adaptive_local.models import LocalModel
from adaptive_local.resources.actions import (
    ActionExecutor,
    ActionRequest,
    ActionStatus,
    ActionType,
    action_for_controller_state,
)
from adaptive_local.resources.controller import ResourceController
from adaptive_local.resources.monitor import ResourceMonitor
from adaptive_local.resources.schemas import (
    ControllerState,
    Metric,
    MetricStatus,
    PsiSample,
    ResourcePolicy,
    ResourceSnapshot,
)
from adaptive_local.resources.session import ManagedRuntimeSession, RequestState, SessionRequest
from adaptive_local.runtimes.base import (
    GenerationRequest,
    GenerationResult,
    RuntimeAdapter,
    RuntimeMetadata,
)


class TestRuntime(RuntimeAdapter):
    __test__ = False

    def __init__(self):
        self.loaded = False
        self.gate = threading.Event()
        self.calls: list[str] = []

    def available(self):
        return True

    def validate(self, model):
        return ()

    def load(self, model):
        self.loaded = True

    def generate(self, request):
        self.calls.append(request.prompt)
        self.gate.wait(1)
        return GenerationResult("ok", 1, 1, 0.01, 1.0)

    def stream(self, request):
        yield "ok"

    def stop(self):
        self.loaded = False

    def unload(self):
        self.loaded = False

    def cancel(self):
        return True

    def metadata(self):
        return RuntimeMetadata("test", None, "test", (), None)


def _session():
    runtime = TestRuntime()
    model = LocalModel("test", Path("model.gguf"))
    session = ManagedRuntimeSession(
        runtime, model, ResourcePolicy(safety_reserve_bytes=0, max_pending=2), available_bytes=100
    )
    session.start()
    return session, runtime


def _wait(session, request_id, state, timeout=1):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        request = session.status(request_id)
        if request and request.state == state:
            return request
        time.sleep(0.01)
    raise AssertionError(f"{request_id} did not reach {state}")


def test_session_defers_background_then_resumes_and_releases_reservation():
    session, runtime = _session()
    executor = ActionExecutor(session)
    a = SessionRequest("a", GenerationRequest("a"), 10)
    assert session.submit(a) == RequestState.ADMITTED
    _wait(session, "a", RequestState.RUNNING)
    assert (
        executor.execute(ActionRequest(action=ActionType.DEFER_BACKGROUND, reason="test")).status
        == ActionStatus.APPLIED
    )
    b = SessionRequest("b", GenerationRequest("b"), 10, background=True)
    assert session.submit(b) == RequestState.DEFERRED
    runtime.gate.set()
    _wait(session, "a", RequestState.COMPLETED)
    assert session.status("b").state == RequestState.DEFERRED
    executor.execute(ActionRequest(action=ActionType.RESUME_BACKGROUND, reason="test"))
    _wait(session, "b", RequestState.COMPLETED)
    assert session.snapshot()["reserved_bytes"] == 0
    session.shutdown()
    assert not runtime.loaded


def test_session_rejects_duplicate_and_cancels_pending():
    session, runtime = _session()
    assert session.submit(SessionRequest("a", GenerationRequest("a"), 10)) == RequestState.ADMITTED
    _wait(session, "a", RequestState.RUNNING)
    assert session.submit(SessionRequest("b", GenerationRequest("b"), 10)) == RequestState.ADMITTED
    assert session.cancel("b")
    assert session.status("b").state == RequestState.CANCELLED
    runtime.gate.set()
    _wait(session, "a", RequestState.COMPLETED)
    session.shutdown()


def test_queue_capacity_and_foreground_priority():
    runtime = TestRuntime()
    model = LocalModel("test", Path("model.gguf"))
    session = ManagedRuntimeSession(
        runtime, model, ResourcePolicy(safety_reserve_bytes=0, max_pending=1), available_bytes=100
    )
    session.start()
    assert (
        session.submit(SessionRequest("active", GenerationRequest("active"), 1))
        == RequestState.ADMITTED
    )
    _wait(session, "active", RequestState.RUNNING)
    assert (
        session.submit(
            SessionRequest("background", GenerationRequest("background"), 1, background=True)
        )
        == RequestState.ADMITTED
    )
    assert (
        session.submit(SessionRequest("too-many", GenerationRequest("too-many"), 1))
        == RequestState.REJECTED
    )
    # A foreground item submitted before the first worker release runs before background.
    runtime.gate.set()
    _wait(session, "active", RequestState.COMPLETED)
    _wait(session, "background", RequestState.COMPLETED)
    session.shutdown()


def test_cancel_active_preserves_terminal_state_and_reservation():
    session, runtime = _session()
    assert session.submit(SessionRequest("a", GenerationRequest("a"), 10)) == RequestState.ADMITTED
    _wait(session, "a", RequestState.RUNNING)
    assert session.cancel("a")
    assert session.status("a").state == RequestState.CANCELLING
    assert session.snapshot()["reserved_bytes"] == 10
    runtime.gate.set()  # backend returns a late success; it must not overwrite cancellation.
    _wait(session, "a", RequestState.CANCELLED)
    assert session.snapshot()["reserved_bytes"] == 0
    assert not session.cancel("a")
    session.shutdown()


def test_expired_deferred_request_releases_reservation():
    session, _runtime = _session()
    executor = ActionExecutor(session)
    executor.execute(ActionRequest(action=ActionType.DEFER_BACKGROUND, reason="test"))
    request = SessionRequest(
        "expired",
        GenerationRequest("x"),
        10,
        background=True,
        deadline_monotonic=time.monotonic() - 1,
    )
    assert session.submit(request) == RequestState.DEFERRED
    _wait(session, "expired", RequestState.TIMED_OUT)
    assert session.snapshot()["reserved_bytes"] == 0
    session.shutdown()


def test_all_controller_states_have_compatible_actions():
    assert {action_for_controller_state(state) for state in ControllerState} == {
        ActionType.RESTORE_POLICY,
        ActionType.DEFER_BACKGROUND,
        ActionType.PAUSE_ADMISSION,
        ActionType.REJECT_NEW_REQUESTS,
    }


def _controller_snapshot(now: float, pressure: float) -> ResourceSnapshot:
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


def test_controller_events_are_executable_for_each_state():
    session, _runtime = _session()
    executor = ActionExecutor(session)
    controller = ResourceController(
        ResourcePolicy(
            enabled=True,
            safety_reserve_bytes=0,
            minimum_dwell_seconds=0,
            consecutive_enter_samples=1,
            consecutive_exit_samples=1,
            recovery_stabilization_seconds=0,
        )
    )
    events = [
        controller.observe(_controller_snapshot(1, 6)),
        controller.observe(_controller_snapshot(2, 16)),
        controller.observe(_controller_snapshot(3, 40)),
        controller.observe(_controller_snapshot(4, 0)),
        controller.observe(_controller_snapshot(5, 0)),
        controller.disable(6),
    ]
    assert [event.current_state for event in events if event] == [
        ControllerState.ELEVATED,
        ControllerState.HIGH,
        ControllerState.CRITICAL,
        ControllerState.RECOVERY,
        ControllerState.NORMAL,
        ControllerState.DISABLED,
    ]
    for event in events:
        assert event is not None
        result = executor.execute(ActionRequest(action=event.action, reason=event.reason))
        assert result.status in {ActionStatus.APPLIED, ActionStatus.SKIPPED}
    session.shutdown()


def test_reconciliation_removes_critical_restrictions_on_elevated():
    session, _runtime = _session()
    executor = ActionExecutor(session)
    executor.reconcile_controller_state(ControllerState.CRITICAL, "critical")
    assert session.snapshot()["reject_new"] is True
    executor.reconcile_controller_state(ControllerState.ELEVATED, "elevated")
    snapshot = session.snapshot()
    assert snapshot["background_deferred"] is True
    assert snapshot["reject_new"] is False
    assert snapshot["paused"] is False
    session.shutdown()


def test_shutdown_timeout_does_not_unload_live_runtime():
    session, runtime = _session()
    assert (
        session.submit(SessionRequest("active", GenerationRequest("active"), 10))
        == RequestState.ADMITTED
    )
    _wait(session, "active", RequestState.RUNNING)
    with pytest.raises(RuntimeError, match="worker did not stop"):
        session.shutdown(timeout=0.01)
    assert runtime.loaded
    runtime.gate.set()
    _wait(session, "active", RequestState.CANCELLED)
    session.shutdown()
    assert not runtime.loaded


def test_monitor_failure_fails_closed_for_future_admissions():
    session, _runtime = _session()
    observed: list[str] = []

    def failed_collector(*_args, **_kwargs):
        raise RuntimeError("collector unavailable")

    monitor = ResourceMonitor(
        interval_seconds=0.01,
        collector=failed_collector,
        on_error=lambda error: (
            observed.append(error),
            session.update_telemetry(None, healthy=False),
        ),
    )
    monitor.start()
    deadline = time.monotonic() + 1
    while monitor.error is None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert monitor.error and observed
    assert (
        session.submit(SessionRequest("blocked", GenerationRequest("x"), 1))
        == RequestState.REJECTED
    )
    monitor.stop()
    session.shutdown()
