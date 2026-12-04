from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


def _script(name: str):
    path = Path(__file__).parents[1] / "scripts" / name
    spec = importlib.util.spec_from_file_location(name.replace(".", "_"), path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_frozen_protocol_has_eight_balanced_paired_blocks():
    runner = _script("run_phase8_placement_validation.py")
    orders = runner.paired_orders()
    assert len(orders) == 8
    assert all(set(pair) == {"cpu", "cuda"} for pair in orders)
    assert sum(pair[0] == "cpu" for pair in orders) == 4


def test_paired_analysis_rejects_missing_runtime_and_reports_ci():
    runner = _script("run_phase8_placement_validation.py")
    rows = [
        {"block": block, "placement": kind, "end_to_end_seconds": float(block + offset)}
        for block in range(1, 9)
        for kind, offset in (("cpu", 1), ("cuda", 0))
    ]
    report = runner.paired_analysis(rows)
    assert report["samples"] == 8
    assert report["mean_seconds"] == 1
    with pytest.raises(RuntimeError, match="exactly one CPU"):
        runner.paired_analysis(rows[:-1])


def test_result_archive_redacts_personal_paths(tmp_path):
    runner = _script("run_phase8_placement_validation.py")
    runner._write(tmp_path, "environment.json", {"hostname": "private", "path": "/home/alice/x"})
    runner._write(tmp_path, "protocol.json", {"identity": "test"})
    archive = runner.archive_results(tmp_path, tmp_path / "Adaptive-Results.zip")
    import zipfile

    with zipfile.ZipFile(archive) as zipped:
        body = json.loads(zipped.read("environment.json"))
    assert "hostname" not in body
    assert "path" not in body


def test_portable_builder_refuses_unapproved_or_wrong_hash_artifacts(tmp_path):
    builder = _script("build_gpu_tester_package.py")
    artifact = tmp_path / "payload.bin"
    artifact.write_bytes(b"reviewed")
    base = {"id": "item", "url": "https://example.invalid/item", "license": "MIT", "size_bytes": 8}
    with pytest.raises(ValueError, match="approval"):
        builder.validate_manifest(
            {
                "artifacts": [
                    {**base, "approval_status": "pending_owner_approval", "sha256": "0" * 64}
                ]
            },
            {"item": artifact},
        )
    with pytest.raises(ValueError, match="SHA-256"):
        builder.validate_manifest(
            {"artifacts": [{**base, "approval_status": "approved", "sha256": "0" * 64}]},
            {"item": artifact},
        )
