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
    ControllerState,
    PressureState,
    ResourcePolicy,
)
from adaptive_local.runtimes.base import GenerationRequest, GenerationResult, RuntimeAdapter


class RequestState(StrEnum):
    PENDING = "pending"
    DEFERRED = "deferred"
    ADMITTED = "admitted"
    RUNNING = "running"
    CANCELLING = "cancelling"
    COMPLETED = "completed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    FAILED = "failed"
    TIMED_OUT = "timed_out"


_TERMINAL = {
    RequestState.COMPLETED,
    RequestState.REJECTED,
    RequestState.CANCELLED,
    RequestState.FAILED,
    RequestState.TIMED_OUT,
}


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
    cancellation_requested: bool = False


class ManagedRuntimeSession:
    """Bounded single-worker session with conservative, in-process controls only."""

    def __init__(
        self,
        runtime: RuntimeAdapter,
        model: LocalModel,
        policy: ResourcePolicy,
        *,
        available_bytes: int,
    ):
        self.runtime, self.model = runtime, model
        self._baseline_policy = policy
        self.policy = policy
        self._available_bytes: int | None = available_bytes
        self._telemetry_healthy = True
        self._last_telemetry_monotonic = time.monotonic()
        self._admission = AdmissionController(policy)
        self._requests: dict[str, SessionRequest] = {}
        self._queue: deque[str] = deque()
        self._lock = threading.RLock()
        self._wake = threading.Condition(self._lock)
        self._worker: threading.Thread | None = None
        self._shutdown = False
        self._shutdown_error: str | None = None
        self._runtime_unloaded = False
        self._paused = False
        self._reject_new = False
        self._background_deferred = False
        self._active_id: str | None = None

    def start(self) -> None:
        with self._lock:
            if self._worker and self._worker.is_alive():
                return
            if self._shutdown:
                raise RuntimeError("session has been shut down")
            self.runtime.load(self.model)
            self._worker = threading.Thread(
                target=self._run, name="adaptive-runtime-session", daemon=True
            )
            self._worker.start()

    def update_telemetry(self, available_bytes: int | None, *, healthy: bool = True) -> None:
        """Use fresh observations for future admission; unknown telemetry fails closed."""
        with self._wake:
            self._available_bytes = available_bytes
            self._telemetry_healthy = healthy
            self._last_telemetry_monotonic = time.monotonic()
            if not healthy:
                self._reject_new = True
            self._wake.notify_all()

    def submit(self, request: SessionRequest) -> RequestState:
        with self._wake:
            self._expire_queued_locked()
            if request.request_id in self._requests:
                raise ValueError("duplicate request_id")
            if self._shutdown or self._reject_new or not self._telemetry_healthy:
                request.state, request.error = (
                    RequestState.REJECTED,
                    "admission is unavailable or rejecting new requests",
                )
                self._requests[request.request_id] = request
                return request.state
            active, pending = (1 if self._active_id else 0), len(self._queue)
            decision = self._admission.decide(
                AdmissionRequest(
                    request_id=request.request_id,
                    estimated_memory_bytes=request.estimated_memory_bytes,
                    background=request.background,
                ),
                available_bytes=self._available_bytes,
                pressure=PressureState.NORMAL,
                active_requests=active,
                pending_requests=pending,
            )
            self._requests[request.request_id] = request
            if decision.status != AdmissionStatus.ACCEPT:
                # Admission deferral has no reservation and cannot be resumed safely;
                # never leave it outside the scheduler.
                request.state = RequestState.REJECTED
                request.error = f"admission rejected: {decision.reason}"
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
            if request is None or request.state in _TERMINAL or request.cancellation_requested:
                return False
            if request_id != self._active_id:
                request.cancellation_requested = True
                self._cancel_pending_locked(request_id, "cancelled before execution")
                self._wake.notify_all()
                return True
            request.cancellation_requested, request.state = True, RequestState.CANCELLING
        try:
            accepted = self.runtime.cancel()
        except Exception as error:
            with self._wake:
                # Generation may have reached a terminal state while the runtime was
                # processing the cancellation request.  Never resurrect it or let a
                # late cancellation failure overwrite that terminal result.
                if request.state not in _TERMINAL and self._active_id == request_id:
                    request.cancellation_requested, request.state = False, RequestState.RUNNING
                    request.error = f"cancellation failed: {error.__class__.__name__}: {error}"
            return False
        if not accepted:
            with self._wake:
                # See the exception path above: cancellation is concurrent with the
                # worker, so only restore RUNNING while this is still the active,
                # non-terminal request.
                if request.state not in _TERMINAL and self._active_id == request_id:
                    request.cancellation_requested, request.state = False, RequestState.RUNNING
                    request.error = "runtime declined cancellation"
            return False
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
                "telemetry_healthy": self._telemetry_healthy,
                "shutdown_error": self._shutdown_error,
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
                previous = self._paused or self._reject_new
                # High pressure must restrict both scheduling and new admissions.
                self._paused = self._reject_new = True
            elif action == ActionType.RESUME_ADMISSION:
                previous, self._paused = self._paused, False
            elif action == ActionType.REJECT_NEW_REQUESTS:
                previous, self._reject_new = self._reject_new, True
            elif action == ActionType.RESTORE_POLICY:
                previous = self._background_deferred or self._paused or self._reject_new
                self._background_deferred = self._paused = self._reject_new = False
                self.policy = self._baseline_policy
                self._admission.update_policy(self.policy)
            elif action == ActionType.SET_ADMISSION_LIMIT:
                if not isinstance(value, int) or value < 1:
                    raise ValueError("admission limit must be a positive integer")
                if value > 1:  # One worker cannot meaningfully execute more concurrent work.
                    return self.policy.max_concurrency, self.policy.max_concurrency, False
                previous = self.policy.max_concurrency
                self.policy = self.policy.model_copy(update={"max_concurrency": value})
                self._admission.update_policy(self.policy)
            else:
                raise ValueError("unsupported action")
            effective = {
                ActionType.DEFER_BACKGROUND: self._background_deferred,
                ActionType.RESUME_BACKGROUND: self._background_deferred,
                ActionType.PAUSE_ADMISSION: self._paused or self._reject_new,
                ActionType.RESUME_ADMISSION: self._paused,
                ActionType.REJECT_NEW_REQUESTS: self._reject_new,
                ActionType.RESTORE_POLICY: self._background_deferred
                or self._paused
                or self._reject_new,
                ActionType.SET_ADMISSION_LIMIT: self.policy.max_concurrency,
            }[action]
            self._wake.notify_all()
            return previous, effective, previous != effective

    def reconcile_controller_state(self, state: ControllerState) -> tuple[bool, bool, bool]:
        """Apply a complete controller-owned policy, independent of transition history."""
        with self._wake:
            previous = (self._background_deferred, self._paused, self._reject_new)
            desired = {
                ControllerState.NORMAL: (False, False, False),
                ControllerState.ELEVATED: (True, False, False),
                ControllerState.HIGH: (True, True, True),
                ControllerState.CRITICAL: (True, True, True),
                ControllerState.RECOVERY: (True, True, True),
                ControllerState.DISABLED: (False, False, False),
            }[state]
            self._background_deferred, self._paused, self._reject_new = desired
            self._wake.notify_all()
            return previous

    def controller_restrictions(self) -> tuple[bool, bool, bool]:
        with self._lock:
            return self._background_deferred, self._paused, self._reject_new

    def shutdown(self, timeout: float = 5.0) -> None:
        with self._wake:
            if self._runtime_unloaded:
                return
            self._shutdown = True
            for request_id in tuple(self._queue):
                self._cancel_pending_locked(request_id, "cancelled during shutdown")
            active = self._active_id
            self._wake.notify_all()
        if active and not self.cancel(active):
            self._shutdown_error = "active generation could not be cancelled"
        worker = self._worker
        if worker:
            worker.join(timeout)
            if worker.is_alive():
                self._shutdown_error = f"worker did not stop within {timeout:g} seconds"
                raise RuntimeError(self._shutdown_error)
        try:
            self.runtime.unload()
            self._runtime_unloaded = True
        except Exception as error:
            self._shutdown_error = f"runtime unload failed: {error.__class__.__name__}: {error}"
            raise

    def _run(self) -> None:
        while True:
            with self._wake:
                self._expire_queued_locked()
                request = self._next_request_locked()
                if request is None:
                    if self._shutdown:
                        return
                    self._wake.wait(0.05)
                    continue
                self._active_id, request.state = request.request_id, RequestState.RUNNING
            result: GenerationResult | None = None
            failure: Exception | None = None
            try:
                result = self.runtime.generate(request.generation)
            except Exception as error:
                failure = error
            finally:
                with self._wake:
                    if request.cancellation_requested:
                        request.state, request.error = (
                            RequestState.CANCELLED,
                            "cancelled during execution",
                        )
                    elif failure is not None:
                        request.state, request.error = (
                            RequestState.FAILED,
                            f"{failure.__class__.__name__}: {failure}",
                        )
                    else:
                        request.result, request.state = result, RequestState.COMPLETED
                    self._active_id = None
                    self._admission.release(request.request_id)
                    self._wake.notify_all()

    def _next_request_locked(self) -> SessionRequest | None:
        if (
            time.monotonic() - self._last_telemetry_monotonic
            > self.policy.max_telemetry_age_seconds
        ):
            self._telemetry_healthy = False
        if self._paused or not self._telemetry_healthy:
            return None
        for background in (False, True):  # foreground first; FIFO inside each class
            for request_id in tuple(self._queue):
                request = self._requests[request_id]
                if request.background != background or (background and self._background_deferred):
                    continue
                self._queue.remove(request_id)
                return request
        return None

    def _expire_queued_locked(self) -> None:
        now = time.monotonic()
        for request_id in tuple(self._queue):
            request = self._requests[request_id]
            if request.deadline_monotonic is not None and now >= request.deadline_monotonic:
                self._cancel_pending_locked(request_id, "request deadline elapsed while queued")
                request.state = RequestState.TIMED_OUT

    def _cancel_pending_locked(self, request_id: str, reason: str) -> None:
        request = self._requests[request_id]
        try:
            self._queue.remove(request_id)
        except ValueError:
            pass
        request.cancellation_requested = True
        request.state, request.error = RequestState.CANCELLED, reason
        self._admission.release(request_id)
