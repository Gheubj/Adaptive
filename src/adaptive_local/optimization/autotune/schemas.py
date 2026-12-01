from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

AUTOTUNE_SCHEMA_VERSION = "1.0"
SEARCH_SPACE_VERSION = "1.0"
OPTIMIZER_VERSION = "1.0"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TuneMode(StrEnum):
    QUICK = "quick"
    STANDARD = "standard"
    DEEP = "deep"


class TuneProfile(StrEnum):
    SPEED = "speed"
    BALANCED = "balanced"
    DESKTOP = "desktop"
    ENERGY = "energy"


class CandidateConfiguration(StrictModel):
    candidate_id: str
    backend: Literal["cpu", "cuda", "rocm", "vulkan", "metal"] = "cpu"
    threads: int = Field(ge=-1, le=1024)
    threads_batch: int | None = Field(default=None, ge=1, le=1024)
    affinity_cpu_ids: tuple[int, ...] = ()
    context_size: int = Field(ge=128)
    batch_size: int = Field(2048, ge=1)
    microbatch_size: int = Field(512, ge=1)
    gpu_layers: int = Field(0, ge=0)
    flash_attention: bool | None = None
    kv_cache_type: str | None = None
    mmap: bool | None = None
    numa: str | None = None

    @model_validator(mode="after")
    def valid_combination(self) -> CandidateConfiguration:
        if self.microbatch_size > self.batch_size:
            raise ValueError("microbatch_size cannot exceed batch_size")
        if self.backend == "cpu" and (self.gpu_layers or self.flash_attention is True):
            raise ValueError("CPU candidates cannot enable GPU-only parameters")
        return self


class ExcludedCandidate(StrictModel):
    candidate: dict[str, object]
    reason: str


class SearchSpaceManifest(StrictModel):
    schema_version: str = SEARCH_SPACE_VERSION
    created_at: datetime
    hardware_fingerprint: str
    runtime_sha256: str
    model_sha256: str
    model_id: str
    required_context: int
    model_context_limit: int | None
    runtime_context_limit: int | None
    available_parameters: tuple[str, ...]
    unavailable_parameters: dict[str, str]
    candidates: tuple[CandidateConfiguration, ...]
    excluded: tuple[ExcludedCandidate, ...] = ()


class TuningBudget(StrictModel):
    mode: TuneMode
    maximum_wall_seconds: float = Field(gt=0)
    maximum_trials: int = Field(ge=1)
    per_trial_timeout_seconds: float = Field(gt=0)
    maximum_memory_bytes: int | None = Field(default=None, ge=1)
    maximum_concurrent_trials: Literal[1] = 1
    cooldown_seconds: float = Field(0, ge=0, le=60)
    search_repetitions: int = Field(ge=1)
    validation_repetitions: int = Field(ge=2)


class AcceptanceCriteria(StrictModel):
    primary_metric: Literal["decode_tokens_per_second_runtime"] = "decode_tokens_per_second_runtime"
    minimum_improvement_fraction: float = Field(0.05, ge=0)
    require_positive_ci_lower_bound: bool = True
    minimum_quality_score: float = Field(1.0, ge=0, le=1)
    maximum_quality_drop: float = Field(0.0, ge=0, le=1)
    maximum_memory_increase_fraction: float = Field(0.10, ge=0)
    maximum_ttft_regression_fraction: float = Field(0.20, ge=0)
    confidence_level: float = Field(0.95, gt=0, lt=1)


class TrialMetrics(StrictModel):
    decode_tokens_per_second_runtime: float | None = Field(default=None, ge=0)
    prefill_tokens_per_second_runtime: float | None = Field(default=None, ge=0)
    ttft_seconds: float | None = Field(default=None, ge=0)
    request_latency_seconds: float | None = Field(default=None, ge=0)
    peak_ram_bytes: int | None = Field(default=None, ge=0)
    desktop_latency_seconds: float | None = Field(default=None, ge=0)
    quality_score: float | None = Field(default=None, ge=0, le=1)
    error_rate: float = Field(0, ge=0, le=1)
    energy_joules: float | None = Field(default=None, ge=0)


class TrialRecord(StrictModel):
    trial_id: str
    strategy: str
    candidate: CandidateConfiguration
    status: Literal[
        "success",
        "incompatible",
        "insufficient_memory",
        "runtime_failure",
        "timeout",
        "invalid_metrics",
        "quality_failure",
        "budget_exceeded",
        "cancelled",
        "eliminated",
    ]
    metrics: TrialMetrics | None = None
    objective: float | None = None
    elapsed_seconds: float = Field(ge=0)
    reason: str | None = None
    benchmark_directory: Path | None = None


class StrategyResult(StrictModel):
    strategy: str
    seed: int | None
    trials: tuple[TrialRecord, ...]
    best_candidate_id: str | None
    best_objective: float | None
    elapsed_seconds: float = Field(ge=0)
    measurement_seconds: float = Field(ge=0)
    selection_overhead_seconds: float = Field(ge=0)


class ValidationDecision(StrictModel):
    accepted: bool
    candidate_id: str
    baseline_id: str
    median_improvement_fraction: float | None
    confidence_interval_95: tuple[float, float] | None
    quality_passed: bool
    memory_passed: bool
    secondary_metrics_passed: bool
    reasons: tuple[str, ...]


class ProfileKey(StrictModel):
    hardware_fingerprint: str
    model_sha256: str
    runtime_sha256: str
    runtime_version: str
    backend: str
    workload_identity: str
    required_context: int
    objective: TuneProfile
    search_space_version: str = SEARCH_SPACE_VERSION
    optimizer_version: str = OPTIMIZER_VERSION
    benchmark_protocol_version: str = "1.1"
    driver_versions: tuple[str, ...] = ()


class TunedProfile(StrictModel):
    schema_version: str = AUTOTUNE_SCHEMA_VERSION
    created_at: datetime
    key: ProfileKey
    selected: CandidateConfiguration
    baseline: CandidateConfiguration
    validation: ValidationDecision
    metrics: TrialMetrics
    applicability_minimum_available_ram_bytes: int
    source_manifest: Path
    energy_profile_available: bool = False
    limitations: tuple[str, ...] = ()
