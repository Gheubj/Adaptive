from __future__ import annotations

from adaptive_local.runtimes.schemas import LifecycleState

_TRANSITIONS = {
    LifecycleState.UNAVAILABLE: {LifecycleState.STOPPED},
    LifecycleState.STOPPED: {LifecycleState.STARTING, LifecycleState.UNAVAILABLE},
    LifecycleState.STARTING: {LifecycleState.READY, LifecycleState.FAILED, LifecycleState.STOPPING},
    LifecycleState.READY: {
        LifecycleState.GENERATING,
        LifecycleState.STOPPING,
        LifecycleState.FAILED,
    },
    LifecycleState.GENERATING: {
        LifecycleState.READY,
        LifecycleState.CANCELLING,
        LifecycleState.FAILED,
    },
    LifecycleState.CANCELLING: {
        LifecycleState.READY,
        LifecycleState.STOPPED,
        LifecycleState.FAILED,
    },
    LifecycleState.STOPPING: {LifecycleState.STOPPED, LifecycleState.FAILED},
    LifecycleState.FAILED: {
        LifecycleState.STOPPING,
        LifecycleState.STOPPED,
        LifecycleState.STARTING,
    },
}


class Lifecycle:
    def __init__(self, initial: LifecycleState):
        self.state = initial

    def transition(self, target: LifecycleState) -> None:
        if target == self.state:
            return
        if target not in _TRANSITIONS[self.state]:
            raise RuntimeError(f"invalid runtime lifecycle transition: {self.state} -> {target}")
        self.state = target
