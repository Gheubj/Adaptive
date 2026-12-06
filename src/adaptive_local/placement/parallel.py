"""Topology-aware *planning* for multi-GPU placement.

This module never loads a runtime.  It only creates candidates that a runtime
has explicitly advertised; actual placement still requires runtime readback.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from pydantic import Field

from adaptive_local.hardware.schemas import AvailabilityStatus, HardwareProfile
from adaptive_local.models.gguf import inspect_gguf
from adaptive_local.placement.schemas import (
    EvidenceQuality,
    PlacementMemoryEstimate,
    PlacementStatus,
    StrictPlacementModel,
)
from adaptive_local.runtimes.artifacts import sha256_file

_GIB = 1024**3
_RESERVE = 512 << 20


class ParallelStrategy(StrEnum):
    SINGLE_GPU = "single_gpu"
    LAYER_SPLIT = "layer_split"
    TENSOR_PARALLEL = "tensor_parallel"
    PIPELINE_PARALLEL = "pipeline_parallel"
    EXPERT_PARALLEL = "expert_parallel"
    REPLICAS = "replicas"
    CPU_MULTI_GPU = "cpu_multi_gpu"
    DRAFT_SECONDARY_GPU = "draft_secondary_gpu"


class ParallelPlacementCandidate(StrictPlacementModel):
    candidate_id: str
    strategy: ParallelStrategy
    runtime_id: str
    device_ids: tuple[str, ...]
    layer_split: tuple[int, ...] = ()
    tensor_split: tuple[float, ...] = ()
    status: PlacementStatus
    memory_by_device: tuple[tuple[str, int], ...] = ()
    host_ram_bytes: int | None = Field(default=None, ge=0)
    communication_confidence: EvidenceQuality
    explanation: tuple[str, ...]
    requires_restart: bool = True


class ParallelPlacementPlan(StrictPlacementModel):
    model_fingerprint: str
    hardware_fingerprint: str
    runtime_id: str
    context_size: int = Field(ge=128)
    candidates: tuple[ParallelPlacementCandidate, ...]
    notes: tuple[str, ...] = ()


class ParallelPlacementPlanner:
    """Produce reserve-aware candidates for supported multi-GPU modes only."""

    def plan(
        self,
        model_path: Path,
        profile: HardwareProfile,
        *,
        context_size: int,
        runtime_id: str,
        supported_strategies: frozenset[ParallelStrategy] = frozenset(),
    ) -> ParallelPlacementPlan:
        metadata = inspect_gguf(model_path)
        model_bytes = model_path.stat().st_size
        devices = tuple(
            gpu
            for gpu in profile.gpus
            if gpu.available_vram_bytes is not None and not gpu.unified_memory
        )
        candidates: list[ParallelPlacementCandidate] = []
        if devices:
            candidates.extend(self._single_gpu(devices, model_bytes, profile, runtime_id))
        if len(devices) >= 2:
            candidates.extend(
                self._multi_gpu(
                    devices,
                    model_bytes,
                    metadata.block_count,
                    profile,
                    runtime_id,
                    supported_strategies,
                )
            )
        return ParallelPlacementPlan(
            model_fingerprint=sha256_file(model_path),
            hardware_fingerprint=profile.fingerprint.digest,
            runtime_id=runtime_id,
            context_size=context_size,
            candidates=tuple(candidates),
            notes=(
                "Candidates are safety estimates; no performance advantage is implied.",
                "Measured topology values outrank theoretical values after a paired experiment.",
            ),
        )

    def _single_gpu(self, devices, model_bytes, profile, runtime_id):
        rows = []
        for gpu in devices:
            available = gpu.available_vram_bytes or 0
            feasible = (
                available >= model_bytes + _RESERVE
                and profile.available_ram_bytes >= model_bytes + _GIB
            )
            rows.append(
                ParallelPlacementCandidate(
                    candidate_id=f"single-{gpu.device_id}",
                    strategy=ParallelStrategy.SINGLE_GPU,
                    runtime_id=runtime_id,
                    device_ids=(gpu.device_id,),
                    status=(
                        PlacementStatus.PENDING_VALIDATION if feasible else PlacementStatus.REJECTED
                    ),
                    memory_by_device=((gpu.device_id, min(model_bytes, available)),),
                    host_ram_bytes=model_bytes,
                    communication_confidence=EvidenceQuality.UNKNOWN,
                    explanation=(
                        "Single-device baseline retains a per-device reserve.",
                        "Insufficient per-device VRAM or host reserve."
                        if not feasible
                        else "Requires runtime placement readback.",
                    ),
                )
            )
        return rows

    def _multi_gpu(self, devices, model_bytes, block_count, profile, runtime_id, supported):
        ids = tuple(item.device_id for item in devices)
        capacities = tuple(max(0, (item.available_vram_bytes or 0) - _RESERVE) for item in devices)
        total = sum(capacities)
        comm = self._communication(profile, ids)
        rows = []
        for strategy in (ParallelStrategy.LAYER_SPLIT, ParallelStrategy.TENSOR_PARALLEL):
            enabled = strategy in supported
            feasible = (
                enabled
                and total >= model_bytes
                and profile.available_ram_bytes >= model_bytes + _GIB
            )
            if strategy is ParallelStrategy.LAYER_SPLIT and block_count:
                split = self._weighted_layers(block_count, capacities)
                tensor = ()
            else:
                split = ()
                tensor = self._weights(capacities)
            reason = (
                "Runtime does not advertise this execution strategy."
                if not enabled
                else "Per-device reserves, unequal VRAM and host staging are accounted for."
            )
            if enabled and not feasible:
                reason = "Insufficient aggregate VRAM or host RAM after reserves."
            rows.append(
                ParallelPlacementCandidate(
                    candidate_id=f"{strategy.value}-{'-'.join(ids)}",
                    strategy=strategy,
                    runtime_id=runtime_id,
                    device_ids=ids,
                    layer_split=split,
                    tensor_split=tensor,
                    status=(
                        PlacementStatus.PENDING_VALIDATION if feasible else PlacementStatus.REJECTED
                    ),
                    memory_by_device=tuple(zip(ids, capacities, strict=True)),
                    host_ram_bytes=model_bytes,
                    communication_confidence=comm,
                    explanation=(reason, "Requires observed effective split after runtime load."),
                )
            )
        return rows

    @staticmethod
    def _weights(capacities: tuple[int, ...]) -> tuple[float, ...]:
        total = sum(capacities)
        return tuple(round(value / total, 6) for value in capacities) if total else ()

    def _weighted_layers(self, blocks: int, capacities: tuple[int, ...]) -> tuple[int, ...]:
        weights = self._weights(capacities)
        if not weights:
            return ()
        values = [int(blocks * weight) for weight in weights]
        for index in range(blocks - sum(values)):
            values[index % len(values)] += 1
        return tuple(values)

    @staticmethod
    def _communication(profile: HardwareProfile, device_ids: tuple[str, ...]) -> EvidenceQuality:
        links = [
            link
            for link in profile.interconnects
            if link.source_device_id in device_ids and link.target_device_id in device_ids
        ]
        if links and all(link.measured_bandwidth_bytes_per_second is not None for link in links):
            return EvidenceQuality.MEASURED
        if links and all(link.theoretical_bandwidth_bytes_per_second is not None for link in links):
            return EvidenceQuality.ESTIMATED
        return EvidenceQuality.UNKNOWN
