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
        self._effective: ControllerState | None = None
        self._last_attempt: float | None = None
        self._last_success: float | None = None
        self._last_failure: str | None = None
        self._last_snapshot_at: float | None = None
        self._last_snapshot_timestamp: float | None = None
        self._diagnostics: deque[dict[str, object]] = deque(maxlen=128)
        self._watchdog_stop = threading.Event()
        self._watchdog: threading.Thread | None = None

    def observe(self, snapshot: ResourceSnapshot) -> ControllerEvent | None:
        with self._lock:
            now = self._clock()
            healthy = self._valid_snapshot(snapshot, now)
            if healthy:
                self._last_snapshot_at = now
                self._last_snapshot_timestamp = snapshot.monotonic_seconds
            self.session.update_telemetry(snapshot.available_ram_bytes.value, healthy=healthy)
            if self._disabled:
                return None
            event = self.controller.observe(snapshot, now=now) if healthy else None
            self._desired = self.controller.state if healthy else ControllerState.CRITICAL
            self._reconcile(now, event, bypass=self._desired == ControllerState.CRITICAL)
            if self._desired in {ControllerState.HIGH, ControllerState.CRITICAL}:
                # Pressure may request an immediate *safe-boundary* idle unload;
                # the session still refuses while work or cancellation is active.
                self.session.maintain(pressure=True)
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

    def start_watchdog(self) -> None:
        with self._lock:
            if self._watchdog and self._watchdog.is_alive():
                return
            self._watchdog_stop.clear()
            self._watchdog = threading.Thread(
                target=self._watchdog_run, name="adaptive-feedback-watchdog", daemon=True
            )
            self._watchdog.start()

    def disable(self) -> ActionResult | None:
        with self._lock:
            self._disabled = True
            # Owner disable also invalidates queued autonomous lifecycle work. It
            # deliberately never interrupts an active generation.
            self.session.disable_autonomous_lifecycle()
            event = self.controller.disable(self._clock())
            self._desired = ControllerState.DISABLED
            # A second explicit disable is an owner-directed restoration retry, not
            # an autonomous retry.  It must be allowed even after a failed restore.
            return self._reconcile(self._clock(), event, bypass=True, force_retry=True)

    def shutdown(self) -> None:
        with self._lock:
            self._disabled = True
            self._watchdog_stop.set()
        if self._watchdog:
            self._watchdog.join(2)

    def status(self) -> dict[str, object]:
        with self._lock:
            return {
                "desired_state": self._desired.value,
                "effective_state": self._effective.value if self._effective else None,
                "last_attempt": self._last_attempt,
                "last_success": self._last_success,
                "last_failure": self._last_failure,
                "diagnostics": tuple(self._diagnostics),
            }

    def _reconcile(
        self,
        now: float,
        event: ControllerEvent | None,
        *,
        bypass: bool,
        force_retry: bool = False,
    ) -> ActionResult | None:
        if self._desired == self._effective and not self._last_failure:
            return None
        # Critical escalation may bypass a successful action cooldown, but a failed
        # action is never retried in a tight loop.  The session is made conservative
        # below while the retry remains rate-limited.
        if (
            self._last_attempt is not None
            and now - self._last_attempt < self.controller.policy.action_cooldown_seconds
            and (not bypass or self._last_failure is not None)
            and not force_retry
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
            # A failed pressure escalation must not leave the session permissive.
            # The normal mutation path is the executor; this direct in-process call
            # is a fail-closed contingency only.  Restoration failures retain the
            # last restrictive effective state rather than claiming a restore.
            if self._desired in {
                ControllerState.ELEVATED,
                ControllerState.HIGH,
                ControllerState.CRITICAL,
            }:
                try:
                    self.session.reconcile_controller_state(ControllerState.CRITICAL)
                    self._effective = ControllerState.CRITICAL
                    self._diagnostics.append(
                        {"at": now, "kind": "conservative_fallback", "state": "critical"}
                    )
                except (TypeError, ValueError, RuntimeError) as fallback_error:
                    self._diagnostics.append(
                        {
                            "at": now,
                            "kind": "conservative_fallback_failed",
                            "failure": f"{fallback_error.__class__.__name__}: {fallback_error}",
                        }
                    )
        self._diagnostics.append(
            {
                "at": now,
                "desired": self._desired.value,
                "effective": self._effective.value if self._effective else None,
                "result": result.status.value,
                "failure": result.failure,
            }
        )
        return result

    def _valid_snapshot(self, snapshot: ResourceSnapshot, now: float) -> bool:
        timestamp = snapshot.monotonic_seconds
        if timestamp > now or now - timestamp > self.controller.policy.max_telemetry_age_seconds:
            return False
        if self._last_snapshot_timestamp is not None and timestamp <= self._last_snapshot_timestamp:
            return False
        mandatory = (snapshot.cpu_psi, snapshot.memory_psi, snapshot.available_ram_bytes)
        for metric in mandatory:
            if metric.status.value != "measured":
                return False
            if getattr(metric, "value", getattr(metric, "some_avg10", None)) is None:
                return False
        return True

    def _watchdog_run(self) -> None:
        interval = min(1.0, max(0.05, self.controller.policy.max_telemetry_age_seconds / 2))
        while not self._watchdog_stop.wait(interval):
            self.tick()
