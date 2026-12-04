"""Explicit Phase 8 external-GPU validation protocol.

It accepts only a reviewed local GGUF and llama-server. It never downloads files,
changes drivers, uploads telemetry, or runs an unsafe placement. ``--execute``
requires affirmative consent.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
import sys
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from adaptive_local.hardware import inspect_hardware
from adaptive_local.models import LocalModel
from adaptive_local.placement import PlacementPlanner, PlacementStatus, verify_cuda_runtime
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter

PROTOCOL_ID = "phase8-external-placement-paired-v1"
PROMPT = "Explain, in three concise sentences, why reproducible benchmarks need paired blocks."
BLOCKS, SEED = 8, 8042
REDACTED_KEYS = {"hostname", "host", "username", "user", "home", "path", "executable"}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the explicit Adaptive Phase 8 GPU protocol")
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--device", required=True)
    parser.add_argument("--gpu-layers", type=int, required=True)
    parser.add_argument("--context-size", type=int, default=2048)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--output", type=Path, default=Path("Adaptive-Results"))
    parser.add_argument("--execute", action="store_true", help="perform bounded local inference")
    parser.add_argument(
        "--yes", action="store_true", help="record explicit non-interactive consent"
    )
    parser.add_argument("--blocks", type=int, default=BLOCKS)
    parser.add_argument("--confirmation-blocks", type=int, default=1)
    return parser


def _write(root: Path, name: str, payload: object) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")


def _jsonl(root: Path, name: str, rows: list[dict[str, Any]]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / name).write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))


def paired_orders(blocks: int = BLOCKS, seed: int = SEED) -> tuple[tuple[str, str], ...]:
    """Freeze balanced AB/BA order: each block has CPU and CUDA exactly once."""
    if blocks <= 0 or blocks % 2:
        raise ValueError("paired blocks must be a positive even number")
    order = ["AB"] * (blocks // 2) + ["BA"] * (blocks // 2)
    random.Random(seed).shuffle(order)
    return tuple(("cpu", "cuda") if item == "AB" else ("cuda", "cpu") for item in order)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _snapshot(profile: object) -> dict[str, int | None]:
    snap = profile.snapshot
    gpu = next((item for item in profile.gpus if item.device_id), None)
    return {
        "available_ram_bytes": getattr(snap, "available_ram_bytes", None),
        "available_vram_bytes": getattr(gpu, "available_vram_bytes", None) if gpu else None,
        "used_vram_bytes": getattr(gpu, "used_vram_bytes", None) if gpu else None,
    }


def _adapter(args: argparse.Namespace, kind: str) -> LlamaCppAdapter:
    return LlamaCppAdapter(
        args.runtime,
        threads=args.threads,
        context_length=args.context_size,
        backend="cuda" if kind == "cuda" else "cpu",
        device_ids=(args.device,) if kind == "cuda" else (),
        gpu_layers=args.gpu_layers if kind == "cuda" else 0,
        # The mandatory real verification probe below supplies the evidence.
        cuda_verified=kind == "cuda",
    )


def _run_sample(
    adapter: LlamaCppAdapter, model: LocalModel, kind: str, block: int, profile: object
) -> dict[str, Any]:
    """Use one owned runtime at a time and always unload it, including on failure."""
    before = _snapshot(profile)
    loaded_at = time.perf_counter()
    try:
        adapter.load(model)
        cold_load = time.perf_counter() - loaded_at
        result = adapter.generate_stream_measured(
            GenerationRequest(PROMPT, max_tokens=64, temperature=0, timeout_seconds=120)
        )
        effective = adapter.metadata().effective_configuration or {}
        tokens = result.generated_tokens
        decode = (
            result.elapsed_seconds - result.first_content_seconds
            if result.first_content_seconds
            else None
        )
        tpot = decode / (tokens - 1) if decode and tokens and tokens > 1 else None
        after = _snapshot(profile)
        row: dict[str, Any] = {
            "protocol": PROTOCOL_ID,
            "block": block,
            "placement": kind,
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "cold_load_seconds": cold_load,
            "ttft_seconds": result.first_content_seconds,
            "tpot_seconds": tpot,
            "prefill_tokens_per_second": result.prompt_tokens_per_second,
            "decode_tokens_per_second": 1 / tpot if tpot else None,
            "end_to_end_seconds": result.elapsed_seconds,
            "prompt_tokens": result.prompt_tokens,
            "generated_tokens": tokens,
            "quality_nonempty": bool(result.text.strip()),
            "observed_gpu_layers": effective.get("observed_gpu_layers"),
            "configured_gpu_layers": effective.get("gpu_layers"),
            "ram_before_bytes": before["available_ram_bytes"],
            "ram_after_bytes": after["available_ram_bytes"],
            "vram_before_bytes": before["available_vram_bytes"],
            "vram_after_bytes": after["available_vram_bytes"],
        }
        finite = all(
            value is None or (isinstance(value, (float, int)) and math.isfinite(value))
            for key, value in row.items()
            if key.endswith(("_seconds", "_per_second"))
        )
        if not finite or not row["quality_nonempty"]:
            raise RuntimeError("invalid metrics or empty benchmark response")
        if kind == "cuda" and not isinstance(row["observed_gpu_layers"], int):
            raise RuntimeError("GPU runtime did not provide effective layer-placement diagnostics")
        return row
    finally:
        adapter.unload()


def _mean_ci(values: list[float]) -> tuple[float, tuple[float, float]]:
    mean = statistics.fmean(values)
    margin = 1.96 * statistics.stdev(values) / len(values) ** 0.5 if len(values) > 1 else 0.0
    return mean, (mean - margin, mean + margin)


def paired_analysis(rows: list[dict[str, Any]], blocks: int = BLOCKS) -> dict[str, Any]:
    by_block: dict[int, dict[str, float]] = {}
    for row in rows:
        if row.get("placement") not in {"cpu", "cuda"}:
            continue
        block, latency = row.get("block"), row.get("end_to_end_seconds")
        if not isinstance(block, int) or not isinstance(latency, (int, float)):
            raise RuntimeError("malformed paired measurement")
        by_block.setdefault(block, {})[str(row["placement"])] = float(latency)
    if len(by_block) != blocks or any(set(pair) != {"cpu", "cuda"} for pair in by_block.values()):
        raise RuntimeError("each paired block must contain exactly one CPU and CUDA sample")
    diff = [by_block[index]["cpu"] - by_block[index]["cuda"] for index in sorted(by_block)]
    mean, interval = _mean_ci(diff)
    return {
        "direction": "cpu_end_to_end_seconds_minus_cuda_end_to_end_seconds",
        "samples": blocks,
        "mean_seconds": mean,
        "ci95_seconds": interval,
        "per_block_seconds": diff,
        "interpretation": "positive values favor CUDA only for this exact hardware/workload",
    }


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _sanitize(item) for key, item in value.items() if key.lower() not in REDACTED_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize(item) for item in value]
    if isinstance(value, str):
        return value.replace(str(Path.home()), "<redacted-home>")
    return value


def archive_results(root: Path, destination: Path) -> Path:
    """Archive only allowlisted sanitized reports; never a model, binary, or local path."""
    allowed = {
        "environment.json",
        "protocol.json",
        "measurements.jsonl",
        "summary.json",
        "failure.json",
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(allowed & {item.name for item in root.iterdir()}):
            source = root / name
            if source.suffix == ".jsonl":
                payload = [json.loads(line) for line in source.read_text().splitlines() if line]
                content = "".join(
                    json.dumps(_sanitize(row), sort_keys=True) + "\n" for row in payload
                )
            else:
                content = (
                    json.dumps(_sanitize(json.loads(source.read_text())), indent=2, sort_keys=True)
                    + "\n"
                )
            archive.writestr(name, content)
    return destination


def _consent(args: argparse.Namespace) -> bool:
    if not args.execute:
        return False
    if args.yes:
        return True
    if not sys.stdin.isatty():
        raise RuntimeError("--execute in non-interactive mode requires --yes")
    return input("Run the bounded local CPU/CUDA experiment? Type YES: ").strip() == "YES"


def _preflight_configuration(args: argparse.Namespace, kind: str) -> object:
    """Refresh resource state immediately before every owned runtime configuration."""
    profile = inspect_hardware(Path("."), args.runtime, refresh=True, cache_path=None)
    plan = PlacementPlanner().plan(args.model, profile, context_size=args.context_size)
    candidate = next(
        (
            item
            for item in plan.candidates
            if (kind == "cpu" and item.backend == "cpu")
            or (kind == "cuda" and item.backend == "cuda")
        ),
        None,
    )
    if candidate is None or candidate.status == PlacementStatus.REJECTED:
        if kind == "cuda" and any(
            "not runtime-verified" in detail
            for item in plan.candidates
            for detail in item.explanation
        ):
            # A real CUDA probe below is exactly what supplies the missing evidence.
            # Do not bypass a resource rejection or unknown estimate.
            gpu = next((item for item in profile.gpus if item.device_id == args.device), None)
            if (
                gpu is not None
                and gpu.available_vram_bytes is not None
                and profile.available_ram_bytes >= args.model.stat().st_size + 1024**3
                and gpu.available_vram_bytes >= 1024**3
            ):
                return profile
        raise RuntimeError(f"resource preflight rejected {kind} configuration")
    return profile


def main() -> int:
    args = _parser().parse_args()
    if not args.model.is_file() or args.model.suffix.lower() != ".gguf":
        raise SystemExit("--model must be an existing GGUF file")
    if not args.runtime.is_file() or args.gpu_layers <= 0 or args.threads <= 0:
        raise SystemExit("runtime, positive --gpu-layers, and positive --threads are required")
    if args.blocks != BLOCKS:
        raise SystemExit(f"the frozen protocol requires exactly {BLOCKS} paired blocks")
    profile = inspect_hardware(Path("."), args.runtime, refresh=True, cache_path=None)
    plan = PlacementPlanner().plan(args.model, profile, context_size=args.context_size)
    _write(args.output, "environment.json", _sanitize(profile.model_dump(mode="json")))
    _write(args.output, "placement-plan.json", plan.model_dump(mode="json"))
    _write(
        args.output,
        "protocol.json",
        {
            "identity": PROTOCOL_ID,
            "paired_blocks": BLOCKS,
            "random_seed": SEED,
            "prompt_sha256": hashlib.sha256(PROMPT.encode()).hexdigest(),
            "context_size": args.context_size,
            "threads": args.threads,
            "model_sha256": _sha256(args.model),
            "same_model_bytes": True,
            "one_runtime_resident": True,
            "confirmation_blocks": args.confirmation_blocks,
        },
    )
    if not _consent(args):
        archive_results(args.output, args.output.parent / "Adaptive-Results.zip")
        print("PREFLIGHT COMPLETE: no inference was run; consent is required for --execute")
        return 0
    cuda = next(
        (
            item
            for item in plan.candidates
            if item.backend == "cuda" and item.status != PlacementStatus.REJECTED
        ),
        None,
    )
    if cuda is None and not any(
        "not runtime-verified" in detail
        for item in plan.candidates
        for detail in item.explanation
    ):
        _write(
            args.output, "failure.json", {"status": "rejected", "reason": "no safe CUDA candidate"}
        )
        archive_results(args.output, args.output.parent / "Adaptive-Results.zip")
        return 2
    model = LocalModel(model_id=args.model.stem, path=args.model, file_sha256=_sha256(args.model))
    rows: list[dict[str, Any]] = []
    try:
        cuda_evidence = verify_cuda_runtime(
            _adapter(args, "cuda"),
            model,
            _preflight_configuration(args, "cuda"),
            device_id=args.device,
            gpu_layers=args.gpu_layers,
        )
        for block, order in enumerate(paired_orders(), start=1):
            for kind in order:
                rows.append(
                    _run_sample(
                        _adapter(args, kind),
                        model,
                        kind,
                        block,
                        _preflight_configuration(args, kind),
                    )
                )
        for index in range(args.confirmation_blocks):
            for kind in ("cuda", "cpu"):
                rows.append(
                    {
                        **_run_sample(
                            _adapter(args, kind),
                            model,
                            kind,
                            BLOCKS + index + 1,
                            _preflight_configuration(args, kind),
                        ),
                        "confirmation": True,
                    }
                )
        _jsonl(args.output, "measurements.jsonl", rows)
        _write(
            args.output,
            "summary.json",
            {
                "status": "completed",
                "cuda_verification": cuda_evidence.model_dump(mode="json"),
                "paired_latency": paired_analysis(rows[: BLOCKS * 2]),
                "fallback": (
                    "No induced runtime crash is performed; CPU fallback is used only after a "
                    "genuine CUDA failure."
                ),
                "resource_rejection": (
                    "Unsafe planner candidates were rejected before runtime load."
                ),
            },
        )
    except KeyboardInterrupt:
        _write(
            args.output, "failure.json", {"status": "cancelled", "reason": "operator cancellation"}
        )
        return 130
    except Exception as error:
        _write(
            args.output,
            "failure.json",
            {"status": "failed", "error": f"{type(error).__name__}: {error}"},
        )
        return 1
    finally:
        archive_results(args.output, args.output.parent / "Adaptive-Results.zip")
    print(f"VALIDATION COMPLETE: sanitized archive {args.output.parent / 'Adaptive-Results.zip'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
