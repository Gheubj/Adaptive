from __future__ import annotations

import subprocess
from unittest.mock import Mock

from runtime_contract import assert_runtime_contract
from test_runtime import Response, StreamResponse, mock_owned_process, setup_runtime

from adaptive_local.runtimes.llamacpp import LlamaCppAdapter


def test_llamacpp_adapter_obeys_shared_runtime_contract(tmp_path, monkeypatch) -> None:
    adapter, model = setup_runtime(tmp_path)
    assert isinstance(adapter, LlamaCppAdapter)
    process = Mock()
    process.poll.return_value = None
    mock_owned_process(monkeypatch)
    monkeypatch.setattr("subprocess.Popen", lambda *_args, **_kwargs: process)
    monkeypatch.setattr(
        "adaptive_local.runtimes.llamacpp.adapter._free_loopback_port", lambda: 18080
    )
    monkeypatch.setattr("httpx.get", lambda *_args, **_kwargs: Response())
    monkeypatch.setattr("httpx.post", lambda *_args, **_kwargs: Response())
    monkeypatch.setattr("httpx.stream", lambda *_args, **_kwargs: StreamResponse())
    monkeypatch.setattr(
        "subprocess.run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess([], 0, stdout="llama test"),
    )
    assert_runtime_contract(adapter, model)
    process.terminate.assert_called_once()
