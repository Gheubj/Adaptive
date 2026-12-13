"""Synthetic harness tests; live inference is a separate hosted protocol."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest


@pytest.fixture
def checks(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return importlib.import_module("e1_live_checks")


def chunk(request_id, text="", finish=None):
    return {
        "id": request_id,
        "choices": [{"delta": {"content": text}, "finish_reason": finish}],
    }


def test_stream_requires_success_terminal_and_done(checks):
    events = [chunk("a", "o"), chunk("a", "k"), chunk("a", finish="stop"), "[DONE]"]
    text, first, request_id = checks.read_stream(events)
    assert (text, request_id) == ("ok", "a")
    assert first is not None
    with pytest.raises(RuntimeError, match="incomplete_stream"):
        checks.read_stream(events[:-1])
    with pytest.raises(RuntimeError, match="incomplete_stream"):
        checks.read_stream([events[0], "[DONE]"])


def test_stream_rejects_mixed_ids_and_errors(checks):
    with pytest.raises(RuntimeError, match="mixed_request_ids"):
        checks.read_stream([chunk("a", "o"), chunk("b", "k"), "[DONE]"])
    with pytest.raises(RuntimeError, match="unexpected_stream_error"):
        checks.read_stream([chunk("a", "o"), {"error": {"type": "request_cancelled"}}])


def test_payload_is_fixed_and_sse_parser_preserves_order(checks):
    request = checks.payload("prompt", stream=True, tokens=512)
    assert request["stream"] is True
    assert request["max_tokens"] == 512
    assert request["temperature"] == 0
    assert request["seed"] == 3407
    assert list(checks.sse([": ignored", 'data: {"id":"a"}', "", "data: [DONE]"])) == [
        {"id": "a"},
        "[DONE]",
    ]


def test_core_stream_requires_success_terminal(checks):
    from adaptive_local.runtimes.base import StreamEvent, StreamEventType

    class Adapter:
        def stream_events(self, _request):
            yield StreamEvent(0, StreamEventType.TEXT, text="ok")
            yield StreamEvent(1, StreamEventType.TERMINAL, finish_reason="stop")

    result = checks.core_stream(Adapter(), None)
    assert result["stream_output_sha256"] == checks.digest("ok")
    assert 0 <= result["stream_ttft_seconds"] <= result["stream_wall_seconds"]
