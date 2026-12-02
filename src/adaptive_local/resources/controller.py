from __future__ import annotations

import threading
from collections import deque

from adaptive_local.resources.actions import action_for_controller_state
from adaptive_local.resources.schemas import (
    ControllerEvent,
    ControllerState,
    MetricStatus,
    PressureKind,
    PressureState,
    ResourcePolicy,
    ResourceSnapshot,
)

_RANK = {
    ControllerState.NORMAL: 0,
    ControllerState.ELEVATED: 1,
    ControllerState.HIGH: 2,
    ControllerState.CRITICAL: 3,
}


class ResourceController:
    """Deterministic, fail-closed feedback FSM; it never performs OS control."""

    def __init__(self, policy: ResourcePolicy):
        self.policy = policy
        self.state = ControllerState.DISABLED if not policy.enabled else ControllerState.NORMAL
        self._last_transition: float | None = None
        self._last_action: float | None = None
        self._transition_times: deque[float] = deque()
        self.events: deque[ControllerEvent] = deque(maxlen=256)
        self._lock = threading.Lock()
        self._manually_disabled = False
        self._candidate: ControllerState | None = None
        self._candidate_count = 0
        self._candidate_started: float | None = None
        self._recovery_started: float | None = None
        self._last_valid_observation: float | None = None

    def disable(self, now: float) -> ControllerEvent | None:
        with self._lock:
            if self.state == ControllerState.DISABLED:
                return None
            self._manually_disabled = True
            return self._emit(now, ControllerState.DISABLED, "manual disable", (), (), bypass=True)

    def observe(
        self, snapshot: ResourceSnapshot, *, now: float | None = None
    ) -> ControllerEvent | None:
        with self._lock:
            clock = snapshot.monotonic_seconds if now is None else now
            if self._manually_disabled or not self.policy.enabled:
                return self._transition(clock, ControllerState.DISABLED, "policy disabled", (), ())
            state, kinds, evidence, valid = self._classify_detail(snapshot, clock)
            if valid:
                self._last_valid_observation = snapshot.monotonic_seconds
            else:
                state = ControllerState.CRITICAL
            target = self._hysteretic_target(state, snapshot, valid)
            if target == ControllerState.CRITICAL:
                return self._transition(
                    clock, target, "critical telemetry evidence", kinds, evidence, bypass=True
                )
            if target == self.state:
                self._reset_candidate()
                return None
            if target == ControllerState.NORMAL and self.state != ControllerState.NORMAL:
                target = ControllerState.RECOVERY
            if self.state == ControllerState.RECOVERY:
                if target != ControllerState.NORMAL and target != ControllerState.RECOVERY:
                    self._recovery_started = None
                    return self._candidate_transition(
                        clock, target, "recovery interrupted", kinds, evidence
                    )
                if not valid:
                    self._recovery_started = None
                    return self._transition(
                        clock,
                        ControllerState.CRITICAL,
                        "telemetry unavailable",
                        kinds,
                        evidence,
                        bypass=True,
                    )
                if self._recovery_started is None:
                    self._recovery_started = clock
                progress = clock - self._recovery_started
                if progress < self.policy.recovery_stabilization_seconds:
                    return None
                return self._candidate_transition(
                    clock, ControllerState.NORMAL, "recovery stabilized", kinds, evidence
                )
            if target == ControllerState.RECOVERY:
                self._recovery_started = clock
                return self._transition(clock, target, "exit thresholds satisfied", kinds, evidence)
            return self._candidate_transition(clock, target, "sustained pressure", kinds, evidence)

    def classify(self, snapshot: ResourceSnapshot) -> PressureState:
        state, _kinds, _evidence, valid = self._classify_detail(
            snapshot, snapshot.monotonic_seconds
        )
        return PressureState.UNKNOWN if not valid else PressureState(state.value)

    def _classify_detail(self, snapshot: ResourceSnapshot, now: float):
        age = now - snapshot.monotonic_seconds
        required = (snapshot.cpu_psi, snapshot.memory_psi, snapshot.available_ram_bytes)
        if (
            age < 0
            or age > self.policy.max_telemetry_age_seconds
            or any(item.status != MetricStatus.MEASURED for item in required)
        ):
            return (
                ControllerState.CRITICAL,
                (PressureKind.UNKNOWN,),
                ("telemetry missing or stale",),
                False,
            )
        values = {
            "cpu": snapshot.cpu_psi.some_avg10,
            "memory": snapshot.memory_psi.some_avg10,
            "io": snapshot.io_psi.some_avg10,
        }
        if (
            values["cpu"] is None
            or values["memory"] is None
            or snapshot.available_ram_bytes.value is None
        ):
            return (
                ControllerState.CRITICAL,
                (PressureKind.UNKNOWN,),
                ("mandatory metric unavailable",),
                False,
            )
        kinds: list[PressureKind] = []
        evidence: list[str] = []
        severity = ControllerState.NORMAL
        for name, kind in (
            ("cpu", PressureKind.CPU_CONTENTION),
            ("memory", PressureKind.MEMORY_PRESSURE),
            ("io", PressureKind.IO_CONTENTION),
        ):
            if values[name] is None:
                continue
            value = float(values[name])
            for state in (ControllerState.CRITICAL, ControllerState.HIGH, ControllerState.ELEVATED):
                limit = getattr(self.policy, f"{state.value}_{name}_psi_some")
                if value >= limit:
                    if _RANK[state] > _RANK[severity]:
                        severity = state
                    kinds.append(kind)
                    evidence.append(f"{name}_psi={value:g}>={limit:g}")
                    break
        if int(snapshot.available_ram_bytes.value) < self.policy.safety_reserve_bytes:
            severity = ControllerState.CRITICAL
            kinds.append(PressureKind.MEMORY_PRESSURE)
            evidence.append("available memory below configured reserve")
        if len(set(kinds)) > 1:
            kinds.append(PressureKind.COMBINED_PRESSURE)
        return severity, tuple(dict.fromkeys(kinds)), tuple(evidence), True

    def _hysteretic_target(
        self, observed: ControllerState, snapshot: ResourceSnapshot, valid: bool
    ) -> ControllerState:
        if not valid or observed == ControllerState.CRITICAL:
            return observed
        current = self.state
        if current in {ControllerState.DISABLED, ControllerState.RECOVERY}:
            return observed
        if _RANK.get(observed, 0) >= _RANK.get(current, 0):
            return observed
        # To leave a restrictive state all PSI metrics must be below its exit thresholds.
        for name, sample in (
            ("cpu", snapshot.cpu_psi),
            ("memory", snapshot.memory_psi),
            ("io", snapshot.io_psi),
        ):
            enter = getattr(self.policy, f"{current.value}_{name}_psi_some")
            ratio = getattr(self.policy, f"{current.value}_exit_ratio")
            if sample.some_avg10 is not None and sample.some_avg10 >= enter * ratio:
                return current
        return observed

    def _candidate_transition(
        self,
        now: float,
        target: ControllerState,
        reason: str,
        kinds: tuple[PressureKind, ...],
        evidence: tuple[str, ...],
    ) -> ControllerEvent | None:
        if target != self._candidate:
            self._candidate, self._candidate_count, self._candidate_started = target, 1, now
        else:
            self._candidate_count += 1
        needed = (
            self.policy.consecutive_exit_samples
            if _RANK.get(target, 0) < _RANK.get(self.state, 0)
            else self.policy.consecutive_enter_samples
        )
        if self._candidate_count < needed:
            return None
        self._reset_candidate()
        return self._transition(now, target, reason, kinds, evidence)

    def _transition(
        self,
        now: float,
        target: ControllerState,
        reason: str,
        kinds: tuple[PressureKind, ...],
        evidence: tuple[str, ...],
        *,
        bypass: bool = False,
    ) -> ControllerEvent | None:
        if target == self.state:
            return None
        if (
            not bypass
            and self._last_transition is not None
            and now - self._last_transition < self.policy.minimum_dwell_seconds
        ):
            return None
        while (
            self._transition_times
            and now - self._transition_times[0] > self.policy.transition_window_seconds
        ):
            self._transition_times.popleft()
        if not bypass and len(self._transition_times) >= self.policy.max_transitions_per_window:
            return None
        return self._emit(now, target, reason, kinds, evidence, bypass=bypass)

    def _emit(
        self,
        now: float,
        target: ControllerState,
        reason: str,
        kinds: tuple[PressureKind, ...],
        evidence: tuple[str, ...],
        *,
        bypass: bool,
    ) -> ControllerEvent:
        previous = self.state
        self.state, self._last_transition = target, now
        self._transition_times.append(now)
        self._last_action = now
        event = ControllerEvent(
            monotonic_seconds=now,
            previous_state=previous,
            current_state=target,
            target_state=target,
            reason=reason,
            action=action_for_controller_state(target).value,
            pressure_kinds=kinds,
            threshold_evidence=evidence,
            consecutive_samples=self._candidate_count,
            recovery_progress_seconds=(
                now - self._recovery_started if self._recovery_started is not None else None
            ),
            suppression_reason="ordinary transition constraints bypassed for safety"
            if bypass and target == ControllerState.CRITICAL
            else None,
        )
        self.events.append(event)
        return event

    def _reset_candidate(self) -> None:
        self._candidate = None
        self._candidate_count = 0
        self._candidate_started = None
