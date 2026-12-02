from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

from adaptive_local.resources.actions import ActionExecutor, ActionResult, ActionStatus
from adaptive_local.resources.controller import ResourceController
from adaptive_local.resources.schemas import ControllerEvent, ControllerState, ResourceSnapshot
from adaptive_local.resources.session import ManagedRuntimeSession


class FeedbackCoordinator:
    """Serializes observation, effective-policy reconciliation, disable, and shutdown."""

    def __init__(
        self,
        controller: ResourceController,
        executor: ActionExecutor,
        session: ManagedRuntimeSession,
        *,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.controller, self.executor, self.session, self._clock = (
            controller,
            executor,
            session,
            clock,
        )
        self._lock = threading.RLock()
        self._disabled = False
        self._desired = controller.state
        self._effective = controller.state
        self._last_attempt: float | None = None
        self._last_success: float | None = None
        self._last_failure: str | None = None
        self._last_snapshot_at: float | None = None
        self._diagnostics: deque[dict[str, object]] = deque(maxlen=128)

    def observe(self, snapshot: ResourceSnapshot) -> ControllerEvent | None:
        with self._lock:
            now = self._clock()
            self._last_snapshot_at = snapshot.monotonic_seconds
            healthy = (
                abs(now - snapshot.monotonic_seconds)
                <= self.controller.policy.max_telemetry_age_seconds
            )
            self.session.update_telemetry(snapshot.available_ram_bytes.value, healthy=healthy)
            if self._disabled:
                return None
            event = self.controller.observe(snapshot, now=now)
            self._desired = self.controller.state
            self._reconcile(now, event, bypass=self._desired == ControllerState.CRITICAL)
            return event

    def tick(self) -> None:
        with self._lock:
            now = self._clock()
            if (
                self._last_snapshot_at is None
                or now - self._last_snapshot_at > self.controller.policy.max_telemetry_age_seconds
            ):
                self.session.update_telemetry(None, healthy=False)
                self._diagnostics.append({"at": now, "kind": "telemetry_silence"})

    def disable(self) -> ActionResult | None:
        with self._lock:
            self._disabled = True
            event = self.controller.disable(self._clock())
            self._desired = ControllerState.DISABLED
            return self._reconcile(self._clock(), event, bypass=True)

    def shutdown(self) -> None:
        with self._lock:
            self._disabled = True

    def status(self) -> dict[str, object]:
        with self._lock:
            return {
                "desired_state": self._desired.value,
                "effective_state": self._effective.value,
                "last_attempt": self._last_attempt,
                "last_success": self._last_success,
                "last_failure": self._last_failure,
                "diagnostics": tuple(self._diagnostics),
            }

    def _reconcile(
        self, now: float, event: ControllerEvent | None, *, bypass: bool
    ) -> ActionResult | None:
        if self._desired == self._effective and not self._last_failure:
            return None
        if (
            not bypass
            and self._last_attempt is not None
            and now - self._last_attempt < self.controller.policy.action_cooldown_seconds
        ):
            self._diagnostics.append(
                {"at": now, "kind": "cooldown", "desired": self._desired.value}
            )
            return None
        self._last_attempt = now
        result = self.executor.reconcile_controller_state(
            self._desired, event.reason if event else "policy reconcile"
        )
        if result.status in {ActionStatus.APPLIED, ActionStatus.SKIPPED, ActionStatus.REVERTED}:
            self._effective, self._last_success, self._last_failure = self._desired, now, None
        else:
            self._last_failure = result.failure or "reconciliation failed"
        self._diagnostics.append(
            {
                "at": now,
                "desired": self._desired.value,
                "effective": self._effective.value,
                "result": result.status.value,
                "failure": result.failure,
            }
        )
        return result
