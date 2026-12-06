#!/usr/bin/env python3
"""Bounded, sanitized real mmap memory calibration on a GitHub-hosted CPU runner."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import threading
from pathlib import Path
from typing import Any

import psutil

from adaptive_local.memory import LargeModelMode, MemoryEstimator, ModelMemoryRequest
from adaptive_local.memory.engine import admission_request_from_estimate
from adaptive_local.models import LocalModel
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter

PHASE7 = Path(__file__).with_name("run_phase7_runtime_research.py")
SPEC = importlib.util.spec_from_file_location("phase7_memory", PHASE7)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Phase 7 research helpers unavailable")
phase7 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(phase7)

PROTOCOL = "phase11-mmap-memory-v2"
CONTEXTS = (512, 2048)
PROMPTS = (
    ("exact", "Reply with exactly: ok"),
    ("memory", "Explain memory safety in one concise sentence."),
)
RESERVE_BYTES = 512 * 1024**2
MEMORY_KEYS = (
    "rss_bytes",
    "pss_bytes",
    "anonymous_bytes",
    "approx_file_backed_bytes",
    "read_bytes",
    "write_bytes",
    "minor_faults",
    "major_faults",
)


def write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def _empty_snapshot() -> dict[str, None]:
    return {key: None for key in MEMORY_KEYS}


def _smaps_rollup(pid: int) -> dict[str, int | None]:
    """Linux memory evidence without retaining process paths or command lines."""
    result: dict[str, int | None] = {
        "rss_bytes": None,
        "pss_bytes": None,
        "anonymous_bytes": None,
        "approx_file_backed_bytes": None,
    }
    try:
        entries = {
            key: value
            for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines()
            if ":" in line
            for key, value in (line.split(":", 1),)
        }

        def to_bytes(name: str) -> int:
            return int(entries[name].strip().split()[0]) * 1024

        result["rss_bytes"] = to_bytes("Rss")
        result["pss_bytes"] = to_bytes("Pss")
        result["anonymous_bytes"] = to_bytes("Anonymous")
        result["approx_file_backed_bytes"] = max(
            0, int(result["rss_bytes"]) - int(result["anonymous_bytes"])
        )
    except (FileNotFoundError, KeyError, PermissionError, ValueError):
        pass
    return result


def _faults(pid: int) -> tuple[int | None, int | None]:
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().split()
        return int(fields[9]), int(fields[11])
    except (FileNotFoundError, IndexError, PermissionError, ValueError):
        return None, None


def _tree_snapshot(adapter: LlamaCppAdapter) -> dict[str, int | None]:
    process = adapter.process
    if process is None or process.poll() is not None:
        return _empty_snapshot()
    try:
        root = psutil.Process(process.pid)
        processes = [root, *root.children(recursive=True)]
    except psutil.Error:
        return _empty_snapshot()
    totals = {key: 0 for key in MEMORY_KEYS}
    observed = {key: False for key in MEMORY_KEYS}
    for item in processes:
        try:
            memory = _smaps_rollup(item.pid)
            for key in ("rss_bytes", "pss_bytes", "anonymous_bytes", "approx_file_backed_bytes"):
                if memory[key] is not None:
                    totals[key] += int(memory[key])
                    observed[key] = True
            io = item.io_counters()
            totals["read_bytes"] += io.read_bytes
            totals["write_bytes"] += io.write_bytes
            observed["read_bytes"] = observed["write_bytes"] = True
            minor, major = _faults(item.pid)
            if minor is not None:
                totals["minor_faults"] += minor
                observed["minor_faults"] = True
            if major is not None:
                totals["major_faults"] += major
                observed["major_faults"] = True
        except (psutil.Error, OSError):
            continue
    return {key: totals[key] if observed[key] else None for key in MEMORY_KEYS}


def _measure(adapter: LlamaCppAdapter, request: GenerationRequest) -> tuple[Any, dict[str, object]]:
    start, peak = _tree_snapshot(adapter), _tree_snapshot(adapter)
    stop = threading.Event()

    def sample() -> None:
        nonlocal peak
        while not stop.wait(0.02):
            current = _tree_snapshot(adapter)
            for key in ("rss_bytes", "pss_bytes", "anonymous_bytes", "approx_file_backed_bytes"):
                if isinstance(current[key], int) and (
                    not isinstance(peak[key], int) or current[key] > peak[key]
                ):
                    peak[key] = current[key]

    worker = threading.Thread(target=sample, daemon=True)
    worker.start()
    try:
        result = adapter.generate_stream_measured(request)
    finally:
        stop.set()
        worker.join(timeout=2)
    end = _tree_snapshot(adapter)
    return result, {
        "peak": peak,
        "io_and_fault_delta": {
            key: end[key] - start[key]
            if isinstance(end[key], int) and isinstance(start[key], int)
            else None
            for key in ("read_bytes", "write_bytes", "minor_faults", "major_faults")
        },
    }


def _runtime_prediction(model_size: int, context: int) -> int:
    """The transparent low-confidence allowance used by the current llama adapter."""
    return model_size + context * 1024 * 64 + RESERVE_BYTES


def _conservative_policy_evidence(model_size: int, available_ram: int) -> dict[str, object]:
    """Exercise the production memory/admission bridge on unknown architecture input."""
    request = ModelMemoryRequest(
        model_weight_bytes=model_size,
        context_tokens=max(CONTEXTS),
        available_ram_bytes=available_ram,
        compute_buffer_bytes=128 * 1024**2,
        runtime_overhead_bytes=128 * 1024**2,
        minimum_tokens_per_second=1,
    )
    estimate = MemoryEstimator().estimate(request)
    rejected = False
    try:
        admission_request_from_estimate("phase11-unknown-architecture", estimate)
    except ValueError:
        rejected = True
    plan = LargeModelMode().plan(request)
    return {
        "unknown_architecture_estimate_safe": estimate.safe_for_admission,
        "unknown_architecture_admission_rejected": rejected,
        "unknown_architecture_large_model_mode_feasible": plan.feasible,
        "reason": estimate.reason,
    }


def _analysis(rows: list[dict[str, object]]) -> dict[str, object]:
    calibration = [row for row in rows if row["dataset"] == "calibration"]
    validation = [row for row in rows if row["dataset"] == "independent_validation"]
    ratios = [
        int(row["peak_process_tree_rss_bytes"]) / int(row["predicted_peak_bytes"])
        for row in calibration
        if isinstance(row["peak_process_tree_rss_bytes"], int)
    ]
    multiplier = max(1.0, *ratios) if ratios else None
    errors: list[dict[str, float | bool]] = []
    for row in validation:
        actual, predicted = row["peak_process_tree_rss_bytes"], row["predicted_peak_bytes"]
        if isinstance(actual, int):
            errors.append(
                {
                    "absolute_error_bytes": actual - int(predicted),
                    "relative_error": actual / int(predicted) - 1,
                    "underestimated_after_calibration": bool(
                        multiplier is not None and actual > int(predicted) * multiplier
                    ),
                }
            )
    return {
        "calibration_sample_count": len(calibration),
        "independent_validation_sample_count": len(validation),
        "calibration_multiplier": multiplier,
        "validation_errors": errors,
        "underestimation_count_after_calibration": sum(
            item["underestimated_after_calibration"] for item in errors
        ),
        "limitation": (
            "the runtime predictor remains low-confidence; "
            "unknown KV shape is refused for admission"
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact-dir", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    ready, environment = phase7.preflight(args.artifact_dir)
    environment["protocol"] = PROTOCOL
    write(args.artifact_dir / "environment.json", environment)
    if not ready:
        write(args.artifact_dir / "final-status.json", {"status": "BLOCKED", "reason": "preflight"})
        return 0
    args.work_dir.mkdir(parents=True, exist_ok=True)
    binary = phase7.clone_and_build(
        "https://github.com/ggml-org/llama.cpp.git", phase7.LLAMA_REVISION, args.work_dir, "llama"
    )
    from huggingface_hub import hf_hub_download

    model_path = Path(
        hf_hub_download(
            phase7.MODEL_REPO,
            phase7.MODEL_FILE,
            revision=phase7.MODEL_REVISION,
            local_dir=args.work_dir / "model",
        )
    )
    if (
        model_path.stat().st_size != phase7.MODEL_SIZE
        or phase7.sha256(model_path) != phase7.MODEL_SHA256
    ):
        raise RuntimeError("approved model integrity verification failed")
    model = LocalModel("phase11-qwen", model_path, "Q4_K_M", file_sha256=phase7.MODEL_SHA256)
    rows: list[dict[str, object]] = []
    for context in CONTEXTS:
        for mmap in (False, True):
            adapter = LlamaCppAdapter(binary, threads=1, context_length=context, mmap=mmap)
            try:
                adapter.load(model)
                for kind, prompt in PROMPTS:
                    result, memory = _measure(
                        adapter,
                        GenerationRequest(
                            prompt, max_tokens=32, temperature=0, seed=3407, timeout_seconds=120
                        ),
                    )
                    rows.append(
                        {
                            "dataset": "calibration"
                            if context == CONTEXTS[0]
                            else "independent_validation",
                            "context": context,
                            "mmap": mmap,
                            "prompt_kind": kind,
                            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                            "predicted_peak_bytes": _runtime_prediction(phase7.MODEL_SIZE, context),
                            "prediction_evidence": (
                                "existing low-confidence llama.cpp "
                                "model-size-plus-context allowance"
                            ),
                            "peak_process_tree_rss_bytes": memory["peak"]["rss_bytes"],
                            "peak_process_tree_pss_bytes": memory["peak"]["pss_bytes"],
                            "peak_anonymous_bytes": memory["peak"]["anonymous_bytes"],
                            "peak_approx_file_backed_bytes": memory["peak"][
                                "approx_file_backed_bytes"
                            ],
                            "io_and_fault_delta": memory["io_and_fault_delta"],
                            "elapsed_seconds": result.elapsed_seconds,
                            "ttft_seconds": result.first_content_seconds,
                            "tokens_per_second": result.tokens_per_second,
                            "prompt_tokens_per_second": result.prompt_tokens_per_second,
                            "generated_tokens": result.generated_tokens,
                            "output_sha256": hashlib.sha256(result.text.encode()).hexdigest(),
                            "exact_quality_passed": result.text.strip().lower() == "ok"
                            if kind == "exact"
                            else None,
                            "output_nonempty": bool(result.text.strip()),
                        }
                    )
            finally:
                adapter.unload()
    write(args.artifact_dir / "raw-measurements.json", rows)
    write(args.artifact_dir / "analysis.json", _analysis(rows))
    write(
        args.artifact_dir / "admission-safety.json",
        _conservative_policy_evidence(phase7.MODEL_SIZE, int(environment["ram_available_bytes"])),
    )
    write(
        args.artifact_dir / "runtime.json",
        {
            "binary_sha256": phase7.sha256(binary),
            "model_sha256": phase7.MODEL_SHA256,
            "model_size": phase7.MODEL_SIZE,
            "mmap_support": "verified by real execution in this protocol",
        },
    )
    write(
        args.artifact_dir / "final-status.json",
        {"status": "COMPLETE", "protocol": PROTOCOL, "samples": len(rows), "cleanup": "finally"},
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
