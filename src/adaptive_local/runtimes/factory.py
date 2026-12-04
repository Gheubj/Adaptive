from __future__ import annotations

from pathlib import Path

from adaptive_local.runtimes.base import RuntimeAdapter
from adaptive_local.runtimes.errors import RuntimeNotFoundError
from adaptive_local.runtimes.ik_llamacpp import IkLlamaCppAdapter
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter


def create_runtime_adapter(
    runtime_id: str, executable: Path, **runtime_options: object
) -> RuntimeAdapter:
    """Create only an implemented, verified adapter.

    Describing a roadmap engine is intentionally not enough to instantiate it. This
    keeps CLI selection fail-closed until an adapter has passed the shared contract
    suite and its local executable has been independently verified.
    """
    if runtime_id == "llama.cpp":
        return LlamaCppAdapter(executable, **runtime_options)
    if runtime_id == "ik_llama.cpp":
        return IkLlamaCppAdapter(executable, **runtime_options)
    raise RuntimeNotFoundError(
        f"runtime adapter {runtime_id!r} is not implemented and verified on this host"
    )
