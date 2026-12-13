"""Optional, loopback-only OpenAI-compatible local API.

The API is deliberately a thin transport over a caller-supplied RuntimeAdapter.
It does not discover, download, or route to remote models.
"""

from __future__ import annotations

import json
import os
import secrets
import select
import socket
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
    {
        "model",
        "messages",
        "max_tokens",
        "temperature",
        "seed",
        "stream",
        "stop",
        "stream_options",
        "tools",
    }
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
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            stream.write(token + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        return load_or_create_token(path)
    except OSError as error:
        raise RuntimeError("could not create API token securely") from error
    return token


def _messages(messages: Any) -> tuple[tuple[str, str], ...]:
    if not isinstance(messages, list) or not messages:
        raise ApiError(400, "invalid_request_error", "messages must be a non-empty array")
    result: list[tuple[str, str]] = []
    for item in messages:
        role = item.get("role") if isinstance(item, dict) else None
        if (
            not isinstance(item, dict)
            or set(item) != {"role", "content"}
            or not isinstance(role, str)
            or role not in {"system", "user", "assistant"}
            or not isinstance(item.get("content"), str)
        ):
            raise ApiError(400, "invalid_request_error", "only text messages are supported")
        result.append((role, item["content"]))
    return tuple(result)


TERMINAL_STATES = {
    RequestState.COMPLETED,
    RequestState.FAILED,
    RequestState.CANCELLED,
    RequestState.REJECTED,
    RequestState.TIMED_OUT,
}


def _request_failure(request: SessionRequest) -> ApiError:
    if request.state == RequestState.CANCELLED:
        return ApiError(499, "request_cancelled", "request was cancelled")
    if request.state == RequestState.TIMED_OUT:
        return ApiError(504, "request_timeout", "request timed out")
    return ApiError(503, "backend_error", "generation did not complete successfully")


class ApiStream(Iterator[dict[str, Any]]):
    """An already admitted stream with an explicit close operation."""

    def __init__(self, service, session, request, model_id, disconnected, include_usage=False):
        self.service = service
        self.session = session
        self.request = request
        self.model_id = model_id
        self.disconnected = disconnected
        self.include_usage = include_usage
        self._iterator = self._iterate()
        self._closed = False
        self.completed = False
        self.created = int(time.time())

    def __next__(self) -> dict[str, Any]:
        return next(self._iterator)

    def _chunk(self, delta, reason=None):
        chunk = {
            "id": self.request.request_id,
            "object": "chat.completion.chunk",
            "created": self.created,
            "model": self.model_id,
            "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
        }
        if self.include_usage:
            chunk["usage"] = None
        return chunk

    def _iterate(self):
        try:
            for piece in self.session.consume_stream(self.request, disconnected=self.disconnected):
                yield self._chunk({"content": piece})
            if self.request.state != RequestState.COMPLETED:
                raise _request_failure(self.request)
            usage = None
            if self.include_usage:
                prompt = self.request.prompt_tokens
                generated = self.request.generated_tokens
                if (
                    type(prompt) is not int
                    or prompt < 0
                    or type(generated) is not int
                    or generated < 0
                ):
                    raise ApiError(503, "backend_error", "runtime stream usage unavailable")
                usage = {
                    "prompt_tokens": prompt,
                    "completion_tokens": generated,
                    "total_tokens": prompt + generated,
                }
            yield self._chunk({}, self.request.finish_reason)
            if usage is not None:
                yield {**self._chunk({}), "choices": [], "usage": usage}
            self.completed = True
        finally:
            self._release()

    def _release(self):
        if self._closed:
            return
        self._closed = True
        if self.request.state not in TERMINAL_STATES:
            self.session.abandon_stream(self.request)
        self.service._release(self.session, self.request.request_id)

    def close(self):
        self._iterator.close()
        # Closing a generator before first iteration does not run its finally.
        self._release()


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
        self._closed = False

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
            if self._closed:
                raise ApiError(503, "backend_error", "service is shutting down")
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
                    raise ApiError(503, "backend_error", "runtime shutdown failed") from error
                del self._sessions[model_id]
            runtime = self.runtime_factory(model)
            session = ManagedRuntimeSession(
                runtime,
                model,
                self.policy.model_copy(update={"enabled": True}),
                available_bytes=self.available_bytes or 0,
                recover_after_request_failure=True,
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
        # Legacy explicit CPU admission allowance, not a calibrated Phase 11 estimate.
        return model.path.stat().st_size + self.context_length * 64 * 1024 + 512 * 1024**2

    def _release(self, session: ManagedRuntimeSession, request_id: str) -> None:
        with self._lock:
            self._requests.pop(request_id, None)
        session.release_request_record(request_id)

    def complete(
        self, payload: dict[str, Any], disconnected: Callable[[], bool] | None = None
    ) -> dict[str, Any] | ApiStream:
        if not isinstance(payload, dict):
            raise ApiError(400, "invalid_request_error", "request must be an object")
        # Open WebUI may include a neutral empty/null tools field even when no
        # tool capability is enabled. Accept only those forms; populated tool
        # definitions remain explicitly unsupported.
        tools = payload.get("tools")
        if "tools" in payload and tools not in (None, []):
            raise ApiError(400, "unsupported_parameter", "unsupported field: 'tools'")
        unknown = set(payload) - SUPPORTED_FIELDS
        if unknown:
            # Report bounded field names to the authenticated caller, never values.
            # Do not log request bodies, prompts, or credentials.
            names = ", ".join(repr(name[:64]) for name in sorted(unknown)[:16])
            suffix = " (additional fields omitted)" if len(unknown) > 16 else ""
            raise ApiError(400, "invalid_request_error", f"unsupported fields: {names}{suffix}")
        model_id = payload.get("model")
        if not isinstance(model_id, str):
            raise ApiError(400, "invalid_request_error", "model is required")
        # ModelRegistry.resolve also accepts raw GGUF paths for the CLI. Never use
        # that fallback in an HTTP request, even with authentication.
        model = next((item for item in self.registry.models() if item.model_id == model_id), None)
        if model is None or not model.path.is_file():
            raise ApiError(404, "model_not_found", "registered model is unavailable")
        messages = _messages(payload.get("messages"))
        max_tokens = payload.get("max_tokens", 64)
        temperature = payload.get("temperature", 0.0)
        seed = payload.get("seed", 3407)
        streaming = payload.get("stream", False)
        if type(max_tokens) is not int or not 1 <= max_tokens <= min(8192, self.context_length):
            raise ApiError(400, "invalid_request_error", "max_tokens exceeds the supported range")
        if type(temperature) not in {int, float} or not 0 <= temperature <= 2:
            raise ApiError(400, "invalid_request_error", "temperature must be between 0 and 2")
        if type(seed) is not int or not 0 <= seed <= 2**31 - 1:
            raise ApiError(400, "invalid_request_error", "seed must be a nonnegative integer")
        if type(streaming) is not bool:
            raise ApiError(400, "invalid_request_error", "stream must be a boolean")
        options = payload.get("stream_options")
        include_usage = False
        if options is not None:
            if (
                not streaming
                or not isinstance(options, dict)
                or set(options) - {"include_usage"}
                or type(options.get("include_usage", False)) is not bool
            ):
                raise ApiError(400, "invalid_request_error", "unsupported stream_options")
            include_usage = options.get("include_usage", False)
        if payload.get("stop") is not None:
            raise ApiError(400, "unsupported_parameter", "stop is not supported by this runtime")
        request_id = "chatcmpl-" + uuid.uuid4().hex
        request = GenerationRequest(
            prompt=messages[-1][1],
            messages=messages,
            max_tokens=max_tokens,
            temperature=float(temperature),
            seed=seed,
        )
        # Serialize model switching and admission, not generation or network I/O.
        with self._lock:
            session = self._session(model)
            self._refresh_evidence(session)
            submitted = SessionRequest(
                request_id=request_id,
                generation=request,
                estimated_memory_bytes=self._estimate(model),
                deadline_monotonic=time.monotonic() + request.timeout_seconds,
            )
            state = session.submit_stream(submitted) if streaming else session.submit(submitted)
            if state not in {RequestState.ADMITTED, RequestState.DEFERRED}:
                session.release_request_record(request_id)
                raise ApiError(503, "resource_exhausted", "request admission rejected")
            self._requests[request_id] = session
        if streaming:
            return ApiStream(self, session, submitted, model.model_id, disconnected, include_usage)
        try:
            while submitted.state not in TERMINAL_STATES:
                if disconnected is not None and disconnected():
                    session.cancel(request_id)
                    raise ApiError(499, "request_cancelled", "client disconnected")
                if time.monotonic() >= submitted.deadline_monotonic:
                    session.cancel(request_id)
                    raise ApiError(504, "request_timeout", "request timed out")
                time.sleep(0.01)
            if submitted.state != RequestState.COMPLETED or submitted.result is None:
                raise _request_failure(submitted)
            result = submitted.result
            usage = None
            if result.prompt_tokens is not None and result.generated_tokens is not None:
                usage = {
                    "prompt_tokens": result.prompt_tokens,
                    "completion_tokens": result.generated_tokens,
                    "total_tokens": result.prompt_tokens + result.generated_tokens,
                }
            return {
                "id": request_id,
                "object": "chat.completion",
                "created": int(time.time()),
                "model": model.model_id,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": result.text},
                        "finish_reason": result.finish_reason,
                    }
                ],
                "usage": usage,
            }
        finally:
            self._release(session, request_id)

    def cancel(self, request_id: str) -> bool:
        with self._lock:
            session = self._requests.get(request_id)
        return bool(session and session.cancel(request_id))

    def close(self) -> None:
        with self._lock:
            self._closed = True
            sessions = tuple(self._sessions.values())
        failures = []
        for session in sessions:
            try:
                session.shutdown(timeout=20)
            except Exception as error:
                failures.append(type(error).__name__)
        if failures:
            raise RuntimeError("runtime cleanup failed: " + ", ".join(failures))
        with self._lock:
            self._sessions.clear()
            self._requests.clear()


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
            if allowed_origin and self.headers.get("Origin") == allowed_origin:
                self.send_header("Access-Control-Allow-Origin", allowed_origin)
                self.send_header("Vary", "Origin")
            self.end_headers()
            self.wfile.write(body)

        def _error(self, error: ApiError) -> None:
            self._write(
                error.status, {"error": {"type": error.error_type, "message": error.message}}
            )

        def _security(self, *, auth: bool = True) -> None:
            hosts = self.headers.get_all("Host", [])
            try:
                parsed = urlsplit("//" + hosts[0]) if len(hosts) == 1 else None
                valid = (
                    parsed is not None
                    and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
                    and parsed.username is None
                    and not (parsed.path or parsed.query or parsed.fragment)
                )
                if parsed is not None:
                    _ = parsed.port
            except ValueError:
                valid = False
            if not valid:
                raise ApiError(403, "forbidden", "Host is not allowed")
            origin = self.headers.get("Origin")
            if origin is not None and origin != allowed_origin:
                raise ApiError(403, "forbidden", "Origin is not allowed")
            if auth and not self._authorized():
                raise ApiError(401, "authentication_error", "Bearer token required")

        def _disconnected(self) -> bool:
            try:
                readable, _, _ = select.select([self.connection], [], [], 0)
                return bool(readable) and not self.connection.recv(1, socket.MSG_PEEK)
            except OSError:
                return True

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
            try:
                self._security(auth=False)
                if not allowed_origin or self.headers.get("Origin") != allowed_origin:
                    raise ApiError(403, "forbidden", "Origin is not allowed")
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", allowed_origin)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
                self.send_header("Vary", "Origin")
                self.end_headers()
            except ApiError as error:
                self._error(error)

        def _event(self, payload: dict[str, Any]) -> None:
            self.wfile.write(
                b"data: " + json.dumps(payload, separators=(",", ":")).encode() + b"\n\n"
            )
            self.wfile.flush()

        def _send_stream(self, stream: ApiStream) -> None:
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    for chunk in stream:
                        self._event(chunk)
                    if stream.completed:
                        self.wfile.write(b"data: [DONE]\n\n")
                        self.wfile.flush()
                except ApiError as error:
                    self._event({"error": {"type": error.error_type, "message": error.message}})
            except OSError:
                pass
            finally:
                stream.close()
                self.close_connection = True

        def do_POST(self) -> None:
            acquired = False
            try:
                self._security()
                path = urlsplit(self.path).path
                if path.startswith("/v1/requests/") and path.endswith("/cancel"):
                    self._write(200, {"cancelled": service.cancel(path.split("/")[3])})
                    return
                if path != "/v1/chat/completions":
                    raise ApiError(404, "not_found", "route not found")
                acquired = service._connection_slots.acquire(blocking=False)
                if not acquired:
                    raise ApiError(429, "concurrency_limit", "API concurrency limit reached")
                lengths = self.headers.get_all("Content-Length", [])
                if len(lengths) != 1 or self.headers.get("Transfer-Encoding"):
                    raise ApiError(400, "invalid_request_error", "Content-Length is required")
                length = int(lengths[0])
                if length < 0 or length > service.max_body_bytes:
                    raise ApiError(413, "request_too_large", "request body exceeds limit")
                body = self.rfile.read(length)
                if len(body) != length:
                    raise ApiError(400, "invalid_request_error", "incomplete request body")
                result = service.complete(json.loads(body), self._disconnected)
                if isinstance(result, ApiStream):
                    self._send_stream(result)
                else:
                    self._write(200, result)
            except ApiError as error:
                self._error(error)
            except (ValueError, UnicodeError):
                self._error(ApiError(400, "invalid_request_error", "invalid request"))
            except OSError:
                pass
            finally:
                if acquired:
                    service._connection_slots.release()

        def log_message(self, _format: str, *_args: object) -> None:
            return

    return Handler


class BoundedHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 16

    def __init__(self, address, handler, *, max_connections=12):
        self._slots = threading.BoundedSemaphore(max_connections)
        if address[0] == "::1":
            self.address_family = socket.AF_INET6
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            try:
                request.settimeout(0.1)
                request.sendall(
                    b"HTTP/1.1 503 Service Unavailable\r\n"
                    b"Connection: close\r\nContent-Length: 0\r\n\r\n"
                )
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            request.settimeout(10.0)
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


def serve(
    service: LocalApiService,
    host: str = "127.0.0.1",
    port: int = 8080,
    *,
    allowed_origin: str | None = None,
) -> None:
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("LAN/public binding is disabled; use loopback only")
    server = BoundedHTTPServer((host, port), make_handler(service, allowed_origin=allowed_origin))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        service.close()
