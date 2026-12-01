from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

import psutil

from adaptive_local.hardware.benchmarks import run_memory_benchmarks, skipped_accelerator_benchmarks
from adaptive_local.hardware.cache import cache_key, read_cache, write_cache
from adaptive_local.hardware.capabilities import probe_capabilities
from adaptive_local.hardware.collectors import (
    collect_cpu,
    collect_gpus,
    collect_memory,
    collect_storage,
    collect_system,
    collect_topology,
)
from adaptive_local.hardware.schemas import (
    SCHEMA_VERSION,
    CPUInfo,
    HardwareFingerprint,
    HardwareProfile,
    MemoryInfo,
    ResourceSnapshot,
    SystemInfo,
)

DEFAULT_CACHE_PATH = Path(".adaptive/cache/hardware_profile.json")
T = TypeVar("T")


def _fallback_cpu() -> CPUInfo:
    import platform

    logical = psutil.cpu_count(logical=True)
    return CPUInfo(
        model=platform.processor() or None,
        architecture=platform.machine(),
        physical_cores=psutil.cpu_count(logical=False),
        logical_threads=logical,
        available_cpu_ids=tuple(range(logical or 0)),
    )


def _fallback_memory() -> MemoryInfo:
    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()
    return MemoryInfo(
        total_bytes=memory.total,
        available_bytes=memory.available,
        used_bytes=memory.used,
        swap_total_bytes=swap.total,
        swap_used_bytes=swap.used,
        shared_bytes=getattr(memory, "shared", None),
    )


def _fallback_system() -> SystemInfo:
    import platform
    import sys

    return SystemInfo(
        operating_system=platform.system(),
        os_version=platform.version(),
        kernel_version=platform.release(),
        architecture=platform.machine(),
        python_version=sys.version.split()[0],
    )


def _safe_collect(name: str, function, fallback: T, errors: list[str]) -> T:
    try:
        return function()
    except Exception as error:  # collectors must degrade independently
        errors.append(f"{name}: {type(error).__name__}: {error}")
        return fallback


def _snapshot(memory: MemoryInfo, gpus) -> ResourceSnapshot:
    current_memory = psutil.virtual_memory()
    current_swap = psutil.swap_memory()
    frequency = psutil.cpu_freq()
    battery = psutil.sensors_battery()
    temperatures = psutil.sensors_temperatures()
    cpu_temperature = None
    for group in ("k10temp", "coretemp", "cpu_thermal", "acpitz"):
        readings = [item.current for item in temperatures.get(group, ()) if item.current > 0]
        if readings:
            cpu_temperature = max(readings)
            break
    return ResourceSnapshot(
        measured_at=datetime.now(UTC),
        available_ram_bytes=current_memory.available,
        used_ram_bytes=current_memory.used,
        swap_used_bytes=current_swap.used,
        cpu_utilization_percent=psutil.cpu_percent(interval=None),
        cpu_current_frequency_hz=int(frequency.current * 1_000_000) if frequency else None,
        cpu_temperature_celsius=cpu_temperature,
        thermal_throttling=None,
        gpu_metrics=gpus,
        ac_power=battery.power_plugged if battery else None,
        battery_percent=battery.percent if battery else None,
        evidence=memory.evidence,
    )


def _fingerprint_payload(cpu, memory, gpus, topology, drivers, system) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "cpu": {
            "vendor": cpu.vendor,
            "model": cpu.model,
            "architecture": cpu.architecture,
            "physical_cores": cpu.physical_cores,
            "logical_threads": cpu.logical_threads,
            "available_cpu_ids": cpu.available_cpu_ids,
            "affinity_cpu_ids": cpu.affinity_cpu_ids,
            "hardware_flags": cpu.hardware_flags,
            "process_flags": cpu.process_flags,
            "caches": [
                (cache.level, cache.kind, cache.size_bytes, cache.shared_cpu_count)
                for cache in cpu.caches
            ],
        },
        "memory": {
            "total_bytes": memory.total_bytes,
            "cgroup_limit_bytes": memory.cgroup_limit_bytes,
            "numa_nodes": [(node.node_id, node.total_bytes) for node in memory.numa_nodes],
        },
        "gpus": [
            {
                "device_id": gpu.device_id,
                "vendor": gpu.vendor,
                "name": gpu.name,
                "kind": gpu.kind,
                "dedicated_vram_bytes": gpu.dedicated_vram_bytes,
                "unified_memory": gpu.unified_memory,
                "pci_address": gpu.pci_address,
                "driver_name": gpu.driver_name,
                "driver_version": gpu.driver_version,
            }
            for gpu in gpus
        ],
        "topology": [row.model_dump(mode="json", exclude={"evidence"}) for row in topology],
        "drivers": [row.model_dump(mode="json", exclude={"evidence"}) for row in drivers],
        "runtime_versions": {"llama_cpp": system.llama_cpp_version},
    }


def build_fingerprint(cpu, memory, gpus, topology, drivers, system) -> HardwareFingerprint:
    encoded = json.dumps(
        _fingerprint_payload(cpu, memory, gpus, topology, drivers, system),
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return HardwareFingerprint(digest=hashlib.sha256(encoded).hexdigest())


def inspect_hardware(
    workspace: Path = Path("."),
    runtime_path: Path | None = None,
    *,
    refresh: bool = False,
    cache_path: Path | None = DEFAULT_CACHE_PATH,
) -> HardwareProfile:
    runtime = runtime_path or Path("vendor/llama.cpp/build/bin/llama-server")
    errors: list[str] = []
    cpu = _safe_collect("cpu", collect_cpu, _fallback_cpu(), errors)
    memory = _safe_collect("memory", collect_memory, _fallback_memory(), errors)
    gpus = _safe_collect("gpu", collect_gpus, (), errors)
    topology = _safe_collect("topology", lambda: collect_topology(gpus), (), errors)
    storage = _safe_collect(
        "storage", lambda: collect_storage(workspace, workspace / "data/models"), (), errors
    )
    system, drivers = _safe_collect(
        "system", lambda: collect_system(runtime), (_fallback_system(), ()), errors
    )
    capabilities = _safe_collect(
        "capabilities", lambda: probe_capabilities(gpus, system), (), errors
    )
    fingerprint = build_fingerprint(cpu, memory, gpus, topology, drivers, system)
    snapshot = _snapshot(memory, gpus)
    profile = HardwareProfile(
        collected_at=datetime.now(UTC),
        cpu=cpu,
        memory=memory,
        gpus=gpus,
        storage=storage,
        system=system,
        drivers=drivers,
        topology=topology,
        capabilities=capabilities,
        fingerprint=fingerprint,
        snapshot=snapshot,
        collection_errors=tuple(errors),
    )
    expected_key = cache_key(profile)
    if not refresh and cache_path is not None:
        cached = read_cache(cache_path, expected_key)
        if cached is not None:
            return cached.model_copy(
                update={
                    "collected_at": profile.collected_at,
                    "snapshot": snapshot,
                    "collection_errors": tuple(errors),
                }
            )
    if cache_path is not None:
        try:
            write_cache(cache_path, profile)
        except OSError as error:
            profile = profile.model_copy(
                update={"collection_errors": (*profile.collection_errors, f"cache: {error}")}
            )
    return profile


def benchmark_hardware(
    workspace: Path = Path("."),
    runtime_path: Path | None = None,
    *,
    refresh: bool = False,
    cache_path: Path | None = DEFAULT_CACHE_PATH,
    repetitions: int = 5,
) -> HardwareProfile:
    profile = inspect_hardware(workspace, runtime_path, refresh=refresh, cache_path=cache_path)
    if profile.benchmark_results and not refresh:
        return profile
    memory_results = run_memory_benchmarks(profile.snapshot, repetitions=repetitions)
    accelerator_results = skipped_accelerator_benchmarks(
        profile.snapshot, "no GPU compute backend passed a real compute probe"
    )
    result = profile.model_copy(
        update={"benchmark_results": (*memory_results, *accelerator_results)}
    )
    if cache_path is not None:
        try:
            write_cache(cache_path, result)
        except OSError:
            pass
    return result
