from __future__ import annotations

from pathlib import Path

from adaptive_local.runtimes.factory import create_runtime_adapter
from adaptive_local.runtimes.ik_llamacpp import IkLlamaCppAdapter


def test_factory_exposes_ik_adapter_without_claiming_host_verification(tmp_path: Path) -> None:
    executable = tmp_path / "llama-server"
    executable.write_text("runtime")
    executable.chmod(0o755)
    adapter = create_runtime_adapter("ik_llama.cpp", executable)
    assert isinstance(adapter, IkLlamaCppAdapter)
    assert adapter.metadata().runtime_id == "ik_llama.cpp"


def test_factory_preserves_explicit_runtime_thread_and_context_settings(tmp_path: Path) -> None:
    executable = tmp_path / "llama-server"
    executable.write_text("runtime")
    executable.chmod(0o755)

    for runtime_id in ("llama.cpp", "ik_llama.cpp"):
        adapter = create_runtime_adapter(runtime_id, executable, threads=1, context_length=2048)

        assert adapter.threads == 1
        assert adapter.context_length == 2048
