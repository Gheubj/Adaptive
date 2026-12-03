"""Shared behavioural contract for concrete local runtime adapters.

An adapter must run this against a real executable before it can be called a
verified runtime in Phase 7. Unit fixtures may exercise the contract mechanics,
but never satisfy the real-runtime acceptance gate.
"""

from __future__ import annotations

from adaptive_local.models import LocalModel
from adaptive_local.runtimes.base import GenerationRequest, RuntimeAdapter, StreamEventType


def assert_runtime_contract(adapter: RuntimeAdapter, model: LocalModel) -> None:
    """Assert the capability, lifecycle, generation, streaming and cleanup contract."""
    assert adapter.available()
    assert adapter.validate(model) == ()
    assert adapter.detect_capabilities()
    adapter.load(model)
    assert adapter.metadata().loaded_model == model.model_id
    result = adapter.generate(GenerationRequest("Reply with exactly: ok", max_tokens=8))
    assert isinstance(result.text, str)
    assert result.elapsed_seconds >= 0
    events = tuple(adapter.stream_events(GenerationRequest("Reply with exactly: ok", max_tokens=8)))
    assert events[-1].event_type == StreamEventType.TERMINAL
    assert all(event.sequence == index for index, event in enumerate(events))
    adapter.unload()
    assert adapter.metadata().loaded_model is None
