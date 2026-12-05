from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class StrictPlacementModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EvidenceQuality(StrEnum):
    MEASURED = "measured"
    ESTIMATED = "estimated"
    UNKNOWN = "unknown"


class PlacementStatus(StrEnum):
    FEASIBLE = "feasible"
    REJECTED = "rejected"
    PENDING_VALIDATION = "pending_validation"


class PlacementKind(StrEnum):
    CPU = "cpu_only"
    GPU = "gpu_only"
    HYBRID = "partial_gpu_layers"
    SHARED_MEMORY = "shared_memory"


class PlacementMemoryEstimate(StrictPlacementModel):
    weights_bytes: int = Field(ge=0)
    layer_bytes: int | None = Field(default=None, ge=0)
    kv_cache_bytes: int | None = Field(default=None, ge=0)
    compute_buffer_bytes: int = Field(ge=0)
    runtime_overhead_bytes: int = Field(ge=0)
    ram_bytes: int | None = Field(default=None, ge=0)
    dedicated_vram_bytes: int | None = Field(default=None, ge=0)
    confidence: EvidenceQuality
    limitations: tuple[str, ...] = ()


class TransferCost(StrictPlacementModel):
    device_id: str
    bandwidth_bytes_per_second: float | None = Field(default=None, ge=0)
    numa_node: int | None = Field(default=None, ge=0)
    confidence: EvidenceQuality
    bandwidth_source: str = "unknown"
    limitation: str | None = None


class PlacementCandidate(StrictPlacementModel):
    candidate_id: str
    kind: PlacementKind
    backend: str = "cpu"
    device_id: str | None = None
    gpu_layers: int = Field(default=0, ge=0)
    status: PlacementStatus
    memory: PlacementMemoryEstimate
    transfer: TransferCost | None = None
    explanation: tuple[str, ...]
    requires_restart: bool = True


class PlacementPlan(StrictPlacementModel):
    model_fingerprint: str
    hardware_fingerprint: str
    context_size: int = Field(ge=128)
    generated_at: str
    candidates: tuple[PlacementCandidate, ...]
    notes: tuple[str, ...] = ()
