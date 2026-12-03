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
