# ruff: noqa: E501
"""Optional, loopback-only OpenAI-compatible local API.

The API is deliberately a thin transport over a caller-supplied RuntimeAdapter.
It does not discover, download, or route to remote models.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from adaptive_local.models import LocalModel, ModelRegistry
from adaptive_local.resources.admission import AdmissionController
from adaptive_local.resources.schemas import (
    AdmissionRequest,
    AdmissionStatus,
    PressureState,
    ResourcePolicy,
)
from adaptive_local.runtimes.base import GenerationRequest, RuntimeAdapter

MAX_BODY_BYTES = 1 * 1024 * 1024
SUPPORTED_FIELDS = frozenset(
    {"model", "messages", "max_tokens", "temperature", "seed", "stream", "stop"}
)


class ApiError(Exception):
    def __init__(self, status: int, error_type: str, message: str):
        super().__init__(message)
        self.status, self.error_type, self.message = status, error_type, message


def load_or_create_token(path: Path) -> str:
    """Load a per-install token, creating it with owner-only permissions."""
    if path.exists():
        if path.stat().st_mode & 0o077:
            raise RuntimeError(f"API token file permissions are too broad: {path}")
        token = path.read_text().strip()
        if len(token) < 32:
            raise RuntimeError(f"API token file is too short: {path}")
        return token
    path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    flags = 0o600
    path.write_text(token + "\n")
    try:
        path.chmod(flags)
    except OSError as error:
        raise RuntimeError("could not restrict API token permissions") from error
    return token


def _message_text(messages: Any) -> str:
    if not isinstance(messages, list) or not messages:
        raise ApiError(400, "invalid_request_error", "messages must be a non-empty array")
    rendered: list[str] = []
    for item in messages:
        if not isinstance(item, dict) or item.get("role") not in {"system", "user", "assistant"}:
            raise ApiError(400, "invalid_request_error", "messages contain an invalid role")
        content = item.get("content")
        if not isinstance(content, str):
            raise ApiError(400, "invalid_request_error", "only string message content is supported")
        rendered.append(f"{item['role']}: {content}")
    return "\n".join(rendered)


class LocalApiService:
    """Thread-safe API service with bounded admission and owned runtime cleanup."""

    def __init__(
        self,
        registry: ModelRegistry,
        runtime_factory: Callable[[LocalModel], RuntimeAdapter],
        *,
        token: str,
        policy: ResourcePolicy | None = None,
        available_bytes: int | None = None,
        max_body_bytes: int = MAX_BODY_BYTES,
    ):
        self.registry = registry
        self.runtime_factory = runtime_factory
        self.token = token
        self.policy = policy or ResourcePolicy(enabled=True)
        self.available_bytes = available_bytes
        self.max_body_bytes = max_body_bytes
        self._runtimes: dict[str, RuntimeAdapter] = {}
        self._locks: dict[str, threading.RLock] = {}
        self._admission = AdmissionController(self.policy.model_copy(update={"enabled": True}))
        self._cancel: dict[str, tuple[str, RuntimeAdapter]] = {}
        self._lock = threading.RLock()

    def models(self) -> list[dict[str, Any]]:
        result = []
        for model in self.registry.models():
            if not model.path.is_file():
                continue
            runtime = self.runtime_factory(model)
            if not runtime.available() or runtime.validate(model):
                continue
            result.append({"id": model.model_id, "object": "model", "owned_by": "adaptive"})
        return result

    def _runtime(self, model: LocalModel) -> tuple[RuntimeAdapter, threading.RLock]:
        with self._lock:
            runtime = self._runtimes.get(model.model_id)
            if runtime is None:
                runtime = self.runtime_factory(model)
                try:
                    runtime.load_model(model)
                except Exception as error:
                    raise ApiError(503, "backend_error", f"runtime failed to load model: {error}") from error
                self._runtimes[model.model_id] = runtime
                self._locks[model.model_id] = threading.RLock()
            return runtime, self._locks[model.model_id]

    def _admit(self, request_id: str, model: LocalModel) -> None:
        estimate = model.path.stat().st_size
        decision = self._admission.decide(
            AdmissionRequest(request_id=request_id, estimated_memory_bytes=estimate),
            available_bytes=self.available_bytes,
            pressure=PressureState.NORMAL if self.available_bytes is not None else PressureState.UNKNOWN,
            active_requests=0,
            pending_requests=0,
        )
        if decision.status != AdmissionStatus.ACCEPT:
            raise ApiError(503, "resource_exhausted", decision.reason)

    def complete(self, payload: dict[str, Any], disconnected: Callable[[], bool] | None = None) -> dict[str, Any] | Iterator[dict[str, Any]]:
        unknown = set(payload) - SUPPORTED_FIELDS
        if unknown:
            raise ApiError(400, "invalid_request_error", f"unsupported fields: {', '.join(sorted(unknown))}")
        model_id = payload.get("model")
        if not isinstance(model_id, str):
            raise ApiError(400, "invalid_request_error", "model is required")
        try:
            model = self.registry.resolve(model_id)
        except Exception as error:
            raise ApiError(404, "model_not_found", str(error)) from error
        if not model.path.is_file():
            raise ApiError(404, "model_not_found", "registered model file is unavailable")
        prompt = _message_text(payload.get("messages"))
        max_tokens = payload.get("max_tokens", 64)
        temperature = payload.get("temperature", 0.0)
        seed = payload.get("seed", 3407)
        if not isinstance(max_tokens, int) or not 1 <= max_tokens <= 8192:
            raise ApiError(400, "invalid_request_error", "max_tokens must be between 1 and 8192")
        if not isinstance(temperature, (int, float)) or not 0 <= temperature <= 2:
            raise ApiError(400, "invalid_request_error", "temperature must be between 0 and 2")
        request_id = "chatcmpl-" + uuid.uuid4().hex
        self._admit(request_id, model)
        runtime, lock = self._runtime(model)
        request = GenerationRequest(prompt=prompt, max_tokens=max_tokens, temperature=float(temperature), seed=int(seed))
        streaming = bool(payload.get("stream", False))
        if streaming:
            return self._stream(request_id, model, runtime, lock, request, disconnected)
        with lock:
            self._cancel[request_id] = (model.model_id, runtime)
            try:
                result = runtime.generate(request)
            except Exception as error:
                raise ApiError(503, "backend_error", str(error)) from error
            finally:
                self._cancel.pop(request_id, None)
                self._admission.release(request_id)
        return {
            "id": request_id,
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model.model_id,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": result.text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": result.prompt_tokens or 0, "completion_tokens": result.generated_tokens or 0, "total_tokens": (result.prompt_tokens or 0) + (result.generated_tokens or 0)},
        }

    def _stream(self, request_id: str, model: LocalModel, runtime: RuntimeAdapter, lock: threading.RLock, request: GenerationRequest, disconnected: Callable[[], bool] | None) -> Iterator[dict[str, Any]]:
        with lock:
            self._cancel[request_id] = (model.model_id, runtime)
            try:
                for piece in runtime.stream(request):
                    if disconnected and disconnected():
                        runtime.cancel()
                        return
                    yield {"id": request_id, "object": "chat.completion.chunk", "created": int(time.time()), "model": model.model_id, "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]}
                yield {"id": request_id, "object": "chat.completion.chunk", "created": int(time.time()), "model": model.model_id, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
            finally:
                self._cancel.pop(request_id, None)
                self._admission.release(request_id)

    def cancel(self, request_id: str) -> bool:
        with self._lock:
            item = self._cancel.get(request_id)
        return bool(item and item[1].cancel())

    def close(self) -> None:
        with self._lock:
            runtimes = tuple(self._runtimes.values())
            self._runtimes.clear()
        for runtime in runtimes:
            try:
                runtime.shutdown()
            except Exception:
                pass


def make_handler(service: LocalApiService, *, allowed_origin: str | None = None):
    class Handler(BaseHTTPRequestHandler):
        server_version = "AdaptiveLocalAPI/1"

        def _authorized(self) -> bool:
            value = self.headers.get("Authorization", "")
            return secrets.compare_digest(value, f"Bearer {service.token}")

        def _write(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if allowed_origin:
                self.send_header("Access-Control-Allow-Origin", allowed_origin)
                self.send_header("Vary", "Origin")
            self.end_headers()
            self.wfile.write(body)

        def _error(self, error: ApiError) -> None:
            self._write(error.status, {"error": {"type": error.error_type, "message": error.message}})

        def _security(self) -> None:
            host = self.headers.get("Host", "").split(":", 1)[0].lower()
            if host not in {"127.0.0.1", "localhost", "::1"}:
                raise ApiError(403, "forbidden", "Host is not allowed")
            origin = self.headers.get("Origin")
            if origin and allowed_origin and origin != allowed_origin:
                raise ApiError(403, "forbidden", "Origin is not allowed")
            if not self._authorized():
                raise ApiError(401, "authentication_error", "Bearer token required")

        def do_GET(self) -> None:
            try:
                self._security()
                path = urlsplit(self.path).path
                if path == "/health":
                    self._write(200, {"status": "ok"})
                elif path == "/v1/models":
                    self._write(200, {"object": "list", "data": service.models()})
                else:
                    raise ApiError(404, "not_found", "route not found")
            except ApiError as error:
                self._error(error)

        def do_OPTIONS(self) -> None:
            origin = self.headers.get("Origin")
            if not allowed_origin or origin != allowed_origin:
                self._error(ApiError(403, "forbidden", "Origin is not allowed"))
                return
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", allowed_origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Max-Age", "600")
            self.end_headers()

        def do_POST(self) -> None:
            try:
                self._security()
                path = urlsplit(self.path).path
                if path.startswith("/v1/requests/") and path.endswith("/cancel"):
                    self._write(200, {"cancelled": service.cancel(path.split("/")[3])})
                    return
                if path != "/v1/chat/completions":
                    raise ApiError(404, "not_found", "route not found")
                length = int(self.headers.get("Content-Length", "-1"))
                if length < 0 or length > service.max_body_bytes:
                    raise ApiError(413, "request_too_large", "request body exceeds limit")
                payload = json.loads(self.rfile.read(length))
                result = service.complete(payload, lambda: False)
                if isinstance(result, Iterator):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()
                    try:
                        for chunk in result:
                            self.wfile.write(
                                b"data: "
                                + json.dumps(chunk, separators=(",", ":")).encode()
                                + b"\n\n"
                            )
                            self.wfile.flush()
                        self.wfile.write(b"data: [DONE]\n\n")
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        service.cancel(chunk.get("id", "") if "chunk" in locals() else "")
                else:
                    self._write(200, result)
            except (ApiError, ValueError, json.JSONDecodeError) as error:
                self._error(error if isinstance(error, ApiError) else ApiError(400, "invalid_request_error", str(error)))

        def log_message(self, _format: str, *_args: object) -> None:
            return

    return Handler


def serve(service: LocalApiService, host: str = "127.0.0.1", port: int = 8080, *, allowed_origin: str | None = None) -> None:
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("LAN/public binding is disabled; use loopback only")
    server = ThreadingHTTPServer((host, port), make_handler(service, allowed_origin=allowed_origin))
    try:
        server.serve_forever()
    finally:
        server.server_close()
        service.close()
