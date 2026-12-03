from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class OwnedProcess:
    """Identity evidence for a child process launched by this Adaptive instance."""

    pid: int
    create_time: float
    process_group_id: int | None


class OwnedProcessRegistry:
    """Tracks only Popen children created by this process; it never discovers strangers."""

    def __init__(self) -> None:
        self._owned: dict[int, OwnedProcess] = {}

    def register(self, process: subprocess.Popen[str]) -> OwnedProcess:
        if not isinstance(process.pid, int) or process.pid <= 0:
            raise ValueError("cannot register a process without a valid PID")
        try:
            created = psutil.Process(process.pid).create_time()
        except psutil.Error as error:
            raise ValueError("cannot verify child process creation time") from error
        try:
            group = os.getpgid(process.pid)
        except OSError:
            group = None
        owned = OwnedProcess(pid=process.pid, create_time=created, process_group_id=group)
        self._owned[process.pid] = owned
        return owned

    def validate(self, owned: OwnedProcess) -> bool:
        """Reject PID reuse and exits before a control backend is allowed to act."""
        registered = self._owned.get(owned.pid)
        if registered != owned:
            return False
        try:
            current = psutil.Process(owned.pid)
            return current.is_running() and current.create_time() == owned.create_time
        except psutil.Error:
            return False

    def forget(self, owned: OwnedProcess) -> None:
        if self._owned.get(owned.pid) == owned:
            self._owned.pop(owned.pid, None)
