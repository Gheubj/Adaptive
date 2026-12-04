from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest


def _research_module():
    path = Path(__file__).parents[1] / "scripts" / "run_phase7_runtime_research.py"
    spec = importlib.util.spec_from_file_location("phase7_runtime_research", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_preflight_creates_a_missing_artifact_directory_before_disk_check(
    monkeypatch, tmp_path: Path
) -> None:
    research = _research_module()
    artifact_dir = tmp_path / "missing" / "artifacts"
    gib = 1024**3
    monkeypatch.setattr(
        research.psutil, "virtual_memory", lambda: SimpleNamespace(available=5 * gib)
    )
    monkeypatch.setattr(research.psutil, "swap_memory", lambda: SimpleNamespace(free=2 * gib))
    monkeypatch.setattr(research.shutil, "disk_usage", lambda path: SimpleNamespace(free=9 * gib))
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "github-hosted")
    monkeypatch.setenv("PHASE7B_SWAP_PROVISIONED", "true")

    ready, details = research.preflight(artifact_dir)

    assert artifact_dir.is_dir()
    assert ready is True
    assert details["status"] == "ready"


def test_preflight_rejects_a_non_hosted_machine_even_when_resources_are_sufficient(
    monkeypatch, tmp_path: Path
) -> None:
    research = _research_module()
    gib = 1024**3
    monkeypatch.setattr(
        research.psutil, "virtual_memory", lambda: SimpleNamespace(available=5 * gib)
    )
    monkeypatch.setattr(research.psutil, "swap_memory", lambda: SimpleNamespace(free=2 * gib))
    monkeypatch.setattr(research.shutil, "disk_usage", lambda path: SimpleNamespace(free=9 * gib))
    monkeypatch.delenv("RUNNER_ENVIRONMENT", raising=False)

    ready, details = research.preflight(tmp_path / "artifacts")

    assert ready is False
    assert details["status"] == "blocked"
    assert details["github_hosted_runner"] is False


def test_frozen_protocol_uses_eight_randomized_ab_ba_pairs_and_meaningful_generation() -> None:
    research = _research_module()
    pairs = research.randomized_paired_blocks()

    assert research.PROTOCOL.endswith("v3")
    assert research.BENCHMARK_TOKENS >= 64
    assert len(pairs) == 8
    assert all(set(pair) == {"llama.cpp", "ik_llama.cpp"} for pair in pairs)
    assert pairs.count(("llama.cpp", "ik_llama.cpp")) == 4
    assert pairs.count(("ik_llama.cpp", "llama.cpp")) == 4


def test_paired_latency_analysis_requires_complete_pairs_and_reports_a_difference() -> None:
    research = _research_module()
    raw = [
        {"block": 1, "runtime_id": "llama.cpp", "end_to_end_seconds": 3.0},
        {"block": 1, "runtime_id": "ik_llama.cpp", "end_to_end_seconds": 2.0},
    ] * 8
    raw = [dict(item, block=index // 2 + 1) for index, item in enumerate(raw)]

    analysis = research.paired_latency_analysis(raw)

    assert analysis["samples"] == 8
    assert analysis["mean_seconds"] == 1.0
    assert analysis["interpretation"] == "positive values favor ik_llama.cpp"


def test_failed_build_command_keeps_a_sanitized_diagnostic(monkeypatch) -> None:
    research = _research_module()
    monkeypatch.setattr(
        research.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=2,
            stdout="fatal error in /tmp/phase7b-runtime-work/ik/build/source.cpp: missing header",
        ),
    )

    with pytest.raises(RuntimeError, match="exit 2") as error:
        research.command("cmake", "--build", "build")

    assert "/tmp/phase7b-runtime-work" not in str(error.value)
    assert "<path>" in str(error.value)


def test_runtime_build_targets_only_server_and_disables_optional_web_ui(
    monkeypatch, tmp_path: Path
) -> None:
    research = _research_module()
    calls: list[tuple[str, ...]] = []

    def fake_command(*args: str, **kwargs: object) -> str:
        calls.append(args)
        if args[:3] == ("cmake", "--build", "build"):
            server = tmp_path / "runtime" / "build" / "bin" / "llama-server"
            server.parent.mkdir(parents=True)
            server.write_text("runtime")
        return ""

    monkeypatch.setattr(research, "command", fake_command)

    executable = research.clone_and_build(
        "https://example.invalid/runtime.git", "revision", tmp_path, "runtime"
    )

    configure = calls[2]
    build = calls[3]
    assert "-DLLAMA_BUILD_UI=OFF" in configure
    assert "-DLLAMA_USE_PREBUILT_UI=OFF" in configure
    assert build[build.index("--target") + 1] == "llama-server"
    assert executable.name == "llama-server"
