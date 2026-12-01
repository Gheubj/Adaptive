from __future__ import annotations

import time
from dataclasses import dataclass

from adaptive_local.optimization.autotune.schemas import (
    CandidateConfiguration,
    TuningBudget,
)


@dataclass
class BudgetState:
    budget: TuningBudget
    started: float
    trials_started: int = 0
    cancelled: bool = False

    @classmethod
    def create(cls, budget: TuningBudget) -> BudgetState:
        return cls(budget, time.monotonic())

    def admit(self, *, available_ram_bytes: int, estimated_memory_bytes: int | None) -> str | None:
        if self.cancelled:
            return "user cancellation"
        if self.trials_started >= self.budget.maximum_trials:
            return "trial budget exceeded"
        if time.monotonic() - self.started >= self.budget.maximum_wall_seconds:
            return "time budget exceeded"
        limit = self.budget.maximum_memory_bytes or available_ram_bytes
        if estimated_memory_bytes is None:
            return "memory estimate unavailable"
        if estimated_memory_bytes > min(limit, available_ram_bytes):
            return "insufficient memory budget"
        self.trials_started += 1
        return None

    def cancel(self) -> None:
        self.cancelled = True


def validate_candidate(
    candidate: CandidateConfiguration,
    *,
    required_context: int,
    allowed_cpu_ids: tuple[int, ...],
    gpu_backend_verified: bool,
) -> tuple[str, ...]:
    reasons = []
    if candidate.context_size < required_context:
        reasons.append("allocated context is below required context")
    if candidate.affinity_cpu_ids and not set(candidate.affinity_cpu_ids).issubset(allowed_cpu_ids):
        reasons.append("CPU affinity escapes the process-visible CPU set")
    if candidate.backend != "cpu" and not gpu_backend_verified:
        reasons.append("requested GPU backend is unverified")
    if candidate.microbatch_size > candidate.batch_size:
        reasons.append("microbatch exceeds batch")
    return tuple(reasons)
