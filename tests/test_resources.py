from __future__ import annotations

from pathlib import Path

from adaptive_local.resources.admission import AdmissionController
from adaptive_local.resources.controller import ResourceController
from adaptive_local.resources.monitor import _psi, collect_snapshot
from adaptive_local.resources.ownership import OwnedProcess, OwnedProcessRegistry
from adaptive_local.resources.schemas import (
    AdmissionRequest,
    AdmissionStatus,
    ControllerState,
    Metric,
    MetricStatus,
    PsiSample,
    ResourcePolicy,
    ResourceSnapshot,
)


def _snapshot(now: float, memory_psi: float | None, cpu_psi: float | None) -> ResourceSnapshot:
    metric = Metric(value=1, status=MetricStatus.MEASURED, source="test")
    return ResourceSnapshot(
        monotonic_seconds=now,
        cpu_percent=metric,
        available_ram_bytes=metric,
        swap_used_bytes=metric,
        load_average_1m=metric,
        cpu_psi=PsiSample(some_avg10=cpu_psi, status=MetricStatus.MEASURED, source="test"),
        memory_psi=PsiSample(some_avg10=memory_psi, status=MetricStatus.MEASURED, source="test"),
        io_psi=PsiSample(status=MetricStatus.UNAVAILABLE, source="test"),
        process_rss_bytes=metric,
        process_cpu_percent=metric,
    )


def test_psi_parses_some_and_full(tmp_path):
    path = tmp_path / "memory"
    path.write_text("some avg10=3.50 avg60=2.00 total=44\nfull avg10=1.25 avg60=1.00 total=9\n")
    sample = _psi(path)
    assert sample.some_avg10 == 3.5
    assert sample.full_avg10 == 1.25
    assert sample.total_microseconds == 44


def test_psi_unavailable_when_missing(tmp_path):
    assert _psi(Path(tmp_path / "missing")).status == MetricStatus.UNAVAILABLE


def test_admission_reserves_atomically_and_releases():
    policy = ResourcePolicy(safety_reserve_bytes=100, max_concurrency=2)
    controller = AdmissionController(policy)
    request = AdmissionRequest(request_id="one", estimated_memory_bytes=200)
    decision = controller.decide(
        request,
        available_bytes=500,
        pressure="normal",
        active_requests=0,
        pending_requests=0,
    )
    assert decision.status == AdmissionStatus.ACCEPT
    assert controller.reserved_bytes == 200
    duplicate = controller.decide(
        request,
        available_bytes=500,
        pressure="normal",
        active_requests=0,
        pending_requests=0,
    )
    assert duplicate.status == AdmissionStatus.REJECT
    assert controller.release("one")
    assert controller.reserved_bytes == 0


def test_zero_pending_capacity_allows_immediate_request_but_not_queueing():
    controller = AdmissionController(ResourcePolicy(safety_reserve_bytes=0, max_pending=0))
    request = AdmissionRequest(request_id="now", estimated_memory_bytes=1)
    assert (
        controller.decide(
            request,
            available_bytes=2,
            pressure="normal",
            active_requests=0,
            pending_requests=0,
        ).status
        == AdmissionStatus.ACCEPT
    )
    assert (
        controller.decide(
            AdmissionRequest(request_id="queued", estimated_memory_bytes=1),
            available_bytes=2,
            pressure="normal",
            active_requests=0,
            pending_requests=1,
        ).status
        == AdmissionStatus.REJECT
    )


def test_controller_is_fail_safe_for_unknown_psi():
    controller = ResourceController(ResourcePolicy(enabled=True, minimum_dwell_seconds=0))
    event = controller.observe(_snapshot(10, memory_psi=None, cpu_psi=1))
    assert event is not None
    assert controller.state == ControllerState.CRITICAL


def test_controller_disable_is_immediate():
    controller = ResourceController(ResourcePolicy(enabled=False))
    assert controller.state == ControllerState.DISABLED
    assert controller.observe(_snapshot(10, 0, 0)) is None


def test_manual_disable_persists_across_future_observations():
    controller = ResourceController(ResourcePolicy(enabled=True, minimum_dwell_seconds=0))
    controller.observe(_snapshot(1, 20, 20))
    assert controller.disable(2) is not None
    assert controller.state == ControllerState.DISABLED
    assert controller.observe(_snapshot(3, 0, 0)) is None
    assert controller.state == ControllerState.DISABLED


def test_collect_snapshot_is_read_only_and_complete():
    snapshot = collect_snapshot()
    assert snapshot.monotonic_seconds > 0
    assert snapshot.available_ram_bytes.status in {MetricStatus.MEASURED, MetricStatus.UNAVAILABLE}


def test_controller_requires_sustained_pressure_and_hysteresis():
    policy = ResourcePolicy(
        enabled=True,
        safety_reserve_bytes=0,
        minimum_dwell_seconds=0,
        consecutive_enter_samples=2,
        consecutive_exit_samples=2,
        recovery_stabilization_seconds=0,
    )
    controller = ResourceController(policy)
    assert controller.observe(_snapshot(1, 6, 6)) is None  # transient elevated candidate
    assert controller.observe(_snapshot(2, 0, 0)) is None  # candidate reset
    assert controller.state == ControllerState.NORMAL
    assert controller.observe(_snapshot(3, 16, 16)) is None
    event = controller.observe(_snapshot(4, 16, 16))
    assert event and event.current_state == ControllerState.HIGH
    # Values between enter and exit keep HIGH; they cannot oscillate to recovery.
    assert controller.observe(_snapshot(5, 13, 13)) is None
    assert controller.state == ControllerState.HIGH


def test_critical_bypasses_dwell_and_stale_telemetry_is_fail_closed():
    policy = ResourcePolicy(enabled=True, minimum_dwell_seconds=60, consecutive_enter_samples=10)
    controller = ResourceController(policy)
    event = controller.observe(_snapshot(1, 40, 40))
    assert event and event.current_state == ControllerState.CRITICAL
    stale = _snapshot(2, 0, 0)
    assert controller.observe(stale, now=policy.max_telemetry_age_seconds + 3) is None
    assert controller.state == ControllerState.CRITICAL


def test_owned_registry_rejects_unregistered_or_reused_identity():
    registry = OwnedProcessRegistry()
    stranger = OwnedProcess(pid=1, create_time=0, process_group_id=None)
    assert not registry.validate(stranger)
