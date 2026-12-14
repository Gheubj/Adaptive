from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SupportStatus(StrEnum):
    ADVERTISED = "advertised"
    DETECTED = "detected"
    VERIFIED = "verified"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


class Precision(StrEnum):
    F32 = "f32"
    F16 = "f16"
    BF16 = "bf16"
    Q8_0 = "q8_0"
    Q6_K = "q6_k"
    Q5_K_M = "q5_k_m"
    Q4_K_M = "q4_k_m"
    K_QUANT = "k_quant"
    I_QUANT = "i_quant"
    AWQ = "awq"
    GPTQ = "gptq"
    EXL3 = "exl3"
    FP8 = "fp8"
    NVFP4 = "nvfp4"
    MXFP4 = "mxfp4"
    UNKNOWN = "unknown"


class ArtifactFormat(StrEnum):
    GGUF = "gguf"
    AWQ = "awq"
    GPTQ = "gptq"
    EXL3 = "exl3"
    UNKNOWN = "unknown"


class CapabilityDescriptor(StrictModel):
    name: str
    weight_precision: Precision
    activation_precision: Precision
    kv_precision: Precision
    algorithm: str
    architecture: tuple[str, ...] = ()
    artifact_format: ArtifactFormat
    runtime_support: tuple[str, ...] = ()
    hardware_requirements: tuple[str, ...] = ()
    required_kernels: tuple[str, ...] = ()
    status: SupportStatus
    evidence: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()


class ToolIdentity(StrictModel):
    name: str
    path: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    version: str | None = None
    source_commit: str | None = None
    arguments: tuple[str, ...] = ()


class QuantizationPlan(StrictModel):
    source: str
    source_sha256: str
    source_size_bytes: int = Field(ge=1)
    target: str
    artifact_format: ArtifactFormat
    weight_precision: Precision
    activation_precision: Precision
    kv_precision: Precision
    compatible: bool
    reasons: tuple[str, ...]
    estimated_output_bytes: int | None = Field(default=None, ge=1)
    estimated_temporary_bytes: int | None = Field(default=None, ge=1)
    estimated_runtime_memory_bytes: int | None = Field(default=None, ge=1)
    required_tools: tuple[str, ...] = ()
    evidence_confidence: SupportStatus
    calibration_required: bool
    quality_evidence: str = "unknown"
    dry_run: bool = True
    source_precision: Precision = Precision.UNKNOWN
    tool_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class QuantizationManifest(StrictModel):
    schema_version: str = "1.0"
    source_model_repo: str | None
    source_revision: str | None
    source_file: str
    source_sha256: str
    source_architecture: str | None
    source_precision: Precision
    target_quantization: Precision
    artifact_format: ArtifactFormat
    conversion_tool: ToolIdentity
    quantization_tool: ToolIdentity
    arguments: tuple[str, ...]
    calibration_dataset: dict[str, Any] | None
    evaluation_dataset: dict[str, Any] | None
    output_sha256: str
    output_size_bytes: int = Field(ge=1)
    created_at: str
    environment: dict[str, Any]
    hardware_fingerprint: dict[str, Any]
    limitations: tuple[str, ...] = ()
