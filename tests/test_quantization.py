import hashlib
import struct
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest

from adaptive_local.quantization import (
    ArtifactFormat,
    Precision,
    QuantizationPlanner,
    SupportStatus,
)
from adaptive_local.quantization.capabilities import capability_registry
from adaptive_local.quantization.execution import execute_quantization
from adaptive_local.quantization.schemas import QuantizationPlan
from adaptive_local.quantization.tools import discover_tool


def _f16_gguf() -> bytes:
    metadata = bytearray()
    for key, value_type, value in (
        ("general.architecture", 8, "qwen2"),
        ("general.file_type", 4, 1),
    ):
        encoded = key.encode()
        metadata += struct.pack("<Q", len(encoded)) + encoded
        metadata += struct.pack("<I", value_type)
        if value_type == 8:
            encoded_value = value.encode()
            metadata += struct.pack("<Q", len(encoded_value)) + encoded_value
        else:
            metadata += struct.pack("<I", value)
    return b"GGUF" + struct.pack("<IQQ", 3, 0, 2) + metadata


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
    source.write_bytes(_f16_gguf())
    tool = tmp_path / "quantize"
    tool.write_text(
        '#!/bin/sh\nif [ "$1" = "--version" ]; then echo pinned; else cp "$1" "$2"; fi\n'
    )
    tool.chmod(0o700)
    digest = hashlib.sha256(tool.read_bytes()).hexdigest()
    with pytest.raises(TypeError):
        execute_quantization(
            source,
            tmp_path / "candidate.gguf",
            target=Precision.K_QUANT,
            quantize_tool=tool,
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
            plan=QuantizationPlanner(available_ram_bytes=psutil.virtual_memory().available).plan(
                source,
                target=Precision.K_QUANT,
                source_precision=Precision.F16,
                tool_sha256=digest,
                explicit_research_approval=True,
                expected_temporary_bytes=source.stat().st_size * 2,
                estimated_memory_bytes=1024**2,
            ),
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
        plan=QuantizationPlanner(available_ram_bytes=psutil.virtual_memory().available).plan(
            source,
            target=Precision.Q8_0,
            source_precision=Precision.F16,
            tool_sha256=digest,
            explicit_research_approval=True,
            expected_temporary_bytes=source.stat().st_size * 2,
            estimated_memory_bytes=1024**2,
        ),
    )
    assert manifest.output_size_bytes == (tmp_path / "new.gguf").stat().st_size
    assert manifest_path.is_file()


@pytest.mark.parametrize("alias", ["source.gguf", "new.gguf"])
def test_execute_quantization_rejects_manifest_alias(tmp_path: Path, alias: str) -> None:
    source = tmp_path / "source.gguf"
    source.write_bytes(_f16_gguf())
    with pytest.raises(ValueError, match="manifest cannot alias"):
        execute_quantization(
            source,
            tmp_path / "new.gguf",
            target=Precision.Q8_0,
            quantize_tool=tmp_path / "unused-tool",
            source_precision=Precision.F16,
            approved=True,
            plan=QuantizationPlan(
                source=str(source),
                source_sha256="a" * 64,
                source_size_bytes=source.stat().st_size,
                target=Precision.Q8_0.value,
                artifact_format=ArtifactFormat.GGUF,
                weight_precision=Precision.Q8_0,
                activation_precision=Precision.F16,
                kv_precision=Precision.F16,
                tool_sha256="b" * 64,
                evidence_confidence=SupportStatus.UNKNOWN,
                calibration_required=False,
                estimated_temporary_bytes=1,
                estimated_runtime_memory_bytes=1,
                compatible=True,
                reasons=(),
            ),
            manifest_path=tmp_path / alias,
        )


def test_planner_rejects_zero_memory_estimate(tmp_path: Path) -> None:
    source = tmp_path / "source.gguf"
    source.write_bytes(_f16_gguf())
    plan = QuantizationPlanner(available_ram_bytes=8 * 1024**3).plan(
        source,
        target=Precision.Q8_0,
        source_precision=Precision.F16,
        tool_sha256="a" * 64,
        estimated_memory_bytes=0,
        explicit_research_approval=True,
    )
    assert not plan.compatible
    assert any("must be positive" in reason for reason in plan.reasons)


def test_planner_rejects_precision_mismatch_from_gguf_metadata(tmp_path: Path) -> None:
    source = tmp_path / "source.gguf"
    source.write_bytes(_f16_gguf())
    plan = QuantizationPlanner(available_ram_bytes=8 * 1024**3).plan(
        source,
        target=Precision.Q8_0,
        source_precision=Precision.F32,
        tool_sha256="a" * 64,
        estimated_memory_bytes=1024**2,
        explicit_research_approval=True,
    )
    assert not plan.compatible
    assert any("does not match" in reason for reason in plan.reasons)


def test_execution_checks_actual_output_filesystem_space(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.gguf"
    source.write_bytes(_f16_gguf())
    tool = tmp_path / "quantize"
    tool.write_text('#!/bin/sh\ncp "$1" "$2"\n')
    tool.chmod(0o700)
    digest = hashlib.sha256(tool.read_bytes()).hexdigest()
    plan = QuantizationPlanner(available_ram_bytes=8 * 1024**3).plan(
        source,
        target=Precision.Q8_0,
        source_precision=Precision.F16,
        tool_sha256=digest,
        expected_temporary_bytes=source.stat().st_size * 2,
        estimated_memory_bytes=1024**2,
        explicit_research_approval=True,
    )
    monkeypatch.setattr(
        "adaptive_local.quantization.execution.shutil.disk_usage",
        lambda _path: SimpleNamespace(free=0),
    )
    with pytest.raises(RuntimeError, match="temporary storage"):
        execute_quantization(
            source,
            tmp_path / "candidate.gguf",
            target=Precision.Q8_0,
            quantize_tool=tool,
            expected_tool_sha256=digest,
            source_commit="a" * 40,
            source_precision=Precision.F16,
            approved=True,
            plan=plan,
            estimated_memory_bytes=1024**2,
        )
