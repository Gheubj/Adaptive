from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from adaptive_local.runtimes.artifacts import sha256_file
from adaptive_local.runtimes.cache import RuntimeCache


@dataclass(frozen=True)
class DiscoveredRuntime:
    source: str
    executable: Path
    binary_sha256: str
    artifact_id: str | None = None
    active: bool = False


def discover_runtimes(
    cache: RuntimeCache,
    explicit_path: Path | None = None,
    *,
    allow_path: bool = False,
) -> tuple[DiscoveredRuntime, ...]:
    found: list[DiscoveredRuntime] = []
    active_file = cache.metadata / "active.json"
    active_id = (
        json.loads(active_file.read_text())["artifact_id"] if active_file.is_file() else None
    )
    for metadata_file in cache.metadata.glob("*.json") if cache.metadata.exists() else ():
        if metadata_file.name in {"active.json", "previous.json"}:
            continue
        body = json.loads(metadata_file.read_text())
        executable = Path(body["installation_path"]) / body["artifact"]["executable_path"]
        if executable.is_file():
            found.append(
                DiscoveredRuntime(
                    "managed",
                    executable,
                    sha256_file(executable),
                    body["artifact"]["artifact_id"],
                    body["artifact"]["artifact_id"] == active_id,
                )
            )
    if explicit_path and explicit_path.is_file():
        found.append(DiscoveredRuntime("explicit", explicit_path, sha256_file(explicit_path)))
    if allow_path and (path := shutil.which("llama-server")):
        executable = Path(path)
        found.append(DiscoveredRuntime("path", executable, sha256_file(executable)))
    unique = {item.executable.resolve(): item for item in found}
    return tuple(unique.values())
