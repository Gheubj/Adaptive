from __future__ import annotations

from pathlib import Path

from adaptive_local.models.gguf import inspect_gguf
from adaptive_local.quantization.capabilities import capability_registry
from adaptive_local.quantization.schemas import (
    ArtifactFormat,
    Precision,
    QuantizationPlan,
    SupportStatus,
)
from adaptive_local.runtimes.artifacts import sha256_file
from adaptive_local.runtimes.errors import ModelIncompatibleError


class QuantizationPlanner:
    def __init__(self, *, available_ram_bytes: int, safety_reserve_bytes: int = 512 * 1024**2):
        self.available_ram_bytes = available_ram_bytes
        self.safety_reserve_bytes = safety_reserve_bytes

    def plan(
        self,
        source: Path,
        *,
        target: Precision,
        artifact_format: ArtifactFormat = ArtifactFormat.GGUF,
        disk_budget_bytes: int | None = None,
        memory_budget_bytes: int | None = None,
        calibration: bool = False,
        source_precision: Precision = Precision.UNKNOWN,
        tool_sha256: str | None = None,
        expected_temporary_bytes: int | None = None,
        estimated_memory_bytes: int | None = None,
        explicit_research_approval: bool = False,
    ) -> QuantizationPlan:
        if not source.is_file():
            raise FileNotFoundError(source)
        size = source.stat().st_size
        reasons: list[str] = []
        compatible = source.suffix.lower() == ".gguf" and artifact_format is ArtifactFormat.GGUF
        metadata = None
        if source.suffix.lower() == ".gguf":
            try:
                metadata = inspect_gguf(source, scan_metadata=True)
            except ModelIncompatibleError as exc:
                compatible = False
                reasons.append(f"invalid GGUF source: {exc}")
        family = (
            Precision.K_QUANT
            if target
            in {
                Precision.Q6_K,
                Precision.Q5_K_M,
                Precision.Q4_K_M,
            }
            else target
        )
        descriptor = next(
            (item for item in capability_registry() if item.weight_precision is family), None
        )
        if not compatible:
            reasons.append("the verified CPU pilot accepts GGUF source and GGUF output only")
        if source_precision not in {Precision.F32, Precision.F16, Precision.BF16}:
            compatible = False
            reasons.append("source precision must be explicitly verified as F32, F16 or BF16")
        file_type_precision = {0: Precision.F32, 1: Precision.F16, 30: Precision.BF16}
        detected_precision = file_type_precision.get(metadata.file_type) if metadata else None
        if detected_precision is None:
            compatible = False
            reasons.append("GGUF general.file_type metadata must identify F32, F16 or BF16")
        elif detected_precision is not source_precision:
            compatible = False
            reasons.append("source precision does not match GGUF general.file_type metadata")
        if descriptor is None:
            compatible = False
            reasons.append(f"no capability descriptor for {target.value}")
        elif descriptor.status is not SupportStatus.VERIFIED and not explicit_research_approval:
            compatible = False
            reasons.append(f"{target.value} has no verified conversion/runtime evidence")
        elif descriptor.status is not SupportStatus.VERIFIED:
            reasons.append(
                "explicit research approval permits execution; recommendation remains disabled"
            )
        estimated = (
            max(1, int(size * 0.55))
            if target
            in {
                Precision.K_QUANT,
                Precision.Q6_K,
                Precision.Q5_K_M,
                Precision.Q4_K_M,
                Precision.I_QUANT,
            }
            else size
        )
        temporary = size + estimated
        if expected_temporary_bytes is not None:
            temporary = expected_temporary_bytes
        if tool_sha256 is None:
            compatible = False
            reasons.append("trusted quantizer digest is required")
        if estimated_memory_bytes is None:
            compatible = False
            reasons.append("conversion memory estimate is required; unknown memory fails closed")
        elif estimated_memory_bytes <= 0:
            compatible = False
            reasons.append("conversion memory estimate must be positive")
        elif estimated_memory_bytes + self.safety_reserve_bytes > self.available_ram_bytes:
            compatible = False
            reasons.append("estimated conversion memory would cross the 512 MiB safety reserve")
        if disk_budget_bytes is not None and temporary > disk_budget_bytes:
            compatible = False
            reasons.append("estimated temporary storage exceeds the requested disk budget")
        if (
            memory_budget_bytes is not None
            and memory_budget_bytes + self.safety_reserve_bytes > self.available_ram_bytes
        ):
            compatible = False
            reasons.append("requested memory budget would cross the 512 MiB safety reserve")
        return QuantizationPlan(
            source=str(source),
            source_sha256=sha256_file(source),
            source_size_bytes=size,
            target=target.value,
            artifact_format=artifact_format,
            weight_precision=target,
            activation_precision=Precision.F16,
            kv_precision=Precision.F16,
            compatible=compatible,
            reasons=tuple(reasons) or ("ready for explicit tool verification",),
            estimated_output_bytes=estimated,
            estimated_temporary_bytes=temporary,
            required_tools=("llama-quantize",),
            evidence_confidence=descriptor.status if descriptor else SupportStatus.UNKNOWN,
            calibration_required=calibration,
            estimated_runtime_memory_bytes=(
                max(1, estimated_memory_bytes) if estimated_memory_bytes is not None else None
            ),
            dry_run=True,
            source_precision=source_precision,
            tool_sha256=tool_sha256,
        )
