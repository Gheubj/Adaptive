from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace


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

    ready, details = research.preflight(artifact_dir)

    assert artifact_dir.is_dir()
    assert ready is True
    assert details["status"] == "ready"
