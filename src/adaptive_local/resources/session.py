from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from enum import StrEnum

from adaptive_local.models import LocalModel
from adaptive_local.resources.actions import ActionType
from adaptive_local.resources.admission import AdmissionController
from adaptive_local.resources.schemas import (
    AdmissionRequest,
    AdmissionStatus,
    PressureState,
    ResourcePolicy,
)
from adaptive_local.runtimes.base import GenerationRequest, GenerationResult, RuntimeAdapter


class RequestState(StrEnum):
    PENDING = "pending"
    DEFERRED = "deferred"
    ADMITTED = "admitted"
    RUNNING = "running"
    COMPLETED = "completed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass
class SessionRequest:
    request_id: str
    generation: GenerationRequest
    estimated_memory_bytes: int
    background: bool = False
    deadline_monotonic: float | None = None
    state: RequestState = RequestState.PENDING
    result: GenerationResult | None = None
    error: str | None = None


class ManagedRuntimeSession:
    """Bounded, single-worker local runtime session; accounting is process-local only."""

    def __init__(
        self,
        runtime: RuntimeAdapter,
        model: LocalModel,
        policy: ResourcePolicy,
        *,
        available_bytes: int,
    ):
        self.runtime, self.model, self.policy = runtime, model, policy
        self._available_bytes = available_bytes
        self._admission = AdmissionController(policy)
        self._requests: dict[str, SessionRequest] = {}
        self._queue: deque[str] = deque()
        self._lock = threading.RLock()
        self._wake = threading.Condition(self._lock)
        self._worker: threading.Thread | None = None
        self._shutdown = False
        self._paused = False
        self._reject_new = False
        self._background_deferred = False
        self._active_id: str | None = None

    def start(self) -> None:
        with self._lock:
            if self._worker and self._worker.is_alive():
                return
            self.runtime.load(self.model)
            self._worker = threading.Thread(
                target=self._run, name="adaptive-runtime-session", daemon=True
            )
            self._worker.start()

    def submit(self, request: SessionRequest) -> RequestState:
        with self._wake:
            if self._shutdown or self._reject_new:
                request.state = RequestState.REJECTED
                request.error = "admission is paused or rejecting new requests"
                self._requests[request.request_id] = request
                return request.state
            if request.request_id in self._requests:
                raise ValueError("duplicate request_id")
            pending = len(self._queue)
            decision = self._admission.decide(
                AdmissionRequest(
                    request_id=request.request_id,
                    estimated_memory_bytes=request.estimated_memory_bytes,
                    background=request.background,
                ),
                available_bytes=self._available_bytes,
                pressure=PressureState.NORMAL,
                # The session has one worker, so queueing an admitted request does not make it
                # concurrent. The worker is the authoritative concurrency boundary.
                active_requests=0,
                pending_requests=pending,
            )
            self._requests[request.request_id] = request
            if decision.status != AdmissionStatus.ACCEPT:
                request.state = (
                    RequestState.DEFERRED
                    if decision.status == AdmissionStatus.DEFER
                    else RequestState.REJECTED
                )
                request.error = decision.reason
                return request.state
            request.state = (
                RequestState.DEFERRED
                if request.background and self._background_deferred
                else RequestState.ADMITTED
            )
            self._queue.append(request.request_id)
            self._wake.notify_all()
            return request.state

    def cancel(self, request_id: str) -> bool:
        with self._wake:
            request = self._requests.get(request_id)
            if not request or request.state in {
                RequestState.COMPLETED,
                RequestState.REJECTED,
                RequestState.CANCELLED,
                RequestState.FAILED,
            }:
                return False
            if request_id == self._active_id:
                try:
                    self.runtime.cancel()
                except Exception:
                    pass
            request.state = RequestState.CANCELLED
            self._admission.release(request_id)
            self._wake.notify_all()
            return True

    def status(self, request_id: str) -> SessionRequest | None:
        with self._lock:
            return self._requests.get(request_id)

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {
                "active": self._active_id,
                "pending": len(self._queue),
                "reserved_bytes": self._admission.reserved_bytes,
                "background_deferred": self._background_deferred,
                "paused": self._paused,
                "reject_new": self._reject_new,
            }

    def apply_action(
        self, action: ActionType, value: int | bool | None
    ) -> tuple[int | bool | None, int | bool | None, bool]:
        with self._wake:
            if action == ActionType.DEFER_BACKGROUND:
                previous, self._background_deferred = self._background_deferred, True
            elif action == ActionType.RESUME_BACKGROUND:
                previous, self._background_deferred = self._background_deferred, False
            elif action == ActionType.PAUSE_ADMISSION:
                previous, self._paused = self._paused, True
            elif action == ActionType.RESUME_ADMISSION:
                previous, self._paused = self._paused, False
            elif action == ActionType.REJECT_NEW_REQUESTS:
                previous, self._reject_new = self._reject_new, True
            elif action == ActionType.RESTORE_POLICY:
                previous = self._background_deferred or self._paused or self._reject_new
                self._background_deferred = self._paused = self._reject_new = False
            elif action == ActionType.SET_ADMISSION_LIMIT:
                if not isinstance(value, int) or value < 1:
                    raise ValueError("admission limit must be a positive integer")
                previous = self.policy.max_concurrency
                self.policy = self.policy.model_copy(update={"max_concurrency": value})
            else:
                raise ValueError("unsupported action")
            effective = {
                ActionType.DEFER_BACKGROUND: self._background_deferred,
                ActionType.RESUME_BACKGROUND: self._background_deferred,
                ActionType.PAUSE_ADMISSION: self._paused,
                ActionType.RESUME_ADMISSION: self._paused,
                ActionType.REJECT_NEW_REQUESTS: self._reject_new,
                ActionType.RESTORE_POLICY: self._background_deferred
                or self._paused
                or self._reject_new,
                ActionType.SET_ADMISSION_LIMIT: self.policy.max_concurrency,
            }[action]
            self._wake.notify_all()
            return previous, effective, previous != effective

    def shutdown(self) -> None:
        with self._wake:
            self._shutdown = True
            for request_id in tuple(self._queue):
                self.cancel(request_id)
            self._wake.notify_all()
        if self._worker:
            self._worker.join(5)
        self.runtime.unload()

    def apply_controller_event(
        self, action: str | None
    ) -> tuple[int | bool | None, int | bool | None, bool] | None:
        """Map the current FSM's safe in-process actions to real scheduler state."""
        mapping = {
            "defer_background": ActionType.DEFER_BACKGROUND,
            "reduce_concurrency": ActionType.SET_ADMISSION_LIMIT,
            "reject_admission": ActionType.REJECT_NEW_REQUESTS,
            "monitoring_only": ActionType.RESTORE_POLICY,
        }
        selected = mapping.get(action)
        if selected is None:
            return None
        value = 1 if selected == ActionType.SET_ADMISSION_LIMIT else None
        return self.apply_action(selected, value)

    def _run(self) -> None:
        while True:
            with self._wake:
                request = self._next_request()
                if request is None:
                    if self._shutdown:
                        return
                    self._wake.wait(0.1)
                    continue
                self._active_id = request.request_id
                request.state = RequestState.RUNNING
            try:
                if (
                    request.deadline_monotonic is not None
                    and time.monotonic() > request.deadline_monotonic
                ):
                    raise TimeoutError("request deadline elapsed before execution")
                request.result = self.runtime.generate(request.generation)
                request.state = RequestState.COMPLETED
            except Exception as error:
                request.state = RequestState.FAILED
                request.error = f"{error.__class__.__name__}: {error}"
            finally:
                with self._wake:
                    self._active_id = None
                    self._admission.release(request.request_id)
                    self._wake.notify_all()

    def _next_request(self) -> SessionRequest | None:
        for request_id in tuple(self._queue):
            request = self._requests[request_id]
            if request.state == RequestState.CANCELLED:
                self._queue.remove(request_id)
                continue
            if self._paused or (request.background and self._background_deferred):
                continue
            self._queue.remove(request_id)
            return request
        return None
