from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from adaptive_local.hardware.schemas import AvailabilityStatus, HardwareProfile
from adaptive_local.models.gguf import GGUFMetadata, inspect_gguf
from adaptive_local.placement.schemas import (
    EvidenceQuality,
    PlacementCandidate,
    PlacementKind,
    PlacementMemoryEstimate,
    PlacementPlan,
    PlacementStatus,
    TransferCost,
)
from adaptive_local.runtimes.artifacts import sha256_file

_GIB = 1024**3
_RUNTIME_OVERHEAD = 512 << 20
_COMPUTE_BUFFERS = 256 << 20


class PlacementPlanner:
    """Generate conservative candidates without applying any placement."""

    def plan(
        self, model_path: Path, profile: HardwareProfile, *, context_size: int
    ) -> PlacementPlan:
        metadata = inspect_gguf(model_path)
        model_bytes = model_path.stat().st_size
        memory = self._estimate(model_bytes, metadata, context_size)
        fingerprint = sha256_file(model_path)
        candidates = [self._cpu_candidate(memory, profile)]
        candidates.extend(self._gpu_candidates(memory, metadata, profile))
        return PlacementPlan(
            model_fingerprint=fingerprint,
            hardware_fingerprint=profile.fingerprint.digest,
            context_size=context_size,
            generated_at=datetime.now(UTC).isoformat(),
            candidates=tuple(candidates),
            notes=(
                "Candidates are estimates, not performance claims.",
                "GPU candidates require runtime-specific effective-placement readback "
                "during validation.",
            ),
        )

    def _estimate(
        self, weights: int, metadata: GGUFMetadata, context: int
    ) -> PlacementMemoryEstimate:
        limits: list[str] = []
        layer_bytes = None
        kv_cache = None
        confidence = EvidenceQuality.ESTIMATED
        if metadata.block_count and metadata.block_count > 0:
            layer_bytes = weights // metadata.block_count
            if metadata.embedding_length:
                kv_cache = context * metadata.block_count * metadata.embedding_length * 4
            else:
                limits.append("GGUF embedding length unavailable; KV-cache size is unknown")
        else:
            confidence = EvidenceQuality.UNKNOWN
            limits.append("GGUF layer count unavailable; partial layer placement is unsafe")
        if kv_cache is None:
            confidence = EvidenceQuality.UNKNOWN
        return PlacementMemoryEstimate(
            weights_bytes=weights,
            layer_bytes=layer_bytes,
            kv_cache_bytes=kv_cache,
            compute_buffer_bytes=_COMPUTE_BUFFERS,
            runtime_overhead_bytes=_RUNTIME_OVERHEAD,
            confidence=confidence,
            limitations=tuple(limits),
        )

    def _cpu_candidate(
        self, memory: PlacementMemoryEstimate, profile: HardwareProfile
    ) -> PlacementCandidate:
        needed = memory.weights_bytes + memory.compute_buffer_bytes + memory.runtime_overhead_bytes
        if memory.kv_cache_bytes is not None:
            needed += memory.kv_cache_bytes
        reserve = max(_GIB, profile.available_ram_bytes // 10)
        safe = (
            memory.confidence != EvidenceQuality.UNKNOWN
            and profile.available_ram_bytes >= needed + reserve
        )
        result = memory.model_copy(update={"ram_bytes": needed, "dedicated_vram_bytes": 0})
        details = [
            "CPU memory includes weights, bounded buffers and a conservative system reserve."
        ]
        if memory.kv_cache_bytes is None:
            details.append("KV cache is unknown; unsafe execution is rejected before loading.")
        if not safe:
            details.append("Insufficient currently available RAM after reserve.")
        return PlacementCandidate(
            candidate_id="cpu-only",
            kind=PlacementKind.CPU,
            status=PlacementStatus.PENDING_VALIDATION if safe else PlacementStatus.REJECTED,
            memory=result,
            explanation=tuple(details),
        )

    def _gpu_candidates(
        self,
        memory: PlacementMemoryEstimate,
        metadata: GGUFMetadata,
        profile: HardwareProfile,
    ) -> list[PlacementCandidate]:
        candidates: list[PlacementCandidate] = []
        for gpu in profile.gpus:
            verified = any(
                item.capability_id == "cuda"
                and item.availability_status == AvailabilityStatus.VERIFIED
                and (item.device_id is None or item.device_id == gpu.device_id)
                for item in profile.capabilities
            )
            dedicated = gpu.available_vram_bytes if gpu.dedicated_vram_bytes else None
            shared = bool(gpu.unified_memory or gpu.kind == "integrated")
            if not verified:
                candidates.append(
                    self._rejected_gpu(
                        memory, gpu.device_id, "CUDA backend is not runtime-verified"
                    )
                )
                continue
            if memory.layer_bytes is None or metadata.block_count is None:
                candidates.append(
                    self._rejected_gpu(
                        memory,
                        gpu.device_id,
                        "GGUF layer metadata is required for safe offload",
                    )
                )
                continue
            for fraction in (1, 2, 3, 4):
                layers = max(1, metadata.block_count * fraction // 4)
                full = layers == metadata.block_count
                gpu_weight = memory.layer_bytes * layers
                gpu_need = gpu_weight + memory.compute_buffer_bytes + memory.runtime_overhead_bytes
                # mmap/page-cache and host staging can retain the full artifact; charge it to
                # RAM even when a subset of layers is offloaded.
                ram_need = (
                    memory.weights_bytes
                    + memory.compute_buffer_bytes
                    + memory.runtime_overhead_bytes
                )
                if memory.kv_cache_bytes is not None:
                    if shared:
                        ram_need += memory.kv_cache_bytes + gpu_need
                        gpu_need = 0
                    else:
                        gpu_need += memory.kv_cache_bytes
                if shared:
                    feasible = profile.available_ram_bytes >= ram_need + max(
                        _GIB, profile.available_ram_bytes // 10
                    )
                    kind = PlacementKind.SHARED_MEMORY
                    reason = "Unified/shared GPU memory is charged only to system RAM."
                else:
                    reserve = max(512 << 20, (dedicated or 0) // 10)
                    ram_reserve = max(_GIB, profile.available_ram_bytes // 10)
                    feasible = (
                        dedicated is not None
                        and dedicated >= gpu_need + reserve
                        and profile.available_ram_bytes >= ram_need + ram_reserve
                        and memory.confidence != EvidenceQuality.UNKNOWN
                    )
                    kind = PlacementKind.GPU if full else PlacementKind.HYBRID
                    reason = "Dedicated VRAM is accounted separately from system RAM."
                estimate = memory.model_copy(
                    update={"ram_bytes": ram_need, "dedicated_vram_bytes": gpu_need}
                )
                topology = next(
                    (item for item in profile.topology if item.device_id == gpu.device_id), None
                )
                bandwidth = topology.theoretical_bandwidth_bytes_per_second if topology else None
                explanations = [reason, "Requires safe restart and placement readback validation."]
                if not feasible:
                    explanations.append(
                        "Insufficient RAM/VRAM after reserves, or a required estimate is unknown."
                    )
                candidates.append(
                    PlacementCandidate(
                        candidate_id=f"{gpu.device_id}-layers-{layers}",
                        kind=kind,
                        backend="cuda",
                        device_id=gpu.device_id,
                        gpu_layers=layers,
                        status=(
                            PlacementStatus.PENDING_VALIDATION
                            if feasible
                            else PlacementStatus.REJECTED
                        ),
                        memory=estimate,
                        transfer=TransferCost(
                            device_id=gpu.device_id,
                            bandwidth_bytes_per_second=bandwidth,
                            numa_node=gpu.numa_node,
                            confidence=(
                                EvidenceQuality.ESTIMATED
                                if bandwidth is not None
                                else EvidenceQuality.UNKNOWN
                            ),
                            bandwidth_source=(
                                "theoretical_pcie_topology" if bandwidth is not None else "unknown"
                            ),
                            limitation=(
                                None
                                if bandwidth is not None
                                else "transfer bandwidth is not observable"
                            ),
                        ),
                        explanation=tuple(explanations),
                    )
                )
        return candidates

    def _rejected_gpu(
        self, memory: PlacementMemoryEstimate, device_id: str, reason: str
    ) -> PlacementCandidate:
        return PlacementCandidate(
            candidate_id=f"{device_id}-gpu-unverified",
            kind=PlacementKind.GPU,
            backend="cuda",
            device_id=device_id,
            gpu_layers=0,
            status=PlacementStatus.REJECTED,
            memory=memory.model_copy(update={"ram_bytes": None, "dedicated_vram_bytes": None}),
            explanation=(reason, "No model loading or GPU activation will be attempted."),
        )
