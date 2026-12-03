"""Behavioral acceptance tests for Phase 5C runtime lifecycle management.

These tests intentionally exercise the production managed session.  The adapter is
instrumented, but it models a real owned runtime: loading creates a process identity,
unloading terminates it, and generation can be held at a deterministic safe boundary.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from types import SimpleNamespace

from adaptive_local.models import LocalModel
from adaptive_local.resources.monitor import ResourceMonitor
from adaptive_local.resources.schemas import ResourcePolicy
from adaptive_local.resources.session import ManagedRuntimeSession, RequestState, SessionRequest
from adaptive_local.runtimes.base import (
    GenerationRequest,
    GenerationResult,
    RuntimeAdapter,
    RuntimeMetadata,
)
from adaptive_local.runtimes.schemas import (
    RuntimeConfig,
    RuntimeConfigurationChange,
    RuntimeConfigurationChangeAssessment,
    ValidatedRuntimeConfig,
)


class InstrumentedRuntime(RuntimeAdapter):
    """Deterministic owned-process adapter; no external model or process is used."""

    def __init__(
        self,
        identity: str,
        *,
        cpu_threads: int = 1,
        fail_load: bool = False,
        gate: threading.Event | None = None,
    ):
        self.identity = identity
        self.cpu_threads = cpu_threads
        self.fail_load = fail_load
        self.gate = gate if gate is not None else threading.Event()
        if gate is None:
            self.gate.set()
        self.loaded = False
        self.load_calls = 0
        self.unload_calls = 0
        self.generate_calls: list[str] = []
        self.started = threading.Event()

    def available(self) -> bool:
        return True

    def validate(self, model: LocalModel) -> tuple[str, ...]:
        return ()

    def validate_configuration(self, config: RuntimeConfig) -> ValidatedRuntimeConfig:
        return ValidatedRuntimeConfig(
            requested=config, effective={"cpu_threads": config.cpu_threads}, valid=True
        )

    def classify_configuration_change(
        self, current: RuntimeConfig, candidate: RuntimeConfig
    ) -> RuntimeConfigurationChangeAssessment:
        changed = tuple(
            name
            for name in RuntimeConfig.model_fields
            if getattr(current, name) != getattr(candidate, name)
        )
        return RuntimeConfigurationChangeAssessment(
            change=(
                RuntimeConfigurationChange.LIVE_SUPPORTED
                if not changed
                else RuntimeConfigurationChange.RESTART_REQUIRED
            ),
            changed_fields=changed,
            reason="instrumented runtime requires a process restart for changes",
        )

    def load(self, model: LocalModel) -> None:
        self.load_calls += 1
        if self.fail_load:
            raise RuntimeError(f"load failed for {self.identity}")
        self.loaded = True

    def generate(self, request: GenerationRequest) -> GenerationResult:
        if not self.loaded:
            raise RuntimeError("generation attempted on an unloaded runtime")
        self.generate_calls.append(request.prompt)
        self.started.set()
        self.gate.wait(2)
        return GenerationResult("ok", 1, 1, 0.001, 1.0)

    def stream(self, request: GenerationRequest):
        yield "ok"

    def cancel(self) -> bool:
        self.gate.set()
        return True

    def health_check(self) -> bool:
        return self.loaded

    def stop(self) -> None:
        self.unload()

    def unload(self) -> None:
        self.unload_calls += 1
        self.loaded = False

    def metadata(self) -> RuntimeMetadata:
        return RuntimeMetadata(
            runtime_id="instrumented",
            version="test",
            executable="instrumented",
            capabilities=(),
            loaded_model=self.identity if self.loaded else None,
            lifecycle_state="ready" if self.loaded else "stopped",
            effective_configuration={
                "process_identity": self.identity,
                "cpu_threads": self.cpu_threads,
            },
        )


def _config(*, threads: int = 1) -> RuntimeConfig:
    return RuntimeConfig(model_id="test", model_path=Path("model.gguf"), cpu_threads=threads)


def _wait(
    session: ManagedRuntimeSession, request_id: str, state: RequestState, timeout: float = 2.0
):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        request = session.status(request_id)
        if request is not None and request.state == state:
            return request
        time.sleep(0.005)
    raise AssertionError(f"{request_id} did not reach {state}")


def _session(runtime: InstrumentedRuntime, factory, *, idle_timeout: float = 1.0):
    session = ManagedRuntimeSession(
        runtime,
        LocalModel("test", Path("model.gguf")),
        ResourcePolicy(
            safety_reserve_bytes=0,
            max_pending=4,
            idle_timeout_seconds=idle_timeout,
            idle_unload_cooldown_seconds=0,
        ),
        available_bytes=10_000,
        runtime_factory=factory,
        runtime_config=_config(),
    )
    session.start()
    return session


def test_idle_timeout_unloads_inactive_runtime_and_reloads_for_eligible_work():
    first = InstrumentedRuntime("p1")
    created = [first]

    def factory(config: RuntimeConfig):
        runtime = InstrumentedRuntime(f"p{len(created) + 1}", cpu_threads=config.cpu_threads)
        created.append(runtime)
        return runtime

    session = _session(first, factory)
    assert session.maintain(now=time.monotonic() + 2)
    assert first.unload_calls == 1
    assert not first.loaded
    assert session.lifecycle_status()["resident"] is False

    request = SessionRequest("reload", GenerationRequest("reload"), 1)
    assert session.submit(request) == RequestState.ADMITTED
    _wait(session, "reload", RequestState.COMPLETED)
    assert len(created) == 2
    assert created[-1].loaded
    assert created[-1].generate_calls == ["reload"]
    assert session.lifecycle_status()["resident"] is True
    session.shutdown()


def test_active_generation_and_eligible_pending_work_prevent_idle_unload():
    gate = threading.Event()
    runtime = InstrumentedRuntime("p1", gate=gate)
    session = _session(runtime, lambda config: InstrumentedRuntime("replacement"))
    assert (
        session.submit(SessionRequest("active", GenerationRequest("active"), 1))
        == RequestState.ADMITTED
    )
    assert runtime.started.wait(1)
    assert not session.maintain(now=time.monotonic() + 100)
    assert runtime.loaded
    assert (
        session.submit(SessionRequest("pending", GenerationRequest("pending"), 1))
        == RequestState.ADMITTED
    )
    gate.set()
    _wait(session, "active", RequestState.COMPLETED)
    _wait(session, "pending", RequestState.COMPLETED)
    session.shutdown()


def test_pressure_requests_safe_boundary_unload_without_waiting_for_idle_timeout():
    runtime = InstrumentedRuntime("p1")
    session = _session(runtime, lambda config: InstrumentedRuntime("p2"), idle_timeout=600)
    assert session.maintain(pressure=True)
    assert runtime.unload_calls == 1
    assert session.lifecycle_status()["resident"] is False
    session.shutdown()


def test_restart_waits_for_safe_boundary_and_preserves_pending_request_deadline():
    gate = threading.Event()
    first = InstrumentedRuntime("p1", gate=gate)
    created = [first]

    def factory(config: RuntimeConfig):
        runtime = InstrumentedRuntime("p2", cpu_threads=config.cpu_threads)
        created.append(runtime)
        return runtime

    session = _session(first, factory, idle_timeout=0)
    assert (
        session.submit(SessionRequest("active", GenerationRequest("active"), 1))
        == RequestState.ADMITTED
    )
    assert first.started.wait(1)
    pending = SessionRequest(
        "pending", GenerationRequest("pending"), 1, deadline_monotonic=time.monotonic() + 1
    )
    assert session.submit(pending) == RequestState.ADMITTED
    outcome: list[bool] = []
    restart = threading.Thread(
        target=lambda: outcome.append(session.request_restart(_config(threads=2)))
    )
    restart.start()
    time.sleep(0.03)
    assert restart.is_alive(), "restart must not stop a runtime during active generation"
    assert first.unload_calls == 0
    gate.set()
    restart.join(2)
    assert outcome == [True]
    _wait(session, "active", RequestState.COMPLETED)
    _wait(session, "pending", RequestState.COMPLETED)
    assert first.unload_calls == 1
    assert len(created) == 2
    status = session.lifecycle_status()
    assert status["runtime_process_identity"] == "p2"
    assert status["effective_configuration"]["cpu_threads"] == 2
    session.shutdown()


def test_failed_restart_rolls_back_to_previous_verified_runtime():
    first = InstrumentedRuntime("p1")
    created = [first]

    def factory(config: RuntimeConfig):
        runtime = (
            InstrumentedRuntime("bad", fail_load=True)
            if config.cpu_threads == 2
            else InstrumentedRuntime("rollback", cpu_threads=config.cpu_threads)
        )
        created.append(runtime)
        return runtime

    session = _session(first, factory, idle_timeout=0)
    assert not session.request_restart(_config(threads=2))
    status = session.lifecycle_status()
    assert status["state"] == "ready"
    assert status["runtime_process_identity"] == "rollback"
    assert status["last_restart_error"] is not None
    assert (
        session.submit(SessionRequest("after-rollback", GenerationRequest("ok"), 1))
        == RequestState.ADMITTED
    )
    _wait(session, "after-rollback", RequestState.COMPLETED)
    session.shutdown()


def test_failed_restart_and_failed_rollback_enters_explicit_safe_failure():
    first = InstrumentedRuntime("p1")

    def factory(config: RuntimeConfig):
        return InstrumentedRuntime("failed", fail_load=True)

    session = _session(first, factory, idle_timeout=0)
    assert not session.request_restart(_config(threads=2))
    status = session.lifecycle_status()
    assert status["state"] == "failed"
    assert status["accepting_requests"] is False
    rejected = SessionRequest("unsafe", GenerationRequest("unsafe"), 1)
    assert session.submit(rejected) == RequestState.REJECTED
    assert rejected.error == "runtime lifecycle is failed"
    session.shutdown()


def test_monitor_is_rebound_to_verified_replacement_runtime_identity():
    first = InstrumentedRuntime("p1")
    first.process = SimpleNamespace(pid=1001)
    monitor = ResourceMonitor(runtime_pid=None)

    def factory(config: RuntimeConfig):
        replacement = InstrumentedRuntime("p2", cpu_threads=config.cpu_threads)
        replacement.process = SimpleNamespace(pid=1002)
        return replacement

    session = _session(first, factory, idle_timeout=0)
    session.set_runtime_rebind_callback(monitor.rebind_runtime_pid)
    assert monitor.runtime_pid == 1001
    assert session.request_restart(_config(threads=2))
    assert monitor.runtime_pid == 1002
    session.shutdown()


def test_shutdown_cancellation_and_restart_do_not_overlap_runtime_operations():
    gate = threading.Event()
    runtime = InstrumentedRuntime("p1", gate=gate)
    session = _session(runtime, lambda config: InstrumentedRuntime("p2"), idle_timeout=0)
    assert (
        session.submit(SessionRequest("active", GenerationRequest("active"), 1))
        == RequestState.ADMITTED
    )
    assert runtime.started.wait(1)
    restart_result: list[bool] = []
    restart = threading.Thread(
        target=lambda: restart_result.append(session.request_restart(_config(threads=2)))
    )
    restart.start()
    assert session.cancel("active")
    gate.set()
    restart.join(2)
    session.shutdown()
    assert not restart.is_alive()
    assert runtime.unload_calls <= 1


def test_manual_disable_blocks_stale_autonomous_idle_or_restart_work():
    first = InstrumentedRuntime("p1")
    created = [first]

    def factory(config: RuntimeConfig):
        runtime = InstrumentedRuntime("p2")
        created.append(runtime)
        return runtime

    session = _session(first, factory)
    session.set_autonomous_lifecycle_enabled(False)
    assert not session.maintain(now=time.monotonic() + 100)
    assert not session.request_restart(_config(threads=2), autonomous=True)
    assert first.loaded
    assert len(created) == 1
    session.shutdown()
