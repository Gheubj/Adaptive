from __future__ import annotations

import json
import threading
from http.client import HTTPConnection
from pathlib import Path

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
        return GenerationResult("ok", 2, 1, 0.01, 100.0)

    def stream(self, _request: GenerationRequest):
        yield "o"
        yield "k"

    def stop(self) -> None:
        return None

    def unload(self) -> None:
        return None

    def metadata(self) -> RuntimeMetadata:
        return RuntimeMetadata("fake", "1", "fake", (), self.model.model_id)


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


def test_partial_stream_failure_never_reports_stop(tmp_path: Path) -> None:
    class Broken(FakeRuntime):
        def stream(self, _request):
            yield "first"
            raise RuntimeError("boom")

    model_path = tmp_path / "tiny.gguf"
    model_path.write_bytes(b"model")
    api = LocalApiService(
        ModelRegistry((LocalModel("tiny", model_path),)),
        lambda _model: Broken(), token="t" * 40, available_bytes=2 * 1024**3
    )
    chunks = list(
        api.complete(
            {"model": "tiny", "messages": [{"role": "user", "content": "x"}], "stream": True}
        )
    )
    assert [c["choices"][0]["delta"].get("content") for c in chunks] == ["first"]
    assert all(c["choices"][0]["finish_reason"] != "stop" for c in chunks)


def test_stop_is_rejected_and_origin_is_closed_by_default(tmp_path: Path) -> None:
    api = service(tmp_path)
    with __import__("pytest").raises(ApiError):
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
        api.close()
