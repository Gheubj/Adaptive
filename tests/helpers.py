from __future__ import annotations

import threading

from adaptive_local.runtimes.base import (
    GenerationResult,
    RuntimeAdapter,
    RuntimeMetadata,
)


class TestRuntime(RuntimeAdapter):
    """Deterministic in-memory runtime used by resource-management tests."""

    __test__ = False

    def __init__(self):
        self.loaded = False
        self.gate = threading.Event()
        self.calls: list[str] = []

    def available(self):
        return True

    def validate(self, model):
        return ()

    def load(self, model):
        self.loaded = True

    def generate(self, request):
        self.calls.append(request.prompt)
        self.gate.wait(1)
        return GenerationResult("ok", 1, 1, 0.01, 1.0)

    def stream(self, request):
        yield "ok"

    def stop(self):
        self.loaded = False

    def unload(self):
        self.loaded = False

    def cancel(self):
        return True

    def metadata(self):
        return RuntimeMetadata("test", None, "test", (), None)
