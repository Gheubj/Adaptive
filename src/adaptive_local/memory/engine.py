"""No-surprises memory estimator and explicit Large Model Mode planner."""

from __future__ import annotations

from adaptive_local.memory.schemas import (
    MemoryEstimate,
    MemoryEvidence,
    MemoryEvidenceKind,
    MemoryPlan,
    ModelMemoryRequest,
)


class MemoryEstimator:
    def estimate(self, request: ModelMemoryRequest) -> MemoryEstimate:
        evidence = [MemoryEvidence(kind=MemoryEvidenceKind.ESTIMATED, source="model weights")]
        kv = self._kv_bytes(request)
        if kv is None:
            return MemoryEstimate(
                weight_bytes=request.model_weight_bytes,
                system_reserve_bytes=request.system_reserve_bytes,
                evidence=tuple(
                    evidence + [MemoryEvidence(kind=MemoryEvidenceKind.UNKNOWN, source="KV cache")]
                ),
                safe_for_admission=False,
                reason="KV-cache shape is unknown; refusing a safety claim",
            )
        if request.compute_buffer_bytes is None or request.runtime_overhead_bytes is None:
            return MemoryEstimate(
                weight_bytes=request.model_weight_bytes,
                kv_cache_bytes=kv,
                compute_buffer_bytes=request.compute_buffer_bytes,
                runtime_overhead_bytes=request.runtime_overhead_bytes,
                system_reserve_bytes=request.system_reserve_bytes,
                evidence=tuple(
                    evidence
                    + [MemoryEvidence(kind=MemoryEvidenceKind.UNKNOWN, source="runtime buffers")]
                ),
                safe_for_admission=False,
                reason="runtime buffer or overhead estimate is unknown",
            )
        base = (
            request.model_weight_bytes
            + kv
            + request.compute_buffer_bytes
            + request.runtime_overhead_bytes
        )
        allocator = int(base * request.allocator_overhead_ratio)
        total = base + allocator + request.system_reserve_bytes
        vram = int(
            (request.model_weight_bytes + kv + request.compute_buffer_bytes)
            * request.gpu_offload_fraction
        )
        ram = total - vram
        safe = request.available_ram_bytes is not None and request.available_ram_bytes >= ram
        if request.gpu_offload_fraction:
            safe = (
                safe
                and request.available_vram_bytes is not None
                and request.available_vram_bytes >= vram
            )
        evidence.extend(
            (
                MemoryEvidence(
                    kind=MemoryEvidenceKind.ESTIMATED, source="architecture KV dimensions"
                ),
                MemoryEvidence(kind=MemoryEvidenceKind.ESTIMATED, source="allocator reserve"),
            )
        )
        return MemoryEstimate(
            total_bytes=total,
            weight_bytes=request.model_weight_bytes,
            kv_cache_bytes=kv,
            compute_buffer_bytes=request.compute_buffer_bytes,
            runtime_overhead_bytes=request.runtime_overhead_bytes,
            allocator_overhead_bytes=allocator,
            system_reserve_bytes=request.system_reserve_bytes,
            ram_bytes=ram,
            vram_bytes=vram,
            evidence=tuple(evidence),
            safe_for_admission=safe,
            reason="reserve-aware estimate is feasible"
            if safe
            else "available RAM or VRAM cannot satisfy reserve-aware estimate",
        )

    @staticmethod
    def _kv_bytes(request: ModelMemoryRequest) -> int | None:
        if request.layers is None:
            return None
        return (
            2
            * request.layers
            * request.kv_heads
            * request.head_dimension
            * request.kv_bytes_per_element
            * request.context_tokens
            * request.concurrency
        )


class LargeModelMode:
    def __init__(self, estimator: MemoryEstimator | None = None):
        self.estimator = estimator or MemoryEstimator()

    def plan(self, request: ModelMemoryRequest) -> MemoryPlan:
        estimate = self.estimator.estimate(request)
        if request.minimum_tokens_per_second is None:
            return MemoryPlan(
                feasible=False,
                mode="large-model",
                estimate=estimate,
                explanation=("minimum inference speed must be explicit",),
            )
        if not estimate.safe_for_admission:
            return MemoryPlan(
                feasible=False,
                mode="large-model",
                estimate=estimate,
                explanation=(
                    estimate.reason,
                    "choose a smaller model or reduce context explicitly",
                ),
            )
        return MemoryPlan(
            feasible=True,
            mode="large-model",
            estimate=estimate,
            explanation=(
                "explicit configuration is feasible",
                "runtime performance still requires measurement",
            ),
        )
