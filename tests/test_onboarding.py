import json
from pathlib import Path

import pytest

from adaptive_local.api import load_or_create_token
from adaptive_local.onboarding import (
    RESERVE_BYTES,
    SetupTransaction,
    integration_report,
    preflight,
    user_paths,
    write_config,
)


def test_user_paths_are_stable_and_private(tmp_path: Path) -> None:
    paths = user_paths(tmp_path)
    assert paths["root"] == tmp_path / ".adaptive"
    assert paths["config"].parent == paths["root"]
    assert paths["registry"].is_relative_to(paths["root"])
    assert paths["token"].is_relative_to(paths["root"])


def test_config_is_atomic_and_token_is_owner_only(tmp_path: Path) -> None:
    paths = user_paths(tmp_path)
    write_config(paths["config"], registry=paths["registry"], runtime=tmp_path / "llama-server")
    assert "registry_path = " in paths["config"].read_text()
    assert paths["config"].stat().st_mode & 0o077 == 0
    token = load_or_create_token(paths["token"])
    assert len(token) >= 32
    assert paths["token"].stat().st_mode & 0o077 == 0
    assert token == load_or_create_token(paths["token"])


def test_config_update_preserves_owner_runtime_and_policy(tmp_path: Path) -> None:
    config = tmp_path / "adaptive.toml"
    config.write_text(
        '[adaptive]\nthreads = 3\nruntime_path = "/owner/runtime"\n'
        "[adaptive.resource_policy]\nsafety_reserve_bytes = 536870912\n"
    )
    write_config(config, registry=tmp_path / "registry.json", runtime=tmp_path / "new-runtime")
    text = config.read_text()
    assert 'runtime_path = "/owner/runtime"' in text
    assert "threads = 3" in text
    assert "safety_reserve_bytes = 536870912" in text


def test_setup_transaction_preserves_working_installation_after_verification_failure(
    tmp_path: Path,
) -> None:
    paths = user_paths(tmp_path)
    paths["root"].mkdir(parents=True)
    paths["config"].write_text('[adaptive]\nthreads = 3\nruntime_path = "/owner/runtime"\n')
    paths["registry"].parent.mkdir(parents=True, exist_ok=True)
    paths["registry"].write_text('{"models": [{"model_id": "working"}]}\n')
    paths["token"].write_text("existing-token\n")
    metadata = paths["runtime_cache"] / "metadata"
    metadata.mkdir(parents=True)
    active = metadata / "active.json"
    active.write_text('{"artifact_id": "working-runtime"}\n')

    transaction = SetupTransaction(paths)
    transaction.config.write_text("[adaptive]\nthreads = 99\n")
    transaction.registry.write_text('{"models": [{"model_id": "bad"}]}\n')
    transaction.token.write_text("new-token\n")
    active.write_text('{"artifact_id": "unverified-runtime"}\n')
    transaction.rollback()

    assert paths["config"].read_text().startswith("[adaptive]\nthreads = 3")
    assert paths["registry"].read_text() == '{"models": [{"model_id": "working"}]}\n'
    assert paths["token"].read_text() == "existing-token\n"
    assert active.read_text() == '{"artifact_id": "working-runtime"}\n'
    assert not list(paths["root"].glob(".setup-staging-*"))


def test_integration_guidance_contains_no_secret(tmp_path: Path) -> None:
    report = integration_report("continue", root=tmp_path / ".adaptive")
    encoded = json.dumps(report)
    assert report["capabilities"] == {"text_chat": True, "streaming": True, "tools": False}
    assert "token_file" in report
    assert "Bearer" not in encoded
    assert "api.token" in str(report["token_file"])


@pytest.mark.parametrize("client", ["continue", "open-webui"])
def test_supported_integrations(client: str, tmp_path: Path) -> None:
    assert integration_report(client, root=tmp_path)["client"] == client


def test_unknown_integration_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsupported integration"):
        integration_report("unknown", root=tmp_path)


def test_preflight_reports_unsupported_target_without_starting_services(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr("adaptive_local.onboarding.platform.system", lambda: "Darwin")
    monkeypatch.setattr("adaptive_local.onboarding.platform.machine", lambda: "arm64")
    result = preflight(tmp_path, runtime=tmp_path / "missing")
    assert result.supported is False
    assert result.runtime_present is False
    assert RESERVE_BYTES == 512 * 1024**2
