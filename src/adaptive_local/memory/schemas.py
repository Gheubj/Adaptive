"""Typed, conservative inputs and outputs for memory planning."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MemoryEvidenceKind(StrEnum):
    MEASURED = "measured"
    ESTIMATED = "estimated"
    UNKNOWN = "unknown"


class MemoryEvidence(_Strict):
    kind: MemoryEvidenceKind
    source: str
    detail: str | None = None


class ModelMemoryRequest(_Strict):
    model_weight_bytes: int = Field(gt=0)
    context_tokens: int = Field(gt=0)
    concurrency: int = Field(default=1, ge=1, le=128)
    layers: int | None = Field(default=None, ge=1)
    kv_heads: int | None = Field(default=None, ge=1)
    head_dimension: int | None = Field(default=None, ge=1)
    kv_bytes_per_element: int | None = Field(default=None, ge=1, le=8)
    compute_buffer_bytes: int | None = Field(default=None, ge=0)
    runtime_overhead_bytes: int | None = Field(default=None, ge=0)
    allocator_overhead_ratio: float = Field(default=0.10, ge=0, le=1)
    system_reserve_bytes: int = Field(default=512 * 1024**2, ge=0)
    available_ram_bytes: int | None = Field(default=None, ge=0)
    available_vram_bytes: int | None = Field(default=None, ge=0)
    gpu_offload_fraction: float = Field(default=0, ge=0, le=1)
    minimum_tokens_per_second: float | None = Field(default=None, gt=0)
    measured_tokens_per_second: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def require_kv_shape(self) -> ModelMemoryRequest:
        values = (self.layers, self.kv_heads, self.head_dimension, self.kv_bytes_per_element)
        if any(value is not None for value in values) and any(value is None for value in values):
            raise ValueError("KV-cache dimensions must be complete or entirely unknown")
        return self


class MemoryEstimate(_Strict):
    total_bytes: int | None = Field(default=None, ge=0)
    weight_bytes: int = Field(ge=0)
    kv_cache_bytes: int | None = Field(default=None, ge=0)
    compute_buffer_bytes: int | None = Field(default=None, ge=0)
    runtime_overhead_bytes: int | None = Field(default=None, ge=0)
    allocator_overhead_bytes: int | None = Field(default=None, ge=0)
    system_reserve_bytes: int = Field(ge=0)
    ram_bytes: int | None = Field(default=None, ge=0)
    vram_bytes: int | None = Field(default=None, ge=0)
    evidence: tuple[MemoryEvidence, ...]
    safe_for_admission: bool
    reason: str


class MemoryPlan(_Strict):
    feasible: bool
    mode: str
    estimate: MemoryEstimate
    explanation: tuple[str, ...] = ()


class MemoryObservation(_Strict):
    predicted_bytes: int = Field(gt=0)
    measured_peak_bytes: int = Field(gt=0)
    runtime_id: str
    runtime_binary_sha256: str
    model_fingerprint: str
    configuration_fingerprint: str
    independent_run: bool


class CalibrationResult(_Strict):
    multiplier: float = Field(ge=1)
    sample_count: int = Field(ge=0)
    calibrated: bool
    reason: str
