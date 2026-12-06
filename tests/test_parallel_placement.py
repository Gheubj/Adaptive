from __future__ import annotations

import struct
from datetime import UTC, datetime

from adaptive_local.benchmark.multi_gpu import MultiGpuProtocol
from adaptive_local.hardware.schemas import (
    CPUInfo,
    GPUInfo,
    HardwareFingerprint,
    HardwareProfile,
    InterDeviceLink,
    MemoryInfo,
    ResourceSnapshot,
    SystemInfo,
)
from adaptive_local.placement import (
    ParallelPlacementPlanner,
    ParallelStrategy,
    PlacementStatus,
    explain_parallel_placement,
)


def _string(value: str) -> bytes:
    raw = value.encode()
    return struct.pack("<Q", len(raw)) + raw


def _model(path):
    rows = [
        ("general.architecture", 8, _string("llama")),
        ("llama.block_count", 4, struct.pack("<I", 13)),
        ("llama.embedding_length", 4, struct.pack("<I", 256)),
    ]
    body = b"".join(_string(k) + struct.pack("<I", kind) + value for k, kind, value in rows)
    path.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 1, len(rows)) + body + b"x" * 8192)


def _profile(*, link_measured: bool = False, low_vram: bool = False) -> HardwareProfile:
    now = datetime.now(UTC)
    vram = 256 << 20 if low_vram else 8 << 30
    return HardwareProfile(
        collected_at=now,
        cpu=CPUInfo(architecture="x86_64", logical_threads=16),
        memory=MemoryInfo(
            total_bytes=32 << 30,
            available_bytes=32 << 30,
            used_bytes=0,
            swap_total_bytes=0,
            swap_used_bytes=0,
        ),
        gpus=(
            GPUInfo(
                device_id="gpu0",
                kind="discrete",
                available_vram_bytes=vram,
                dedicated_vram_bytes=vram,
                compute_capability="8.9",
            ),
            GPUInfo(
                device_id="gpu1",
                kind="discrete",
                available_vram_bytes=vram // 2,
                dedicated_vram_bytes=vram // 2,
                compute_capability="8.6",
            ),
        ),
        system=SystemInfo(
            operating_system="Linux",
            kernel_version="test",
            architecture="x86_64",
            python_version="3.12",
        ),
        interconnects=(
            InterDeviceLink(
                source_device_id="gpu0",
                target_device_id="gpu1",
                theoretical_bandwidth_bytes_per_second=16e9,
                measured_bandwidth_bytes_per_second=12e9 if link_measured else None,
            ),
        ),
        fingerprint=HardwareFingerprint(digest="9" * 64),
        snapshot=ResourceSnapshot(
            measured_at=now,
            available_ram_bytes=32 << 30,
            used_ram_bytes=0,
            swap_used_bytes=0,
        ),
    )


def test_heterogeneous_layer_split_is_weighted_and_requires_runtime_advertisement(tmp_path):
    model = tmp_path / "tiny.gguf"
    _model(model)
    plan = ParallelPlacementPlanner().plan(
        model,
        _profile(link_measured=True),
        context_size=512,
        runtime_id="llama.cpp",
        supported_strategies=frozenset({ParallelStrategy.LAYER_SPLIT}),
    )
    layer = next(row for row in plan.candidates if row.strategy is ParallelStrategy.LAYER_SPLIT)
    tensor = next(
        row for row in plan.candidates if row.strategy is ParallelStrategy.TENSOR_PARALLEL
    )
    assert layer.status is PlacementStatus.PENDING_VALIDATION
    assert sum(layer.layer_split) == 13
    assert layer.layer_split[0] > layer.layer_split[1]
    assert layer.communication_confidence.value == "measured"
    assert tensor.status is PlacementStatus.REJECTED
    assert "does not advertise" in tensor.explanation[0]


def test_parallel_plan_rejects_memory_and_explanation_never_claims_validation(tmp_path):
    model = tmp_path / "tiny.gguf"
    _model(model)
    plan = ParallelPlacementPlanner().plan(
        model,
        _profile(low_vram=True),
        context_size=512,
        runtime_id="llama.cpp",
        supported_strategies=frozenset({ParallelStrategy.LAYER_SPLIT}),
    )
    layer = next(row for row in plan.candidates if row.strategy is ParallelStrategy.LAYER_SPLIT)
    assert layer.status is PlacementStatus.REJECTED
    rendered = explain_parallel_placement(layer)
    assert rendered["eligible_to_load"] is False
    assert rendered["requires_runtime_readback"] is True


def test_protocol_has_paired_ab_ba_blocks_for_all_required_workloads():
    protocol = MultiGpuProtocol()
    orders = protocol.randomized_orders(seed=3)
    assert len(orders) == 8
    assert all(set(order) == {"manual", "adaptive"} for order in orders)
    assert {item.value for item in protocol.workloads} == {
        "batch_one",
        "concurrent_requests",
        "long_context",
        "external_gpu_load",
    }
