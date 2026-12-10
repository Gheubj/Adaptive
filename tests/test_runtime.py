import subprocess
from unittest.mock import Mock

import pytest

from adaptive_local.errors import (
    InferenceTimeoutError,
    RuntimeCrashedError,
    RuntimeUnavailableError,
)
from adaptive_local.models import LocalModel
from adaptive_local.resources.ownership import OwnedProcess
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter
from adaptive_local.runtimes.schemas import LifecycleState


class Response:
    status_code = 200

    def json(self):
        return {
            "choices": [{"message": {"content": "ok"}}],
            "usage": {"prompt_tokens": 2, "completion_tokens": 1},
            "timings": {"predicted_per_second": 10.0},
        }


class StreamResponse:
    status_code = 200

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def iter_lines(self):
        yield 'data: {"choices":[{"delta":{"content":"o"}}]}'
        yield 'data: {"choices":[{"delta":{"content":"k"}}]}'
        yield "data: [DONE]"


def setup_runtime(tmp_path):
    executable = tmp_path / "llama-server"
    executable.write_text("binary")
    executable.chmod(0o755)
    model_path = tmp_path / "model.gguf"
    model_path.write_text("weights")
    return LlamaCppAdapter(executable), LocalModel("model", model_path)


def mock_owned_process(monkeypatch):
    owned = OwnedProcess(pid=12345, create_time=1.0, process_group_id=None)
    monkeypatch.setattr(
        "adaptive_local.resources.ownership.OwnedProcessRegistry.register",
        lambda _self, _process: owned,
    )
    monkeypatch.setattr(
        "adaptive_local.resources.ownership.OwnedProcessRegistry.validate",
        lambda _self, _owned: True,
    )


def test_runtime_validate_metadata_and_generate(tmp_path, monkeypatch):
    runtime, model = setup_runtime(tmp_path)
    process = Mock()
    process.poll.return_value = None
    mock_owned_process(monkeypatch)
    monkeypatch.setattr("subprocess.Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(
        "adaptive_local.runtimes.llamacpp.adapter._free_loopback_port", lambda: 18080
    )
    monkeypatch.setattr("httpx.get", lambda *args, **kwargs: Response())
    monkeypatch.setattr("httpx.post", lambda *args, **kwargs: Response())
    runtime.load(model)
    result = runtime.generate(GenerationRequest("hello"))
    assert result.text == "ok"
    assert result.generated_tokens == 1
    monkeypatch.setattr("httpx.stream", lambda *args, **kwargs: StreamResponse())
    assert "".join(runtime.stream(GenerationRequest("hello"))) == "ok"
    runtime.unload()
    process.terminate.assert_called_once()


def test_runtime_sends_cache_prompt_only_when_explicitly_enabled(tmp_path):
    executable = tmp_path / "llama-server"
    executable.write_text("binary")
    model_path = tmp_path / "model.gguf"
    model_path.write_text("weights")
    model = LocalModel("model", model_path)
    request = GenerationRequest("shared prefix")

    standard = LlamaCppAdapter(executable)
    standard.model = model
    standard.process = Mock()
    standard.process.poll.return_value = None
    cached = LlamaCppAdapter(executable, cache_prompt=True)
    cached.model = model
    cached.process = Mock()
    cached.process.poll.return_value = None

    assert standard._payload(request, stream=False)["cache_prompt"] is False
    assert cached._payload(request, stream=False)["cache_prompt"] is True


def test_runtime_reports_crash_during_load(tmp_path, monkeypatch):
    runtime, model = setup_runtime(tmp_path)
    process = Mock()
    process.poll.return_value = 2
    mock_owned_process(monkeypatch)
    process.stderr.read.return_value = "bad model"
    monkeypatch.setattr("subprocess.Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(
        "adaptive_local.runtimes.llamacpp.adapter._free_loopback_port", lambda: 18080
    )
    with pytest.raises(RuntimeCrashedError, match="bad model"):
        runtime.load(model)


def test_runtime_load_timeout_cleans_up(tmp_path, monkeypatch):
    runtime, model = setup_runtime(tmp_path)
    runtime.load_timeout_seconds = 0.001
    process = Mock()
    process.poll.return_value = None
    mock_owned_process(monkeypatch)
    monkeypatch.setattr("subprocess.Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(
        "adaptive_local.runtimes.llamacpp.adapter._free_loopback_port", lambda: 18080
    )

    def unavailable(*args, **kwargs):
        import httpx

        raise httpx.ConnectError("not ready")

    monkeypatch.setattr("httpx.get", unavailable)
    with pytest.raises(InferenceTimeoutError):
        runtime.load(model)
    process.terminate.assert_called_once()


def test_registration_failure_cleans_direct_child_handle(tmp_path, monkeypatch):
    runtime, model = setup_runtime(tmp_path)
    process = Mock()
    process.poll.return_value = None
    monkeypatch.setattr("subprocess.Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(
        "adaptive_local.runtimes.llamacpp.adapter._free_loopback_port", lambda: 18080
    )
    monkeypatch.setattr(
        "adaptive_local.resources.ownership.OwnedProcessRegistry.register",
        lambda _self, _process: (_ for _ in ()).throw(ValueError("identity unavailable")),
    )
    with pytest.raises(RuntimeUnavailableError, match="could not establish"):
        runtime.load(model)
    process.terminate.assert_called_once()
    process.wait.assert_called_once_with(timeout=5)


def test_registration_failure_keeps_direct_handle_on_cleanup_timeout(tmp_path, monkeypatch):
    runtime, model = setup_runtime(tmp_path)
    process = Mock()
    process.poll.return_value = None
    process.wait.side_effect = subprocess.TimeoutExpired("llama-server", 5)
    monkeypatch.setattr("subprocess.Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(
        "adaptive_local.runtimes.llamacpp.adapter._free_loopback_port", lambda: 18080
    )
    monkeypatch.setattr(
        "adaptive_local.resources.ownership.OwnedProcessRegistry.register",
        lambda _self, _process: (_ for _ in ()).throw(ValueError("identity unavailable")),
    )
    with pytest.raises(RuntimeUnavailableError, match="cleanup incomplete"):
        runtime.load(model)
    assert runtime.process is process
    assert runtime._registration_cleanup_error is not None
    process.wait.side_effect = None
    runtime.unload()
    assert runtime.process is None
    assert process.terminate.call_count == 2


def test_runtime_unload_recovers_after_unexpected_process_exit(tmp_path):
    runtime, _model = setup_runtime(tmp_path)
    process = Mock()
    process.poll.return_value = 9
    runtime.process = process
    runtime.lifecycle.transition(LifecycleState.STARTING)
    runtime.lifecycle.transition(LifecycleState.READY)
    runtime.unload()
    assert runtime.lifecycle.state == LifecycleState.STOPPED


def test_runtime_unload_recovers_from_interrupted_start(tmp_path):
    runtime, _model = setup_runtime(tmp_path)
    runtime.lifecycle.transition(LifecycleState.STARTING)
    runtime.unload()
    assert runtime.lifecycle.state == LifecycleState.STOPPED
    assert runtime.process is None


def test_stream_terminal_usage_is_captured_and_reset(tmp_path, monkeypatch):
    runtime, model = setup_runtime(tmp_path)
    process = Mock()
    process.poll.return_value = None
    mock_owned_process(monkeypatch)
    monkeypatch.setattr("subprocess.Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(
        "adaptive_local.runtimes.llamacpp.adapter._free_loopback_port", lambda: 18080
    )
    monkeypatch.setattr("httpx.get", lambda *args, **kwargs: Response())
    runtime.load(model)

    class WithUsage(StreamResponse):
        def iter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"ok"}}],"usage":null}'
            yield 'data: {"choices":[{"finish_reason":"stop","delta":{}}]}'
            yield 'data: {"choices":[],"usage":{"prompt_tokens":12,"completion_tokens":2}}'
            yield "data: [DONE]"

    monkeypatch.setattr("httpx.stream", lambda *args, **kwargs: WithUsage())
    first = list(runtime.stream_events(GenerationRequest("hello")))[-1]
    assert (first.prompt_tokens, first.generated_tokens, first.finish_reason) == (12, 2, "stop")
    monkeypatch.setattr("httpx.stream", lambda *args, **kwargs: StreamResponse())
    second = list(runtime.stream_events(GenerationRequest("hello")))[-1]
    assert second.prompt_tokens is None
    assert second.generated_tokens is None
    runtime.unload()
