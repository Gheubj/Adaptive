from __future__ import annotations

import os
import platform
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import psutil

from adaptive_local.quantization.schemas import (
    ArtifactFormat,
    Precision,
    QuantizationManifest,
)
from adaptive_local.quantization.tools import discover_tool, sha256_file

_TARGETS = {
    "q8_0": "Q8_0",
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
) -> QuantizationManifest:
    if target not in {Precision.Q8_0, Precision.K_QUANT, Precision.I_QUANT}:
        raise ValueError(f"pinned llama.cpp quantizer does not verify target {target.value}")
    if not source.is_file():
        raise FileNotFoundError(source)
    available = psutil.virtual_memory().available
    if available <= safety_reserve_bytes:
        raise RuntimeError("quantization would cross the 512 MiB safety reserve")
    source_hash = sha256_file(source)
    tool = discover_tool(quantize_tool, source_commit=source_commit)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(
        tempfile.mkstemp(prefix=f".{output.name}.", suffix=".partial", dir=output.parent)[1]
    )
    os.unlink(temporary)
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
        os.replace(temporary, output)
        return QuantizationManifest(
            source_model_repo=source_repo,
            source_revision=source_revision,
            source_file=str(source),
            source_sha256=source_hash,
            source_architecture=None,
            source_precision=Precision.F16,
            target_quantization=target,
            artifact_format=ArtifactFormat.GGUF,
            conversion_tool=tool,
            quantization_tool=tool,
            arguments=command,
            calibration_dataset=None,
            evaluation_dataset=evaluation_dataset,
            output_sha256=sha256_file(output),
            output_size_bytes=output.stat().st_size,
            created_at=datetime.now(UTC).isoformat(),
            environment={"platform": platform.platform(), "python": platform.python_version()},
            hardware_fingerprint={
                "architecture": platform.machine(),
                "available_ram_bytes": available,
            },
            limitations=("Quality and performance evidence must be collected separately.",),
        )
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
