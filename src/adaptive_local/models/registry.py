from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path

from adaptive_local.errors import ModelNotFoundError


@dataclass(frozen=True)
class LocalModel:
    model_id: str
    path: Path
    family: str = "unknown"
    parameters: int | None = None
    quantization: str = "unknown"
    license: str = "unknown"
    context_length: int | None = None
    file_sha256: str | None = None
    source_repo: str | None = None
    revision: str | None = None
    source_filename: str | None = None
    file_size_bytes: int | None = None


@dataclass(frozen=True)
class ModelStatus:
    model: LocalModel
    available: bool
    hash_valid: bool | None
    message: str


class ModelRegistry:
    _write_lock = threading.Lock()

    def __init__(self, models: tuple[LocalModel, ...], source: Path | None = None):
        ids = [item.model_id for item in models]
        if len(ids) != len(set(ids)):
            raise ValueError("model registry contains duplicate model_id values")
        self.source = source
        self._models = {item.model_id: item for item in models}

    @classmethod
    def load(cls, path: Path) -> ModelRegistry:
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('{"models": []}\n')
        payload = json.loads(path.read_text())
        models = tuple(
            LocalModel(**{**row, "path": Path(row["path"])}) for row in payload.get("models", [])
        )
        return cls(models, path)

    def models(self) -> tuple[LocalModel, ...]:
        return tuple(self._models.values())

    def resolve(self, identifier: str) -> LocalModel:
        if identifier in self._models:
            return self._models[identifier]
        path = Path(identifier).expanduser()
        if path.suffix.lower() == ".gguf":
            return LocalModel(model_id=path.stem, path=path)
        raise ModelNotFoundError(
            f"model not found in registry and is not a GGUF path: {identifier}"
        )

    def inspect(self, verify_hash: bool = False) -> tuple[ModelStatus, ...]:
        result = []
        for model in self.models():
            available = model.path.is_file()
            valid = None
            message = "available" if available else f"missing model file: {model.path}"
            if available and verify_hash and model.file_sha256:
                with model.path.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                valid = digest == model.file_sha256
                message = "available; hash valid" if valid else "hash mismatch"
            result.append(ModelStatus(model, available, valid, message))
        return tuple(result)

    def register(self, model: LocalModel) -> None:
        """Persist a model only after its artifact has been validated.

        A registry without a source is intentionally read-only: callers must
        make the storage location explicit rather than silently creating one.
        """
        if self.source is None:
            raise ValueError("cannot persist a registry without a source path")
        with self._write_lock:
            if model.model_id in self._models:
                existing = self._models[model.model_id]
                if existing.path != model.path or existing.file_sha256 != model.file_sha256:
                    raise ValueError(
                        f"model_id already belongs to a different artifact: {model.model_id}"
                    )
                return
            self._models[model.model_id] = model
            payload = {
                "models": [{**item.__dict__, "path": str(item.path)} for item in self.models()]
            }
            temporary = self.source.with_suffix(self.source.suffix + ".tmp")
            with temporary.open("w") as stream:
                json.dump(payload, stream, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.source)
