from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MetricStatus(StrEnum):
    MEASURED = "measured"
    UNAVAILABLE = "unavailable"
    STALE = "stale"
    ERROR = "error"


class PressureState(StrEnum):
    NORMAL = "normal"
    ELEVATED = "elevated"
    HIGH = "high"
    CRITICAL = "critical"
    UNKNOWN = "unknown"


class PressureKind(StrEnum):
    CPU_CONTENTION = "cpu_contention"
    MEMORY_PRESSURE = "memory_pressure"
    IO_CONTENTION = "io_contention"
    COMBINED_PRESSURE = "combined_pressure"
    UNKNOWN = "unknown"


class ControllerState(StrEnum):
    NORMAL = "normal"
    ELEVATED = "elevated"
    HIGH = "high"
    CRITICAL = "critical"
    RECOVERY = "recovery"
    DISABLED = "disabled"


class AdmissionStatus(StrEnum):
    ACCEPT = "accept"
    DEFER = "defer"
    REJECT = "reject"


class Metric(StrictModel):
    value: float | int | None = None
    status: MetricStatus
    source: str
    detail: str | None = None


class PsiSample(StrictModel):
    some_avg10: float | None = Field(default=None, ge=0)
    full_avg10: float | None = Field(default=None, ge=0)
    total_microseconds: int | None = Field(default=None, ge=0)
    status: MetricStatus
    source: str


class ResourceSnapshot(StrictModel):
    monotonic_seconds: float = Field(ge=0)
    cpu_percent: Metric
    available_ram_bytes: Metric
    swap_used_bytes: Metric
    load_average_1m: Metric
    cpu_psi: PsiSample
    memory_psi: PsiSample
    io_psi: PsiSample
    process_rss_bytes: Metric
    process_cpu_percent: Metric
    errors: tuple[str, ...] = ()


class ResourcePolicy(StrictModel):
    version: str = "resource-policy-v2"
    enabled: bool = False
    sampling_interval_seconds: float = Field(default=1.0, ge=0.1, le=60)
    history_size: int = Field(default=120, ge=1, le=3600)
    safety_reserve_bytes: int = Field(default=512 * 1024**2, ge=0)
    max_concurrency: int = Field(default=1, ge=1, le=128)
    max_pending: int = Field(default=8, ge=0, le=1024)
    elevated_memory_psi_some: float = Field(default=5.0, ge=0, le=100)
    high_memory_psi_some: float = Field(default=15.0, ge=0, le=100)
    critical_memory_psi_some: float = Field(default=35.0, ge=0, le=100)
    elevated_cpu_psi_some: float = Field(default=10.0, ge=0, le=100)
    high_cpu_psi_some: float = Field(default=25.0, ge=0, le=100)
    critical_cpu_psi_some: float = Field(default=50.0, ge=0, le=100)
    elevated_io_psi_some: float = Field(default=10.0, ge=0, le=100)
    high_io_psi_some: float = Field(default=25.0, ge=0, le=100)
    critical_io_psi_some: float = Field(default=50.0, ge=0, le=100)
    elevated_exit_ratio: float = Field(default=0.8, gt=0, lt=1)
    high_exit_ratio: float = Field(default=0.8, gt=0, lt=1)
    critical_exit_ratio: float = Field(default=0.8, gt=0, lt=1)
    consecutive_enter_samples: int = Field(default=2, ge=1, le=120)
    consecutive_exit_samples: int = Field(default=2, ge=1, le=120)
    minimum_dwell_seconds: float = Field(default=5.0, ge=0)
    action_cooldown_seconds: float = Field(default=2.0, ge=0)
    recovery_stabilization_seconds: float = Field(default=10.0, ge=0)
    max_transitions_per_window: int = Field(default=6, ge=1)
    transition_window_seconds: float = Field(default=60.0, gt=0)
    max_telemetry_age_seconds: float = Field(default=5.0, gt=0, le=3600)
    idle_timeout_seconds: float = Field(default=0.0, ge=0, le=86400)
    idle_unload_cooldown_seconds: float = Field(default=30.0, ge=0, le=86400)

    @model_validator(mode="after")
    def _validate_thresholds(self) -> ResourcePolicy:
        for prefix in ("memory", "cpu", "io"):
            values = [
                getattr(self, f"elevated_{prefix}_psi_some"),
                getattr(self, f"high_{prefix}_psi_some"),
                getattr(self, f"critical_{prefix}_psi_some"),
            ]
            if values != sorted(values):
                raise ValueError(f"{prefix} severity thresholds must be ordered")
        return self


class AdmissionRequest(StrictModel):
    request_id: str
    estimated_memory_bytes: int = Field(ge=0)
    background: bool = False


class AdmissionDecision(StrictModel):
    status: AdmissionStatus
    reason: str
    available_bytes: int | None = Field(default=None, ge=0)
    reserved_bytes: int = Field(ge=0)
    safety_reserve_bytes: int = Field(ge=0)
    reservation_id: str | None = None


class ControllerEvent(StrictModel):
    monotonic_seconds: float = Field(ge=0)
    previous_state: ControllerState
    current_state: ControllerState
    reason: str
    action: str | None = None
    target_state: ControllerState | None = None
    pressure_kinds: tuple[PressureKind, ...] = ()
    telemetry_age_seconds: float | None = Field(default=None, ge=0)
    threshold_evidence: tuple[str, ...] = ()
    consecutive_samples: int = Field(default=0, ge=0)
    recovery_progress_seconds: float | None = Field(default=None, ge=0)
    suppression_reason: str | None = None
