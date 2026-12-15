"""Evidence-gated research kernels with safe reference fallbacks."""

from adaptive_local.kernel_research.benchmark import BenchmarkSummary, benchmark_pair
from adaptive_local.kernel_research.dispatch import (
    DispatchKey,
    KernelEvidence,
    eligible_for_reviewed_dispatch,
)
from adaptive_local.kernel_research.reference import (
    VectorView,
    fused_residual_rmsnorm,
    rmsnorm,
    rope,
)
from adaptive_local.kernel_research.registry import KernelDescriptor, kernel_registry, select_kernel

__all__ = [
    "BenchmarkSummary",
    "DispatchKey",
    "KernelDescriptor",
    "KernelEvidence",
    "VectorView",
    "benchmark_pair",
    "eligible_for_reviewed_dispatch",
    "fused_residual_rmsnorm",
    "kernel_registry",
    "rmsnorm",
    "rope",
    "select_kernel",
]
