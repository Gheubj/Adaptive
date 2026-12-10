from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from queue import Empty, Full, Queue
from typing import Any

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
from adaptive_local.runtimes.base import (
    GenerationRequest,
    GenerationResult,
    RuntimeAdapter,
    StreamEventType,
)
from adaptive_local.runtimes.errors import UnsupportedOperationError
from adaptive_local.runtimes.schemas import RuntimeConfig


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


class RuntimeSessionState(StrEnum):
    READY = "ready"
    IDLE_UNLOADED = "idle_unloaded"
    RESTARTING = "restarting"
    FAILED = "failed"
    SHUTDOWN = "shutdown"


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
    stream: bool = False
    stream_queue: Queue[object] | None = None
    stream_done: threading.Event | None = None
    stream_abandoned: threading.Event | None = None
    finish_reason: str | None = None
    discard_on_finish: bool = False
    prompt_tokens: int | None = None
    generated_tokens: int | None = None


class ManagedRuntimeSession:
    """Bounded single-worker session with conservative, in-process controls only."""

    def __init__(
        self,
        runtime: RuntimeAdapter,
        model: LocalModel,
        policy: ResourcePolicy,
        *,
        available_bytes: int,
        runtime_config: RuntimeConfig | None = None,
        runtime_factory: Callable[[RuntimeConfig], RuntimeAdapter] | None = None,
        on_runtime_rebound: Callable[[int | None], None] | None = None,
        recover_after_request_failure: bool = False,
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
        self._runtime_loaded = False
        self._runtime_state = RuntimeSessionState.IDLE_UNLOADED
        self._runtime_config = runtime_config
        self._runtime_factory = runtime_factory
        self._on_runtime_rebound = on_runtime_rebound
        self._os_control_backend: Any | None = None
        self._owned_runtime_provider: Callable[[RuntimeAdapter], Any | None] | None = None
        self._bound_owned_runtime: Any | None = None
        self._owned_affinity_cpu_ids: tuple[int, ...] = ()
        self._lifecycle_in_progress = False
        self._lifecycle_disabled = False
        self._lifecycle_epoch = 0
        self._active_cancel_in_progress = False
        self._recover_after_request_failure = recover_after_request_failure
        self._last_activity_monotonic = time.monotonic()
        self._last_unload_monotonic: float | None = None
        self._runtime_resident_bytes = 0
        self._lifecycle_diagnostics: deque[str] = deque(maxlen=64)
        self._paused = False
        self._reject_new = False
        self._background_deferred = False
        self._active_id: str | None = None

    def start(self, *, lazy: bool = False) -> None:
        with self._lock:
            if self._worker and self._worker.is_alive():
                return
            if self._shutdown:
                raise RuntimeError("session has been shut down")
            if not lazy:
                self._load_runtime_locked()
            self._worker = threading.Thread(
                target=self._run, name="adaptive-runtime-session", daemon=True
            )
            self._worker.start()

    def submit_stream(self, request: SessionRequest) -> RequestState:
        """Admit synchronously, before a transport commits a success response."""
        request.stream = True
        request.stream_queue = Queue(maxsize=32)
        request.stream_done = threading.Event()
        request.stream_abandoned = threading.Event()
        return self.submit(request)

    def consume_stream(self, request: SessionRequest, *, disconnected=None):
        """Drain an admitted stream without discarding content at completion."""
        assert request.stream_queue is not None and request.stream_done is not None
        try:
            while True:
                if disconnected is not None and disconnected():
                    return
                try:
                    item = request.stream_queue.get(timeout=0.1)
                except Empty:
                    if request.stream_done.is_set():
                        break
                    continue
                yield str(item)
        finally:
            if request.state not in _TERMINAL:
                self.abandon_stream(request)

    def abandon_stream(self, request: SessionRequest) -> None:
        """A disconnected consumer must never strand a producer on a full queue."""
        if request.stream_abandoned is not None:
            request.stream_abandoned.set()
        self.cancel(request.request_id)

    def stream(self, request: SessionRequest):
        state = self.submit_stream(request)
        if state not in {RequestState.ADMITTED, RequestState.DEFERRED}:
            raise RuntimeError(request.error or f"session admission: {state.value}")
        yield from self.consume_stream(request)

    def release_request_record(self, request_id: str) -> None:
        """Release API-owned records after the consumer no longer needs them."""
        with self._wake:
            request = self._requests.get(request_id)
            if request is not None:
                request.discard_on_finish = True
                if request.state in _TERMINAL:
                    self._requests.pop(request_id, None)

    def _notify_terminal_locked(self, request: SessionRequest) -> None:
        if request.stream_done is not None:
            request.stream_done.set()
        if request.discard_on_finish:
            self._requests.pop(request.request_id, None)
        self._wake.notify_all()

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
            if self._runtime_state == RuntimeSessionState.FAILED:
                request.state, request.error = RequestState.REJECTED, "runtime lifecycle is failed"
                self._requests[request.request_id] = request
                return request.state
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
            self._active_cancel_in_progress = True
        try:
            accepted = self.runtime.cancel()
        except Exception as error:
            with self._wake:
                self._active_cancel_in_progress = False
                # Generation may have reached a terminal state while the runtime was
                # processing the cancellation request.  Never resurrect it or let a
                # late cancellation failure overwrite that terminal result.
                if request.state not in _TERMINAL and self._active_id == request_id:
                    request.cancellation_requested, request.state = False, RequestState.RUNNING
                    request.error = f"cancellation failed: {error.__class__.__name__}: {error}"
            return False
        if not accepted:
            with self._wake:
                self._active_cancel_in_progress = False
                # See the exception path above: cancellation is concurrent with the
                # worker, so only restore RUNNING while this is still the active,
                # non-terminal request.
                if request.state not in _TERMINAL and self._active_id == request_id:
                    request.cancellation_requested, request.state = False, RequestState.RUNNING
                    request.error = "runtime declined cancellation"
            return False
        with self._wake:
            self._active_cancel_in_progress = False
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
                "telemetry_healthy": self._telemetry_healthy,
                "shutdown_error": self._shutdown_error,
                "runtime_state": self._runtime_state.value,
                "runtime_loaded": self._runtime_loaded,
                "runtime_resident_bytes": self._runtime_resident_bytes,
                "last_activity_monotonic": self._last_activity_monotonic,
                "lifecycle_disabled": self._lifecycle_disabled,
                "lifecycle_diagnostics": tuple(self._lifecycle_diagnostics),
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

    def lifecycle_status(self) -> dict[str, object]:
        """Expose bounded, process-owned lifecycle evidence for diagnostics and tests."""
        with self._lock:
            return {
                "state": self._runtime_state.value,
                "loaded": self._runtime_loaded,
                "resident": self._runtime_loaded,
                "config": self._runtime_config,
                "effective_configuration": self._effective_configuration(),
                "runtime_process_identity": self._runtime_identity(),
                "accepting_requests": not self._shutdown
                and not self._reject_new
                and self._runtime_state != RuntimeSessionState.FAILED,
                "last_restart_error": next(
                    (
                        item
                        for item in reversed(self._lifecycle_diagnostics)
                        if item.startswith("restart failed:")
                    ),
                    None,
                ),
                "diagnostics": tuple(self._lifecycle_diagnostics),
                "epoch": self._lifecycle_epoch,
            }

    def disable_autonomous_lifecycle(self) -> None:
        """Prevent later automatic unload/restart without interrupting active generation."""
        with self._wake:
            self._lifecycle_disabled = True
            self._lifecycle_epoch += 1
            self._lifecycle_diagnostics.append("autonomous lifecycle disabled")
            self._wake.notify_all()

    def set_autonomous_lifecycle_enabled(self, enabled: bool) -> None:
        """Owner-facing lifecycle switch; enabling never replays deferred work itself."""
        if not enabled:
            self.disable_autonomous_lifecycle()
            return
        with self._wake:
            self._lifecycle_disabled = False
            self._lifecycle_epoch += 1
            self._lifecycle_diagnostics.append("autonomous lifecycle enabled")
            self._wake.notify_all()

    def set_runtime_rebind_callback(self, callback: Callable[[int | None], None] | None) -> None:
        """Attach the monitor callback owned by the CLI after its construction."""
        with self._wake:
            self._on_runtime_rebound = callback
            self._notify_rebound_locked()

    def configure_owned_os_controls(
        self,
        backend: Any,
        owned_runtime_provider: Callable[[RuntimeAdapter], Any | None],
        *,
        affinity_cpu_ids: tuple[int, ...] = (),
    ) -> None:
        """Explicitly opt in to controls for verified runtime identities only."""
        with self._wake:
            self._os_control_backend = backend
            self._owned_runtime_provider = owned_runtime_provider
            self._owned_affinity_cpu_ids = affinity_cpu_ids
            self._bind_owned_os_controls_locked()

    def apply_owned_os_controls(self) -> bool:
        """Apply explicitly configured controls only to the bound owned runtime."""
        with self._wake:
            if self._os_control_backend is None or self._bound_owned_runtime is None:
                return True
            if not self._owned_affinity_cpu_ids:
                return True
            result = self._os_control_backend.apply_affinity(
                self._bound_owned_runtime, self._owned_affinity_cpu_ids
            )
            status = getattr(result.status, "value", result.status)
            if status != "applied":
                self._lifecycle_diagnostics.append(
                    f"owned OS-control application unresolved: {status}"
                )
                return False
            self._lifecycle_diagnostics.append("owned OS controls applied")
            return True

    def restore_owned_os_controls(self) -> bool:
        """Restore only restrictions recorded for the current owned runtime."""
        with self._wake:
            if self._os_control_backend is None or self._bound_owned_runtime is None:
                return True
            results = self._os_control_backend.restore_all(self._bound_owned_runtime)
            failed = any(
                getattr(item.status, "value", item.status) in {"failed", "blocked"}
                for item in results
            )
            if failed:
                self._lifecycle_diagnostics.append("owned OS-control restoration failed")
                return False
            self._lifecycle_diagnostics.append("owned OS controls restored")
            return True

    def maintain(self, *, now: float | None = None, pressure: bool = False) -> bool:
        """Unload an idle owned runtime only at a safe request boundary.

        `pressure=True` permits immediate unloading after the boundary; normal operation
        requires the configured timeout.  Queued eligible work always wins over unloading.
        """
        clock = time.monotonic() if now is None else now
        with self._wake:
            if (
                self._shutdown
                or self._lifecycle_disabled
                or self._lifecycle_in_progress
                or not self._runtime_loaded
                or self._active_id is not None
                or self._active_cancel_in_progress
                or self._has_eligible_pending_locked()
            ):
                return False
            timeout = self.policy.idle_timeout_seconds
            if not pressure and (timeout <= 0 or clock - self._last_activity_monotonic < timeout):
                return False
            if (
                self._last_unload_monotonic is not None
                and clock - self._last_unload_monotonic < self.policy.idle_unload_cooldown_seconds
            ):
                return False
            epoch = self._lifecycle_epoch
            self._lifecycle_in_progress = True
        try:
            self._unload_runtime(self.runtime)
            if not self._verify_unloaded():
                raise RuntimeError("runtime did not confirm unload")
        except Exception as error:
            with self._wake:
                self._lifecycle_diagnostics.append(
                    f"idle unload failed: {error.__class__.__name__}: {error}"
                )
                self._lifecycle_in_progress = False
                self._wake.notify_all()
            return False
        with self._wake:
            if self._lifecycle_disabled or epoch != self._lifecycle_epoch:
                self._lifecycle_diagnostics.append("idle unload completed after disable")
            self._runtime_loaded = False
            self._runtime_state = RuntimeSessionState.IDLE_UNLOADED
            self._runtime_resident_bytes = 0
            self._last_unload_monotonic = clock
            self._lifecycle_in_progress = False
            self._lifecycle_diagnostics.append("idle runtime unloaded")
            self._wake.notify_all()
        return True

    def request_restart(self, candidate: RuntimeConfig, *, autonomous: bool = False) -> bool:
        """Replace the owned runtime only at a safe boundary, with one rollback attempt."""
        with self._wake:
            if (
                self._shutdown
                or (autonomous and self._lifecycle_disabled)
                or self._lifecycle_in_progress
                or self._runtime_factory is None
                or self._runtime_config is None
            ):
                return False
            if candidate.model_id != self.model.model_id or candidate.model_path != self.model.path:
                self._lifecycle_diagnostics.append("restart rejected: model identity change")
                return False
            assessment = self.runtime.classify_configuration_change(self._runtime_config, candidate)
            if assessment.change.value in {"unknown", "unsupported"}:
                self._lifecycle_diagnostics.append(f"restart rejected: {assessment.reason}")
                return False
            if assessment.requires_explicit_authorization and autonomous:
                self._lifecycle_diagnostics.append("restart rejected: owner authorization required")
                return False
            if candidate.context_size != self._runtime_config.context_size:
                self._lifecycle_diagnostics.append(
                    "restart rejected: context change requires owner"
                )
                return False
            try:
                validated = self.runtime.validate_configuration(candidate)
            except (RuntimeError, ValueError, UnsupportedOperationError) as error:
                self._lifecycle_diagnostics.append(f"restart validation failed: {error}")
                return False
            if not validated.valid or validated.unsupported_parameters:
                self._lifecycle_diagnostics.append("restart rejected: unsupported configuration")
                return False
            epoch, previous_runtime, previous_config = (
                self._lifecycle_epoch,
                self.runtime,
                self._runtime_config,
            )
            self._lifecycle_in_progress = True
            self._runtime_state = RuntimeSessionState.RESTARTING
            self._paused = self._reject_new = True
            deadline = time.monotonic() + candidate.startup_timeout
            while self._active_id is not None or self._active_cancel_in_progress:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._lifecycle_in_progress = False
                    self._runtime_state = RuntimeSessionState.READY
                    self._paused = self._reject_new = False
                    self._lifecycle_diagnostics.append(
                        "restart timed out waiting for request boundary"
                    )
                    self._wake.notify_all()
                    return False
                self._wake.wait(min(0.05, remaining))
            if (autonomous and self._lifecycle_disabled) or epoch != self._lifecycle_epoch:
                self._lifecycle_in_progress = False
                self._runtime_state = RuntimeSessionState.READY
                self._paused = self._reject_new = False
                return False
        replacement: RuntimeAdapter | None = None
        try:
            self._unload_runtime(previous_runtime)
            replacement = self._runtime_factory(candidate)
            self._load_runtime(replacement)
            self._verify_healthy(replacement)
        except Exception as error:
            return self._rollback_restart(previous_runtime, previous_config, replacement, error)
        with self._wake:
            self.runtime, self._runtime_config = replacement, candidate
            self._runtime_loaded = True
            self._runtime_state = RuntimeSessionState.READY
            self._runtime_resident_bytes = self._model_resident_bytes()
            self._last_activity_monotonic = time.monotonic()
            self._lifecycle_in_progress = False
            self._paused = self._reject_new = False
            self._lifecycle_diagnostics.append("runtime restart completed")
            self._bind_owned_os_controls_locked()
            self._notify_rebound_locked()
            self._wake.notify_all()
        return True

    def _load_runtime_locked(self) -> None:
        """Load the stored model through the sole session lifecycle owner."""
        # A runtime that was deliberately unloaded may have terminated its owned
        # process.  Ask the configured factory for a fresh adapter when available;
        # initial startup continues to use the adapter supplied by the caller.
        if (
            self._last_unload_monotonic is not None
            and self._runtime_factory
            and self._runtime_config
        ):
            self.runtime = self._runtime_factory(self._runtime_config)
        self._load_runtime(self.runtime)
        self._verify_healthy(self.runtime)
        self._runtime_loaded = True
        self._runtime_state = RuntimeSessionState.READY
        self._runtime_resident_bytes = self._model_resident_bytes()
        self._last_activity_monotonic = time.monotonic()
        self._bind_owned_os_controls_locked()
        self._notify_rebound_locked()

    def _verify_healthy(self, runtime: RuntimeAdapter) -> None:
        try:
            healthy = runtime.health_check()
        except (AttributeError, UnsupportedOperationError):
            # Older adapters do not expose a health endpoint.  Their successful
            # owned-process load is the only available evidence; instrumented and
            # llama.cpp adapters still provide an explicit health check.
            return
        if not healthy:
            raise RuntimeError("runtime health check failed")

    def _verify_unloaded(self) -> bool:
        try:
            return self.runtime.metadata().loaded_model is None
        except AttributeError:
            # RuntimeAdapter implementations expose metadata.  This compatibility
            # path preserves older in-process adapters which expose only unload().
            return True

    def _load_runtime(self, runtime: RuntimeAdapter) -> None:
        loader = getattr(runtime, "load_model", runtime.load)
        loader(self.model)

    @staticmethod
    def _unload_runtime(runtime: RuntimeAdapter) -> None:
        unloader = getattr(runtime, "unload_model", None)
        if unloader is None:
            unloader = runtime.unload
        unloader()

    def _model_resident_bytes(self) -> int:
        try:
            return self.model.path.stat().st_size
        except OSError:
            return 0

    def _runtime_identity(self) -> str | int | None:
        metadata = self.runtime.metadata()
        if metadata.effective_configuration:
            identity = metadata.effective_configuration.get("process_identity")
            if isinstance(identity, (str, int)):
                return identity
        process = getattr(self.runtime, "process", None)
        pid = getattr(process, "pid", None)
        return pid if isinstance(pid, int) else None

    def _effective_configuration(self) -> dict[str, object] | None:
        return self.runtime.metadata().effective_configuration

    def _notify_rebound_locked(self) -> None:
        if self._on_runtime_rebound is None:
            return
        process = getattr(self.runtime, "process", None)
        pid = getattr(process, "pid", None)
        self._on_runtime_rebound(pid if isinstance(pid, int) else None)

    def _bind_owned_os_controls_locked(self) -> None:
        if self._os_control_backend is None or self._owned_runtime_provider is None:
            return
        owned = self._owned_runtime_provider(self.runtime)
        if owned is None:
            self._lifecycle_diagnostics.append("owned OS controls unavailable for runtime identity")
            self._bound_owned_runtime = None
            return
        self._os_control_backend.bind_runtime(owned)
        self._bound_owned_runtime = owned

    def _has_eligible_pending_locked(self) -> bool:
        if (
            self._paused
            or not self._telemetry_healthy
            or (self._recover_after_request_failure and self._active_cancel_in_progress)
        ):
            return False
        return any(
            not self._requests[request_id].background or not self._background_deferred
            for request_id in self._queue
        )

    def _rollback_restart(
        self,
        previous_runtime: RuntimeAdapter,
        previous_config: RuntimeConfig,
        replacement: RuntimeAdapter | None,
        error: Exception,
    ) -> bool:
        if replacement is not None:
            try:
                self._unload_runtime(replacement)
            except Exception:
                pass
        try:
            rollback = (
                self._runtime_factory(previous_config)
                if self._runtime_factory
                else previous_runtime
            )
            self._load_runtime(rollback)
            self._verify_healthy(rollback)
        except Exception as rollback_error:
            with self._wake:
                self._runtime_state = RuntimeSessionState.FAILED
                self._runtime_loaded = False
                self._runtime_resident_bytes = 0
                self._lifecycle_in_progress = False
                self._paused = self._reject_new = True
                self._lifecycle_diagnostics.append(
                    f"restart failed: {error.__class__.__name__}: {error}; rollback failed: "
                    f"{rollback_error.__class__.__name__}: {rollback_error}"
                )
                self._fail_queued_locked("runtime restart and rollback failed")
                self._wake.notify_all()
            return False
        with self._wake:
            self.runtime, self._runtime_config = rollback, previous_config
            self._runtime_loaded = True
            self._runtime_state = RuntimeSessionState.READY
            self._runtime_resident_bytes = self._model_resident_bytes()
            self._last_activity_monotonic = time.monotonic()
            self._lifecycle_in_progress = False
            self._paused = self._reject_new = False
            self._lifecycle_diagnostics.append(
                f"restart failed: {error.__class__.__name__}: {error}"
            )
            self._bind_owned_os_controls_locked()
            self._notify_rebound_locked()
            self._wake.notify_all()
        return False

    def _fail_queued_locked(self, reason: str) -> None:
        for request_id in tuple(self._queue):
            request = self._requests[request_id]
            self._queue.remove(request_id)
            request.state, request.error = RequestState.FAILED, reason
            self._admission.release(request_id)
            self._notify_terminal_locked(request)

    def shutdown(self, timeout: float = 5.0) -> None:
        with self._wake:
            if self._runtime_unloaded:
                return
            self._shutdown = True
            self._lifecycle_disabled = True
            self._lifecycle_epoch += 1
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
        if not self.restore_owned_os_controls():
            self._shutdown_error = "owned OS-control restoration failed"
            raise RuntimeError(self._shutdown_error)
        try:
            if self._runtime_loaded:
                self._unload_runtime(self.runtime)
                if not self._verify_unloaded():
                    raise RuntimeError("runtime did not confirm unload")
            self._runtime_loaded = False
            self._runtime_resident_bytes = 0
            self._runtime_state = RuntimeSessionState.SHUTDOWN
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
                if not self._runtime_loaded:
                    try:
                        self._load_runtime_locked()
                    except Exception as error:
                        request.state = RequestState.FAILED
                        request.error = (
                            f"runtime reload failed: {error.__class__.__name__}: {error}"
                        )
                        self._admission.release(request.request_id)
                        self._notify_terminal_locked(request)
                        self._runtime_state = RuntimeSessionState.FAILED
                        self._reject_new = True
                        self._lifecycle_diagnostics.append(request.error)
                        self._fail_queued_locked("runtime reload failed")
                        self._wake.notify_all()
                        continue
                self._active_id, request.state = request.request_id, RequestState.RUNNING
            result: GenerationResult | None = None
            failure: Exception | None = None
            try:
                if request.stream:
                    events = self.runtime.stream_events(request.generation)
                    try:
                        for event in events:
                            if request.cancellation_requested or (
                                request.stream_abandoned is not None
                                and request.stream_abandoned.is_set()
                            ):
                                break
                            if event.event_type == StreamEventType.TERMINAL:
                                request.finish_reason = event.finish_reason
                                request.prompt_tokens = event.prompt_tokens
                                request.generated_tokens = event.generated_tokens
                                continue
                            if event.event_type == StreamEventType.ERROR:
                                raise RuntimeError(event.error or "runtime streaming error")
                            if request.stream_queue is None:
                                raise RuntimeError("stream queue is unavailable")
                            while not request.cancellation_requested and not (
                                request.stream_abandoned is not None
                                and request.stream_abandoned.is_set()
                            ):
                                try:
                                    request.stream_queue.put(event.text, timeout=0.1)
                                    break
                                except Full:
                                    continue
                    finally:
                        events.close()
                else:
                    result = self.runtime.generate(request.generation)
            except Exception as error:
                failure = error
            finally:
                with self._wake:
                    while self._recover_after_request_failure and self._active_cancel_in_progress:
                        self._wake.wait(0.05)
                    if request.cancellation_requested or (
                        request.stream_abandoned is not None and request.stream_abandoned.is_set()
                    ):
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
                    if self._recover_after_request_failure and request.state in {
                        RequestState.CANCELLED,
                        RequestState.FAILED,
                    }:
                        try:
                            self._unload_runtime(self.runtime)
                            self._runtime_loaded = False
                            self._runtime_resident_bytes = 0
                            self._runtime_state = RuntimeSessionState.IDLE_UNLOADED
                        except Exception as error:
                            self._runtime_state = RuntimeSessionState.FAILED
                            self._reject_new = True
                            self._shutdown_error = f"runtime cleanup failed: {type(error).__name__}"
                            self._fail_queued_locked(self._shutdown_error)
                    self._active_id = None
                    self._admission.release(request.request_id)
                    self._last_activity_monotonic = time.monotonic()
                    self._notify_terminal_locked(request)

    def _next_request_locked(self) -> SessionRequest | None:
        if (
            time.monotonic() - self._last_telemetry_monotonic
            > self.policy.max_telemetry_age_seconds
        ):
            self._telemetry_healthy = False
        if (
            self._paused
            or not self._telemetry_healthy
            or (self._recover_after_request_failure and self._active_cancel_in_progress)
        ):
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
        self._notify_terminal_locked(request)
