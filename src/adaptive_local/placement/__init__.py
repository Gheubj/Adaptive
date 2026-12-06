"""Conservative CPU/GPU placement planning; plans are not performance proof."""

from adaptive_local.placement.explain import explain_parallel_placement
from adaptive_local.placement.parallel import (
    ParallelPlacementCandidate,
    ParallelPlacementPlan,
    ParallelPlacementPlanner,
    ParallelStrategy,
)
from adaptive_local.placement.planner import PlacementPlanner
from adaptive_local.placement.schemas import PlacementCandidate, PlacementPlan, PlacementStatus
from adaptive_local.placement.verification import CudaVerificationEvidence, verify_cuda_runtime

__all__ = (
    "CudaVerificationEvidence",
    "explain_parallel_placement",
    "PlacementCandidate",
    "ParallelPlacementCandidate",
    "ParallelPlacementPlan",
    "ParallelPlacementPlanner",
    "ParallelStrategy",
    "PlacementPlan",
    "PlacementPlanner",
    "PlacementStatus",
    "verify_cuda_runtime",
)
