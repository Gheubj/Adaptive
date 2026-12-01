from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from adaptive_local.hardware.schemas import (
    AvailabilityStatus,
    CapabilityRecord,
    CPUInfo,
    HardwareFingerprint,
    HardwareProfile,
    MemoryInfo,
    ProbeStatus,
    ResourceSnapshot,
    SystemInfo,
)


def minimal_profile(digest: str = "0" * 64) -> HardwareProfile:
    now = datetime.now(UTC)
    memory = MemoryInfo(
        total_bytes=1024,
        available_bytes=512,
        used_bytes=512,
        swap_total_bytes=0,
        swap_used_bytes=0,
    )
    return HardwareProfile(
        collected_at=now,
        cpu=CPUInfo(architecture="x86_64", logical_threads=1),
        memory=memory,
        system=SystemInfo(
            operating_system="Linux",
            kernel_version="fixture",
            architecture="x86_64",
            python_version="3.12",
        ),
        capabilities=(
            CapabilityRecord(
                capability_id="cpu",
                hardware_present=True,
                software_present=True,
                probe_status=ProbeStatus.PASSED,
                availability_status=AvailabilityStatus.VERIFIED,
                measured_at=now,
            ),
        ),
        fingerprint=HardwareFingerprint(digest=digest),
        snapshot=ResourceSnapshot(
            measured_at=now,
            available_ram_bytes=512,
            used_ram_bytes=512,
            swap_used_bytes=0,
        ),
    )


def test_schema_json_round_trip_and_unknown_values():
    profile = minimal_profile()
    restored = HardwareProfile.model_validate_json(profile.model_dump_json())
    assert restored == profile
    assert restored.cpu.model is None
    assert restored.memory.memory_type is None


def test_schema_rejects_invalid_units_and_digest():
    with pytest.raises(ValidationError):
        MemoryInfo(
            total_bytes=-1,
            available_bytes=0,
            used_bytes=0,
            swap_total_bytes=0,
            swap_used_bytes=0,
        )
    with pytest.raises(ValidationError):
        HardwareFingerprint(digest="not-a-hash")
