from __future__ import annotations

from pathlib import Path

from adaptive_local.runtimes.cache import RuntimeCache
from adaptive_local.runtimes.errors import RuntimeNotFoundError
from adaptive_local.runtimes.registry import DiscoveredRuntime, discover_runtimes


class RuntimeManager:
    def __init__(self, cache_root: Path):
        self.cache = RuntimeCache(cache_root)

    def discover(
        self, explicit_path: Path | None = None, *, allow_path: bool = False
    ) -> tuple[DiscoveredRuntime, ...]:
        return discover_runtimes(self.cache, explicit_path, allow_path=allow_path)

    def resolve(self, explicit_path: Path | None = None, *, allow_path: bool = False) -> Path:
        runtimes = self.discover(explicit_path, allow_path=allow_path)
        active = next((item for item in runtimes if item.active), None)
        explicit = next((item for item in runtimes if item.source == "explicit"), None)
        selected = active or explicit or (runtimes[0] if runtimes else None)
        if not selected:
            raise RuntimeNotFoundError("no compatible llama.cpp runtime was discovered")
        return selected.executable
