"""Optional Triton RMSNorm research backend; never mandatory for Adaptive."""

from __future__ import annotations

import math

try:  # pragma: no cover - only exercised on a compatible GPU runner.
    import torch
    import triton
    import triton.language as tl
except ImportError:  # pragma: no cover - normal CPU installation.
    torch = None
    triton = None
    tl = None


def available() -> bool:
    return torch is not None and triton is not None and bool(torch.cuda.is_available())


def _validate(x: object, weight: object) -> None:
    if not available():
        raise RuntimeError("Triton research backend is unavailable")
    if not isinstance(x, torch.Tensor) or not isinstance(weight, torch.Tensor):
        raise TypeError("Triton kernels require torch.Tensor inputs")
    if x.ndim != 2 or weight.ndim != 1 or not x.shape[0] or not x.shape[1] or not weight.shape[0]:
        raise ValueError("RMSNorm requires non-empty [batch, hidden] and [hidden]")
    if x.shape[1] != weight.shape[0]:
        raise ValueError("RMSNorm expects [batch, hidden] and [hidden]")
    if (
        not x.is_cuda
        or not weight.is_cuda
        or x.device != weight.device
        or not x.is_contiguous()
        or not weight.is_contiguous()
    ):
        raise ValueError("only contiguous CUDA tensors on one device are supported")
    if x.dtype not in (torch.float16, torch.bfloat16, torch.float32) or weight.dtype != x.dtype:
        raise TypeError("input and weight dtypes must match and be FP16/BF16/FP32")


if triton is not None:  # pragma: no cover - compiled only on a compatible GPU.

    @triton.jit
    def _rmsnorm(x_ptr, w_ptr, y_ptr, n_cols, eps, BLOCK: tl.constexpr):
        row = tl.program_id(0)
        offsets = tl.arange(0, BLOCK)
        mask = offsets < n_cols
        x = tl.load(x_ptr + row * n_cols + offsets, mask=mask, other=0.0).to(tl.float32)
        w = tl.load(w_ptr + offsets, mask=mask, other=0.0).to(tl.float32)
        scale = tl.rsqrt(tl.sum(x * x, axis=0) / n_cols + eps)
        tl.store(y_ptr + row * n_cols + offsets, x * scale * w, mask=mask)

    @triton.jit
    def _fused(x_ptr, r_ptr, w_ptr, y_ptr, n_cols, eps, BLOCK: tl.constexpr):
        row = tl.program_id(0)
        offsets = tl.arange(0, BLOCK)
        mask = offsets < n_cols
        x = tl.load(x_ptr + row * n_cols + offsets, mask=mask, other=0.0).to(tl.float32)
        residual = tl.load(r_ptr + row * n_cols + offsets, mask=mask, other=0.0).to(tl.float32)
        w = tl.load(w_ptr + offsets, mask=mask, other=0.0).to(tl.float32)
        added = x + residual
        scale = tl.rsqrt(tl.sum(added * added, axis=0) / n_cols + eps)
        tl.store(y_ptr + row * n_cols + offsets, added * scale * w, mask=mask)


def rmsnorm(
    x: object,
    weight: object,
    *,
    epsilon: float = 1e-5,
    block_size: int | None = None,
    num_warps: int = 4,
    num_stages: int = 2,
):
    _validate(x, weight)
    if not isinstance(epsilon, (int, float)) or not math.isfinite(epsilon) or epsilon <= 0:
        raise ValueError("epsilon must be finite and positive")
    output = torch.empty_like(x)
    block = block_size or min(triton.next_power_of_2(x.shape[1]), 4096)
    if block < x.shape[1] or block > 4096:
        raise ValueError("block_size must cover hidden dimension and be at most 4096")
    _rmsnorm[(x.shape[0],)](
        x,
        weight,
        output,
        x.shape[1],
        epsilon,
        BLOCK=block,
        num_warps=num_warps,
        num_stages=num_stages,
    )
    return output


def fused_residual_rmsnorm(
    x: object,
    residual: object,
    weight: object,
    *,
    epsilon: float = 1e-5,
    block_size: int | None = None,
    num_warps: int = 4,
    num_stages: int = 2,
):
    _validate(x, weight)
    if (
        not isinstance(residual, torch.Tensor)
        or residual.shape != x.shape
        or not residual.is_cuda
        or not residual.is_contiguous()
    ):
        raise ValueError("residual must be a contiguous CUDA tensor matching input shape")
    if residual.dtype != x.dtype:
        raise TypeError("residual and input dtypes must match")
    if not isinstance(epsilon, (int, float)) or not math.isfinite(epsilon) or epsilon <= 0:
        raise ValueError("epsilon must be finite and positive")
    output = torch.empty_like(x)
    block = block_size or min(triton.next_power_of_2(x.shape[1]), 4096)
    if block < x.shape[1] or block > 4096:
        raise ValueError("block_size must cover hidden dimension and be at most 4096")
    _fused[(x.shape[0],)](
        x,
        residual,
        weight,
        output,
        x.shape[1],
        epsilon,
        BLOCK=block,
        num_warps=num_warps,
        num_stages=num_stages,
    )
    return output
