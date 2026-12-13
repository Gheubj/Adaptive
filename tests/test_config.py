from pathlib import Path

import pytest
from pydantic import ValidationError

from adaptive_local.config import AdaptiveConfig, load_config


def test_defaults_are_local_and_minimal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    loaded = load_config()
    assert loaded.source is None
    assert loaded.config.runtime_path.name == "llama-server"


def test_new_config_rejects_unknown_fields(tmp_path):
    path = tmp_path / "adaptive.toml"
    path.write_text("[adaptive]\ncloud_provider = 'forbidden'\n")
    with pytest.raises(ValidationError):
        load_config(path)


def test_legacy_config_keeps_local_keys_and_warns(tmp_path):
    path = tmp_path / "adaptiveai.toml"
    path.write_text(
        "[adaptiveai]\nbackend_path='llama-server'\n"
        "request_timeout_seconds=7\ndefault_routing_mode='balanced'\n"
    )
    loaded = load_config(path)
    assert loaded.config.runtime_path == Path("llama-server")
    assert loaded.config.timeout_seconds == 7
    assert any("default_routing_mode" in item for item in loaded.migration_warnings)


def test_generated_user_config_is_discovered_without_cwd_editing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("adaptive_local.config.settings.Path.home", lambda: tmp_path)
    user_config = tmp_path / ".adaptive" / "adaptive.toml"
    user_config.parent.mkdir()
    user_config.write_text("[adaptive]\nthreads = 3\n")
    loaded = load_config()
    assert loaded.source == user_config
    assert loaded.config.threads == 3


def test_config_bounds():
    with pytest.raises(ValidationError):
        AdaptiveConfig(timeout_seconds=0)
