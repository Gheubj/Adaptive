from __future__ import annotations

import threading

from adaptive_local.resources.schemas import (
    AdmissionDecision,
    AdmissionRequest,
    AdmissionStatus,
    PressureState,
    ResourcePolicy,
)


class AdmissionController:
    """Atomic, in-memory request admission and memory reservation accounting."""

    def __init__(self, policy: ResourcePolicy):
        self._policy = policy
        self._reservations: dict[str, int] = {}
        self._lock = threading.Lock()

    @property
    def reserved_bytes(self) -> int:
        with self._lock:
            return sum(self._reservations.values())

    def decide(
        self,
        request: AdmissionRequest,
        *,
        available_bytes: int | None,
        pressure: PressureState,
        active_requests: int,
        pending_requests: int,
    ) -> AdmissionDecision:
        with self._lock:
            reserved = sum(self._reservations.values())
            if request.request_id in self._reservations:
                return AdmissionDecision(
                    status=AdmissionStatus.REJECT,
                    reason="duplicate request_id already has a reservation",
                    available_bytes=available_bytes,
                    reserved_bytes=reserved,
                    safety_reserve_bytes=self._policy.safety_reserve_bytes,
                )
            if available_bytes is None:
                return self._decision(
                    AdmissionStatus.DEFER, "available memory is unknown", None, reserved
                )
            # This controller reserves memory for a bounded *serial* session.
            # ``active_requests`` is still passed and recorded by its caller, but
            # queue capacity is the effective limit while its one worker is busy.
            # A future multi-worker backend must add a separate execution-slot gate.
            if pending_requests >= self._policy.max_pending and (
                pending_requests > 0 or active_requests > 0
            ):
                return self._decision(
                    AdmissionStatus.REJECT,
                    "pending queue limit reached",
                    available_bytes,
                    reserved,
                )
            if pressure in {PressureState.CRITICAL, PressureState.UNKNOWN}:
                return self._decision(
                    AdmissionStatus.REJECT, "resource pressure is unsafe", available_bytes, reserved
                )
            if request.background and pressure in {PressureState.ELEVATED, PressureState.HIGH}:
                return self._decision(
                    AdmissionStatus.DEFER,
                    "background work deferred by pressure",
                    available_bytes,
                    reserved,
                )
            required = request.estimated_memory_bytes + self._policy.safety_reserve_bytes + reserved
            if available_bytes < required:
                return self._decision(
                    AdmissionStatus.REJECT,
                    "memory reservation would violate reserve",
                    available_bytes,
                    reserved,
                )
            self._reservations[request.request_id] = request.estimated_memory_bytes
            return AdmissionDecision(
                status=AdmissionStatus.ACCEPT,
                reason="reservation accepted",
                available_bytes=available_bytes,
                reserved_bytes=reserved + request.estimated_memory_bytes,
                safety_reserve_bytes=self._policy.safety_reserve_bytes,
                reservation_id=request.request_id,
            )

    def release(self, reservation_id: str) -> bool:
        with self._lock:
            return self._reservations.pop(reservation_id, None) is not None

    def update_policy(self, policy: ResourcePolicy) -> None:
        """Atomically replace the policy used for subsequent admission decisions."""
        with self._lock:
            self._policy = policy

    def _decision(
        self,
        status: AdmissionStatus,
        reason: str,
        available_bytes: int | None,
        reserved_bytes: int,
    ) -> AdmissionDecision:
        return AdmissionDecision(
            status=status,
            reason=reason,
            available_bytes=available_bytes,
            reserved_bytes=reserved_bytes,
            safety_reserve_bytes=self._policy.safety_reserve_bytes,
        )
