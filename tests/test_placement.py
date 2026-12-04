from __future__ import annotations

import struct
from datetime import UTC, datetime

from adaptive_local.hardware.schemas import (
    AvailabilityStatus,
    CapabilityRecord,
    CPUInfo,
    GPUInfo,
    HardwareFingerprint,
    HardwareProfile,
    MemoryInfo,
    ProbeStatus,
    ResourceSnapshot,
    SystemInfo,
)
from adaptive_local.placement import PlacementPlanner, PlacementStatus
from adaptive_local.placement.verification import verify_cuda_runtime
from adaptive_local.runtimes.base import GenerationResult, RuntimeMetadata


def _string(value: str) -> bytes:
    raw = value.encode()
    return struct.pack("<Q", len(raw)) + raw


def _gguf(path):
    rows = [
        ("general.architecture", 8, _string("llama")),
        ("llama.block_count", 4, struct.pack("<I", 8)),
        ("llama.embedding_length", 4, struct.pack("<I", 256)),
    ]
    body = b"".join(_string(key) + struct.pack("<I", kind) + value for key, kind, value in rows)
    path.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 1, len(rows)) + body + b"x" * 8192)


def _profile(*, verified: bool, shared: bool = False, ram: int = 16 << 30) -> HardwareProfile:
    now = datetime.now(UTC)
    gpu = GPUInfo(
        device_id="gpu0",
        kind="integrated" if shared else "discrete",
        unified_memory=shared,
        dedicated_vram_bytes=None if shared else 8 << 30,
        available_vram_bytes=None if shared else 8 << 30,
    )
    status = AvailabilityStatus.VERIFIED if verified else AvailabilityStatus.UNVERIFIED
    return HardwareProfile(
        collected_at=now,
        cpu=CPUInfo(architecture="x86_64", logical_threads=8),
        memory=MemoryInfo(
            total_bytes=ram,
            available_bytes=ram,
            used_bytes=0,
            swap_total_bytes=0,
            swap_used_bytes=0,
        ),
        gpus=(gpu,),
        system=SystemInfo(
            operating_system="Linux",
            kernel_version="test",
            architecture="x86_64",
            python_version="3.12",
        ),
        capabilities=(
            CapabilityRecord(
                capability_id="cuda",
                device_id="gpu0",
                hardware_present=True,
                software_present=True,
                probe_status=ProbeStatus.PASSED,
                availability_status=status,
                measured_at=now,
            ),
        ),
        fingerprint=HardwareFingerprint(digest="1" * 64),
        snapshot=ResourceSnapshot(
            measured_at=now,
            available_ram_bytes=ram,
            used_ram_bytes=0,
            swap_used_bytes=0,
        ),
    )


def test_planner_rejects_gpu_without_verified_backend(tmp_path):
    model = tmp_path / "tiny.gguf"
    _gguf(model)
    plan = PlacementPlanner().plan(model, _profile(verified=False), context_size=512)
    assert plan.candidates[0].status == PlacementStatus.PENDING_VALIDATION
    assert plan.candidates[1].status == PlacementStatus.REJECTED
    assert "not runtime-verified" in plan.candidates[1].explanation[0]


def test_shared_memory_is_charged_to_ram_not_independent_vram(tmp_path):
    model = tmp_path / "tiny.gguf"
    _gguf(model)
    plan = PlacementPlanner().plan(model, _profile(verified=True, shared=True), context_size=512)
    shared = next(item for item in plan.candidates if item.candidate_id != "cpu-only")
    assert shared.memory.dedicated_vram_bytes == 0
    assert shared.memory.ram_bytes is not None
    assert "charged only to system RAM" in shared.explanation[0]


def test_cpu_rejection_happens_before_loading(tmp_path):
    model = tmp_path / "tiny.gguf"
    _gguf(model)
    plan = PlacementPlanner().plan(model, _profile(verified=False, ram=128 << 20), context_size=512)
    assert plan.candidates[0].status == PlacementStatus.REJECTED


def test_dedicated_gpu_requires_host_ram_and_vram(tmp_path):
    model = tmp_path / "tiny.gguf"
    _gguf(model)
    profile = _profile(verified=True, ram=128 << 20)
    plan = PlacementPlanner().plan(model, profile, context_size=512)
    gpu = next(item for item in plan.candidates if item.candidate_id != "cpu-only")
    assert gpu.status == PlacementStatus.REJECTED
    assert "RAM/VRAM" in gpu.explanation[-1]


def test_model_fingerprint_is_the_actual_artifact_sha256(tmp_path):
    model = tmp_path / "tiny.gguf"
    _gguf(model)
    plan = PlacementPlanner().plan(model, _profile(verified=False), context_size=512)
    import hashlib

    assert plan.model_fingerprint == hashlib.sha256(model.read_bytes()).hexdigest()


def test_theoretical_topology_bandwidth_is_not_claimed_measured(tmp_path):
    model = tmp_path / "tiny.gguf"
    _gguf(model)
    profile = _profile(verified=True).model_copy(
        update={
            "topology": (),
        }
    )
    plan = PlacementPlanner().plan(model, profile, context_size=512)
    candidate = next(item for item in plan.candidates if item.candidate_id != "cpu-only")
    assert candidate.transfer is not None
    assert candidate.transfer.bandwidth_source == "unknown"


def test_cuda_verification_requires_observed_runtime_offload(tmp_path):
    model = tmp_path / "tiny.gguf"
    _gguf(model)
    executable = tmp_path / "runtime"
    executable.write_text("runtime")

    class Probe:
        def load(self, _model):
            return None

        def unload(self):
            return None

        def generate(self, _request):
            return GenerationResult(
                text="ok",
                prompt_tokens=1,
                generated_tokens=1,
                elapsed_seconds=0.1,
                tokens_per_second=10,
            )

        def metadata(self):
            return RuntimeMetadata(
                runtime_id="llama.cpp",
                version="test",
                executable=str(executable),
                capabilities=(),
                loaded_model=None,
                effective_configuration={"observed_gpu_layers": 4},
            )

    evidence = verify_cuda_runtime(
        Probe(),
        type("Model", (), {"path": model})(),
        _profile(verified=False),
        device_id="gpu0",
        gpu_layers=4,
    )
    assert evidence.successful_inference
    assert evidence.observed_gpu_layers == 4
