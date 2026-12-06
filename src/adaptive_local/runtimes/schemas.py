from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

RUNTIME_SCHEMA_VERSION = "1.0"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SupportStatus(StrEnum):
    ADVERTISED = "advertised"
    DETECTED = "detected"
    VERIFIED = "verified"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


class RuntimeConfigurationChange(StrEnum):
    """Whether an adapter can safely apply a requested configuration change."""

    LIVE_SUPPORTED = "live_supported"
    RESTART_REQUIRED = "restart_required"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


class LifecycleState(StrEnum):
    UNAVAILABLE = "unavailable"
    STOPPED = "stopped"
    STARTING = "starting"
    READY = "ready"
    GENERATING = "generating"
    CANCELLING = "cancelling"
    STOPPING = "stopping"
    FAILED = "failed"


class RuntimeCapability(StrictModel):
    capability_id: str
    status: SupportStatus
    evidence: tuple[str, ...] = ()
    limitation: str | None = None


class RuntimeConfig(StrictModel):
    schema_version: str = RUNTIME_SCHEMA_VERSION
    runtime_id: str = "llama.cpp"
    artifact_id: str | None = None
    model_id: str
    model_path: Path
    backend: Literal["cpu", "cuda", "rocm", "vulkan", "metal"] = "cpu"
    device_ids: tuple[str, ...] = ()
    cpu_threads: int = Field(ge=1, le=1024)
    gpu_layers: int = Field(0, ge=0)
    split_mode: Literal["none", "layer", "tensor"] = "none"
    tensor_split: tuple[float, ...] = ()
    context_size: int = Field(2048, ge=128)
    batch_size: int | None = Field(default=None, ge=1)
    microbatch_size: int | None = Field(default=None, ge=1)
    flash_attention: bool | None = None
    kv_cache_type: str | None = None
    mmap: bool | None = None
    numa: str | None = None
    seed: int = 3407
    startup_timeout: float = Field(60, gt=0, le=600)
    request_timeout: float = Field(120, gt=0, le=3600)

    @model_validator(mode="after")
    def validate_parallel_placement(self) -> RuntimeConfig:
        if self.split_mode == "none" and self.tensor_split:
            raise ValueError("tensor_split requires split_mode=tensor")
        if self.split_mode == "tensor":
            if len(self.device_ids) < 2 or len(self.tensor_split) != len(self.device_ids):
                raise ValueError("tensor split requires one weight per selected device")
            if any(value <= 0 for value in self.tensor_split):
                raise ValueError("tensor split weights must be positive")
            if abs(sum(self.tensor_split) - 1.0) > 0.001:
                raise ValueError("tensor split weights must sum to one")
        if self.split_mode == "layer" and len(self.device_ids) < 2:
            raise ValueError("layer split requires at least two selected devices")
        return self


class RuntimeConfigurationChangeAssessment(StrictModel):
    """Adapter evidence used by the managed restart lifecycle.

    ``requires_explicit_authorization`` is deliberately separate from the
    mechanical restart decision: a backend may be able to restart with a
    different model or context, but Adaptive must not make that quality or
    identity change autonomously.
    """

    change: RuntimeConfigurationChange
    changed_fields: tuple[str, ...] = ()
    requires_explicit_authorization: bool = False
    reason: str


class ValidatedRuntimeConfig(StrictModel):
    requested: RuntimeConfig
    effective: dict[str, object]
    runtime_defaults: tuple[str, ...] = ()
    unsupported_parameters: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    valid: bool


class MemoryEstimate(StrictModel):
    minimum_bytes: int | None = Field(default=None, ge=0)
    maximum_bytes: int | None = Field(default=None, ge=0)
    confidence: Literal["low", "medium", "high", "unknown"]
    source: str
    limitations: tuple[str, ...]


class RuntimeArtifactManifest(StrictModel):
    schema_version: str = RUNTIME_SCHEMA_VERSION
    artifact_id: str
    runtime_name: Literal["llama.cpp"]
    runtime_version: str
    upstream_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    source_url: HttpUrl
    download_url: HttpUrl | None = None
    artifact_origin: Literal["upstream_release", "locally_built_from_pinned_source"]
    platform: str
    architecture: str
    compute_backend: str
    cpu_requirements: tuple[str, ...] = ()
    gpu_requirements: tuple[str, ...] = ()
    driver_requirements: tuple[str, ...] = ()
    archive_format: Literal["tar.gz", "zip"]
    archive_size: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    checksum_source: str
    executable_path: str
    executable_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    license: str
    dependencies: tuple[str, ...] = ()
    validation_status: Literal["verified", "unverified", "rejected"]
    release_channel: Literal["pinned", "experimental"]

    @model_validator(mode="after")
    def safe_executable_path(self) -> RuntimeArtifactManifest:
        path = Path(self.executable_path)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("executable_path must remain inside the artifact")
        return self


class InstalledRuntimeMetadata(StrictModel):
    schema_version: str = RUNTIME_SCHEMA_VERSION
    artifact: RuntimeArtifactManifest
    installed_at: datetime
    installation_path: Path
    executable_sha256: str
    probe_output: str
    verified: bool


class InstallationPlan(StrictModel):
    artifact: RuntimeArtifactManifest
    cache_root: Path
    compatibility_reasons: tuple[str, ...]
    requires_approval: bool = True

    @property
    def download_size(self) -> int:
        return self.artifact.archive_size

    @property
    def expected_disk_bytes(self) -> int:
        return max(self.artifact.archive_size * 8, 64 << 20)
