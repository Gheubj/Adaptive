"""Explicit, bounded Phase 8 hardware validation runner.

It never downloads a model/runtime, changes drivers, or enables automatic placement.  Use only a
reviewed local CUDA-enabled llama-server and an existing GGUF artifact.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import psutil

from adaptive_local.hardware import inspect_hardware
from adaptive_local.models import LocalModel
from adaptive_local.placement import PlacementPlanner, verify_cuda_runtime
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run explicit Phase 8 CPU/CUDA placement validation"
    )
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--device", required=True)
    parser.add_argument("--gpu-layers", type=int, required=True)
    parser.add_argument("--context-size", type=int, default=2048)
    parser.add_argument("--output", type=Path, default=Path("phase8-placement-results"))
    parser.add_argument("--execute", action="store_true", help="perform bounded local inference")
    return parser


def _write(path: Path, name: str, payload: object) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / name).write_text(json.dumps(payload, indent=2, default=str) + "\n")


def main() -> int:
    args = _parser().parse_args()
    if not args.model.is_file() or args.model.suffix.lower() != ".gguf":
        raise SystemExit("--model must be an existing GGUF file")
    if not args.runtime.is_file():
        raise SystemExit("--runtime must be an existing reviewed llama-server executable")
    if args.gpu_layers <= 0:
        raise SystemExit("--gpu-layers must be positive")
    profile = inspect_hardware(Path("."), args.runtime, refresh=True, cache_path=None)
    plan = PlacementPlanner().plan(args.model, profile, context_size=args.context_size)
    _write(args.output, "environment.json", profile.model_dump(mode="json"))
    _write(args.output, "placement-plan.json", plan.model_dump(mode="json"))
    if not args.execute:
        print("PREFLIGHT COMPLETE: pass --execute only after reviewing placement-plan.json")
        return 0
    model = LocalModel(model_id=args.model.stem, path=args.model)
    cpu = LlamaCppAdapter(args.runtime, context_length=args.context_size)
    started = time.perf_counter()
    try:
        cpu.load(model)
        cpu_result = cpu.generate_stream_measured(
            GenerationRequest(
                "Reply with exactly: ok", max_tokens=8, temperature=0, timeout_seconds=60
            )
        )
    finally:
        cpu.unload()
    cuda = LlamaCppAdapter(
        args.runtime,
        context_length=args.context_size,
        backend="cuda",
        device_ids=(args.device,),
        gpu_layers=args.gpu_layers,
        cuda_verified=True,
    )
    try:
        evidence = verify_cuda_runtime(
            cuda, model, profile, device_id=args.device, gpu_layers=args.gpu_layers
        )
    except Exception as error:
        _write(args.output, "failure.json", {"error": f"{type(error).__name__}: {error}"})
        raise
    _write(
        args.output,
        "measurements.jsonl",
        {
            "protocol": "phase8-v1-bounded-smoke",
            "cpu": {
                "ttft": cpu_result.first_content_seconds,
                "elapsed": cpu_result.elapsed_seconds,
                "tokens": cpu_result.generated_tokens,
                "tpot": cpu_result.tokens_per_second,
            },
            "cuda_verification": evidence.model_dump(mode="json"),
            "runner_rss_bytes": psutil.Process().memory_info().rss,
            "elapsed_seconds": time.perf_counter() - started,
        },
    )
    print(f"VALIDATION COMPLETE: sanitized results in {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
