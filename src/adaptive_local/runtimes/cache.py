from __future__ import annotations

import os
from pathlib import Path


class RuntimeCache:
    def __init__(self, root: Path):
        self.root = root
        self.artifacts = root / "artifacts"
        self.installed = root / "installed"
        self.metadata = root / "metadata"
        self.staging = root / "staging"

    def prepare(self) -> None:
        for path in (self.artifacts, self.installed, self.metadata, self.staging):
            path.mkdir(parents=True, exist_ok=True)

    def lock(self) -> int:
        self.prepare()
        return os.open(self.root / ".install.lock", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)

    def unlock(self, descriptor: int) -> None:
        os.close(descriptor)
        (self.root / ".install.lock").unlink(missing_ok=True)
