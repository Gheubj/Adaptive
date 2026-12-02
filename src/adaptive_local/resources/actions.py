from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING

from adaptive_local.resources.schemas import StrictModel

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


class ActionExecutor:
    """Executes only in-process session controls and verifies their effective state."""

    def __init__(self, session: ManagedRuntimeSession):
        self._session = session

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
        return ActionResult(
            action=request.action,
            status=ActionStatus.APPLIED if changed else ActionStatus.SKIPPED,
            previous_value=previous,
            effective_value=effective,
            reason=request.reason,
        )
