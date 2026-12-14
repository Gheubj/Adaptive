import hashlib
import struct
from pathlib import Path

import pytest

from adaptive_local.quantization import (
    ArtifactFormat,
    Precision,
    QuantizationPlanner,
    SupportStatus,
)
from adaptive_local.quantization.capabilities import capability_registry
from adaptive_local.quantization.execution import execute_quantization
from adaptive_local.quantization.tools import discover_tool


def test_capability_registry_is_explicit_and_fail_closed() -> None:
    entries = {item.name: item for item in capability_registry()}
    assert entries["gguf-k-quants"].status is SupportStatus.UNKNOWN
    assert entries["awq"].status is SupportStatus.UNKNOWN
    assert entries["nvfp4"].status is SupportStatus.UNKNOWN


def test_planner_rejects_unverified_format_without_side_effects(tmp_path: Path) -> None:
    source = tmp_path / "source.gguf"
    source.write_bytes(b"GGUF" + b"x" * 1024)
    plan = QuantizationPlanner(available_ram_bytes=8 * 1024**3).plan(
        source, target=Precision.K_QUANT, artifact_format=ArtifactFormat.GGUF
    )
    assert plan.compatible is False
    assert "no verified conversion/runtime evidence" in " ".join(plan.reasons)
    assert tuple(tmp_path.iterdir()) == (source,)


def test_planner_rejects_non_gguf_pilot(tmp_path: Path) -> None:
    source = tmp_path / "source.bin"
    source.write_bytes(b"source")
    plan = QuantizationPlanner(available_ram_bytes=8 * 1024**3).plan(
        source, target=Precision.Q8_0, artifact_format=ArtifactFormat.AWQ
    )
    assert plan.compatible is False
    assert any("GGUF source" in reason for reason in plan.reasons)


def test_planner_preserves_safety_reserve_and_disk_constraints(tmp_path: Path) -> None:
    source = tmp_path / "source.gguf"
    source.write_bytes(b"GGUF" + b"x" * 1024)
    plan = QuantizationPlanner(available_ram_bytes=1024**3).plan(
        source,
        target=Precision.Q8_0,
        disk_budget_bytes=1,
        memory_budget_bytes=600 * 1024**2,
    )
    assert any("disk budget" in reason for reason in plan.reasons)
    assert any("512 MiB" in reason for reason in plan.reasons)


@pytest.mark.parametrize("target", [Precision.AWQ, Precision.GPTQ, Precision.EXL3, Precision.FP8])
def test_non_cpu_pilot_targets_are_not_claimed(target: Precision, tmp_path: Path) -> None:
    source = tmp_path / "source.gguf"
    source.write_bytes(b"GGUF" + b"x" * 128)
    plan = QuantizationPlanner(available_ram_bytes=8 * 1024**3).plan(source, target=target)
    assert plan.compatible is False


def test_tool_identity_binds_checksum_and_source_commit(tmp_path: Path) -> None:
    tool = tmp_path / "tool"
    tool.write_text("#!/bin/sh\nprintf 'tool 1\\n'\n")
    tool.chmod(0o700)
    digest = hashlib.sha256(tool.read_bytes()).hexdigest()
    identity = discover_tool(tool, source_commit="a" * 40, expected_sha256=digest)
    assert identity.sha256
    assert identity.source_commit == "a" * 40


def test_execution_requires_approval_and_never_replaces_existing_output(tmp_path: Path) -> None:
    source = tmp_path / "source.gguf"
    source.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, 0))
    tool = tmp_path / "quantize"
    tool.write_text(
        '#!/bin/sh\nif [ "$1" = "--version" ]; then echo pinned; else cp "$1" "$2"; fi\n'
    )
    tool.chmod(0o700)
    digest = hashlib.sha256(tool.read_bytes()).hexdigest()
    with pytest.raises(PermissionError):
        execute_quantization(
            source,
            tmp_path / "candidate.gguf",
            target=Precision.K_QUANT,
            quantize_tool=tool,
            expected_tool_sha256=digest,
            source_commit="a" * 40,
            source_precision=Precision.F16,
        )
    output = tmp_path / "candidate.gguf"
    output.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        execute_quantization(
            source,
            output,
            target=Precision.K_QUANT,
            quantize_tool=tool,
            expected_tool_sha256=digest,
            source_commit="a" * 40,
            source_precision=Precision.F16,
            approved=True,
        )

    manifest_path = tmp_path / "new.gguf.manifest.json"
    manifest = execute_quantization(
        source,
        tmp_path / "new.gguf",
        target=Precision.Q8_0,
        quantize_tool=tool,
        expected_tool_sha256=digest,
        source_commit="a" * 40,
        source_precision=Precision.F16,
        approved=True,
        estimated_memory_bytes=1024**2,
        manifest_path=manifest_path,
    )
    assert manifest.output_size_bytes == (tmp_path / "new.gguf").stat().st_size
    assert manifest_path.is_file()
