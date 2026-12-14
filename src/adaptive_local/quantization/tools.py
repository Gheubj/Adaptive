from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

from adaptive_local.quantization.schemas import ToolIdentity


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def discover_tool(path: Path, *, source_commit: str | None = None) -> ToolIdentity:
    if not path.is_file() or not os.access(path, os.X_OK):
        raise FileNotFoundError(f"quantization tool is not executable: {path}")
    completed = subprocess.run([str(path), "--version"], capture_output=True, text=True, timeout=10)
    version = (
        (completed.stdout or completed.stderr).strip().splitlines()[0]
        if completed.returncode == 0
        else None
    )
    return ToolIdentity(
        name=path.name,
        path=str(path),
        sha256=sha256_file(path),
        version=version,
        source_commit=source_commit,
    )
