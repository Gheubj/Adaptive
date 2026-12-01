from __future__ import annotations

import importlib.util
import platform
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime

from adaptive_local.hardware.schemas import (
    AvailabilityStatus,
    CapabilityRecord,
    EvidenceKind,
    GPUInfo,
    MeasurementEvidence,
    ProbeStatus,
    SystemInfo,
)

ProbeRunner = Callable[[list[str], float], subprocess.CompletedProcess[str]]


def _run(arguments: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(arguments, capture_output=True, text=True, timeout=timeout, check=False)


def _cpu_probe(runner: ProbeRunner, measured_at: datetime) -> CapabilityRecord:
    code = (
        "import hashlib,struct; "
        "v=hashlib.sha256(struct.pack('<4I',1,2,3,4)).hexdigest(); "
        "expected='cf97adeedb59e05bfd73a2b4c2a8885708c4f4f70c84c64b27120e72ab733b72'; "
        "raise SystemExit(0 if v==expected else 1)"
    )
    try:
        result = runner([sys.executable, "-I", "-c", code], 5.0)
    except subprocess.TimeoutExpired:
        return CapabilityRecord(
            capability_id="cpu",
            hardware_present=True,
            software_present=True,
            probe_status=ProbeStatus.TIMED_OUT,
            availability_status=AvailabilityStatus.UNAVAILABLE,
            failure_reason="bounded CPU compute probe timed out",
            measured_at=measured_at,
        )
    except OSError as error:
        return CapabilityRecord(
            capability_id="cpu",
            hardware_present=True,
            software_present=True,
            probe_status=ProbeStatus.FAILED,
            availability_status=AvailabilityStatus.UNAVAILABLE,
            failure_reason=str(error),
            measured_at=measured_at,
        )
    passed = result.returncode == 0
    return CapabilityRecord(
        capability_id="cpu",
        device_id="cpu:0",
        hardware_present=True,
        software_present=True,
        probe_status=ProbeStatus.PASSED if passed else ProbeStatus.FAILED,
        availability_status=AvailabilityStatus.VERIFIED
        if passed
        else AvailabilityStatus.UNAVAILABLE,
        evidence=(
            MeasurementEvidence(
                kind=EvidenceKind.RUNTIME_PROBE,
                source="isolated Python CPU SHA-256 known-answer test",
            ),
        ),
        failure_reason=None if passed else f"known-answer process exited {result.returncode}",
        measured_at=measured_at,
    )


def probe_capabilities(
    gpus: tuple[GPUInfo, ...],
    system: SystemInfo,
    *,
    runner: ProbeRunner = _run,
) -> tuple[CapabilityRecord, ...]:
    measured_at = datetime.now(UTC)
    records = [_cpu_probe(runner, measured_at)]
    vendors = {gpu.vendor for gpu in gpus}
    definitions = (
        ("cuda", "NVIDIA" in vendors, shutil.which("nvidia-smi") is not None, "nvidia-smi"),
        ("rocm", "AMD" in vendors, shutil.which("rocminfo") is not None, "rocminfo"),
        ("vulkan", bool(gpus), shutil.which("vulkaninfo") is not None, "vulkaninfo"),
        ("sycl", bool(gpus), shutil.which("sycl-ls") is not None, "sycl-ls"),
        (
            "openvino",
            True,
            importlib.util.find_spec("openvino") is not None,
            "Python openvino package",
        ),
    )
    for capability_id, hardware_present, software_present, source in definitions:
        if not hardware_present:
            status = AvailabilityStatus.UNAVAILABLE
            reason = "compatible hardware was not detected"
        elif not software_present:
            status = AvailabilityStatus.UNAVAILABLE
            reason = f"optional probe component unavailable: {source}"
        else:
            status = AvailabilityStatus.UNVERIFIED
            reason = (
                f"{source} was detected, but no safe compute-context probe is available "
                "without an optional backend binding"
            )
        records.append(
            CapabilityRecord(
                capability_id=capability_id,
                hardware_present=hardware_present,
                software_present=software_present,
                probe_status=ProbeStatus.NOT_ATTEMPTED,
                availability_status=status,
                evidence=(MeasurementEvidence(kind=EvidenceKind.SYSTEM_API, source=source),),
                failure_reason=reason,
                measured_at=measured_at,
            )
        )
    metal_applicable = platform.system() == "Darwin" and platform.machine() == "arm64"
    records.append(
        CapabilityRecord(
            capability_id="metal",
            hardware_present=metal_applicable if metal_applicable else False,
            software_present=None if metal_applicable else False,
            probe_status=(
                ProbeStatus.NOT_ATTEMPTED if metal_applicable else ProbeStatus.NOT_APPLICABLE
            ),
            availability_status=(
                AvailabilityStatus.UNVERIFIED
                if metal_applicable
                else AvailabilityStatus.NOT_APPLICABLE
            ),
            failure_reason=(
                "Metal compute probe is not implemented on this unvalidated platform"
                if metal_applicable
                else "Metal is not applicable to this host"
            ),
            measured_at=measured_at,
        )
    )
    order = {
        name: index
        for index, name in enumerate(("cpu", "cuda", "rocm", "vulkan", "metal", "sycl", "openvino"))
    }
    return tuple(sorted(records, key=lambda record: order[record.capability_id]))
