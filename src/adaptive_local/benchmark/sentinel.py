from __future__ import annotations

import multiprocessing
import os
import tempfile
import time
from pathlib import Path

from adaptive_local.benchmark.schemas import DesktopMetrics


def _cpu_worker(interval: float, duration: float, output) -> None:
    started = time.monotonic()
    deadline = started
    rows = []
    missed = 0
    while time.monotonic() - started < duration:
        deadline += interval
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        actual = time.monotonic()
        delay = max(0.0, actual - deadline)
        task_started = time.perf_counter()
        sum(index * index for index in range(500))
        rows.append((delay, time.perf_counter() - task_started))
        if delay > interval:
            missed += 1
    output.put((rows, missed))


def run_cpu_sentinel(duration_seconds: float, interval_seconds: float = 0.05) -> DesktopMetrics:
    if not 0.1 <= duration_seconds <= 300:
        raise ValueError("sentinel duration must be between 0.1 and 300 seconds")
    context = multiprocessing.get_context("spawn")
    output = context.Queue()
    process = context.Process(target=_cpu_worker, args=(interval_seconds, duration_seconds, output))
    process.start()
    process.join(duration_seconds + 5)
    if process.is_alive():
        process.terminate()
        process.join(2)
        raise TimeoutError("desktop CPU sentinel did not stop")
    rows, missed = output.get(timeout=2)
    return DesktopMetrics(
        cpu_scheduling_delays_seconds=tuple(row[0] for row in rows),
        cpu_task_latencies_seconds=tuple(row[1] for row in rows),
        missed_intervals=missed,
    )


def run_io_sentinel(operations: int = 8, size_bytes: int = 4096) -> DesktopMetrics:
    if not 1 <= operations <= 100 or not 1 <= size_bytes <= 1024 * 1024:
        raise ValueError("unsafe I/O sentinel budget")
    reads, writes = [], []
    payload = b"A" * size_bytes
    with tempfile.TemporaryDirectory(prefix="adaptive-sentinel-") as directory:
        path = Path(directory) / "probe.bin"
        for _ in range(operations):
            started = time.perf_counter()
            path.write_bytes(payload)
            writes.append(time.perf_counter() - started)
            started = time.perf_counter()
            path.read_bytes()
            reads.append(time.perf_counter() - started)
    return DesktopMetrics(
        io_read_latencies_seconds=tuple(reads), io_write_latencies_seconds=tuple(writes)
    )


def run_application_scenario() -> float:
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="adaptive-app-scenario-") as directory:
        path = Path(directory) / "records.txt"
        path.write_text("\n".join(f"record-{index:04d}" for index in range(1000)))
        sorted(path.read_text().splitlines(), reverse=True)
        os.stat(path)
    return time.perf_counter() - started
