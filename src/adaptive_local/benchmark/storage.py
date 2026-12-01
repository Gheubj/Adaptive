from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel


def _data(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, (list, tuple)):
        return [_data(item) for item in value]
    if isinstance(value, dict):
        return {key: _data(item) for key, item in value.items()}
    return value


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w") as handle:
            json.dump(_data(value), handle, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def append_jsonl(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(json.dumps(_data(value), sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def read_jsonl(path: Path, model_type) -> list:
    if not path.exists():
        return []
    result = []
    for number, line in enumerate(path.read_text().splitlines(), 1):
        try:
            result.append(model_type.model_validate_json(line))
        except ValueError as error:
            raise ValueError(f"invalid JSONL at {path}:{number}: {error}") from error
    return result


class ExperimentStore:
    def __init__(self, directory: Path, *, overwrite: bool = False):
        if directory.exists() and any(directory.iterdir()) and not overwrite:
            raise FileExistsError(
                f"experiment directory already exists and is not empty: {directory}"
            )
        directory.mkdir(parents=True, exist_ok=True)
        self.directory = directory

    def write_manifest(self, name: str, value: Any) -> None:
        atomic_json(self.directory / name, value)

    def append(self, name: str, value: Any) -> None:
        append_jsonl(self.directory / name, value)
