from __future__ import annotations

import argparse
import json
import threading
import time
from pathlib import Path

import psutil

from adaptive_local.models import LocalModel
from adaptive_local.models.gguf import inspect_gguf
from adaptive_local.runtimes.base import GenerationRequest, StreamEventType
from adaptive_local.runtimes.errors import GenerationCancelledError
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    model = LocalModel("qwen2.5-0.5b-instruct-q4km", args.model)
    gguf = inspect_gguf(args.model)
    runtime = LlamaCppAdapter(args.runtime, threads=4, context_length=2048)
    evidence: dict[str, object] = {
        "runtime": str(args.runtime),
        "model": str(args.model),
        "gguf": gguf.model_dump(mode="json"),
    }
    runtime.load(model)
    evidence["initial_health"] = runtime.health_check()
    evidence["metadata"] = runtime.metadata().__dict__
    first_events = list(runtime.stream_events(GenerationRequest("Reply with exactly: ok", 8)))
    evidence["initial_stream"] = {
        "text": "".join(
            item.text for item in first_events if item.event_type == StreamEventType.TEXT
        ),
        "terminal": first_events[-1].event_type == StreamEventType.TERMINAL,
        "finish_reason": first_events[-1].finish_reason,
    }
    started = threading.Event()
    cancellation: dict[str, object] = {"chunks": 0, "exception": None}

    def consume() -> None:
        try:
            request = GenerationRequest(
                "Write a long numbered guide with at least one hundred detailed items.",
                512,
                timeout_seconds=120,
            )
            for event in runtime.stream_events(request):
                if event.event_type == StreamEventType.TEXT:
                    cancellation["chunks"] = int(cancellation["chunks"]) + 1
                    started.set()
        except GenerationCancelledError as error:
            cancellation["exception"] = type(error).__name__

    worker = threading.Thread(target=consume, name="phase3-cancellation")
    worker.start()
    if not started.wait(20):
        raise RuntimeError("no streamed content arrived before cancellation deadline")
    old_pid = runtime.process.pid if runtime.process else None
    cancellation["cancel_returned"] = runtime.cancel()
    worker.join(10)
    cancellation["worker_stopped"] = not worker.is_alive()
    cancellation["old_pid"] = old_pid
    cancellation["old_pid_alive"] = psutil.pid_exists(old_pid) if old_pid else None
    cancellation["state_after_cancel"] = runtime.lifecycle.state.value
    evidence["cancellation"] = cancellation
    runtime.load(model)
    recovery = runtime.generate(GenerationRequest("Reply with exactly: ok", 8))
    evidence["recovery"] = {
        "text": recovery.text,
        "prompt_tokens": recovery.prompt_tokens,
        "generated_tokens": recovery.generated_tokens,
        "health": runtime.health_check(),
    }
    recovery_pid = runtime.process.pid if runtime.process else None
    runtime.shutdown()
    time.sleep(0.2)
    evidence["shutdown"] = {
        "pid": recovery_pid,
        "pid_alive": psutil.pid_exists(recovery_pid) if recovery_pid else None,
        "state": runtime.lifecycle.state.value,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2, sort_keys=True))
    print(json.dumps(evidence, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
