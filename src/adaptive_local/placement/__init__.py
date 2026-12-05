"""Conservative CPU/GPU placement planning; plans are not performance proof."""

from adaptive_local.placement.planner import PlacementPlanner
from adaptive_local.placement.schemas import PlacementCandidate, PlacementPlan, PlacementStatus
from adaptive_local.placement.verification import CudaVerificationEvidence, verify_cuda_runtime

__all__ = (
    "CudaVerificationEvidence",
    "PlacementCandidate",
    "PlacementPlan",
    "PlacementPlanner",
    "PlacementStatus",
    "verify_cuda_runtime",
)
