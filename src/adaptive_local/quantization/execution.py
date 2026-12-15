from __future__ import annotations

import os
import platform
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import psutil

from adaptive_local.models.gguf import inspect_gguf
from adaptive_local.quantization.planner import QuantizationPlanner
from adaptive_local.quantization.schemas import (
    ArtifactFormat,
    Precision,
    QuantizationManifest,
    QuantizationPlan,
)
from adaptive_local.quantization.tools import discover_tool, sha256_file

_TARGETS = {
    "q8_0": "Q8_0",
    "q6_k": "Q6_K",
    "q5_k_m": "Q5_K_M",
    "q4_k_m": "Q4_K_M",
    "k_quant": "Q4_K_M",
    "i_quant": "IQ4_XS",
}


def execute_quantization(
    source: Path,
    output: Path,
    *,
    target: Precision,
    quantize_tool: Path,
    source_commit: str | None = None,
    source_repo: str | None = None,
    source_revision: str | None = None,
    evaluation_dataset: dict[str, object] | None = None,
    timeout_seconds: float = 3600,
    safety_reserve_bytes: int = 512 * 1024**2,
    expected_tool_sha256: str | None = None,
    source_precision: Precision = Precision.UNKNOWN,
    approved: bool = False,
    plan: QuantizationPlan,
    manifest_path: Path | None = None,
    estimated_memory_bytes: int | None = None,
) -> QuantizationManifest:
    if not approved:
        raise PermissionError("quantization requires explicit approval after a compatible plan")
    if target not in {
        Precision.Q8_0,
        Precision.Q6_K,
        Precision.Q5_K_M,
        Precision.Q4_K_M,
        Precision.K_QUANT,
        Precision.I_QUANT,
    }:
        raise ValueError(f"pinned llama.cpp quantizer does not verify target {target.value}")
    if not source.is_file():
        raise FileNotFoundError(source)
    if output.resolve() == source.resolve():
        raise ValueError("quantization output cannot replace the source artifact")
    if manifest_path is not None and manifest_path.resolve() in {
        source.resolve(),
        output.resolve(),
    }:
        raise ValueError("quantization manifest cannot alias the source or output artifact")
    if output.exists():
        raise FileExistsError(f"refusing to replace existing artifact: {output}")
    if manifest_path is not None and manifest_path.exists():
        raise FileExistsError(f"refusing to replace existing manifest: {manifest_path}")
    metadata = inspect_gguf(source, scan_metadata=True)
    detected_precision = {0: Precision.F32, 1: Precision.F16, 30: Precision.BF16}.get(
        metadata.file_type
    )
    if detected_precision is not source_precision:
        raise ValueError("source precision does not match GGUF general.file_type metadata")
    available = psutil.virtual_memory().available
    if available <= safety_reserve_bytes:
        raise RuntimeError("quantization would cross the 512 MiB safety reserve")
    source_hash = sha256_file(source)
    tool = discover_tool(
        quantize_tool, source_commit=source_commit, expected_sha256=expected_tool_sha256
    )
    computed_plan = QuantizationPlanner(
        available_ram_bytes=available, safety_reserve_bytes=safety_reserve_bytes
    ).plan(
        source,
        target=target,
        source_precision=source_precision,
        tool_sha256=tool.sha256,
        expected_temporary_bytes=source.stat().st_size * 2,
        estimated_memory_bytes=estimated_memory_bytes,
        explicit_research_approval=True,
    )
    if plan.model_dump(exclude={"dry_run"}) != computed_plan.model_dump(exclude={"dry_run"}):
        raise ValueError("execution plan does not match the current source, tool or resources")
    if (
        plan.estimated_temporary_bytes is None
        or shutil.disk_usage(output.parent).free < plan.estimated_temporary_bytes
    ):
        raise RuntimeError("output filesystem lacks the planned temporary storage")
    if not computed_plan.compatible:
        raise RuntimeError("quantization plan rejected: " + "; ".join(computed_plan.reasons))
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{output.name}.", suffix=".partial", dir=output.parent
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    temporary.unlink(missing_ok=True)
    manifest_temporary: Path | None = None
    try:
        command = (str(quantize_tool), str(source), str(temporary), _TARGETS[target.value])
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout_seconds)
        if completed.returncode != 0:
            raise RuntimeError(
                (completed.stderr or completed.stdout).strip()[-2000:] or "quantization failed"
            )
        if not temporary.is_file() or temporary.stat().st_size <= 8:
            raise RuntimeError("quantizer produced no valid artifact")
        if sha256_file(source) != source_hash:
            raise RuntimeError("source changed during quantization")
        with temporary.open("rb") as stream:
            if stream.read(4) != b"GGUF":
                raise RuntimeError("quantizer output is not a GGUF artifact")
        manifest = QuantizationManifest(
            source_model_repo=source_repo,
            source_revision=source_revision,
            source_file=str(source),
            source_sha256=source_hash,
            source_architecture=None,
            source_precision=source_precision,
            target_quantization=target,
            artifact_format=ArtifactFormat.GGUF,
            conversion_tool=tool,
            quantization_tool=tool,
            arguments=command,
            calibration_dataset=None,
            evaluation_dataset=evaluation_dataset,
            output_sha256=sha256_file(temporary),
            output_size_bytes=temporary.stat().st_size,
            created_at=datetime.now(UTC).isoformat(),
            environment={"platform": platform.platform(), "python": platform.python_version()},
            hardware_fingerprint={
                "architecture": platform.machine(),
                "available_ram_bytes": available,
            },
            limitations=("Quality and performance evidence must be collected separately.",),
        )
        if manifest_path is not None:
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_temporary = manifest_path.with_suffix(manifest_path.suffix + ".partial")
            manifest_temporary.write_text(manifest.model_dump_json(indent=2) + "\n")
        os.replace(temporary, output)
        try:
            if manifest_path is not None and manifest_temporary is not None:
                os.replace(manifest_temporary, manifest_path)
        except Exception:
            output.unlink(missing_ok=True)
            raise
        return manifest
    except Exception:
        temporary.unlink(missing_ok=True)
        if manifest_temporary is not None:
            manifest_temporary.unlink(missing_ok=True)
        raise
