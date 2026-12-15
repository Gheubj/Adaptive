from __future__ import annotations

from collections.abc import Callable

from adaptive_local.kernel_research.reference import fused_residual_rmsnorm, rmsnorm, rope
from adaptive_local.kernel_research.schemas import KernelDescriptor, KernelStatus

_DESCRIPTORS = (
    KernelDescriptor(
        "reference-rmsnorm",
        "rmsnorm",
        "python-reference",
        KernelStatus.REFERENCE_ONLY,
        "rmsnorm",
        limitations=("No production dispatch evidence; CPU reference only.",),
    ),
    KernelDescriptor(
        "reference-fused-residual-rmsnorm",
        "fused_residual_rmsnorm",
        "python-reference",
        KernelStatus.REFERENCE_ONLY,
        "fused_residual_rmsnorm",
        limitations=("No production dispatch evidence; CPU reference only.",),
    ),
    KernelDescriptor(
        "reference-rope",
        "rope",
        "python-reference",
        KernelStatus.REFERENCE_ONLY,
        "rope",
        limitations=("No production dispatch evidence; CPU reference only.",),
    ),
)
_FALLBACKS: dict[str, Callable[..., object]] = {
    "rmsnorm": rmsnorm,
    "fused_residual_rmsnorm": fused_residual_rmsnorm,
    "rope": rope,
}


def kernel_registry() -> tuple[KernelDescriptor, ...]:
    return _DESCRIPTORS


def select_kernel(operation: str) -> Callable[..., object]:
    """Return only a safe reference fallback; experimental dispatch is not enabled."""

    try:
        return _FALLBACKS[operation]
    except KeyError as error:
        raise ValueError(f"no safe fallback for kernel operation {operation!r}") from error
