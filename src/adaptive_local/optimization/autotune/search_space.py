from __future__ import annotations

from datetime import UTC, datetime

from adaptive_local.hardware.schemas import AvailabilityStatus, HardwareProfile
from adaptive_local.optimization.autotune.schemas import (
    CandidateConfiguration,
    ExcludedCandidate,
    SearchSpaceManifest,
)


def _thread_values(profile: HardwareProfile) -> tuple[int, ...]:
    cpu = profile.cpu
    physical = cpu.physical_cores or 1
    logical = cpu.logical_threads or len(cpu.affinity_cpu_ids) or physical
    visible = len(cpu.affinity_cpu_ids) or logical
    values = {1, 2, physical, logical, visible, max(1, physical - 1), max(1, physical * 2 // 3)}
    return tuple(sorted(value for value in values if 1 <= value <= visible))


def generate_search_space(
    profile: HardwareProfile,
    *,
    runtime_sha256: str,
    model_sha256: str,
    model_id: str,
    required_context: int,
    model_context_limit: int | None,
    runtime_context_limit: int | None = None,
) -> SearchSpaceManifest:
    if model_context_limit is not None and required_context > model_context_limit:
        raise ValueError("required context exceeds model context limit")
    if runtime_context_limit is not None and required_context > runtime_context_limit:
        raise ValueError("required context exceeds runtime context limit")

    cpu_verified = any(
        item.capability_id == "cpu" and item.availability_status == AvailabilityStatus.VERIFIED
        for item in profile.capabilities
    )
    if not cpu_verified:
        raise ValueError("CPU backend has not passed the capability probe")
    gpu_verified = any(
        item.capability_id in {"cuda", "rocm", "vulkan", "metal"}
        and item.availability_status == AvailabilityStatus.VERIFIED
        for item in profile.capabilities
    )

    candidates = []
    for threads in _thread_values(profile):
        for batch, microbatch in ((2048, 512), (512, 128)):
            candidates.append(
                CandidateConfiguration(
                    candidate_id=f"cpu-t{threads}-b{batch}-ub{microbatch}-ctx{required_context}",
                    threads=threads,
                    threads_batch=threads,
                    context_size=required_context,
                    batch_size=batch,
                    microbatch_size=microbatch,
                    mmap=True,
                )
            )
    excluded = ()
    if not gpu_verified:
        excluded = (
            ExcludedCandidate(
                candidate={"backend": "gpu", "gpu_layers": "search"},
                reason="no GPU compute backend passed a real probe",
            ),
        )
    unavailable = {
        "gpu_layers": "no verified GPU backend",
        "flash_attention": "no verified GPU backend",
        "kv_cache_type": "quality-sensitive; excluded from Phase 4 CPU search",
        "numa": "single NUMA node provides no meaningful alternative",
        "affinity_cpu_ids": "physical-core sibling mapping is not verified",
    }
    return SearchSpaceManifest(
        created_at=datetime.now(UTC),
        hardware_fingerprint=profile.fingerprint.digest,
        runtime_sha256=runtime_sha256,
        model_sha256=model_sha256,
        model_id=model_id,
        required_context=required_context,
        model_context_limit=model_context_limit,
        runtime_context_limit=runtime_context_limit,
        available_parameters=(
            "threads",
            "threads_batch",
            "batch_size",
            "microbatch_size",
            "mmap",
        ),
        unavailable_parameters=unavailable,
        candidates=tuple(candidates),
        excluded=excluded,
    )
