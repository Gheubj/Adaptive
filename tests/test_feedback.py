from __future__ import annotations

from pathlib import Path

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
from adaptive_local.resources.session import ManagedRuntimeSession
from tests.test_resource_session import TestRuntime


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
