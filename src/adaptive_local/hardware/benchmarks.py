from __future__ import annotations

import ctypes
import hashlib
import os
import statistics
import time
from datetime import UTC, datetime

import psutil

from adaptive_local.hardware.schemas import (
    BenchmarkEnvironment,
    EvidenceKind,
    MeasurementEvidence,
    MicrobenchmarkResult,
    ResourceSnapshot,
)

BENCHMARK_IMPLEMENTATION_VERSION = "ram-native-v1"
MIB = 1024**2
DEFAULT_MAX_BUFFER_BYTES = 64 * MIB
MIN_BUFFER_BYTES = 8 * MIB


def safe_buffer_size(available_bytes: int, maximum_bytes: int = DEFAULT_MAX_BUFFER_BYTES) -> int:
    if available_bytes < 4 * MIN_BUFFER_BYTES:
        return 0
    budget = min(maximum_bytes, available_bytes // 16)
    return max(0, budget - (budget % MIB))


def _environment(snapshot: ResourceSnapshot) -> BenchmarkEnvironment:
    battery = psutil.sensors_battery()
    return BenchmarkEnvironment(
        measured_at=datetime.now(UTC),
        cpu_frequency_hz=snapshot.cpu_current_frequency_hz,
        temperature_celsius=None,
        ac_power=battery.power_plugged if battery else None,
        available_ram_bytes=snapshot.available_ram_bytes,
        process_cpu_count=len(os.sched_getaffinity(0))
        if hasattr(os, "sched_getaffinity")
        else (os.cpu_count() or 1),
        notes=("short, explicit microbenchmark; not an LLM performance score",),
    )


def _summarize(
    benchmark_id: str,
    operation: str,
    size: int,
    raw: list[float],
    repetitions: int,
    warmup: int,
    environment: BenchmarkEnvironment,
) -> MicrobenchmarkResult:
    mean = statistics.fmean(raw)
    variation = statistics.pstdev(raw) / mean if len(raw) > 1 and mean else 0.0
    return MicrobenchmarkResult(
        benchmark_id=benchmark_id,
        implementation_version=BENCHMARK_IMPLEMENTATION_VERSION,
        operation=operation,
        status="measured",
        buffer_size_bytes=size,
        data_type="bytes",
        threads=1,
        repetitions=repetitions,
        warmup_repetitions=warmup,
        raw_measurements=tuple(raw),
        median=statistics.median(raw),
        minimum=min(raw),
        maximum=max(raw),
        coefficient_of_variation=variation,
        unit="bytes_per_second",
        environment=environment,
        evidence=(
            MeasurementEvidence(
                kind=EvidenceKind.MEASURED_BENCHMARK,
                source="time.perf_counter_ns + CPython native buffer/hash operations",
            ),
        ),
    )


def run_memory_benchmarks(
    snapshot: ResourceSnapshot,
    *,
    repetitions: int = 5,
    warmup: int = 1,
    maximum_buffer_bytes: int = DEFAULT_MAX_BUFFER_BYTES,
) -> tuple[MicrobenchmarkResult, ...]:
    if repetitions < 1 or warmup < 0:
        raise ValueError("repetitions must be positive and warmup must be non-negative")
    size = safe_buffer_size(snapshot.available_ram_bytes, maximum_buffer_bytes)
    environment = _environment(snapshot)
    if size == 0:
        return (
            MicrobenchmarkResult(
                benchmark_id="ram",
                implementation_version=BENCHMARK_IMPLEMENTATION_VERSION,
                operation="memory bandwidth suite",
                status="skipped",
                repetitions=0,
                warmup_repetitions=0,
                unit="bytes_per_second",
                environment=environment,
                reason="less than 32 MiB RAM was safely available",
            ),
        )
    source = bytearray(os.urandom(min(size, MIB))) * (size // min(size, MIB))
    target = bytearray(source)
    source_address = ctypes.addressof(ctypes.c_char.from_buffer(source))
    target_address = ctypes.addressof(ctypes.c_char.from_buffer(target))
    libc = ctypes.CDLL(None)
    libc.memcmp.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    libc.memset.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t]
    libc.memmove.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]

    operations = {
        "ram_sequential_read": (
            lambda: libc.memcmp(source_address, target_address, size),
            2,
            "native memcmp of equal buffers (reports total bytes read)",
        ),
        "ram_sequential_write": (
            lambda: libc.memset(target_address, 0xA5, size),
            1,
            "native memset",
        ),
        "ram_copy": (
            lambda: libc.memmove(target_address, source_address, size),
            1,
            "native memmove",
        ),
        "cpu_sha256": (
            lambda: hashlib.sha256(source).digest(),
            1,
            "single-threaded SHA-256 buffer throughput",
        ),
    }
    results = []
    for benchmark_id, (operation, byte_factor, description) in operations.items():
        for _ in range(warmup):
            operation()
        raw = []
        for _ in range(repetitions):
            started = time.perf_counter_ns()
            operation()
            elapsed = (time.perf_counter_ns() - started) / 1_000_000_000
            raw.append((size * byte_factor) / elapsed)
        results.append(
            _summarize(
                benchmark_id,
                operation=description,
                size=size,
                raw=raw,
                repetitions=repetitions,
                warmup=warmup,
                environment=environment,
            )
        )
    return tuple(results)


def skipped_accelerator_benchmarks(
    snapshot: ResourceSnapshot, reason: str
) -> tuple[MicrobenchmarkResult, ...]:
    environment = _environment(snapshot)
    return tuple(
        MicrobenchmarkResult(
            benchmark_id=benchmark_id,
            implementation_version="accelerator-v1",
            operation=operation,
            status="skipped",
            repetitions=0,
            warmup_repetitions=0,
            unit="bytes_per_second",
            environment=environment,
            reason=reason,
        )
        for benchmark_id, operation in (
            ("gpu_memory_copy", "device memory copy"),
            ("host_to_device", "host to device transfer"),
            ("device_to_host", "device to host transfer"),
            ("gpu_to_gpu", "peer device transfer"),
        )
    )
