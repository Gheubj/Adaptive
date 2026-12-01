from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import psutil

from adaptive_local.benchmark.schemas import ResourceSample


def _psi(path: Path) -> float | None:
    try:
        first = path.read_text().splitlines()[0]
        for item in first.split():
            if item.startswith("avg10="):
                return float(item.split("=", 1)[1])
    except (OSError, ValueError, IndexError):
        return None
    return None


def _pss(pid: int) -> int | None:
    try:
        for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
            if line.startswith("Pss:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


class ResourceSampler:
    def __init__(
        self,
        run_id: str,
        pid: int | None,
        interval_seconds: float = 0.1,
        maximum_samples: int = 10000,
    ):
        if not 0.02 <= interval_seconds <= 10:
            raise ValueError("sampling interval must be between 0.02 and 10 seconds")
        self.run_id = run_id
        self.pid = pid
        self.interval_seconds = interval_seconds
        self.maximum_samples = maximum_samples
        self.samples: list[ResourceSample] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._started = 0.0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            raise RuntimeError("sampler already running")
        self._started = time.monotonic()
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop, name=f"adaptive-sampler-{self.run_id}", daemon=True
        )
        self._thread.start()

    def _loop(self) -> None:
        process = psutil.Process(self.pid) if self.pid else None
        if process:
            process.cpu_percent(None)
        while not self._stop.is_set() and len(self.samples) < self.maximum_samples:
            memory = psutil.virtual_memory()
            swap = psutil.swap_memory()
            rss = tree_rss = None
            cpu_process = None
            if process:
                try:
                    rss = process.memory_info().rss
                    children = process.children(recursive=True)
                    tree_rss = rss + sum(
                        child.memory_info().rss for child in children if child.is_running()
                    )
                    cpu_process = process.cpu_percent(None)
                except psutil.Error:
                    pass
            frequency = psutil.cpu_freq()
            battery = psutil.sensors_battery()
            temperatures = psutil.sensors_temperatures()
            cpu_temp = None
            for group in ("k10temp", "coretemp", "cpu_thermal", "acpitz"):
                readings = [
                    item.current for item in temperatures.get(group, ()) if item.current > 0
                ]
                if readings:
                    cpu_temp = max(readings)
                    break
            self.samples.append(
                ResourceSample(
                    run_id=self.run_id,
                    monotonic_seconds=time.monotonic() - self._started,
                    process_rss_bytes=rss,
                    process_tree_rss_bytes=tree_rss,
                    process_pss_bytes=_pss(self.pid) if self.pid else None,
                    system_available_ram_bytes=memory.available,
                    swap_used_bytes=swap.used,
                    cpu_percent_system=psutil.cpu_percent(None),
                    cpu_percent_process=cpu_process,
                    cpu_frequency_hz=int(frequency.current * 1_000_000) if frequency else None,
                    cpu_temperature_celsius=cpu_temp,
                    psi_cpu_some_avg10=_psi(Path("/proc/pressure/cpu")),
                    psi_memory_some_avg10=_psi(Path("/proc/pressure/memory")),
                    psi_io_some_avg10=_psi(Path("/proc/pressure/io")),
                    system_load_1m=os.getloadavg()[0] if hasattr(os, "getloadavg") else None,
                    power_source="ac"
                    if battery and battery.power_plugged
                    else "battery"
                    if battery
                    else "unknown",
                )
            )
            self._stop.wait(self.interval_seconds)

    def stop(self) -> tuple[ResourceSample, ...]:
        self._stop.set()
        if self._thread:
            self._thread.join(max(1.0, self.interval_seconds * 3))
        return tuple(self.samples)

    def __enter__(self) -> ResourceSampler:
        self.start()
        return self

    def __exit__(self, *_args: object) -> None:
        self.stop()
