"""Evidence-gated research kernels with safe reference fallbacks."""

from adaptive_local.kernel_research.benchmark import BenchmarkSummary, benchmark_pair
from adaptive_local.kernel_research.reference import (
    VectorView,
    fused_residual_rmsnorm,
    rmsnorm,
    rope,
)
from adaptive_local.kernel_research.registry import KernelDescriptor, kernel_registry, select_kernel

__all__ = [
    "BenchmarkSummary",
    "KernelDescriptor",
    "VectorView",
    "benchmark_pair",
    "fused_residual_rmsnorm",
    "kernel_registry",
    "rmsnorm",
    "rope",
    "select_kernel",
]
