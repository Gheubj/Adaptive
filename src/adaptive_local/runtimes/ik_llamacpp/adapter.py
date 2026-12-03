from __future__ import annotations

from pathlib import Path

from adaptive_local.runtimes.llamacpp import LlamaCppAdapter


class IkLlamaCppAdapter(LlamaCppAdapter):
    """ik_llama.cpp adapter using its compatible local OpenAI-style server surface.

    The adapter intentionally reuses the loopback-only transport, lifecycle ownership,
    timeout and cancellation behavior that the upstream server interface supports.  It
    becomes eligible for automatic selection only after a real contract artifact has
    verified this exact binary on the current host.
    """

    def __init__(self, executable: Path, **kwargs: object):
        super().__init__(executable, runtime_id="ik_llama.cpp", **kwargs)
