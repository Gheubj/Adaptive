"""Frozen software protocol for Phase 9 real multi-GPU experiments.

It describes experiments but does not fabricate measurements when no multi-GPU
host is available.  Runners must persist raw records separately.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MultiGpuWorkload(StrEnum):
    BATCH_ONE = "batch_one"
    CONCURRENT_REQUESTS = "concurrent_requests"
    LONG_CONTEXT = "long_context"
    EXTERNAL_GPU_LOAD = "external_gpu_load"


class MultiGpuProtocol(_Strict):
    protocol_id: str = "phase9-multi-gpu-v1"
    randomized_pairs: int = Field(default=8, ge=8)
    confirmation_pairs: int = Field(default=2, ge=1)
    workloads: tuple[MultiGpuWorkload, ...] = (
        MultiGpuWorkload.BATCH_ONE,
        MultiGpuWorkload.CONCURRENT_REQUESTS,
        MultiGpuWorkload.LONG_CONTEXT,
        MultiGpuWorkload.EXTERNAL_GPU_LOAD,
    )
    metrics: tuple[str, ...] = (
        "prefill_throughput_tokens_per_second",
        "decode_throughput_tokens_per_second",
        "ttft_seconds",
        "tpot_seconds",
        "end_to_end_latency_seconds",
        "per_device_peak_vram_bytes",
        "communication_latency_seconds",
        "quality",
        "reliability",
    )

    def randomized_orders(self, seed: int) -> tuple[tuple[str, str], ...]:
        """Deterministic AB/BA orders; every pair contains both strategies."""
        # No random module state is leaked into benchmark execution.
        return tuple(
            ("adaptive", "manual") if (seed + index) % 2 == 0 else ("manual", "adaptive")
            for index in range(self.randomized_pairs)
        )
