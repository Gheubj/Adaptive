import pytest

from adaptive_local.memory import (
    LargeModelMode,
    MemoryEstimator,
    MemoryObservation,
    ModelMemoryRequest,
    admission_request_from_estimate,
)


def _request(**changes):
    data = dict(
        model_weight_bytes=1_000,
        context_tokens=100,
        layers=2,
        kv_heads=2,
        head_dimension=4,
        kv_bytes_per_element=2,
        compute_buffer_bytes=100,
        runtime_overhead_bytes=100,
        system_reserve_bytes=100,
        available_ram_bytes=10_000,
    )
    data.update(changes)
    return ModelMemoryRequest(**data)


def test_estimator_accounts_for_kv_context_concurrency_and_reserve():
    one = MemoryEstimator().estimate(_request())
    many = MemoryEstimator().estimate(_request(context_tokens=200, concurrency=2))
    assert one.safe_for_admission
    assert many.kv_cache_bytes == one.kv_cache_bytes * 4
    assert many.total_bytes > one.total_bytes


def test_unknown_kv_or_runtime_components_fail_closed():
    unknown_kv = MemoryEstimator().estimate(
        _request(layers=None, kv_heads=None, head_dimension=None, kv_bytes_per_element=None)
    )
    unknown_buffers = MemoryEstimator().estimate(_request(compute_buffer_bytes=None))
    assert not unknown_kv.safe_for_admission
    assert not unknown_buffers.safe_for_admission


def test_large_model_mode_requires_measured_speed_and_never_mutates_request():
    request = _request(minimum_tokens_per_second=None)
    assert not LargeModelMode().plan(request).feasible
    requested = request.model_copy(update={"minimum_tokens_per_second": 1.0})
    assert not LargeModelMode().plan(requested).feasible
    plan = LargeModelMode().plan(requested.model_copy(update={"measured_tokens_per_second": 1.0}))
    assert plan.feasible


def test_large_model_mode_rejects_measured_throughput_below_explicit_minimum():
    request = _request(minimum_tokens_per_second=2.0, measured_tokens_per_second=1.9)
    plan = LargeModelMode().plan(request)
    assert not plan.feasible
    assert "does not satisfy" in plan.explanation[0]


def test_calibration_requires_independent_runs_and_never_reduces_estimate():
    observations = tuple(
        MemoryObservation(
            predicted_bytes=100,
            measured_peak_bytes=peak,
            runtime_id="llama.cpp",
            runtime_binary_sha256="a" * 64,
            model_fingerprint="b" * 64,
            configuration_fingerprint="c" * 64,
            independent_run=True,
        )
        for peak in (110, 125)
    )
    result = MemoryEstimator.calibrate(observations)
    assert result.calibrated
    assert result.multiplier == 1.25
    assert not MemoryEstimator.calibrate(observations[:1]).calibrated


def test_only_safe_estimates_can_enter_existing_admission_controller():
    safe = MemoryEstimator().estimate(_request())
    assert admission_request_from_estimate("one", safe).estimated_memory_bytes == safe.ram_bytes
    unsafe = MemoryEstimator().estimate(_request(available_ram_bytes=1))
    with pytest.raises(ValueError, match="unsafe"):
        admission_request_from_estimate("two", unsafe)
