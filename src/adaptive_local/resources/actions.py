from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING

from adaptive_local.resources.schemas import ControllerState, StrictModel

if TYPE_CHECKING:
    from adaptive_local.resources.session import ManagedRuntimeSession


class ActionType(StrEnum):
    DEFER_BACKGROUND = "defer_background"
    RESUME_BACKGROUND = "resume_background"
    SET_ADMISSION_LIMIT = "set_admission_limit"
    PAUSE_ADMISSION = "pause_admission"
    RESUME_ADMISSION = "resume_admission"
    REJECT_NEW_REQUESTS = "reject_new_requests"
    RESTORE_POLICY = "restore_policy"


class ActionStatus(StrEnum):
    APPLIED = "applied"
    SKIPPED = "skipped"
    FAILED = "failed"
    REVERTED = "reverted"


# This is the only translation from controller state to a session action.  The
# controller remains policy-only; the executor remains the sole mutating layer.
CONTROLLER_ACTIONS: dict[ControllerState, ActionType] = {
    ControllerState.NORMAL: ActionType.RESTORE_POLICY,
    ControllerState.ELEVATED: ActionType.DEFER_BACKGROUND,
    ControllerState.HIGH: ActionType.PAUSE_ADMISSION,
    ControllerState.CRITICAL: ActionType.REJECT_NEW_REQUESTS,
    ControllerState.RECOVERY: ActionType.PAUSE_ADMISSION,
    ControllerState.DISABLED: ActionType.RESTORE_POLICY,
}


def action_for_controller_state(state: ControllerState) -> ActionType:
    return CONTROLLER_ACTIONS[state]


class ActionRequest(StrictModel):
    action: ActionType
    value: int | bool | None = None
    reason: str


class ActionResult(StrictModel):
    action: ActionType
    status: ActionStatus
    previous_value: int | bool | None = None
    effective_value: int | bool | None = None
    reason: str
    failure: str | None = None
    previous_restrictions: tuple[bool, bool, bool] | None = None
    effective_restrictions: tuple[bool, bool, bool] | None = None


class ActionExecutor:
    """Executes only in-process session controls and verifies their effective state."""

    def __init__(self, session: ManagedRuntimeSession):
        self._session = session

    def _restore_owned_os_controls(self) -> str | None:
        """Ask an opt-in session binding to restore its own OS restrictions.

        Sessions without an OS-control binding retain their established
        in-process-only behavior.
        """
        restore = getattr(self._session, "restore_owned_os_controls", None)
        if not callable(restore):
            return None
        try:
            outcome = restore()
        except (TypeError, ValueError, RuntimeError) as error:
            return f"OS-control restoration failed: {error.__class__.__name__}: {error}"
        if outcome is False:
            return "OS-control restoration reported failure"
        return None

    def _apply_owned_os_controls(self) -> str | None:
        apply = getattr(self._session, "apply_owned_os_controls", None)
        if not callable(apply):
            return None
        try:
            outcome = apply()
        except (TypeError, ValueError, RuntimeError) as error:
            return f"OS-control application failed: {error.__class__.__name__}: {error}"
        if outcome is False:
            return "OS-control application reported an unresolved state"
        return None

    def execute(self, request: ActionRequest) -> ActionResult:
        try:
            previous, effective, changed = self._session.apply_action(request.action, request.value)
        except (TypeError, ValueError, RuntimeError) as error:
            return ActionResult(
                action=request.action,
                status=ActionStatus.FAILED,
                reason=request.reason,
                failure=f"{error.__class__.__name__}: {error}",
            )
        restoration_failure = (
            self._restore_owned_os_controls()
            if request.action == ActionType.RESTORE_POLICY
            else None
        )
        if restoration_failure:
            return ActionResult(
                action=request.action,
                status=ActionStatus.FAILED,
                reason=request.reason,
                failure=restoration_failure,
            )
        return ActionResult(
            action=request.action,
            status=ActionStatus.APPLIED if changed else ActionStatus.SKIPPED,
            previous_value=previous,
            effective_value=effective,
            reason=request.reason,
        )

    def reconcile_controller_state(self, state: ControllerState, reason: str) -> ActionResult:
        """Apply the state-owned restriction set atomically through the session boundary."""
        try:
            previous = self._session.reconcile_controller_state(state)
        except (TypeError, ValueError, RuntimeError) as error:
            return ActionResult(
                action=action_for_controller_state(state),
                status=ActionStatus.FAILED,
                reason=reason,
                failure=f"{error.__class__.__name__}: {error}",
            )
        restoration_failure = (
            self._restore_owned_os_controls()
            if state in {ControllerState.NORMAL, ControllerState.DISABLED}
            else None
        )
        if restoration_failure:
            return ActionResult(
                action=action_for_controller_state(state),
                status=ActionStatus.FAILED,
                reason=reason,
                failure=restoration_failure,
            )
        application_failure = (
            self._apply_owned_os_controls()
            if state in {ControllerState.HIGH, ControllerState.CRITICAL}
            else None
        )
        if application_failure:
            return ActionResult(
                action=action_for_controller_state(state),
                status=ActionStatus.FAILED,
                reason=reason,
                failure=application_failure,
            )
        effective = self._session.controller_restrictions()
        changed = previous != effective
        restoration = state in {ControllerState.NORMAL, ControllerState.DISABLED} and any(previous)
        return ActionResult(
            action=action_for_controller_state(state),
            status=(ActionStatus.REVERTED if restoration else ActionStatus.APPLIED)
            if changed
            else ActionStatus.SKIPPED,
            previous_value=any(previous),
            effective_value=any(effective),
            previous_restrictions=previous,
            effective_restrictions=effective,
            reason=reason,
        )
