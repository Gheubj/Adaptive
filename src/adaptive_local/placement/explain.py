"""Human-readable, deliberately non-promotional placement explanations."""

from __future__ import annotations

from adaptive_local.placement.parallel import ParallelPlacementCandidate
from adaptive_local.placement.schemas import PlacementStatus


def explain_parallel_placement(candidate: ParallelPlacementCandidate) -> dict[str, object]:
    """Return stable structured data for CLI/UI consumers.

    ``pending_validation`` is not a performance claim and must remain visible
    to callers instead of being flattened into an affirmative recommendation.
    """

    return {
        "candidate_id": candidate.candidate_id,
        "strategy": candidate.strategy.value,
        "devices": candidate.device_ids,
        "status": candidate.status.value,
        "eligible_to_load": candidate.status is PlacementStatus.PENDING_VALIDATION,
        "requires_runtime_readback": True,
        "memory_by_device": dict(candidate.memory_by_device),
        "communication_confidence": candidate.communication_confidence.value,
        "explanation": candidate.explanation,
    }
