"""Safe, ownership-scoped Linux resource controls.

This module deliberately has no process discovery or global cgroup behaviour.
Every mutating operation starts from an :class:`OwnedProcess` registered by the
runtime that launched it.  The cgroup filesystem is an injected, small
interface so fixture tests are not represented as kernel validation.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

import psutil
from pydantic import Field, field_validator

from adaptive_local.resources.ownership import OwnedProcess, OwnedProcessRegistry
from adaptive_local.resources.schemas import StrictModel


class ControlStatus(StrEnum):
    """Evidence level or result for an OS control action.

    ``DETECTED`` and ``SUPPORTED`` are deliberately weaker than ``VERIFIED``;
    only an effective-state read after a permitted action earns verification.
    """

    DETECTED = "detected"
    SUPPORTED = "supported"
    VERIFIED = "verified"
    UNAVAILABLE = "unavailable"
    BLOCKED = "blocked"
    APPLIED = "applied"
    RESTORED = "restored"
    FAILED = "failed"
    SKIPPED = "skipped"


class ResourceControlCapability(StrictModel):
    control: str
    status: ControlStatus
    reason: str
    scope: str = "owned-child-process-only"


class CgroupControlRequest(StrictModel):
    """A bounded subset of cgroup-v2 settings safe for a delegated scope."""

    cpu_weight: int | None = Field(default=None, ge=1, le=10000)
    cpu_max: str | None = None
    memory_high: str | None = None
    io_weight: int | None = Field(default=None, ge=1, le=10000)

    @field_validator("cpu_max")
    @classmethod
    def _valid_cpu_max(cls, value: str | None) -> str | None:
        if value is None:
            return value
        parts = value.split()
        if len(parts) != 2 or parts[1] == "0":
            raise ValueError("cpu_max must be 'max PERIOD' or 'QUOTA PERIOD'")
        if parts[0] != "max" and (not parts[0].isdigit() or int(parts[0]) <= 0):
            raise ValueError("cpu_max quota must be positive or 'max'")
        if not parts[1].isdigit() or int(parts[1]) <= 0:
            raise ValueError("cpu_max period must be positive")
        return value

    @field_validator("memory_high")
    @classmethod
    def _valid_memory_high(cls, value: str | None) -> str | None:
        if value is not None and value != "max" and (not value.isdigit() or int(value) <= 0):
            raise ValueError("memory_high must be a positive byte value or 'max'")
        return value

    def values(self) -> dict[str, str]:
        result: dict[str, str] = {}
        if self.cpu_weight is not None:
            result["cpu.weight"] = str(self.cpu_weight)
        if self.cpu_max is not None:
            result["cpu.max"] = self.cpu_max
        if self.memory_high is not None:
            result["memory.high"] = self.memory_high
        if self.io_weight is not None:
            result["io.weight"] = str(self.io_weight)
        return result


class ControlActionResult(StrictModel):
    control: str
    status: ControlStatus
    reason: str
    previous_value: tuple[int, ...] | dict[str, str] | None = None
    effective_value: tuple[int, ...] | dict[str, str] | None = None
    rollback_attempted: bool = False
    diagnostics: tuple[str, ...] = ()


class CgroupFilesystem(Protocol):
    def exists(self, path: str) -> bool: ...

    def is_dir(self, path: str) -> bool: ...

    def read_text(self, path: str) -> str: ...

    def write_text(self, path: str, value: str) -> None: ...

    def is_writable(self, path: str) -> bool: ...


class LocalCgroupFilesystem:
    """Filesystem adapter used only for an explicitly supplied cgroup scope."""

    def exists(self, path: str) -> bool:
        return Path(path).exists()

    def is_dir(self, path: str) -> bool:
        return Path(path).is_dir()

    def read_text(self, path: str) -> str:
        return Path(path).read_text(encoding="utf-8")

    def write_text(self, path: str, value: str) -> None:
        Path(path).write_text(f"{value}\n", encoding="utf-8")

    def is_writable(self, path: str) -> bool:
        return os.access(path, os.W_OK)


@dataclass(frozen=True)
class _AffinitySnapshot:
    cpus: tuple[int, ...]
    threads: tuple[int, ...]


class LinuxResourceControlBackend:
    """Bounded Linux controls for one verified Adaptive-owned child at a time."""

    def __init__(
        self,
        registry: OwnedProcessRegistry,
        *,
        process_factory: Callable[[int], Any] = psutil.Process,
        filesystem: CgroupFilesystem | None = None,
        linux: bool | None = None,
    ) -> None:
        self._registry = registry
        self._process_factory = process_factory
        self._filesystem = filesystem or LocalCgroupFilesystem()
        self._linux = (os.name == "posix") if linux is None else linux
        self._affinity: dict[OwnedProcess, _AffinitySnapshot] = {}
        self._cgroup: dict[tuple[OwnedProcess, str], dict[str, str]] = {}
        self._bound_runtime: OwnedProcess | None = None

    def bind_runtime(self, owned: OwnedProcess) -> tuple[ControlActionResult, ...]:
        """Bind controls to a newly verified runtime identity.

        Replacement never transfers a restriction by PID.  Any records for the
        prior identity are restored first where that identity is still valid;
        later actions for it are rejected.
        """
        restored: tuple[ControlActionResult, ...] = ()
        if self._bound_runtime is not None and self._bound_runtime != owned:
            restored = self.restore_all(self._bound_runtime)
        self._bound_runtime = owned
        return restored

    def _owned_process(self, owned: OwnedProcess) -> tuple[Any | None, str | None]:
        if not self._linux:
            return None, "Linux resource controls are unavailable on this platform"
        if self._bound_runtime is not None and owned != self._bound_runtime:
            return None, "process is not the currently bound Adaptive runtime identity"
        if not self._registry.validate(owned):
            return None, "process is not a currently verified Adaptive-owned child"
        try:
            process = self._process_factory(owned.pid)
            if not process.is_running() or process.create_time() != owned.create_time:
                return None, "process identity changed or exited (PID reuse protection)"
            return process, None
        except (psutil.Error, OSError, ProcessLookupError) as error:
            return None, f"owned process is unavailable: {error.__class__.__name__}"

    def affinity_capability(self, owned: OwnedProcess) -> ResourceControlCapability:
        process, error = self._owned_process(owned)
        if error:
            return ResourceControlCapability(
                control="cpu-affinity", status=ControlStatus.BLOCKED, reason=error
            )
        if not hasattr(process, "cpu_affinity"):
            return ResourceControlCapability(
                control="cpu-affinity",
                status=ControlStatus.UNAVAILABLE,
                reason="process affinity API unavailable",
            )
        return ResourceControlCapability(
            control="cpu-affinity",
            status=ControlStatus.SUPPORTED,
            reason=(
                "owned process identity and affinity API verified; effective state not yet changed"
            ),
        )

    def apply_affinity(self, owned: OwnedProcess, cpu_ids: tuple[int, ...]) -> ControlActionResult:
        capability = self.affinity_capability(owned)
        if capability.status is not ControlStatus.SUPPORTED:
            return ControlActionResult(
                control="cpu-affinity", status=capability.status, reason=capability.reason
            )
        if not cpu_ids or len(set(cpu_ids)) != len(cpu_ids) or any(cpu < 0 for cpu in cpu_ids):
            return ControlActionResult(
                control="cpu-affinity",
                status=ControlStatus.BLOCKED,
                reason="CPU set must be non-empty, unique, and non-negative",
            )
        process, error = self._owned_process(owned)
        assert process is not None or error is not None
        if error:
            return ControlActionResult(
                control="cpu-affinity", status=ControlStatus.BLOCKED, reason=error
            )
        try:
            original = tuple(sorted(process.cpu_affinity()))
            requested = tuple(sorted(cpu_ids))
            if not set(requested).issubset(original):
                return ControlActionResult(
                    control="cpu-affinity",
                    status=ControlStatus.BLOCKED,
                    reason="requested CPUs expand beyond the original allowed CPU set",
                    previous_value=original,
                )
            threads = tuple(sorted(thread.id for thread in process.threads()))
            if not threads:
                return ControlActionResult(
                    control="cpu-affinity",
                    status=ControlStatus.BLOCKED,
                    reason="could not verify runtime worker threads",
                )
            self._affinity.setdefault(owned, _AffinitySnapshot(cpus=original, threads=threads))
            process.cpu_affinity(list(requested))
            verified_process, verified_error = self._owned_process(owned)
            if verified_error or verified_process is None:
                raise RuntimeError(verified_error or "process disappeared during affinity update")
            effective = tuple(sorted(verified_process.cpu_affinity()))
            effective_threads = tuple(sorted(thread.id for thread in verified_process.threads()))
            if effective != requested or not set(threads).issubset(effective_threads):
                raise RuntimeError(
                    "effective affinity or worker-thread identity verification failed"
                )
            return ControlActionResult(
                control="cpu-affinity",
                status=ControlStatus.APPLIED,
                reason="owned process affinity verified",
                previous_value=original,
                effective_value=effective,
            )
        except (psutil.Error, OSError, ProcessLookupError, RuntimeError) as error:
            return ControlActionResult(
                control="cpu-affinity",
                status=ControlStatus.FAILED,
                reason="affinity action failed",
                diagnostics=(f"{error.__class__.__name__}: {error}",),
            )

    def restore_affinity(self, owned: OwnedProcess) -> ControlActionResult:
        snapshot = self._affinity.get(owned)
        if snapshot is None:
            return ControlActionResult(
                control="cpu-affinity",
                status=ControlStatus.SKIPPED,
                reason="no controller-owned affinity restriction",
            )
        process, error = self._owned_process(owned)
        if error or process is None:
            return ControlActionResult(
                control="cpu-affinity",
                status=ControlStatus.BLOCKED,
                reason=error or "process unavailable",
            )
        try:
            process.cpu_affinity(list(snapshot.cpus))
            effective = tuple(sorted(process.cpu_affinity()))
            if effective != snapshot.cpus:
                raise RuntimeError("effective affinity restoration verification failed")
            self._affinity.pop(owned, None)
            return ControlActionResult(
                control="cpu-affinity",
                status=ControlStatus.RESTORED,
                reason="original affinity restored",
                effective_value=effective,
            )
        except (psutil.Error, OSError, ProcessLookupError, RuntimeError) as error:
            return ControlActionResult(
                control="cpu-affinity",
                status=ControlStatus.FAILED,
                reason="affinity restoration failed",
                diagnostics=(f"{error.__class__.__name__}: {error}",),
            )

    def _scope_error(self, scope: str, owned: OwnedProcess) -> str | None:
        path = Path(scope)
        if not path.is_absolute() or str(path) in {"/", "/sys/fs/cgroup"}:
            return "scope must be an explicitly supplied non-root delegated cgroup directory"
        if not self._registry.validate(owned):
            return "process is not a currently verified Adaptive-owned child"
        if not self._filesystem.is_dir(scope):
            return "delegated cgroup scope does not exist"
        procs = f"{scope}/cgroup.procs"
        controllers = f"{scope}/cgroup.controllers"
        if not self._filesystem.exists(procs) or not self._filesystem.exists(controllers):
            return "scope is not a cgroup-v2 directory with controller evidence"
        if not self._filesystem.is_writable(procs):
            return "delegated cgroup scope is not writable"
        try:
            members = {int(value) for value in self._filesystem.read_text(procs).split()}
        except (OSError, ValueError):
            return "cannot verify cgroup process membership"
        if owned.pid not in members:
            return "owned process is not a member of the supplied cgroup scope"
        return None

    def cgroup_capabilities(
        self, scope: str, owned: OwnedProcess
    ) -> tuple[ResourceControlCapability, ...]:
        error = self._scope_error(scope, owned)
        names = ("cpu.weight", "cpu.max", "memory.high", "io.weight")
        if error:
            return tuple(
                ResourceControlCapability(control=name, status=ControlStatus.BLOCKED, reason=error)
                for name in names
            )
        controllers = set(self._filesystem.read_text(f"{scope}/cgroup.controllers").split())
        prefixes = {
            "cpu.weight": "cpu",
            "cpu.max": "cpu",
            "memory.high": "memory",
            "io.weight": "io",
        }
        result: list[ResourceControlCapability] = []
        for name in names:
            path = f"{scope}/{name}"
            if prefixes[name] not in controllers or not self._filesystem.exists(path):
                result.append(
                    ResourceControlCapability(
                        control=name,
                        status=ControlStatus.UNAVAILABLE,
                        reason="controller or control file unavailable in delegated scope",
                    )
                )
            elif not self._filesystem.is_writable(path):
                result.append(
                    ResourceControlCapability(
                        control=name,
                        status=ControlStatus.BLOCKED,
                        reason="control file is not writable",
                    )
                )
            else:
                result.append(
                    ResourceControlCapability(
                        control=name,
                        status=ControlStatus.VERIFIED,
                        reason="delegated scope, membership, and write permission verified",
                    )
                )
        return tuple(result)

    def apply_cgroup(
        self, owned: OwnedProcess, scope: str, request: CgroupControlRequest
    ) -> ControlActionResult:
        values = request.values()
        if not values:
            return ControlActionResult(
                control="cgroup-v2",
                status=ControlStatus.SKIPPED,
                reason="no cgroup control requested",
            )
        capabilities = {item.control: item for item in self.cgroup_capabilities(scope, owned)}
        blocked = [
            item
            for name, item in capabilities.items()
            if name in values and item.status is not ControlStatus.VERIFIED
        ]
        if blocked:
            return ControlActionResult(
                control="cgroup-v2",
                status=ControlStatus.BLOCKED,
                reason="; ".join(f"{item.control}: {item.reason}" for item in blocked),
            )
        previous: dict[str, str] = {}
        written: list[str] = []
        try:
            for name, value in values.items():
                path = f"{scope}/{name}"
                previous[name] = self._filesystem.read_text(path).strip()
                self._filesystem.write_text(path, value)
                if self._filesystem.read_text(path).strip() != value:
                    raise RuntimeError(f"effective {name} did not match requested value")
                written.append(name)
        except (OSError, RuntimeError) as error:
            for name in reversed(written):
                try:
                    self._filesystem.write_text(f"{scope}/{name}", previous[name])
                except OSError:
                    pass
            return ControlActionResult(
                control="cgroup-v2",
                status=ControlStatus.FAILED,
                reason="cgroup action failed; written controls rolled back where possible",
                previous_value=previous,
                rollback_attempted=True,
                diagnostics=(f"{error.__class__.__name__}: {error}",),
            )
        self._cgroup[(owned, scope)] = previous
        return ControlActionResult(
            control="cgroup-v2",
            status=ControlStatus.APPLIED,
            reason="delegated cgroup controls verified",
            previous_value=previous,
            effective_value=values,
        )

    def restore_cgroup(self, owned: OwnedProcess, scope: str) -> ControlActionResult:
        previous = self._cgroup.get((owned, scope))
        if previous is None:
            return ControlActionResult(
                control="cgroup-v2",
                status=ControlStatus.SKIPPED,
                reason="no controller-owned cgroup controls",
            )
        error = self._scope_error(scope, owned)
        if error:
            return ControlActionResult(
                control="cgroup-v2", status=ControlStatus.BLOCKED, reason=error
            )
        try:
            for name, value in previous.items():
                path = f"{scope}/{name}"
                self._filesystem.write_text(path, value)
                if self._filesystem.read_text(path).strip() != value:
                    raise RuntimeError(f"effective {name} restoration did not match previous value")
            self._cgroup.pop((owned, scope), None)
            return ControlActionResult(
                control="cgroup-v2",
                status=ControlStatus.RESTORED,
                reason="previous cgroup controls restored",
                effective_value=previous,
            )
        except (OSError, RuntimeError) as error:
            return ControlActionResult(
                control="cgroup-v2",
                status=ControlStatus.FAILED,
                reason="cgroup restoration failed",
                diagnostics=(f"{error.__class__.__name__}: {error}",),
            )

    def priority_capability(self, owned: OwnedProcess) -> ResourceControlCapability:
        _process, error = self._owned_process(owned)
        return ResourceControlCapability(
            control="nice-ionice",
            status=ControlStatus.BLOCKED,
            reason=error
            or "nice/ionice not enabled: full reversible verification is not implemented",
        )

    def restore_all(self, owned: OwnedProcess) -> tuple[ControlActionResult, ...]:
        """Restore only restrictions this backend recorded for the exact process identity."""
        results = [self.restore_affinity(owned)]
        for registered, scope in tuple(self._cgroup):
            if registered == owned:
                results.append(self.restore_cgroup(owned, scope))
        return tuple(results)
