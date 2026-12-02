"""Extra end-to-end acceptance coverage for Phase 5D.

Unlike the injected control-filesystem tests, this module verifies CPU affinity
against only a short-lived process launched and registered by Adaptive itself.
It never touches the test runner, a user process, or a system service.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from adaptive_local.resources.linux_controls import ControlStatus, LinuxResourceControlBackend
from adaptive_local.resources.ownership import OwnedProcess, OwnedProcessRegistry


@contextmanager
def _owned_child(registry: OwnedProcessRegistry) -> Iterator[OwnedProcess]:
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        yield registry.register(process)
    finally:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)


@pytest.mark.skipif(
    not hasattr(os, "sched_getaffinity"), reason="requires Linux sched_getaffinity support"
)
def test_real_owned_child_affinity_is_verified_and_restored():
    """Scenario 1: a real control is reversible for one Adaptive-owned child."""
    registry = OwnedProcessRegistry()
    backend = LinuxResourceControlBackend(registry=registry)
    with _owned_child(registry) as child:
        original = tuple(sorted(os.sched_getaffinity(child.pid)))
        assert original
        restricted = backend.apply_affinity(child, (original[0],))
        assert restricted.status is ControlStatus.APPLIED
        assert restricted.previous_value == original
        assert restricted.effective_value == (original[0],)
        assert tuple(sorted(os.sched_getaffinity(child.pid))) == (original[0],)

        restored = backend.restore_affinity(child)
        assert restored.status is ControlStatus.RESTORED
        assert tuple(sorted(os.sched_getaffinity(child.pid))) == original


@pytest.mark.skipif(
    not hasattr(os, "sched_getaffinity"), reason="requires Linux sched_getaffinity support"
)
def test_real_child_rejects_cpu_outside_its_original_allowance():
    """Scenario 2: rejection leaves the actual child's affinity untouched."""
    registry = OwnedProcessRegistry()
    backend = LinuxResourceControlBackend(registry=registry)
    with _owned_child(registry) as child:
        original = tuple(sorted(os.sched_getaffinity(child.pid)))
        result = backend.apply_affinity(child, (max(original) + 100_000,))
        assert result.status is ControlStatus.BLOCKED
        assert tuple(sorted(os.sched_getaffinity(child.pid))) == original


def test_action_executor_restores_registered_os_controls_on_manual_disable():
    """Scenario 9: control integration owns restoration rather than the caller."""
    from adaptive_local.resources.actions import (
        ActionExecutor,
        ActionRequest,
        ActionStatus,
        ActionType,
    )

    class SessionWithOwnedControls:
        def __init__(self) -> None:
            self.restored = False

        def apply_action(self, action, value):
            return None, value, True

        def restore_owned_os_controls(self):
            self.restored = True
            return True

    session = SessionWithOwnedControls()
    executor = ActionExecutor(session)  # type: ignore[arg-type]
    result = executor.execute(
        ActionRequest(action=ActionType.RESTORE_POLICY, reason="manual disable")
    )
    assert result.status in {ActionStatus.APPLIED, ActionStatus.REVERTED}
    assert session.restored is True


def test_feedback_manual_disable_routes_restoration_through_the_controller_boundary():
    """Scenario 9: a coordinator disable restores controller-owned restrictions."""
    from adaptive_local.resources.actions import ActionExecutor, ActionStatus
    from adaptive_local.resources.controller import ResourceController
    from adaptive_local.resources.feedback import FeedbackCoordinator
    from adaptive_local.resources.schemas import ControllerState, ResourcePolicy

    class SessionWithOwnedControls:
        def __init__(self) -> None:
            self.autonomous_disabled = False
            self.restored = False

        def disable_autonomous_lifecycle(self) -> None:
            self.autonomous_disabled = True

        def reconcile_controller_state(self, state: ControllerState):
            assert state is ControllerState.DISABLED
            self.restored = True
            return (True, True, True)

        def controller_restrictions(self):
            return (False, False, False)

    session = SessionWithOwnedControls()
    controller = ResourceController(ResourcePolicy(enabled=True, safety_reserve_bytes=0))
    coordinator = FeedbackCoordinator(
        controller, ActionExecutor(session), session, clock=lambda: 1.0
    )
    result = coordinator.disable()
    assert result is not None and result.status is ActionStatus.REVERTED
    assert session.autonomous_disabled is True
    assert session.restored is True


def test_runtime_replacement_invalidates_old_control_binding():
    """Scenario 10: a restart cannot let an old runtime receive a new action."""
    registry = OwnedProcessRegistry()
    backend = LinuxResourceControlBackend(registry=registry)
    with _owned_child(registry) as old_child, _owned_child(registry) as new_child:
        backend.bind_runtime(old_child)
        backend.bind_runtime(new_child)
        assert backend.apply_affinity(old_child, (0,)).status is ControlStatus.BLOCKED
        assert registry.validate(new_child)
