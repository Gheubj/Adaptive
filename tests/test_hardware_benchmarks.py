from datetime import UTC, datetime

from adaptive_local.hardware.benchmarks import run_memory_benchmarks, safe_buffer_size
from adaptive_local.hardware.schemas import ResourceSnapshot


def snapshot(available: int) -> ResourceSnapshot:
    return ResourceSnapshot(
        measured_at=datetime.now(UTC),
        available_ram_bytes=available,
        used_ram_bytes=0,
        swap_used_bytes=0,
    )


def test_benchmark_resource_limit_and_skip():
    assert safe_buffer_size(31 * 1024**2) == 0
    result = run_memory_benchmarks(snapshot(31 * 1024**2), repetitions=1)
    assert result[0].status == "skipped"


def test_real_short_memory_benchmark_contract():
    results = run_memory_benchmarks(
        snapshot(256 * 1024**2), repetitions=2, warmup=0, maximum_buffer_bytes=8 * 1024**2
    )
    assert {item.benchmark_id for item in results} == {
        "ram_sequential_read",
        "ram_sequential_write",
        "ram_copy",
        "cpu_sha256",
    }
    assert all(len(item.raw_measurements) == 2 for item in results)
    assert all(item.median and item.median > 0 for item in results)
