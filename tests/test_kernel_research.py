from __future__ import annotations

import math

import pytest

from adaptive_local.kernel_research import (
    DispatchKey,
    KernelEvidence,
    VectorView,
    benchmark_pair,
    eligible_for_reviewed_dispatch,
    fused_residual_rmsnorm,
    rmsnorm,
    rope,
)
from adaptive_local.kernel_research.registry import kernel_registry, select_kernel
from adaptive_local.kernel_research.schemas import KernelStatus


def test_rmsnorm_supports_contiguous_and_strided_views() -> None:
    weight = (1.0, 0.5, 2.0, 1.5)
    contiguous = rmsnorm(VectorView((1.0, 2.0, 3.0, 4.0), 4), weight)
    strided = rmsnorm(VectorView((1.0, 99.0, 2.0, 99.0, 3.0, 99.0, 4.0), 4, 2), weight)
    assert strided == pytest.approx(contiguous, rel=1e-12, abs=1e-12)


def test_fused_residual_and_rope_are_deterministic() -> None:
    view = VectorView((1.0, 2.0, 3.0, 4.0), 4)
    result = fused_residual_rmsnorm(view, VectorView((1.0, 1.0, 1.0, 1.0), 4), (1.0,) * 4)
    assert result == fused_residual_rmsnorm(view, VectorView((1.0, 1.0, 1.0, 1.0), 4), (1.0,) * 4)
    rotated = rope(view, (1.0, 0.0), (0.0, 1.0))
    assert rotated == pytest.approx((1.0, 2.0, -4.0, 3.0))


@pytest.mark.parametrize(
    "call",
    [
        lambda: rmsnorm(VectorView((1.0, 2.0), 2), (1.0,)),
        lambda: rmsnorm(VectorView((1.0, math.nan), 2), (1.0, 1.0)),
        lambda: rope(VectorView((1.0, 2.0, 3.0), 3), (1.0,), (0.0,)),
        lambda: VectorView((1.0,), 2),
    ],
)
def test_invalid_shapes_values_and_boundaries_fail_closed(call) -> None:
    with pytest.raises(ValueError):
        call()


def test_registry_is_reference_only_and_falls_back() -> None:
    assert all(item.status is KernelStatus.REFERENCE_ONLY for item in kernel_registry())
    assert select_kernel("rmsnorm") is rmsnorm
    with pytest.raises(ValueError):
        select_kernel("unknown")


def test_benchmark_reports_uncertainty() -> None:
    summary, candidate = benchmark_pair(sum, sum, ((1, 2, 3),), warmup=1, samples=3)
    assert summary.samples == candidate.samples == 3
    assert summary.median_seconds >= 0
    assert candidate.standard_error_seconds >= 0


def test_dispatch_evidence_is_exact_and_fail_closed() -> None:
    key = DispatchKey(
        "cpu-test",
        (1, 128),
        "f32",
        "contiguous",
        "cpu",
        "none",
        "llama.cpp",
        "a" * 64,
        "phase13-v1",
        (("python", "3.12"),),
    )
    incomplete = KernelEvidence(key, "rmsnorm", True, True, 9, 1.2, None, True)
    assert not eligible_for_reviewed_dispatch(incomplete, key)
    complete = KernelEvidence(key, "rmsnorm", True, True, 9, 1.2, 1.05, True, approved=True)
    assert eligible_for_reviewed_dispatch(complete, key)
    slower = KernelEvidence(key, "rmsnorm", True, True, 9, 1.2, 0.99, True, approved=True)
    assert not eligible_for_reviewed_dispatch(slower, key)
    other_key = DispatchKey(
        "cpu-test",
        (1, 256),
        "f32",
        "contiguous",
        "cpu",
        "none",
        "llama.cpp",
        "a" * 64,
        "phase13-v1",
    )
    assert not eligible_for_reviewed_dispatch(complete, other_key)
    with pytest.raises(ValueError):
        KernelEvidence(key, "rmsnorm", True, True, 9, float("nan"), 1.05, True)
    with pytest.raises(ValueError):
        DispatchKey("", (1,), "f32", "contiguous", "cpu", "none", "runtime", "a" * 64, "v1")
