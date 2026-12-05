from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from pydantic import Field

from adaptive_local.hardware.schemas import HardwareProfile
from adaptive_local.models.registry import LocalModel
from adaptive_local.placement.schemas import StrictPlacementModel
from adaptive_local.runtimes.artifacts import sha256_file
from adaptive_local.runtimes.base import GenerationRequest, RuntimeAdapter


class CudaVerificationEvidence(StrictPlacementModel):
    runtime_binary_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    runtime_id: str
    device_id: str
    driver_identity: str | None = None
    hardware_fingerprint: str
    model_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    requested_gpu_layers: int = Field(gt=0)
    observed_gpu_layers: int = Field(gt=0)
    successful_inference: bool
    measured_at: str
    limitations: tuple[str, ...] = ()


def verify_cuda_runtime(
    adapter: RuntimeAdapter,
    model: LocalModel,
    profile: HardwareProfile,
    *,
    device_id: str,
    gpu_layers: int,
    timeout_seconds: float = 30,
) -> CudaVerificationEvidence:
    """Perform one bounded, local GPU inference; discovery alone cannot pass this probe."""
    if gpu_layers <= 0:
        raise ValueError("CUDA verification requires a positive gpu_layers value")
    device = next((item for item in profile.gpus if item.device_id == device_id), None)
    if device is None:
        raise ValueError(f"requested GPU device is not present: {device_id}")
    adapter.load(model)
    try:
        result = adapter.generate(
            GenerationRequest(
                "Reply with exactly: ok",
                max_tokens=8,
                temperature=0,
                timeout_seconds=timeout_seconds,
            )
        )
        effective = adapter.metadata().effective_configuration or {}
        observed = effective.get("observed_gpu_layers")
        if not isinstance(observed, int) or observed < gpu_layers:
            raise RuntimeError("runtime diagnostics did not confirm requested GPU layer placement")
        if not result.text.strip():
            raise RuntimeError("CUDA verification inference returned no text")
        executable = adapter.metadata().executable
        if not executable:
            raise RuntimeError("runtime executable identity is unavailable")
        return CudaVerificationEvidence(
            runtime_binary_sha256=sha256_file(Path(executable)),
            runtime_id=adapter.metadata().runtime_id,
            device_id=device_id,
            driver_identity=" ".join(
                part for part in (device.driver_name, device.driver_version) if part
            )
            or None,
            hardware_fingerprint=profile.fingerprint.digest,
            model_sha256=sha256_file(model.path),
            requested_gpu_layers=gpu_layers,
            observed_gpu_layers=observed,
            successful_inference=True,
            measured_at=datetime.now(UTC).isoformat(),
            limitations=(
                "Verification is bound to this binary, model, device, and hardware fingerprint.",
            ),
        )
    finally:
        adapter.unload()
