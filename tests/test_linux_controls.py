from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from adaptive_local.resources.linux_controls import (
    CgroupControlRequest,
    ControlStatus,
    LinuxResourceControlBackend,
    ResourceControlCapability,
)
from adaptive_local.resources.ownership import OwnedProcess, OwnedProcessRegistry


@dataclass
class FakeThread:
    id: int


@dataclass
class FakeProcess:
    pid: int = 42
    created: float = 10.0
    allowed_cpus: list[int] = field(default_factory=lambda: [0, 1, 2, 3])
    running: bool = True
    thread_ids: list[int] = field(default_factory=lambda: [101, 102])

    def is_running(self) -> bool:
        return self.running

    def create_time(self) -> float:
        return self.created

    def cpu_affinity(self, cpus: list[int] | None = None) -> list[int] | None:
        if not self.running:
            raise ProcessLookupError(self.pid)
        if cpus is None:
            return list(self.allowed_cpus)
        self.allowed_cpus = list(cpus)
        return None

    def threads(self) -> list[FakeThread]:
        if not self.running:
            raise ProcessLookupError(self.pid)
        return [FakeThread(thread_id) for thread_id in self.thread_ids]


class FakeRegistry(OwnedProcessRegistry):
    def __init__(self, owned: OwnedProcess, valid: bool = True) -> None:
        self.owned = owned
        self.valid = valid

    def validate(self, owned: OwnedProcess) -> bool:
        return self.valid and owned == self.owned


class FakeCgroupFilesystem:
    def __init__(self) -> None:
        self.files = {
            "/delegated/adaptive/cgroup.controllers": "cpu memory io",
            "/delegated/adaptive/cgroup.procs": "42\n",
            "/delegated/adaptive/cpu.weight": "100\n",
            "/delegated/adaptive/cpu.max": "max 100000\n",
            "/delegated/adaptive/memory.high": "max\n",
            "/delegated/adaptive/io.weight": "default 100\n",
        }
        self.writable = True
        self.fail_on: str | None = None
        self.read_fail_on: str | None = None
        self.read_fail_once_on: str | None = None
        self.descendants: dict[str, str] = {}

    def exists(self, path: str) -> bool:
        return path in self.files

    def is_dir(self, path: str) -> bool:
        return path == "/delegated/adaptive"

    def read_text(self, path: str) -> str:
        if path == self.read_fail_once_on:
            self.read_fail_once_on = None
            raise OSError("injected one-time readback failure")
        if path == self.read_fail_on:
            raise OSError("injected readback failure")
        return self.files[path]

    def write_text(self, path: str, value: str) -> None:
        if not self.writable:
            raise PermissionError(path)
        if path == self.fail_on:
            raise OSError("injected write failure")
        self.files[path] = value + "\n"

    def is_writable(self, path: str) -> bool:
        return self.writable

    def descendant_cgroup_procs(self, scope: str) -> tuple[str, ...]:
        return tuple(self.descendants)


@pytest.fixture
def setup() -> tuple[LinuxResourceControlBackend, FakeProcess, OwnedProcess, FakeCgroupFilesystem]:
    owned = OwnedProcess(pid=42, create_time=10.0, process_group_id=42)
    process = FakeProcess()
    filesystem = FakeCgroupFilesystem()
    backend = LinuxResourceControlBackend(
        registry=FakeRegistry(owned),
        process_factory=lambda _pid: process,
        filesystem=filesystem,
        linux=True,
    )
    return backend, process, owned, filesystem


def test_owned_affinity_restriction_is_verified_and_reversible(setup):
    backend, process, owned, _filesystem = setup

    result = backend.apply_affinity(owned, (1, 2))
    assert result.status is ControlStatus.APPLIED
    assert result.previous_value == (0, 1, 2, 3)
    assert result.effective_value == (1, 2)
    assert process.allowed_cpus == [1, 2]

    restored = backend.restore_affinity(owned)
    assert restored.status is ControlStatus.RESTORED
    assert process.allowed_cpus == [0, 1, 2, 3]


def test_affinity_rejects_invalid_or_expanding_cpu_sets(setup):
    backend, _process, owned, _filesystem = setup
    assert backend.apply_affinity(owned, ()).status is ControlStatus.BLOCKED
    assert backend.apply_affinity(owned, (99,)).status is ControlStatus.BLOCKED
    assert backend.apply_affinity(owned, (1, 1)).status is ControlStatus.BLOCKED


def test_affinity_rejects_unregistered_pid_and_pid_reuse(setup):
    backend, process, owned, _filesystem = setup
    stranger = OwnedProcess(pid=99, create_time=10.0, process_group_id=None)
    assert backend.apply_affinity(stranger, (1,)).status is ControlStatus.BLOCKED
    process.created = 11.0
    assert backend.apply_affinity(owned, (1,)).status is ControlStatus.BLOCKED


def test_affinity_reports_process_exit_without_claiming_success(setup):
    backend, process, owned, _filesystem = setup
    process.running = False
    assert backend.apply_affinity(owned, (1,)).status is ControlStatus.BLOCKED


def test_cgroup_capability_and_permission_are_separate(setup):
    backend, _process, owned, filesystem = setup
    capabilities = {
        item.control: item for item in backend.cgroup_capabilities("/delegated/adaptive", owned)
    }
    assert capabilities["cpu.weight"].status is ControlStatus.VERIFIED
    filesystem.writable = False
    capabilities = {
        item.control: item for item in backend.cgroup_capabilities("/delegated/adaptive", owned)
    }
    assert capabilities["cpu.weight"].status is ControlStatus.BLOCKED


def test_fixture_cgroup_controls_apply_verify_and_restore(setup):
    backend, _process, owned, filesystem = setup
    request = CgroupControlRequest(
        cpu_weight=200, cpu_max="50000 100000", memory_high="4096", io_weight=300
    )
    result = backend.apply_cgroup(owned, "/delegated/adaptive", request)
    assert result.status is ControlStatus.APPLIED
    assert filesystem.files["/delegated/adaptive/cpu.weight"].strip() == "200"
    assert result.effective_value["io.weight"] == "300"

    restored = backend.restore_cgroup(owned, "/delegated/adaptive")
    assert restored.status is ControlStatus.RESTORED
    assert filesystem.files["/delegated/adaptive/cpu.weight"].strip() == "100"
    assert filesystem.files["/delegated/adaptive/io.weight"].strip() == "default 100"


def test_cgroup_partial_failure_rolls_back_the_values_already_written(setup):
    backend, _process, owned, filesystem = setup
    filesystem.fail_on = "/delegated/adaptive/memory.high"
    result = backend.apply_cgroup(
        owned, "/delegated/adaptive", CgroupControlRequest(cpu_weight=200, memory_high="4096")
    )
    assert result.status is ControlStatus.FAILED
    assert result.rollback_attempted is True
    assert filesystem.files["/delegated/adaptive/cpu.weight"].strip() == "100"


def test_cgroup_readback_failure_rolls_back_the_attempted_write(setup):
    backend, _process, owned, filesystem = setup
    filesystem.read_fail_once_on = "/delegated/adaptive/cpu.weight"

    result = backend.apply_cgroup(
        owned, "/delegated/adaptive", CgroupControlRequest(cpu_weight=200)
    )

    assert result.status is ControlStatus.FAILED
    assert result.rollback_attempted is True
    assert filesystem.files["/delegated/adaptive/cpu.weight"].strip() == "100"


def test_cgroup_restore_preserves_original_value_across_repeated_updates(setup):
    backend, _process, owned, filesystem = setup
    first = backend.apply_cgroup(owned, "/delegated/adaptive", CgroupControlRequest(cpu_weight=200))
    second = backend.apply_cgroup(
        owned, "/delegated/adaptive", CgroupControlRequest(cpu_weight=300)
    )
    restored = backend.restore_cgroup(owned, "/delegated/adaptive")

    assert first.status is ControlStatus.APPLIED
    assert second.status is ControlStatus.APPLIED
    assert second.previous_value == {"cpu.weight": "100"}
    assert restored.status is ControlStatus.RESTORED
    assert filesystem.files["/delegated/adaptive/cpu.weight"].strip() == "100"


def test_cgroup_requires_exclusive_member_and_empty_descendants(setup):
    backend, _process, owned, filesystem = setup
    filesystem.files["/delegated/adaptive/cgroup.procs"] = "42\n77\n"
    foreign = backend.apply_cgroup(
        owned, "/delegated/adaptive", CgroupControlRequest(cpu_weight=200)
    )
    assert foreign.status is ControlStatus.BLOCKED

    filesystem.files["/delegated/adaptive/cgroup.procs"] = "42\n"
    filesystem.descendants["/delegated/adaptive/child/cgroup.procs"] = "88\n"
    filesystem.files["/delegated/adaptive/child/cgroup.procs"] = "88\n"
    descendant = backend.apply_cgroup(
        owned, "/delegated/adaptive", CgroupControlRequest(cpu_weight=200)
    )
    assert descendant.status is ControlStatus.BLOCKED


def test_unsafe_scope_and_priority_control_are_truthfully_blocked(setup):
    backend, _process, owned, _filesystem = setup
    assert (
        backend.apply_cgroup(owned, "/", CgroupControlRequest(cpu_weight=200)).status
        is ControlStatus.BLOCKED
    )
    capability = backend.priority_capability(owned)
    assert isinstance(capability, ResourceControlCapability)
    assert capability.status is ControlStatus.BLOCKED
