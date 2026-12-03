from __future__ import annotations

import os
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

import psutil

from adaptive_local.resources.schemas import Metric, MetricStatus, PsiSample, ResourceSnapshot


def _metric(value: float | int | None, source: str, detail: str | None = None) -> Metric:
    status = MetricStatus.MEASURED if value is not None else MetricStatus.UNAVAILABLE
    return Metric(value=value, status=status, source=source, detail=detail)


def _psi(path: Path) -> PsiSample:
    try:
        groups: dict[str, dict[str, str]] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if not parts:
                continue
            groups[parts[0]] = {
                key: value
                for part in parts[1:]
                if "=" in part
                for key, value in [part.split("=", 1)]
            }
        some = groups.get("some", {})
        full = groups.get("full", {})
        if not some and not full:
            raise ValueError("PSI file contained no pressure groups")
        return PsiSample(
            some_avg10=float(some["avg10"]) if "avg10" in some else None,
            full_avg10=float(full["avg10"]) if "avg10" in full else None,
            total_microseconds=int(some["total"]) if "total" in some else None,
            status=MetricStatus.MEASURED,
            source=str(path),
        )
    except (OSError, ValueError):
        return PsiSample(status=MetricStatus.UNAVAILABLE, source=str(path))


def collect_snapshot(
    runtime_pid: int | None = None, *, observed_process: psutil.Process | None = None
) -> ResourceSnapshot:
    process, memory, swap = psutil.Process(), psutil.virtual_memory(), psutil.swap_memory()
    try:
        load = os.getloadavg()[0]
    except OSError:
        load = None
    observed = observed_process or (
        psutil.Process(runtime_pid) if runtime_pid is not None else process
    )
    try:
        rss, process_cpu = observed.memory_info().rss, observed.cpu_percent(interval=None)
    except psutil.Error:
        rss, process_cpu = None, None
    return ResourceSnapshot(
        monotonic_seconds=time.monotonic(),
        cpu_percent=_metric(psutil.cpu_percent(interval=None), "psutil.cpu_percent"),
        available_ram_bytes=_metric(memory.available, "psutil.virtual_memory.available"),
        swap_used_bytes=_metric(swap.used, "psutil.swap_memory.used"),
        load_average_1m=_metric(load, "os.getloadavg"),
        cpu_psi=_psi(Path("/proc/pressure/cpu")),
        memory_psi=_psi(Path("/proc/pressure/memory")),
        io_psi=_psi(Path("/proc/pressure/io")),
        process_rss_bytes=_metric(rss, "psutil.Process.memory_info.rss"),
        process_cpu_percent=_metric(process_cpu, "psutil.Process.cpu_percent"),
    )


class ResourceMonitor:
    """Bounded in-process sampler; it never becomes a global daemon."""

    def __init__(
        self,
        interval_seconds: float = 1.0,
        history_size: int = 120,
        *,
        runtime_pid: int | None = None,
        on_snapshot: Callable[[ResourceSnapshot], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        collector: Callable[..., ResourceSnapshot] = collect_snapshot,
    ):
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        if history_size <= 0:
            raise ValueError("history_size must be positive")
        self.interval_seconds = interval_seconds
        self.runtime_pid = runtime_pid
        self._on_snapshot = on_snapshot
        self._on_error = on_error
        self._collector = collector
        self._history: deque[ResourceSnapshot] = deque(maxlen=history_size)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._error: str | None = None
        try:
            self._observed_process = (
                psutil.Process(runtime_pid) if runtime_pid is not None else None
            )
        except psutil.Error:
            self._observed_process = None

    def sample_once(self) -> ResourceSnapshot:
        snapshot = self._collector(self.runtime_pid, observed_process=self._observed_process)
        with self._lock:
            self._history.append(snapshot)
        if self._on_snapshot:
            self._on_snapshot(snapshot)
        return snapshot

    def snapshots(self) -> tuple[ResourceSnapshot, ...]:
        with self._lock:
            return tuple(self._history)

    def rebind_runtime_pid(self, runtime_pid: int | None) -> None:
        """Move process-specific sampling to a replacement owned runtime.

        The session is the lifecycle owner and invokes this only after it has
        verified the replacement runtime.  A missing or already-exited PID is
        represented as unavailable process telemetry instead of retaining a stale
        process handle.
        """
        with self._lock:
            self.runtime_pid = runtime_pid
            try:
                self._observed_process = (
                    psutil.Process(runtime_pid) if runtime_pid is not None else None
                )
            except psutil.Error:
                self._observed_process = None

    @property
    def error(self) -> str | None:
        with self._lock:
            return self._error

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="adaptive-resource-monitor",
            daemon=True,
        )
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.sample_once()
            except Exception as error:
                # A collector failure is observable and must not leave an unjoinable sampler.
                with self._lock:
                    self._error = f"{error.__class__.__name__}: {error}"
                if self._on_error:
                    self._on_error(self._error)
                self._stop.set()
                return
            self._stop.wait(self.interval_seconds)

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)
