from __future__ import annotations

from collections.abc import Callable

from adaptive_local.optimization.autotune.schemas import CandidateConfiguration


def successive_halving(
    candidates: tuple[CandidateConfiguration, ...],
    evaluate: Callable[[CandidateConfiguration, int], float | None],
    *,
    fidelities: tuple[int, ...] = (1, 3),
) -> tuple[CandidateConfiguration, ...]:
    survivors = list(candidates)
    evaluated_order: list[CandidateConfiguration] = []
    for fidelity in fidelities:
        scored = []
        for candidate in survivors:
            if candidate not in evaluated_order:
                evaluated_order.append(candidate)
            value = evaluate(candidate, fidelity)
            if value is not None:
                scored.append((value, candidate.candidate_id, candidate))
        if not scored:
            return tuple(evaluated_order)
        scored.sort(reverse=True)
        survivors = [item[2] for item in scored[: max(1, (len(scored) + 1) // 2)]]
    return tuple(evaluated_order)
