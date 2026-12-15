from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class VectorView:
    """A small strided 1-D view used to exercise non-contiguous correctness."""

    storage: tuple[float, ...]
    length: int
    stride: int = 1

    def __post_init__(self) -> None:
        if self.length < 1 or self.stride < 1:
            raise ValueError("length and stride must be positive")
        if (self.length - 1) * self.stride >= len(self.storage):
            raise ValueError("view exceeds storage")

    def values(self) -> tuple[float, ...]:
        return tuple(self.storage[index * self.stride] for index in range(self.length))


def _validate_vector(name: str, values: Sequence[float], expected: int | None = None) -> None:
    if not values or (expected is not None and len(values) != expected):
        raise ValueError(f"{name} has an invalid shape")
    if not all(math.isfinite(float(value)) for value in values):
        raise ValueError(f"{name} contains non-finite values")


def rmsnorm(
    values: VectorView, weight: Sequence[float], *, epsilon: float = 1e-5
) -> tuple[float, ...]:
    """Reference RMSNorm supporting a contiguous or strided input view."""

    if epsilon <= 0 or not math.isfinite(epsilon):
        raise ValueError("epsilon must be finite and positive")
    source = values.values()
    _validate_vector("values", source)
    _validate_vector("weight", weight, len(source))
    scale = math.sqrt(sum(float(value) ** 2 for value in source) / len(source) + epsilon)
    return tuple(
        float(value) / scale * float(gain) for value, gain in zip(source, weight, strict=False)
    )


def fused_residual_rmsnorm(
    residual: VectorView, update: VectorView, weight: Sequence[float], *, epsilon: float = 1e-5
) -> tuple[float, ...]:
    """Reference residual add followed by RMSNorm."""

    left, right = residual.values(), update.values()
    if len(left) != len(right):
        raise ValueError("residual and update shapes must match")
    added = tuple(a + b for a, b in zip(left, right, strict=False))
    return rmsnorm(VectorView(added, len(added)), weight, epsilon=epsilon)


def rope(values: VectorView, cosines: Sequence[float], sines: Sequence[float]) -> tuple[float, ...]:
    """Reference rotary embedding for an interleaved even-width vector."""

    source = values.values()
    if len(source) % 2:
        raise ValueError("RoPE requires an even hidden dimension")
    half = len(source) // 2
    _validate_vector("cosines", cosines, half)
    _validate_vector("sines", sines, half)
    result: list[float] = []
    for pair in range(half):
        even, odd = source[2 * pair : 2 * pair + 2]
        cosine, sine = float(cosines[pair]), float(sines[pair])
        result.extend((even * cosine - odd * sine, even * sine + odd * cosine))
    return tuple(result)
