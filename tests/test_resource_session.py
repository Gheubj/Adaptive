from __future__ import annotations

import threading
import time
from pathlib import Path

from adaptive_local.models import LocalModel
from adaptive_local.resources.actions import ActionExecutor, ActionRequest, ActionStatus, ActionType
from adaptive_local.resources.schemas import ResourcePolicy
from adaptive_local.resources.session import ManagedRuntimeSession, RequestState, SessionRequest
from adaptive_local.runtimes.base import (
    GenerationRequest,
    GenerationResult,
    RuntimeAdapter,
    RuntimeMetadata,
)


class TestRuntime(RuntimeAdapter):
    __test__ = False

    def __init__(self):
        self.loaded = False
        self.gate = threading.Event()
        self.calls: list[str] = []

    def available(self):
        return True

    def validate(self, model):
        return ()

    def load(self, model):
        self.loaded = True

    def generate(self, request):
        self.calls.append(request.prompt)
        self.gate.wait(1)
        return GenerationResult("ok", 1, 1, 0.01, 1.0)

    def stream(self, request):
        yield "ok"

    def stop(self):
        self.loaded = False

    def unload(self):
        self.loaded = False

    def metadata(self):
        return RuntimeMetadata("test", None, "test", (), None)


def _session():
    runtime = TestRuntime()
    model = LocalModel("test", Path("model.gguf"))
    session = ManagedRuntimeSession(
        runtime, model, ResourcePolicy(safety_reserve_bytes=0, max_pending=2), available_bytes=100
    )
    session.start()
    return session, runtime


def _wait(session, request_id, state, timeout=1):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        request = session.status(request_id)
        if request and request.state == state:
            return request
        time.sleep(0.01)
    raise AssertionError(f"{request_id} did not reach {state}")


def test_session_defers_background_then_resumes_and_releases_reservation():
    session, runtime = _session()
    executor = ActionExecutor(session)
    a = SessionRequest("a", GenerationRequest("a"), 10)
    assert session.submit(a) == RequestState.ADMITTED
    _wait(session, "a", RequestState.RUNNING)
    assert (
        executor.execute(ActionRequest(action=ActionType.DEFER_BACKGROUND, reason="test")).status
        == ActionStatus.APPLIED
    )
    b = SessionRequest("b", GenerationRequest("b"), 10, background=True)
    assert session.submit(b) == RequestState.DEFERRED
    runtime.gate.set()
    _wait(session, "a", RequestState.COMPLETED)
    assert session.status("b").state == RequestState.DEFERRED
    executor.execute(ActionRequest(action=ActionType.RESUME_BACKGROUND, reason="test"))
    _wait(session, "b", RequestState.COMPLETED)
    assert session.snapshot()["reserved_bytes"] == 0
    session.shutdown()
    assert not runtime.loaded


def test_session_rejects_duplicate_and_cancels_pending():
    session, runtime = _session()
    assert session.submit(SessionRequest("a", GenerationRequest("a"), 10)) == RequestState.ADMITTED
    _wait(session, "a", RequestState.RUNNING)
    assert session.submit(SessionRequest("b", GenerationRequest("b"), 10)) == RequestState.ADMITTED
    assert session.cancel("b")
    assert session.status("b").state == RequestState.CANCELLED
    runtime.gate.set()
    _wait(session, "a", RequestState.COMPLETED)
    session.shutdown()
