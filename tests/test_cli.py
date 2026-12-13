import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from adaptive_local.cli import main as cli_main
from adaptive_local.cli.main import _parser, _run, main
from adaptive_local.config import AdaptiveConfig
from adaptive_local.models import LocalModel, ModelRegistry
from adaptive_local.resources.schemas import (
    Metric,
    MetricStatus,
    PsiSample,
    ResourcePolicy,
    ResourceSnapshot,
)
from adaptive_local.runtimes.base import GenerationResult
from adaptive_local.runtimes.errors import RuntimeNotFoundError
from adaptive_local.runtimes.intelligence import (
    RuntimeDescriptor,
    RuntimeSelectionStore,
    RuntimeSelector,
    RuntimeVerification,
)
from adaptive_local.runtimes.schemas import MemoryEstimate


def write_config(tmp_path, runtime, registry):
    path = tmp_path / "adaptive.toml"
    path.write_text(
        "[adaptive]\n"
        f"runtime_path={json.dumps(str(runtime))}\n"
        f"registry_path={json.dumps(str(registry))}\n"
    )
    return path


def test_cli_hardware_models_and_doctor(tmp_path, capsys):
    runtime = tmp_path / "llama-server"
    runtime.write_text("x")
    runtime.chmod(0o755)
    model = tmp_path / "model.gguf"
    model.write_text("x")
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"models": [{"model_id": "m", "path": str(model)}]}))
    config = write_config(tmp_path, runtime, registry)
    assert main(["--config", str(config), "doctor"]) == 0
    assert "PASS runtime" in capsys.readouterr().out
    assert main(["--config", str(config), "hardware", "inspect", "--json"]) == 0
    assert '"schema_version": "1.0"' in capsys.readouterr().out
    assert (
        main(
            [
                "--config",
                str(config),
                "hardware",
                "benchmark",
                "--json",
                "--refresh",
                "--repetitions",
                "1",
            ]
        )
        == 0
    )
    assert '"benchmark_results"' in capsys.readouterr().out
    assert main(["--config", str(config), "models", "list"]) == 0
    assert '"model_id": "m"' in capsys.readouterr().out


def test_cli_monitor_once_json(capsys):
    assert main(["monitor", "--once", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["resource_management"]["status"] == "monitoring_only"
    assert payload["resource_management"]["capabilities"]
    assert "memory_psi" in payload


def test_managed_affinity_cli_option_is_explicit_and_resource_managed_only():
    parsed = _parser().parse_args(
        [
            "run",
            "model.gguf",
            "--prompt",
            "ok",
            "--resource-management",
            "--managed-affinity-cpus",
            "0",
            "1",
        ]
    )
    assert parsed.resource_management is True
    assert parsed.managed_affinity_cpus == [0, 1]


def test_engine_selection_cli_defaults_to_verified_llama_and_accepts_explicit_engine():
    default = _parser().parse_args(["run", "model.gguf", "--prompt", "ok"])
    explicit = _parser().parse_args(
        ["run", "model.gguf", "--prompt", "ok", "--engine", "llama.cpp"]
    )
    selection = _parser().parse_args(["runtime", "select", "model.gguf", "--json"])
    assert default.engine == "auto"
    assert explicit.engine == "llama.cpp"
    assert selection.engine == "auto"


def test_runtime_select_reports_only_verified_engine_and_rejects_unknown(
    monkeypatch, tmp_path, capsys
):
    model_path = tmp_path / "model.gguf"
    model_path.write_bytes(b"GGUF")
    runtime_path = tmp_path / "llama-server"
    runtime_path.write_text("runtime")
    runtime_path.chmod(0o755)
    model = LocalModel("model", model_path, file_sha256="a" * 64)
    config = SimpleNamespace(registry_path=tmp_path / "registry.json", runtime_path=runtime_path)
    monkeypatch.setattr(cli_main, "_registry", lambda _path: ModelRegistry((model,)))
    monkeypatch.setattr(cli_main.RuntimeManager, "resolve", lambda _self, _requested: runtime_path)
    monkeypatch.setattr(
        cli_main,
        "inspect_hardware",
        lambda *_args, **_kwargs: SimpleNamespace(fingerprint=SimpleNamespace(digest="host")),
    )
    monkeypatch.setattr(
        cli_main,
        "_runtime_selector",
        lambda runtime, _cache, **_kwargs: RuntimeSelector(
            (
                RuntimeDescriptor(
                    runtime_id="llama.cpp",
                    display_name="llama.cpp",
                    executable=runtime,
                    verification=RuntimeVerification.VERIFIED,
                    version="test",
                    build_identity="test",
                    supported_platforms=("linux",),
                    supported_architectures=("x86_64",),
                    supported_formats=("gguf",),
                ),
            ),
            RuntimeSelectionStore(tmp_path / "selection.json"),
        ),
    )
    auto = _parser().parse_args(
        ["runtime", "select", "model", "--cache", str(tmp_path / "cache"), "--json"]
    )
    assert cli_main._runtime_command(auto, config) == 0
    assert json.loads(capsys.readouterr().out)["runtime_id"] == "llama.cpp"
    unknown = _parser().parse_args(
        [
            "runtime",
            "select",
            "model",
            "--cache",
            str(tmp_path / "cache"),
            "--engine",
            "ik_llama.cpp",
        ]
    )
    with pytest.raises(RuntimeNotFoundError, match="not eligible"):
        cli_main._runtime_command(unknown, config)


def _startup_snapshot(*, cpu: float = 0.0, memory: float = 0.0, available: int = 10_000):
    measured = MetricStatus.MEASURED
    return ResourceSnapshot(
        monotonic_seconds=time.monotonic(),
        cpu_percent=Metric(value=0, status=measured, source="test"),
        available_ram_bytes=Metric(value=available, status=measured, source="test"),
        swap_used_bytes=Metric(value=0, status=measured, source="test"),
        load_average_1m=Metric(value=0, status=measured, source="test"),
        cpu_psi=PsiSample(some_avg10=cpu, status=measured, source="test"),
        memory_psi=PsiSample(some_avg10=memory, status=measured, source="test"),
        io_psi=PsiSample(some_avg10=0, status=measured, source="test"),
        process_rss_bytes=Metric(value=0, status=measured, source="test"),
        process_cpu_percent=Metric(value=0, status=measured, source="test"),
    )


class _StartupAdapter:
    instances: list["_StartupAdapter"] = []

    def __init__(self, *_args, **_kwargs):
        self.process = SimpleNamespace(pid=os.getpid())
        self.generated = 0
        self.unloaded = False
        self.__class__.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.unload()

    def estimate_memory(self, _config):
        return MemoryEstimate(
            minimum_bytes=1,
            maximum_bytes=1,
            confidence="high",
            source="test",
            limitations=(),
        )

    def load(self, _model):
        return None

    def generate(self, _request):
        self.generated += 1
        return GenerationResult("ok", 1, 1, 0.001, 1000.0)

    def stream(self, _request):
        yield "ok"

    def cancel(self):
        return True

    def unload(self):
        self.unloaded = True


class _NoopMonitor:
    def __init__(self, **_kwargs):
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


class _NoProcessStartupAdapter(_StartupAdapter):
    def __init__(self, *_args, **_kwargs):
        super().__init__()
        self.process = None


def _startup_args(*, managed: bool):
    return SimpleNamespace(
        model="m",
        runtime=None,
        runtime_cache=Path("unused"),
        context_length=None,
        threads=None,
        profile=None,
        no_profile=True,
        profile_cache=Path("unused"),
        resource_management=managed,
        prompt="hello",
        max_tokens=1,
        temperature=0.0,
        seed=1,
        timeout=1.0,
        stream=False,
    )


def _configure_startup(monkeypatch, tmp_path, snapshot, *, available_hardware=2 * 1024**3):
    model_path = tmp_path / "model.gguf"
    model_path.write_bytes(b"x")
    runtime_path = tmp_path / "llama-server"
    runtime_path.write_text("test runtime")
    runtime_path.chmod(0o755)
    model = LocalModel(model_id="m", path=model_path)
    monkeypatch.setattr(cli_main, "_registry", lambda _path: ModelRegistry((model,)))
    monkeypatch.setattr(
        cli_main.RuntimeManager,
        "resolve",
        lambda _self, _requested: runtime_path,
    )
    monkeypatch.setattr(
        cli_main,
        "inspect_hardware",
        lambda *_args, **_kwargs: SimpleNamespace(
            available_ram_bytes=available_hardware, fingerprint=SimpleNamespace(digest="test")
        ),
    )
    monkeypatch.setattr(cli_main, "collect_snapshot", lambda: snapshot)
    monkeypatch.setattr(cli_main, "LlamaCppAdapter", _StartupAdapter)
    monkeypatch.setattr(cli_main, "ResourceMonitor", _NoopMonitor)
    monkeypatch.setattr(
        cli_main,
        "_runtime_selector",
        lambda runtime, _cache, **_kwargs: RuntimeSelector(
            (
                RuntimeDescriptor(
                    runtime_id="llama.cpp",
                    display_name="llama.cpp",
                    executable=runtime,
                    verification=RuntimeVerification.VERIFIED,
                    version="test",
                    build_identity="test",
                    supported_platforms=("linux",),
                    supported_architectures=("x86_64",),
                    supported_formats=("gguf",),
                ),
            ),
            RuntimeSelectionStore(tmp_path / "selection.json"),
        ),
    )
    _StartupAdapter.instances.clear()
    return model


@pytest.mark.parametrize(
    ("cpu", "expected"),
    [(0, "completed"), (12, "completed"), (30, "rejected")],
    ids=("normal", "elevated", "high"),
)
def test_managed_cli_startup_matrix_applies_real_initial_policy(
    monkeypatch, tmp_path, cpu, expected, capsys
):
    """Managed startup must use the session rather than silently running unmanaged."""
    _configure_startup(monkeypatch, tmp_path, _startup_snapshot(cpu=cpu))
    sessions = []
    real_session = cli_main.ManagedRuntimeSession

    def capture_session(*args, **kwargs):
        session = real_session(*args, **kwargs)
        sessions.append(session)
        return session

    monkeypatch.setattr(cli_main, "ManagedRuntimeSession", capture_session)
    policy = ResourcePolicy(
        enabled=False,
        safety_reserve_bytes=0,
        consecutive_enter_samples=1,
        minimum_dwell_seconds=0,
        recovery_stabilization_seconds=0,
    )
    config = AdaptiveConfig(resource_policy=policy)
    if expected == "completed":
        assert _run(_startup_args(managed=True), config) == 0
        assert capsys.readouterr().out.strip() == "ok"
    else:
        with pytest.raises(Exception, match="session admission: rejected"):
            _run(_startup_args(managed=True), config)
    assert len(sessions) == 1
    request = sessions[0].status("local-run")
    assert request is not None
    assert request.state.value == expected
    assert _StartupAdapter.instances[-1].unloaded


@pytest.mark.parametrize(
    "snapshot",
    [
        _startup_snapshot(cpu=60),
        _startup_snapshot().model_copy(
            update={
                "cpu_psi": PsiSample(
                    some_avg10=None, status=MetricStatus.UNAVAILABLE, source="test"
                )
            }
        ),
    ],
    ids=("critical", "unknown_telemetry"),
)
def test_managed_cli_refuses_unsafe_or_unknown_startup_telemetry(monkeypatch, tmp_path, snapshot):
    _configure_startup(monkeypatch, tmp_path, snapshot)
    policy = ResourcePolicy(enabled=False, safety_reserve_bytes=0, consecutive_enter_samples=1)
    with pytest.raises(Exception, match="resource policy reject"):
        _run(_startup_args(managed=True), AdaptiveConfig(resource_policy=policy))
    # The estimator object is constructed during preflight, but unsafe telemetry
    # must prevent entering the runtime context or generating a request.
    assert len(_StartupAdapter.instances) == 1
    assert _StartupAdapter.instances[0].generated == 0


def test_managed_cli_rejects_stale_initial_telemetry(monkeypatch, tmp_path):
    snapshot = _startup_snapshot().model_copy(
        update={"monotonic_seconds": max(0, time.monotonic() - 10)}
    )
    _configure_startup(monkeypatch, tmp_path, snapshot)
    policy = ResourcePolicy(enabled=False, safety_reserve_bytes=0, consecutive_enter_samples=1)
    with pytest.raises(Exception, match="session admission: rejected"):
        _run(_startup_args(managed=True), AdaptiveConfig(resource_policy=policy))
    assert _StartupAdapter.instances[-1].generated == 0
    assert _StartupAdapter.instances[-1].unloaded


def test_managed_cli_refuses_insufficient_memory_before_runtime_start(monkeypatch, tmp_path):
    _configure_startup(
        monkeypatch,
        tmp_path,
        _startup_snapshot(),
        available_hardware=1,
    )
    with pytest.raises(Exception, match="not enough currently available RAM"):
        _run(_startup_args(managed=True), AdaptiveConfig())
    assert not _StartupAdapter.instances


def test_managed_cli_never_falls_back_to_unmanaged_execution(monkeypatch, tmp_path):
    _configure_startup(monkeypatch, tmp_path, _startup_snapshot())
    monkeypatch.setattr(cli_main, "LlamaCppAdapter", _NoProcessStartupAdapter)
    _NoProcessStartupAdapter.instances.clear()
    policy = ResourcePolicy(enabled=False, safety_reserve_bytes=0, consecutive_enter_samples=1)
    with pytest.raises(RuntimeError, match="refusing unmanaged fallback"):
        _run(_startup_args(managed=True), AdaptiveConfig(resource_policy=policy))
    assert _NoProcessStartupAdapter.instances[-1].generated == 0


def test_ordinary_cli_run_remains_unmanaged_by_default(monkeypatch, tmp_path, capsys):
    _configure_startup(monkeypatch, tmp_path, _startup_snapshot())
    session_calls = []
    monkeypatch.setattr(
        cli_main, "ManagedRuntimeSession", lambda *_a, **_k: session_calls.append(True)
    )
    assert _run(_startup_args(managed=False), AdaptiveConfig()) == 0
    assert session_calls == []
    assert _StartupAdapter.instances[-1].generated == 1
    assert capsys.readouterr().out.strip() == "ok"
