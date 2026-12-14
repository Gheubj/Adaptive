from __future__ import annotations

from pathlib import Path

from adaptive_local.quantization.capabilities import capability_registry
from adaptive_local.quantization.schemas import (
    ArtifactFormat,
    Precision,
    QuantizationPlan,
    SupportStatus,
)
from adaptive_local.runtimes.artifacts import sha256_file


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
    ) -> QuantizationPlan:
        if not source.is_file():
            raise FileNotFoundError(source)
        size = source.stat().st_size
        descriptor = next(
            (item for item in capability_registry() if item.weight_precision is target), None
        )
        reasons: list[str] = []
        compatible = source.suffix.lower() == ".gguf" and artifact_format is ArtifactFormat.GGUF
        if not compatible:
            reasons.append("the verified CPU pilot accepts GGUF source and GGUF output only")
        if descriptor is None:
            compatible = False
            reasons.append(f"no capability descriptor for {target.value}")
        elif descriptor.status is not SupportStatus.VERIFIED:
            compatible = False
            reasons.append(f"{target.value} has no verified conversion/runtime evidence")
        estimated = (
            max(1, int(size * 0.55)) if target in {Precision.K_QUANT, Precision.I_QUANT} else size
        )
        temporary = size + estimated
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
            dry_run=True,
        )
