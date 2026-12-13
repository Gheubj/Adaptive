from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from adaptive_local.resources.schemas import ResourcePolicy


class AdaptiveConfig(BaseModel):
    """Validated Phase 0 local runtime configuration."""

    model_config = ConfigDict(extra="forbid")
    registry_path: Path = Path("data/local_model_registry.json")
    runtime_path: Path = Path("vendor/llama.cpp/build/bin/llama-server")
    timeout_seconds: float = Field(120.0, gt=0, le=3600)
    load_timeout_seconds: float = Field(60.0, gt=0, le=600)
    threads: int = Field(6, ge=1, le=1024)
    context_length: int = Field(2048, ge=128)
    log_level: str = "INFO"
    resource_policy: ResourcePolicy = Field(default_factory=ResourcePolicy)


@dataclass(frozen=True)
class LoadedConfig:
    config: AdaptiveConfig
    source: Path | None
    migration_warnings: tuple[str, ...] = ()


_LEGACY_MAP = {"backend_path": "runtime_path", "request_timeout_seconds": "timeout_seconds"}
_LEGACY_LOCAL_KEYS = {"registry_path", "backend_path", "request_timeout_seconds", "log_level"}


def load_config(path: Path | None = None) -> LoadedConfig:
    configured = path or Path(os.getenv("ADAPTIVE_CONFIG", "adaptive.toml"))
    if path is None and "ADAPTIVE_CONFIG" not in os.environ and not configured.exists():
        user_config = Path.home() / ".adaptive" / "adaptive.toml"
        if user_config.exists():
            configured = user_config
    if not configured.exists():
        legacy = Path("adaptiveai.toml")
        if not path and legacy.exists():
            configured = legacy
        else:
            return LoadedConfig(AdaptiveConfig(), None)
    payload = tomllib.loads(configured.read_text())
    if "adaptive" in payload:
        return LoadedConfig(AdaptiveConfig.model_validate(payload["adaptive"]), configured)
    legacy_payload = payload.get("adaptiveai", payload)
    retained = {
        _LEGACY_MAP.get(key, key): legacy_payload[key]
        for key in _LEGACY_LOCAL_KEYS
        if key in legacy_payload
    }
    removed = sorted(set(legacy_payload) - _LEGACY_LOCAL_KEYS)
    warnings = (
        "loaded legacy [adaptiveai] configuration",
        *(f"ignored removed AdaptiveAI setting: {item}" for item in removed),
    )
    return LoadedConfig(AdaptiveConfig.model_validate(retained), configured, tuple(warnings))
