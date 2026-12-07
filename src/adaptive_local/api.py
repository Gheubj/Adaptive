# ruff: noqa: E501
"""Optional, loopback-only OpenAI-compatible local API.

The API is deliberately a thin transport over a caller-supplied RuntimeAdapter.
It does not discover, download, or route to remote models.
"""

from __future__ import annotations

import json
import os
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
from adaptive_local.resources.monitor import collect_snapshot
from adaptive_local.resources.schemas import ResourcePolicy
from adaptive_local.resources.session import (
    ManagedRuntimeSession,
    RequestState,
    SessionRequest,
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
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, flags)
        with os.fdopen(descriptor, "w") as stream:
            stream.write(token + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        return load_or_create_token(path)
    except OSError as error:
        raise RuntimeError("could not create API token securely") from error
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
        context_length: int = 2048,
        max_connections: int = 8,
    ):
        self.registry = registry
        self.runtime_factory = runtime_factory
        self.token = token
        self.policy = policy or ResourcePolicy(enabled=True)
        self.available_bytes = available_bytes
        self.context_length = context_length
        self.max_body_bytes = max_body_bytes
        self._connection_slots = threading.BoundedSemaphore(max_connections)
        self._sessions: dict[str, ManagedRuntimeSession] = {}
        self._requests: dict[str, ManagedRuntimeSession] = {}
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

    def _session(self, model: LocalModel) -> ManagedRuntimeSession:
        with self._lock:
            existing = self._sessions.get(model.model_id)
            if existing is not None:
                return existing
            for model_id, old in tuple(self._sessions.items()):
                snapshot = old.snapshot()
                if snapshot["active"] or snapshot["pending"]:
                    raise ApiError(503, "resource_exhausted", "another model request is active")
                try:
                    old.shutdown()
                except Exception as error:
                    raise ApiError(503, "backend_error", f"runtime shutdown failed: {error}") from error
                del self._sessions[model_id]
            runtime = self.runtime_factory(model)
            session = ManagedRuntimeSession(
                runtime,
                model,
                self.policy.model_copy(update={"enabled": True}),
                available_bytes=self.available_bytes or 0,
            )
            session.start(lazy=True)
            self._sessions[model.model_id] = session
            return session

    def _refresh_evidence(self, session: ManagedRuntimeSession) -> None:
        snapshot = collect_snapshot()
        available = snapshot.available_ram_bytes.value
        if not isinstance(available, int):
            session.update_telemetry(None, healthy=False)
            raise ApiError(503, "resource_exhausted", "available memory is unknown")
        self.available_bytes = available
        session.update_telemetry(available, healthy=True)

    def _estimate(self, model: LocalModel) -> int:
        # Account for weights plus a bounded KV/context allowance; the session
        # adds its configured safety reserve and tracks active/pending requests.
        return model.path.stat().st_size + self.context_length * 64 * 1024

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
        if payload.get("stop") is not None:
            raise ApiError(400, "unsupported_parameter", "stop is not supported by this runtime")
        request_id = "chatcmpl-" + uuid.uuid4().hex
        session = self._session(model)
        self._refresh_evidence(session)
        request = GenerationRequest(prompt=prompt, max_tokens=max_tokens, temperature=float(temperature), seed=int(seed))
        streaming = bool(payload.get("stream", False))
        if streaming:
            return self._stream(request_id, model, session, request)
        submitted = SessionRequest(
            request_id=request_id,
            generation=request,
            estimated_memory_bytes=self._estimate(model),
            deadline_monotonic=time.monotonic() + request.timeout_seconds,
        )
        state = session.submit(submitted)
        if state not in {RequestState.ADMITTED, RequestState.DEFERRED}:
            raise ApiError(503, "resource_exhausted", submitted.error or state.value)
        with self._lock:
            self._requests[request_id] = session
        while True:
            current = session.status(request_id)
            if current and current.state in {
                RequestState.COMPLETED,
                RequestState.FAILED,
                RequestState.CANCELLED,
                RequestState.REJECTED,
                RequestState.TIMED_OUT,
            }:
                break
            time.sleep(0.01)
        with self._lock:
            self._requests.pop(request_id, None)
        if current is None or current.state != RequestState.COMPLETED or current.result is None:
            raise ApiError(499 if current and current.state == RequestState.CANCELLED else 503, "request_failed", current.error if current else "request lost")
        result = current.result
        return {
            "id": request_id,
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model.model_id,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": result.text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": result.prompt_tokens or 0, "completion_tokens": result.generated_tokens or 0, "total_tokens": (result.prompt_tokens or 0) + (result.generated_tokens or 0)},
        }

    def _stream(self, request_id: str, model: LocalModel, session: ManagedRuntimeSession, request: GenerationRequest) -> Iterator[dict[str, Any]]:
        submitted = SessionRequest(
            request_id=request_id,
            generation=request,
            estimated_memory_bytes=self._estimate(model),
            deadline_monotonic=time.monotonic() + request.timeout_seconds,
        )
        with self._lock:
            self._requests[request_id] = session
        try:
            for piece in session.stream(submitted):
                yield {"id": request_id, "object": "chat.completion.chunk", "created": int(time.time()), "model": model.model_id, "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]}
            current = session.status(request_id)
            if not current or current.state != RequestState.COMPLETED:
                return
            yield {"id": request_id, "object": "chat.completion.chunk", "created": int(time.time()), "model": model.model_id, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
        finally:
            with self._lock:
                self._requests.pop(request_id, None)

    def cancel(self, request_id: str) -> bool:
        with self._lock:
            session = self._requests.get(request_id)
        return bool(session and session.cancel(request_id))

    def close(self) -> None:
        with self._lock:
            sessions = tuple(self._sessions.values())
            self._sessions.clear()
            self._requests.clear()
        for session in sessions:
            try:
                session.shutdown()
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
            if origin != allowed_origin:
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
            if not service._connection_slots.acquire(timeout=5):
                self._error(ApiError(429, "concurrency_limit", "API concurrency limit reached"))
                return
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
            finally:
                service._connection_slots.release()

        def log_message(self, _format: str, *_args: object) -> None:
            return

    return Handler


def serve(service: LocalApiService, host: str = "127.0.0.1", port: int = 8080, *, allowed_origin: str | None = None) -> None:
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("LAN/public binding is disabled; use loopback only")
    class TimeoutServer(ThreadingHTTPServer):
        daemon_threads = True
        request_queue_size = 16

        def finish_request(self, request, client_address):
            request.settimeout(10.0)
            super().finish_request(request, client_address)

    server = TimeoutServer((host, port), make_handler(service, allowed_origin=allowed_origin))
    try:
        server.serve_forever()
    finally:
        server.server_close()
        service.close()
