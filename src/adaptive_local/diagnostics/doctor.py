from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from adaptive_local.config import AdaptiveConfig
from adaptive_local.hardware import inspect_hardware
from adaptive_local.models import ModelRegistry
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str
    detail: str


def run_doctor(config: AdaptiveConfig, workspace: Path = Path(".")) -> tuple[CheckResult, ...]:
    results = []
    runtime = LlamaCppAdapter(config.runtime_path)
    metadata = runtime.metadata()
    results.append(
        CheckResult(
            "runtime",
            "PASS" if runtime.available() else "FAIL",
            metadata.version or f"unavailable: {config.runtime_path}",
        )
    )
    try:
        registry = ModelRegistry.load(config.registry_path)
        statuses = registry.inspect()
        available = sum(item.available for item in statuses)
        results.append(
            CheckResult(
                "models",
                "PASS" if available else "WARN",
                f"{available}/{len(statuses)} registered model files available",
            )
        )
    except (OSError, ValueError) as error:
        results.append(CheckResult("models", "FAIL", str(error)))
    hardware = inspect_hardware(workspace, config.runtime_path)
    results.append(
        CheckResult(
            "memory",
            "PASS" if hardware.available_ram_bytes >= 512 * 1024**2 else "WARN",
            f"{hardware.available_ram_bytes / 1024**3:.2f} GiB currently available",
        )
    )
    results.append(
        CheckResult(
            "hardware fingerprint",
            "PASS",
            hardware.fingerprint.digest,
        )
    )
    for capability in hardware.capabilities:
        status = "PASS" if capability.availability_status == "verified" else "WARN"
        detail = capability.availability_status.value
        if capability.failure_reason:
            detail += f": {capability.failure_reason}"
        results.append(CheckResult(f"backend {capability.capability_id}", status, detail))
    if hardware.collection_errors:
        results.append(
            CheckResult(
                "hardware collectors",
                "WARN",
                "; ".join(hardware.collection_errors),
            )
        )
    results.append(
        CheckResult(
            "network",
            "PASS",
            "no public server; llama.cpp transport is created on 127.0.0.1 only",
        )
    )
    return tuple(results)
