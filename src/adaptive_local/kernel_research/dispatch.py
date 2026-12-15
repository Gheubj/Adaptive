"""Conservative evidence records for future kernel dispatch."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DispatchKey:
    architecture: str
    shape: tuple[int, ...]
    dtype: str
    runtime_id: str
    runtime_sha256: str
    kernel_version: str

    def __post_init__(self) -> None:
        if (
            not self.architecture
            or not self.dtype
            or not self.runtime_id
            or not self.kernel_version
        ):
            raise ValueError("dispatch identity fields must be non-empty")
        if not self.shape or any(dimension < 1 for dimension in self.shape):
            raise ValueError("dispatch shape must contain positive dimensions")
        if len(self.runtime_sha256) != 64 or any(
            char not in "0123456789abcdef" for char in self.runtime_sha256
        ):
            raise ValueError("runtime_sha256 must be a lowercase SHA-256 digest")


@dataclass(frozen=True)
class KernelEvidence:
    key: DispatchKey
    kernel_name: str
    correctness_passed: bool
    fallback_passed: bool
    benchmark_samples: int
    median_speedup: float
    e2e_speedup: float | None
    quality_preserved: bool
    approved: bool = False

    def __post_init__(self) -> None:
        if not self.kernel_name or self.benchmark_samples < 2:
            raise ValueError("kernel name and benchmark sample count are invalid")
        if self.median_speedup < 0 or (self.e2e_speedup is not None and self.e2e_speedup < 0):
            raise ValueError("speedup values must be non-negative")


def eligible_for_reviewed_dispatch(evidence: KernelEvidence) -> bool:
    """Return true only for complete evidence; ordinary dispatch remains unchanged."""

    return all(
        (
            evidence.approved,
            evidence.correctness_passed,
            evidence.fallback_passed,
            evidence.quality_preserved,
            evidence.e2e_speedup is not None and evidence.e2e_speedup > 0,
        )
    )
