from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

BENCHMARK_SCHEMA_VERSION = "1.0"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvaluationMethod(StrEnum):
    NONE = "none"
    EXACT = "exact_match"
    NORMALIZED = "normalized_exact_match"
    NUMERIC = "numeric_tolerance"
    MULTIPLE_CHOICE = "multiple_choice"
    JSON_VALID = "json_validity"
    JSON_SCHEMA = "json_schema"
    REQUIRED_FIELDS = "required_fields"
    INSTRUCTION = "instruction_compliance"
    FACTS = "fact_extraction"
    TOOL_CALL = "tool_call_structure"


class SamplingParameters(StrictModel):
    seed: int = 3407
    temperature: float = Field(0.0, ge=0, le=2)
    top_k: int | None = Field(default=None, ge=0)
    top_p: float | None = Field(default=None, gt=0, le=1)
    max_output_tokens: int = Field(64, ge=1, le=4096)
    stop: tuple[str, ...] = ()


class ResourceBudget(StrictModel):
    timeout_seconds: float = Field(120.0, gt=0, le=3600)
    maximum_ram_bytes: int | None = Field(default=None, ge=1)
    maximum_concurrency: int = Field(1, ge=1, le=16)


class WorkloadManifest(StrictModel):
    schema_version: str = BENCHMARK_SCHEMA_VERSION
    workload_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]+$")
    workload_version: str
    suite: Literal["quick", "standard", "extended", "holdout"]
    category: str
    prompt: str = Field(min_length=1)
    prompt_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    target_input_tokens: int | None = Field(default=None, ge=1)
    expected_output: Any | None = None
    evaluation_method: EvaluationMethod = EvaluationMethod.NONE
    evaluation_options: dict[str, Any] = {}
    context_length: int = Field(2048, ge=128)
    sampling: SamplingParameters = SamplingParameters()
    concurrency: int = Field(1, ge=1, le=16)
    repetitions: int = Field(10, ge=1)
    warmup_runs: int = Field(2, ge=0)
    resource_budget: ResourceBudget = ResourceBudget()
    development: bool = True

    @model_validator(mode="after")
    def validate_hash(self) -> WorkloadManifest:
        import hashlib

        if hashlib.sha256(self.prompt.encode()).hexdigest() != self.prompt_sha256:
            raise ValueError("prompt_sha256 does not match prompt")
        return self


class BenchmarkConfiguration(StrictModel):
    configuration_id: str
    threads: int = Field(ge=-1)
    threads_batch: int | None = Field(default=None, ge=1)
    affinity_cpu_ids: tuple[int, ...] = ()
    context_length: int = Field(ge=128)
    gpu_layers: int = Field(0, ge=0)
    batch_size: int | None = Field(default=None, ge=1)
    microbatch_size: int | None = Field(default=None, ge=1)
    flash_attention: bool | None = None
    kv_cache: str | None = None
    mmap: bool | None = None
    numa: str | None = None


class ModelProvenance(StrictModel):
    model_id: str
    path: str
    file_sha256: str
    size_bytes: int = Field(ge=1)
    family: str
    architecture: str | None = None
    quantization: str
    revision: str | None = None
    tokenizer: str | None = None
    chat_template: str | None = None
    context_length: int | None = None


class RuntimeProvenance(StrictModel):
    runtime: str
    version: str | None = None
    commit: str | None = None
    build: str | None = None
    compute_backend: str
    parameters: dict[str, Any]
    evidence: dict[str, str]


class ExperimentManifest(StrictModel):
    schema_version: str = BENCHMARK_SCHEMA_VERSION
    experiment_id: str
    created_at: datetime
    suite_id: str
    suite_checksum: str
    model: ModelProvenance
    runtime: RuntimeProvenance
    configurations: tuple[BenchmarkConfiguration, ...]
    randomization_seed: int
    primary_metrics: tuple[str, ...]
    invalid_run_reasons: tuple[str, ...]
    protocol_notes: tuple[str, ...]


class ResourceSample(StrictModel):
    schema_version: str = BENCHMARK_SCHEMA_VERSION
    run_id: str
    monotonic_seconds: float = Field(ge=0)
    process_rss_bytes: int | None = Field(default=None, ge=0)
    process_tree_rss_bytes: int | None = Field(default=None, ge=0)
    process_pss_bytes: int | None = Field(default=None, ge=0)
    system_available_ram_bytes: int = Field(ge=0)
    swap_used_bytes: int = Field(ge=0)
    cpu_percent_system: float | None = Field(default=None, ge=0)
    cpu_percent_process: float | None = Field(default=None, ge=0)
    cpu_frequency_hz: int | None = Field(default=None, ge=0)
    cpu_temperature_celsius: float | None = None
    gpu_vram_used_bytes: int | None = Field(default=None, ge=0)
    gpu_utilization_percent: float | None = Field(default=None, ge=0, le=100)
    psi_cpu_some_avg10: float | None = Field(default=None, ge=0)
    psi_memory_some_avg10: float | None = Field(default=None, ge=0)
    psi_io_some_avg10: float | None = Field(default=None, ge=0)
    system_load_1m: float | None = Field(default=None, ge=0)
    power_source: Literal["ac", "battery", "unknown"] = "unknown"


class InferenceMetrics(StrictModel):
    runtime_initialization_seconds: float | None = Field(default=None, ge=0)
    model_loading_seconds: float | None = Field(default=None, ge=0)
    request_latency_seconds: float | None = Field(default=None, ge=0)
    ttft_seconds: float | None = Field(default=None, ge=0)
    tpot_seconds: float | None = Field(default=None, ge=0)
    chunk_intervals_seconds: tuple[float, ...] = ()
    exact_token_itl_available: bool = False
    end_to_end_seconds: float | None = Field(default=None, ge=0)
    prompt_tokens: int | None = Field(default=None, ge=0)
    generated_tokens: int | None = Field(default=None, ge=0)
    prefill_tokens_per_second_runtime: float | None = Field(default=None, ge=0)
    decode_tokens_per_second_client: float | None = Field(default=None, ge=0)
    decode_tokens_per_second_runtime: float | None = Field(default=None, ge=0)
    requests_per_second: float | None = Field(default=None, ge=0)
    observed_peak_process_rss_bytes: int | None = Field(default=None, ge=0)
    minimum_available_ram_bytes: int | None = Field(default=None, ge=0)
    peak_vram_bytes: int | None = Field(default=None, ge=0)
    energy_joules: float | None = Field(default=None, ge=0)
    prefix_cache_hit_rate: float | None = None
    kv_cache_usage_bytes: int | None = None
    draft_acceptance_rate: float | None = None


class DesktopMetrics(StrictModel):
    cpu_scheduling_delays_seconds: tuple[float, ...] = ()
    cpu_task_latencies_seconds: tuple[float, ...] = ()
    missed_intervals: int = Field(0, ge=0)
    io_read_latencies_seconds: tuple[float, ...] = ()
    io_write_latencies_seconds: tuple[float, ...] = ()
    application_latency_seconds: float | None = Field(default=None, ge=0)


class BenchmarkRun(StrictModel):
    schema_version: str = BENCHMARK_SCHEMA_VERSION
    run_id: str
    experiment_id: str
    configuration_id: str
    workload_id: str
    repetition: int = Field(ge=0)
    run_kind: Literal["warmup", "warm", "process_cold", "repeated_prefix"]
    started_at: datetime
    status: Literal["success", "invalid", "failed", "skipped"]
    invalid_reason: str | None = None
    response_text: str = ""
    metrics: InferenceMetrics
    desktop: DesktopMetrics | None = None
    sampling_interval_seconds: float | None = None
    error: str | None = None


class QualityResult(StrictModel):
    schema_version: str = BENCHMARK_SCHEMA_VERSION
    run_id: str
    workload_id: str
    category: str
    method: EvaluationMethod
    passed: bool | None = None
    invalid: bool = False
    score: float | None = Field(default=None, ge=0, le=1)
    reason: str | None = None
    response_text: str


class StatisticalSummary(StrictModel):
    metric: str
    count: int = Field(ge=0)
    mean: float | None = None
    median: float | None = None
    standard_deviation: float | None = None
    minimum: float | None = None
    maximum: float | None = None
    coefficient_of_variation: float | None = None
    p50: float | None = None
    p95: float | None = None
    p99: float | None = None
    confidence_interval_95: tuple[float, float] | None = None
    warning: str | None = None


class ComparisonResult(StrictModel):
    compatible: bool
    warnings: tuple[str, ...]
    baseline_id: str
    candidate_id: str
    metrics: dict[str, dict[str, float | None]]
