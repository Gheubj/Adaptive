from __future__ import annotations

import json
import os
import signal
from pathlib import Path

from pydantic import ValidationError

from adaptive_local.errors import ModelNotFoundError, RuntimeUnavailableError
from adaptive_local.models import LocalModel
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.errors import InvalidRuntimeConfigurationError
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter
from adaptive_local.runtimes.schemas import RuntimeConfig


def main() -> None:
    runtime_path = Path(os.environ["ADAPTIVE_PHASE3_RUNTIME"])
    model_path = Path(os.environ["ADAPTIVE_PHASE3_MODEL"])
    output = Path(os.environ["ADAPTIVE_PHASE3_OUTPUT"])
    results: dict[str, object] = {}

    missing_runtime = LlamaCppAdapter(Path("/definitely/missing/llama-server"))
    results["invalid_runtime_path"] = {
        "available": missing_runtime.available(),
        "state": missing_runtime.lifecycle.state.value,
    }

    try:
        RuntimeConfig(model_id="x", model_path=model_path, cpu_threads=0)
    except ValidationError as error:
        results["invalid_configuration"] = {"rejected": True, "error": error.errors()[0]["type"]}

    valid = RuntimeConfig(model_id="x", model_path=model_path, cpu_threads=1)
    adapter = LlamaCppAdapter(runtime_path)
    try:
        adapter.validate_configuration(valid.model_copy(update={"runtime_id": "unknown"}))
    except InvalidRuntimeConfigurationError as error:
        results["unknown_runtime_parameter"] = {"rejected": True, "code": error.code}

    missing = LocalModel(
        model_id="missing",
        path=Path("/definitely/missing/model.gguf"),
        family="test",
        parameters=1,
        quantization="test",
        license="test",
        context_length=128,
    )
    try:
        adapter.load(missing)
    except ModelNotFoundError as error:
        results["missing_model"] = {"rejected": True, "type": type(error).__name__}

    model = LocalModel(
        model_id="qwen2.5-0.5b-instruct-q4km",
        path=model_path,
        family="Qwen2.5",
        parameters=500_000_000,
        quantization="Q4_K_M",
        license="Apache-2.0",
        context_length=32768,
    )
    adapter.load(model)
    assert adapter.process is not None
    pid = adapter.process.pid
    os.killpg(pid, signal.SIGTERM)
    adapter.process.wait(10)
    results["unexpected_process_exit"] = {
        "pid": pid,
        "returncode": adapter.process.returncode,
        "health_after_exit": adapter.health_check(),
    }
    try:
        adapter.generate(GenerationRequest("ok"))
    except RuntimeUnavailableError as error:
        results["request_after_exit"] = {"rejected": True, "type": type(error).__name__}
    finally:
        adapter.unload()
    results["cleanup"] = {"state": adapter.lifecycle.state.value, "process": adapter.process}

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
