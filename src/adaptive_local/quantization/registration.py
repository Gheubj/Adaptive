from __future__ import annotations

import json
from pathlib import Path

from adaptive_local.models.registry import LocalModel, ModelRegistry


class RegistryTransaction:
    """Snapshot a registry so failed quality/load checks can roll it back."""

    def __init__(self, path: Path):
        self.path = path
        self.before = path.read_bytes() if path.exists() else None
        self._committed = False

    def register(self, model: LocalModel) -> None:
        ModelRegistry.load(self.path).register(model)

    def commit(self) -> None:
        self._committed = True

    def rollback(self) -> None:
        if self._committed:
            return
        if self.before is None:
            self.path.unlink(missing_ok=True)
        else:
            self.path.write_bytes(self.before)

    def __enter__(self) -> RegistryTransaction:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        if exc_type is not None:
            self.rollback()
        return False


def validate_registry_json(path: Path) -> None:
    payload = json.loads(path.read_text())
    if not isinstance(payload, dict) or not isinstance(payload.get("models", []), list):
        raise ValueError("invalid model registry")
