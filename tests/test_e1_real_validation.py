from __future__ import annotations

import importlib
import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from adaptive_local.cli.main import _runtime_selector
from adaptive_local.models import LocalModel
from adaptive_local.runtimes.errors import RuntimeNotFoundError


@pytest.fixture
def research(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return importlib.import_module("run_e1_real_validation")


def test_fresh_runner_requires_matching_contract(research, monkeypatch, tmp_path):
    runtime = tmp_path / "llama-server"
    runtime.write_bytes(b"synthetic runtime fixture")
    runtime.chmod(0o700)
    model = tmp_path / "model.gguf"
    model.write_bytes(b"GGUF")
    cache = tmp_path / "runtime-cache"
    local_model = LocalModel("approved", model)
    selector = _runtime_selector(runtime, cache, hardware_fingerprint="test-host")
    with pytest.raises(RuntimeNotFoundError, match="runtime verification is detected"):
        selector.select(local_model, engine="llama.cpp")

    monkeypatch.setattr(
        research,
        "inspect_hardware",
        lambda *_: SimpleNamespace(fingerprint=SimpleNamespace(digest="test-host")),
    )
    monkeypatch.setattr(research, "LlamaCppAdapter", lambda *a, **kw: nullcontext(object()))
    # Synthetic test only: the production runner calls the real Phase 7 contract.
    monkeypatch.setattr(research, "_real_contract", lambda *_: {"contract_result": "passed"})
    result = research.verify_runtime_contract(runtime, model, tmp_path)
    assert result["result"]["contract_result"] == "passed"
    selector = _runtime_selector(runtime, cache, hardware_fingerprint="test-host")
    assert selector.select(local_model, engine="llama.cpp").executable == runtime
    other_host = _runtime_selector(runtime, cache, hardware_fingerprint="other-host")
    with pytest.raises(RuntimeNotFoundError, match="runtime verification is detected"):
        other_host.select(local_model, engine="llama.cpp")
    payload = json.loads((cache / "contract-evidence.json").read_text())
    assert payload["contracts"][0]["binary_sha256"] == research.sha256(runtime)


def test_contract_failure_does_not_authorize_runtime(research, monkeypatch, tmp_path):
    monkeypatch.setattr(
        research,
        "inspect_hardware",
        lambda *_: SimpleNamespace(fingerprint=SimpleNamespace(digest="test-host")),
    )
    monkeypatch.setattr(research, "LlamaCppAdapter", lambda *a, **kw: nullcontext(object()))
    monkeypatch.setattr(research, "_real_contract", lambda *_: {"contract_result": "failed"})
    with pytest.raises(research.ResearchFailure, match="runtime_contract_not_passed"):
        research.verify_runtime_contract(tmp_path / "runtime", tmp_path / "model", tmp_path)
    assert not (tmp_path / "runtime-cache" / "contract-evidence.json").exists()


def test_cli_failure_is_reported_without_private_stderr(research, monkeypatch, tmp_path):
    executable = tmp_path / "adaptive"
    executable.write_text(
        "#!/bin/sh\n"
        "echo 'runtime verification is detected; private=/secret/token' >&2\n"
        "exit 2\n"
    )
    executable.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(research.ResearchFailure) as error:
        research.sample_cli(tmp_path / "config", tmp_path)
    assert error.value.code == "cli_runtime_contract_missing_or_invalid"
    assert error.value.exit_code == 2
    assert "/secret/token" not in str(error.value)
