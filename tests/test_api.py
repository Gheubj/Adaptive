from __future__ import annotations

import json
import threading
import time
from http.client import HTTPConnection
from pathlib import Path

import pytest

from adaptive_local.api import ApiError, LocalApiService, load_or_create_token, make_handler
from adaptive_local.models import LocalModel, ModelRegistry
from adaptive_local.resources.schemas import ResourcePolicy
from adaptive_local.runtimes.base import (
    GenerationRequest,
    GenerationResult,
    RuntimeAdapter,
    RuntimeMetadata,
)


class FakeRuntime(RuntimeAdapter):
    def available(self) -> bool:
        return True

    def validate(self, _model: LocalModel) -> tuple[str, ...]:
        return ()

    def load(self, model: LocalModel) -> None:
        self.model = model

    def generate(self, _request: GenerationRequest) -> GenerationResult:
        return GenerationResult("ok", 2, 1, 0.01, 100.0, finish_reason="stop")

    def stream(self, _request: GenerationRequest):
        yield "o"
        yield "k"

    def stop(self) -> None:
        return None

    def unload(self) -> None:
        self.model = None

    def metadata(self) -> RuntimeMetadata:
        model = getattr(self, "model", None)
        return RuntimeMetadata("fake", "1", "fake", (), model.model_id if model else None)


def service(tmp_path: Path) -> LocalApiService:
    model_path = tmp_path / "tiny.gguf"
    model_path.write_bytes(b"model")
    registry = ModelRegistry((LocalModel("tiny", model_path),))
    return LocalApiService(
        registry,
        lambda _model: FakeRuntime(),
        token="t" * 40,
        policy=ResourcePolicy(enabled=True),
        available_bytes=2 * 1024**3,
    )


def test_token_is_owner_only_and_stable(tmp_path: Path) -> None:
    path = tmp_path / "token"
    first = load_or_create_token(path)
    assert len(first) >= 32
    assert path.stat().st_mode & 0o077 == 0
    assert load_or_create_token(path) == first


def test_service_openai_completion_and_stream(tmp_path: Path) -> None:
    api = service(tmp_path)
    payload = {"model": "tiny", "messages": [{"role": "user", "content": "hi"}]}
    result = api.complete(payload)
    assert result["choices"][0]["message"]["content"] == "ok"
    chunks = list(api.complete({**payload, "stream": True}))
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    api.close()


def test_partial_stream_failure_never_reports_stop(tmp_path: Path) -> None:
    class Broken(FakeRuntime):
        def stream(self, _request):
            yield "first"
            raise RuntimeError("boom")

    model_path = tmp_path / "tiny.gguf"
    model_path.write_bytes(b"model")
    api = LocalApiService(
        ModelRegistry((LocalModel("tiny", model_path),)),
        lambda _model: Broken(),
        token="t" * 40,
        available_bytes=2 * 1024**3,
    )
    stream = api.complete(
        {"model": "tiny", "messages": [{"role": "user", "content": "x"}], "stream": True}
    )
    first = next(stream)
    assert first["choices"][0]["delta"]["content"] == "first"
    with pytest.raises(ApiError, match="did not complete"):
        next(stream)
    api.close()


def test_stop_is_rejected_and_origin_is_closed_by_default(tmp_path: Path) -> None:
    api = service(tmp_path)
    with pytest.raises(ApiError):
        api.complete(
            {"model": "tiny", "messages": [{"role": "user", "content": "x"}], "stop": ["."]}
        )


def test_handler_requires_token_and_lists_models(tmp_path: Path) -> None:
    api = service(tmp_path)
    from http.server import ThreadingHTTPServer

    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(api))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=2)
        connection.request("GET", "/v1/models", headers={"Host": "127.0.0.1"})
        assert connection.getresponse().status == 401
        connection.request(
            "GET",
            "/v1/models",
            headers={"Host": "127.0.0.1", "Authorization": "Bearer " + api.token},
        )
        response = connection.getresponse()
        assert response.status == 200
        assert json.loads(response.read())["data"][0]["id"] == "tiny"
        body = json.dumps(
            {"model": "tiny", "messages": [{"role": "user", "content": "hi"}]}
        ).encode()
        connection.request(
            "POST",
            "/v1/chat/completions",
            body=body,
            headers={
                "Host": "127.0.0.1",
                "Authorization": "Bearer " + api.token,
                "Content-Type": "application/json",
                "Content-Length": str(len(body)),
            },
        )
        response = connection.getresponse()
        assert response.status == 200
        assert json.loads(response.read())["choices"][0]["message"]["content"] == "ok"
    finally:
        server.shutdown()
        server.server_close()
        api.close()


def _payload(**fields):
    return {"model": "tiny", "messages": [{"role": "user", "content": "hi"}], **fields}


def test_api_rejects_unregistered_existing_gguf(tmp_path):
    api = service(tmp_path)
    other = tmp_path / "not-registered.gguf"
    other.write_bytes(b"not registered")
    with pytest.raises(ApiError) as error:
        api.complete(_payload(model=str(other)))
    assert error.value.status == 404
    api.close()


def test_admission_rejected_before_stream_is_returned(tmp_path, monkeypatch):
    api = service(tmp_path)
    from types import SimpleNamespace

    monkeypatch.setattr(
        "adaptive_local.api.collect_snapshot",
        lambda: SimpleNamespace(available_ram_bytes=SimpleNamespace(value=1)),
    )
    with pytest.raises(ApiError) as error:
        api.complete(_payload(stream=True))
    assert error.value.status == 503
    api.close()


def test_slow_stream_lossless_and_records_released(tmp_path):
    class Many(FakeRuntime):
        def stream(self, _request):
            yield from map(str, range(70))

    path = tmp_path / "tiny.gguf"
    path.write_bytes(b"model")
    api = LocalApiService(
        ModelRegistry((LocalModel("tiny", path),)),
        lambda _: Many(),
        token="t" * 40,
        available_bytes=2 * 1024**3,
    )
    stream = api.complete(_payload(stream=True))
    time.sleep(0.1)  # let the bounded queue fill
    pieces = [
        c["choices"][0]["delta"]["content"] for c in stream if "content" in c["choices"][0]["delta"]
    ]
    assert pieces == list(map(str, range(70)))
    assert stream.completed
    assert stream.session.status(stream.request.request_id) is None
    api.close()


def test_close_before_iteration_releases_admission(tmp_path):
    api = service(tmp_path)
    stream = api.complete(_payload(stream=True))
    stream.close()
    deadline = time.monotonic() + 2
    while stream.session.snapshot()["reserved_bytes"] and time.monotonic() < deadline:
        time.sleep(0.01)
    assert stream.session.snapshot()["reserved_bytes"] == 0
    assert stream.session.status(stream.request.request_id) is None
    api.close()


@pytest.mark.parametrize("include_usage", [False, True])
def test_http_partial_failure_has_error_and_no_done(tmp_path, include_usage):
    class Broken(FakeRuntime):
        def stream(self, _request):
            yield "first"
            raise RuntimeError("boom")

    path = tmp_path / "tiny.gguf"
    path.write_bytes(b"model")
    api = LocalApiService(
        ModelRegistry((LocalModel("tiny", path),)),
        lambda _: Broken(),
        token="t" * 40,
        available_bytes=2 * 1024**3,
    )
    from adaptive_local.api import BoundedHTTPServer

    server = BoundedHTTPServer(("127.0.0.1", 0), make_handler(api))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    try:
        connection.request(
            "POST",
            "/v1/chat/completions",
            json.dumps(_payload(stream=True, stream_options={"include_usage": include_usage})),
            {"Authorization": "Bearer " + api.token, "Content-Type": "application/json"},
        )
        response = connection.getresponse()
        assert response.status == 200
        body = response.read().decode()
        assert '"content":"first"' in body
        assert '"error":' in body
        assert "[DONE]" not in body
        assert '"finish_reason":"stop"' not in body
        assert '"total_tokens"' not in body
    finally:
        connection.close()
        server.shutdown()
        server.server_close()
        api.close()


@pytest.mark.parametrize("disconnect", [False, True])
def test_http_cancel_or_disconnect_recovers(tmp_path, disconnect):
    import httpx

    from adaptive_local.api import BoundedHTTPServer

    class Controlled(FakeRuntime):
        def __init__(self):
            self.cancelled = threading.Event()
            self.unloaded = threading.Event()

        def load(self, model):
            self.cancelled.clear()
            super().load(model)

        def stream(self, _request):
            yield "first"
            if not self.cancelled.wait(5):
                raise RuntimeError("test cancellation did not arrive")

        def cancel(self):
            self.cancelled.set()
            return True

        def unload(self):
            super().unload()
            self.unloaded.set()

    model = tmp_path / "model.gguf"
    model.write_bytes(b"model")
    runtime = Controlled()
    api = LocalApiService(
        ModelRegistry((LocalModel("tiny", model),)),
        lambda _: runtime,
        token="t" * 40,
        available_bytes=2 * 1024**3,
    )
    server = BoundedHTTPServer(("127.0.0.1", 0), make_handler(api))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        with httpx.Client(
            timeout=8, trust_env=False, headers={"Authorization": f"Bearer {api.token}"}
        ) as client:
            with client.stream(
                "POST", url + "/v1/chat/completions", json=_payload(stream=True)
            ) as response:
                response.raise_for_status()
                events = response.iter_lines()
                first = json.loads(next(events)[6:])
                assert first["choices"][0]["delta"]["content"] == "first"
                request_id = first["id"]
                cancel_url = url + f"/v1/requests/{request_id}/cancel"
                if not disconnect:
                    assert client.post(cancel_url).json() == {"cancelled": True}
                    body = "\n".join(events)
                    assert "request_cancelled" in body
                    assert "[DONE]" not in body
            assert runtime.cancelled.wait(5)
            assert runtime.unloaded.wait(5)
            completed = client.post(url + "/v1/chat/completions", json=_payload())
            completed.raise_for_status()
            assert completed.json()["choices"][0]["message"]["content"] == "ok"
            assert completed.json()["id"] != request_id
            assert client.post(cancel_url).json() == {"cancelled": False}
    finally:
        server.shutdown()
        server.server_close()
        api.close()


def test_unsupported_fields_report_names_not_values(tmp_path):
    api = service(tmp_path)
    try:
        with pytest.raises(ApiError) as error:
            api.complete(_payload(reasoning=False, top_p="private-value"))
        assert error.value.status == 400
        assert error.value.message == "unsupported fields: 'reasoning', 'top_p'"
        assert "private-value" not in error.value.message
        assert not api._sessions
    finally:
        api.close()


@pytest.mark.parametrize("tools", [None, []])
def test_neutral_empty_tools_field_is_accepted(tmp_path, tools):
    api = service(tmp_path)
    payload = _payload(messages=[{"role": "user", "content": "ok"}])
    payload["tools"] = tools
    result = api.complete(payload)
    assert result["choices"][0]["message"]["content"] == "ok"


def test_nonempty_tools_field_remains_unsupported(tmp_path):
    api = service(tmp_path)
    payload = _payload(messages=[{"role": "user", "content": "ok"}])
    payload["tools"] = [{"type": "function", "function": {"name": "do_not_call"}}]
    with pytest.raises(ApiError, match="tools"):
        api.complete(payload)
    api.close()


@pytest.mark.parametrize("role", [[], {}, 1, None])
def test_http_rejects_non_string_message_roles_with_structured_400(tmp_path, role):
    api = service(tmp_path)
    from http.server import ThreadingHTTPServer

    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(api))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        body = json.dumps(_payload(messages=[{"role": role, "content": "ok"}])).encode()
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=2)
        connection.request(
            "POST",
            "/v1/chat/completions",
            body=body,
            headers={
                "Host": "127.0.0.1",
                "Authorization": "Bearer " + api.token,
                "Content-Type": "application/json",
                "Content-Length": str(len(body)),
            },
        )
        response = connection.getresponse()
        assert response.status == 400
        payload = json.loads(response.read())
        assert payload["error"] == {
            "type": "invalid_request_error",
            "message": "only text messages are supported",
        }
    finally:
        server.shutdown()
        server.server_close()
        api.close()


def test_unsupported_field_diagnostics_are_bounded(tmp_path):
    api = service(tmp_path)
    try:
        fields = {f"field_{index:02d}": "private-value" for index in range(20)}
        fields["a" * 1000] = "private-value"
        with pytest.raises(ApiError) as error:
            api.complete(_payload(**fields))
        assert "additional fields omitted" in error.value.message
        assert "a" * 65 not in error.value.message
        assert "private-value" not in error.value.message
        assert len(error.value.message) < 1200
    finally:
        api.close()


@pytest.mark.parametrize("options", [{}, {"include_usage": False}, {"include_usage": True}])
def test_stream_options_usage_contract(tmp_path, options):
    from adaptive_local.runtimes.base import StreamEvent, StreamEventType

    class Metered(FakeRuntime):
        def stream_events(self, _request):
            yield StreamEvent(0, StreamEventType.TEXT, text="ok")
            yield StreamEvent(
                1,
                StreamEventType.TERMINAL,
                finish_reason="stop",
                prompt_tokens=12,
                generated_tokens=2,
            )

    path = tmp_path / "model.gguf"
    path.write_bytes(b"model")
    api = LocalApiService(
        ModelRegistry((LocalModel("tiny", path),)),
        lambda _: Metered(),
        token="t" * 40,
        available_bytes=2 * 1024**3,
    )
    from http.server import ThreadingHTTPServer

    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(api))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    try:
        connection.request(
            "POST",
            "/v1/chat/completions",
            json.dumps(_payload(stream=True, stream_options=options)),
            {"Authorization": "Bearer " + api.token, "Content-Type": "application/json"},
        )
        response = connection.getresponse()
        assert response.status == 200
        lines = [
            line[6:] for line in response.read().decode().splitlines() if line.startswith("data: ")
        ]
        assert lines[-1] == "[DONE]"
        chunks = [json.loads(line) for line in lines[:-1]]
        assert chunks[0]["choices"][0]["delta"]["content"] == "ok"
        if options.get("include_usage"):
            assert len(chunks) == 3
            assert chunks[1]["choices"][0]["finish_reason"] == "stop"
            assert all(chunk["usage"] is None for chunk in chunks[:-1])
            assert chunks[-1]["choices"] == []
            assert chunks[-1]["usage"] == {
                "prompt_tokens": 12,
                "completion_tokens": 2,
                "total_tokens": 14,
            }
            assert len({chunk["id"] for chunk in chunks}) == 1
        else:
            assert len(chunks) == 2
            assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
            assert all("usage" not in chunk for chunk in chunks)
    finally:
        connection.close()
        server.shutdown()
        server.server_close()
        api.close()


@pytest.mark.parametrize(
    "stream,options",
    [
        (False, {"include_usage": True}),
        (True, {"include_usage": 1}),
        (True, {"unknown": True}),
        (True, "invalid"),
    ],
)
def test_stream_options_reject_invalid_before_admission(tmp_path, stream, options):
    api = service(tmp_path)
    try:
        with pytest.raises(ApiError, match="unsupported stream_options") as error:
            api.complete(_payload(stream=stream, stream_options=options))
        assert error.value.status == 400
        assert not api._sessions
    finally:
        api.close()


def test_requested_usage_is_never_fabricated(tmp_path):
    api = service(tmp_path)
    try:
        stream = api.complete(_payload(stream=True, stream_options={"include_usage": True}))
        assert next(stream)["usage"] is None
        assert next(stream)["usage"] is None
        with pytest.raises(ApiError, match="runtime stream usage unavailable"):
            next(stream)
        assert not stream.completed
    finally:
        api.close()
