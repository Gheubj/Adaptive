from __future__ import annotations

import threading
from collections import deque

from adaptive_local.resources.schemas import (
    ControllerEvent,
    ControllerState,
    PressureState,
    ResourcePolicy,
    ResourceSnapshot,
)


class ResourceController:
    """A deterministic, monitor-driven FSM that never changes OS settings itself."""

    def __init__(self, policy: ResourcePolicy):
        self.policy = policy
        self.state = ControllerState.DISABLED if not policy.enabled else ControllerState.NORMAL
        self._last_transition: float | None = None
        self._transition_times: deque[float] = deque()
        self.events: deque[ControllerEvent] = deque(maxlen=256)
        self._lock = threading.Lock()
        self._manually_disabled = False

    def disable(self, now: float) -> ControllerEvent | None:
        """Immediately disable decisions; manual disable bypasses dwell/rate limits."""
        with self._lock:
            if self.state == ControllerState.DISABLED:
                return None
            self._manually_disabled = True
            previous = self.state
            self.state = ControllerState.DISABLED
            event = ControllerEvent(
                monotonic_seconds=now,
                previous_state=previous,
                current_state=ControllerState.DISABLED,
                reason="manual disable",
                action="monitoring_only",
            )
            self.events.append(event)
            return event

    def observe(self, snapshot: ResourceSnapshot) -> ControllerEvent | None:
        with self._lock:
            return self._observe_locked(snapshot)

    def _observe_locked(self, snapshot: ResourceSnapshot) -> ControllerEvent | None:
        if self._manually_disabled or not self.policy.enabled:
            return self._transition(
                snapshot.monotonic_seconds, ControllerState.DISABLED, "policy disabled"
            )
        pressure = self.classify(snapshot)
        target = (
            ControllerState.CRITICAL
            if pressure == PressureState.UNKNOWN
            else ControllerState(pressure.value)
        )
        if target == ControllerState.NORMAL and self.state in {
            ControllerState.ELEVATED,
            ControllerState.HIGH,
            ControllerState.CRITICAL,
        }:
            target = ControllerState.RECOVERY
        elif self.state == ControllerState.RECOVERY and pressure == PressureState.NORMAL:
            target = ControllerState.NORMAL
        elif self.state == ControllerState.RECOVERY:
            target = ControllerState(pressure.value)
        return self._transition(
            snapshot.monotonic_seconds, target, f"classified pressure: {pressure.value}"
        )

    def classify(self, snapshot: ResourceSnapshot) -> PressureState:
        memory = snapshot.memory_psi.some_avg10
        cpu = snapshot.cpu_psi.some_avg10
        if memory is None or cpu is None:
            return PressureState.UNKNOWN
        thresholds = (
            (
                PressureState.CRITICAL,
                self.policy.critical_memory_psi_some,
                self.policy.critical_cpu_psi_some,
            ),
            (PressureState.HIGH, self.policy.high_memory_psi_some, self.policy.high_cpu_psi_some),
            (
                PressureState.ELEVATED,
                self.policy.elevated_memory_psi_some,
                self.policy.elevated_cpu_psi_some,
            ),
        )
        for state, memory_limit, cpu_limit in thresholds:
            if memory >= memory_limit or cpu >= cpu_limit:
                return state
        return PressureState.NORMAL

    def _transition(
        self, now: float, target: ControllerState, reason: str
    ) -> ControllerEvent | None:
        if target == self.state:
            return None
        if (
            self._last_transition is not None
            and now - self._last_transition < self.policy.minimum_dwell_seconds
        ):
            return None
        while (
            self._transition_times
            and now - self._transition_times[0] > self.policy.transition_window_seconds
        ):
            self._transition_times.popleft()
        if len(self._transition_times) >= self.policy.max_transitions_per_window:
            return None
        previous = self.state
        self.state = target
        self._last_transition = now
        self._transition_times.append(now)
        action = {
            ControllerState.ELEVATED: "defer_background",
            ControllerState.HIGH: "reduce_concurrency",
            ControllerState.CRITICAL: "reject_admission",
            ControllerState.RECOVERY: "hold_recovery",
            ControllerState.DISABLED: "monitoring_only",
        }.get(target)
        event = ControllerEvent(
            monotonic_seconds=now,
            previous_state=previous,
            current_state=target,
            reason=reason,
            action=action,
        )
        self.events.append(event)
        return event
