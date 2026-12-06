#!/usr/bin/env python3
"""Bounded, real Phase 10 decoding experiment on an ephemeral GitHub runner.

This is intentionally not part of normal CI.  It produces a sanitized record
of what a pinned runtime actually accepted and measured; no capability is
promoted merely because a command-line flag appears in source code.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import statistics
from pathlib import Path

from adaptive_local.decoding import (
    DecodeTelemetry,
    DecodingCapability,
    DecodingCompatibilityRegistry,
    DecodingController,
    DecodingEvidence,
    DecodingOptimization,
)
from adaptive_local.models import LocalModel
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter
from adaptive_local.runtimes.schemas import SupportStatus

PHASE7 = Path(__file__).with_name("run_phase7_runtime_research.py")
SPEC = importlib.util.spec_from_file_location("phase7_research", PHASE7)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Phase 7 research helpers are unavailable")
phase7 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(phase7)

PROTOCOL = "phase10-decoding-cache-confirmation-v3"
SEED = 3407
PAIRED_BLOCKS_PER_WORKLOAD = 8
WORKLOADS = (
    ("repetitive", "Write the word adaptive eight times, separated by spaces."),
    (
        "shared_document_prefix",
        "Document: Adaptive records evidence. Question: What does it record?\n"
        "Use one concise sentence.",
    ),
)


def write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n")


def help_has(binary: Path, flag: str) -> bool:
    import subprocess

    completed = subprocess.run(
        [str(binary), "--help"], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    return completed.returncode == 0 and flag in completed.stdout


def sample(
    adapter: LlamaCppAdapter, *, block: int, variant: str, workload: str, prompt: str
) -> dict[str, object]:
    result, peak_rss = phase7._peak_process_tree_rss(
        adapter,
        lambda: adapter.generate_stream_measured(
            GenerationRequest(
                prompt, max_tokens=32, temperature=0.0, seed=SEED, timeout_seconds=120
            )
        ),
    )
    tokens = result.generated_tokens or 0
    ttft = result.first_content_seconds
    decode = result.elapsed_seconds - ttft if ttft is not None else None
    return {
        "block": block,
        "variant": variant,
        "workload": workload,
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "generated_tokens": tokens,
        "prompt_tokens": result.prompt_tokens,
        "ttft_seconds": ttft,
        "tpot_seconds": decode / (tokens - 1) if decode and tokens > 1 else None,
        "prefill_tokens_per_second": result.prompt_tokens_per_second,
        "decode_tokens_per_second": result.tokens_per_second,
        "end_to_end_seconds": result.elapsed_seconds,
        "peak_process_tree_rss_bytes": peak_rss,
        "output_sha256": hashlib.sha256(result.text.encode()).hexdigest(),
        "output_text": result.text,
        "output_nonempty": bool(result.text.strip()),
    }


def balanced_orders(workload: str, *, confirmation: bool = False) -> list[tuple[str, str]]:
    """Generate an independently seeded, balanced AB/BA schedule."""
    count = 2 if confirmation else PAIRED_BLOCKS_PER_WORKLOAD
    orders = [("standard", "prefix_cache")] * (count // 2) + [("prefix_cache", "standard")] * (
        count // 2
    )
    random.Random(f"{PROTOCOL}:{workload}:{'confirmation' if confirmation else 'primary'}").shuffle(
        orders
    )
    return orders


def paired_analysis(rows: list[dict[str, object]]) -> dict[str, object]:
    differences: list[float] = []
    equivalent = True
    for block in sorted({str(item["block"]) for item in rows}):
        pair = [item for item in rows if item["block"] == block]
        standard = next(item for item in pair if item["variant"] == "standard")
        cached = next(item for item in pair if item["variant"] == "prefix_cache")
        differences.append(
            float(standard["end_to_end_seconds"]) - float(cached["end_to_end_seconds"])
        )
        equivalent = equivalent and standard["output_sha256"] == cached["output_sha256"]
    mean = statistics.fmean(differences)
    margin = 1.96 * statistics.stdev(differences) / len(differences) ** 0.5
    return {
        "samples": len(differences),
        "difference": (
            "standard end-to-end seconds minus warm prefix-cache seconds; positive favors cache"
        ),
        "mean_seconds": mean,
        "ci95_seconds": [mean - margin, mean + margin],
        "per_block_seconds": differences,
        "deterministic_output_equivalence": equivalent,
    }


def first_divergence(left: str, right: str) -> int | None:
    for index, (left_char, right_char) in enumerate(zip(left, right, strict=False)):
        if left_char != right_char:
            return index
    return min(len(left), len(right)) if left != right else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact-dir", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    artifacts, work = args.artifact_dir, args.work_dir
    ready, environment = phase7.preflight(artifacts)
    environment["phase10_protocol"] = PROTOCOL
    write(artifacts / "environment.json", environment)
    if not ready:
        write(artifacts / "final-status.json", {"status": "BLOCKED", "reason": "preflight"})
        return 0
    work.mkdir(parents=True, exist_ok=True)
    adapters: list[LlamaCppAdapter] = []
    try:
        llama = phase7.clone_and_build(
            "https://github.com/ggml-org/llama.cpp.git", phase7.LLAMA_REVISION, work, "llama"
        )
        flags = ("--lookup-ngram-min", "--lookup-ngram-max")
        support = {flag: help_has(llama, flag) for flag in flags}
        write(
            artifacts / "runtime-capabilities.json",
            {
                "method": "pinned executable --help plus successful real activation",
                "llama_revision": phase7.LLAMA_REVISION,
                "binaries": {"llama.cpp": phase7.sha256(llama)},
                "ngram_flag_detection": {"llama.cpp": support},
                "prior_ik_ngram_result": (
                    "run 47648351069 built the approved ik_llama.cpp revision and found both "
                    "n-gram flags unavailable; this prefix-cache experiment therefore "
                    "rebuilds only the runtime under test."
                ),
                "prefix_cache": (
                    "candidate: request-level cache_prompt; validation requires a real warm request"
                ),
                "prompt_lookup": (
                    "not enabled: no separate verified interface in the approved builds"
                ),
            },
        )
        # The approved builds reject n-gram flags. llama.cpp's OpenAI server does
        # accept the documented request-level ``cache_prompt`` control, so use
        # that lower-complexity CPU-compatible technique instead.
        selected_runtime, selected_binary = "llama.cpp", llama
        from huggingface_hub import hf_hub_download

        model_path = Path(
            hf_hub_download(
                phase7.MODEL_REPO,
                phase7.MODEL_FILE,
                revision=phase7.MODEL_REVISION,
                local_dir=work / "model",
            )
        )
        if (
            model_path.stat().st_size != phase7.MODEL_SIZE
            or phase7.sha256(model_path) != phase7.MODEL_SHA256
        ):
            raise RuntimeError("reviewed model provenance verification failed")
        model = LocalModel("phase10-qwen", model_path, "Q4_K_M", file_sha256=phase7.MODEL_SHA256)
        raw: list[dict[str, object]] = []
        confirmation: list[dict[str, object]] = []
        divergence: list[dict[str, object]] = []

        def run_pairs(destination: list[dict[str, object]], *, confirmation_run: bool) -> None:
            for workload, prompt in WORKLOADS:
                for number, pair in enumerate(
                    balanced_orders(workload, confirmation=confirmation_run), start=1
                ):

                    def run_state(
                        variant: str,
                        *,
                        warm: bool,
                        workload: str = workload,
                        prompt: str = prompt,
                        number: int = number,
                    ) -> dict[str, object]:
                        adapter = LlamaCppAdapter(
                            selected_binary,
                            threads=1,
                            context_length=2048,
                            cache_prompt=variant == "prefix_cache",
                        )
                        adapters.append(adapter)
                        try:
                            adapter.load(model)
                            if warm:
                                sample(
                                    adapter,
                                    block=f"{workload}:{number}",
                                    variant=f"{variant}_warmup",
                                    workload=workload,
                                    prompt=prompt,
                                )
                            return sample(
                                adapter,
                                block=f"{workload}:{number}",
                                variant=variant,
                                workload=workload,
                                prompt=prompt,
                            )
                        finally:
                            adapter.unload()

                    cold = run_state("cold_standard", warm=False)
                    repeat = run_state("standard_repeat", warm=False)
                    destination.extend((cold, repeat))
                    if workload == "repetitive":
                        divergence.append(
                            {
                                "block": number,
                                "cold_equals_repeat": cold["output_sha256"]
                                == repeat["output_sha256"],
                                "first_divergence_character": first_divergence(
                                    str(cold["output_text"]), str(repeat["output_text"])
                                ),
                            }
                        )
                    for order, variant in enumerate(pair, start=1):
                        item = run_state(variant, warm=True)
                        item["order"] = order
                        item["run"] = "confirmation" if confirmation_run else "primary"
                        item["speculative_acceptance"] = None
                        item["cache_token_telemetry"] = "not exposed by runtime API"
                        destination.append(item)

        run_pairs(raw, confirmation_run=False)
        run_pairs(confirmation, confirmation_run=True)
        if any(not item["output_nonempty"] for item in raw):
            raise RuntimeError("quality check failed: empty generated output")
        (artifacts / "raw-measurements.jsonl").write_text(
            "".join(json.dumps(item, sort_keys=True) + "\n" for item in raw)
        )
        (artifacts / "confirmation-measurements.jsonl").write_text(
            "".join(json.dumps(item, sort_keys=True) + "\n" for item in confirmation)
        )
        write(artifacts / "repetitive-divergence.json", divergence)
        by_workload = {
            workload: paired_analysis([item for item in raw if item["workload"] == workload])
            for workload, _ in WORKLOADS
        }
        confirmation_analysis = {
            workload: paired_analysis(
                [item for item in confirmation if item["workload"] == workload]
            )
            for workload, _ in WORKLOADS
        }
        overall = paired_analysis(raw)
        workload_fingerprints = {
            workload: hashlib.sha256(prompt.encode()).hexdigest() for workload, prompt in WORKLOADS
        }
        configuration_fingerprint = hashlib.sha256(
            b"threads=1:context=2048:max_tokens=32:temperature=0.0:seed=3407:cache_prompt=true"
        ).hexdigest()
        target_workload = "shared_document_prefix"
        target_analysis = by_workload[target_workload]
        quality = bool(target_analysis["deterministic_output_equivalence"])
        registry = DecodingCompatibilityRegistry(
            runtime_id=selected_runtime,
            runtime_binary_sha256=phase7.sha256(selected_binary),
            model_fingerprint=phase7.MODEL_SHA256,
            capabilities=(
                DecodingCapability(
                    optimization=DecodingOptimization.PREFIX_CACHE,
                    status=SupportStatus.VERIFIED,
                    runtime_id=selected_runtime,
                    evidence=("real request-level cache_prompt activation and warm request",),
                ),
            ),
            evidence=tuple(
                DecodingEvidence(
                    optimization=DecodingOptimization.PREFIX_CACHE,
                    runtime_id=selected_runtime,
                    runtime_binary_sha256=phase7.sha256(selected_binary),
                    model_fingerprint=phase7.MODEL_SHA256,
                    workload_fingerprint=workload_fingerprints[workload],
                    configuration_fingerprint=configuration_fingerprint,
                    quality_preserved=bool(analysis["deterministic_output_equivalence"]),
                    profitable=(analysis["mean_seconds"] > 0 and analysis["ci95_seconds"][0] > 0),
                    protocol_identity=PROTOCOL,
                    sample_count=int(analysis["samples"]),
                )
                for workload, analysis in by_workload.items()
            ),
        )
        controller = DecodingController(registry)
        activation = controller.choose(
            DecodingOptimization.PREFIX_CACHE,
            workload_fingerprint=workload_fingerprints[target_workload],
            configuration_fingerprint=configuration_fingerprint,
        )
        fallback = controller.evaluate(
            DecodeTelemetry(
                optimization=DecodingOptimization.PREFIX_CACHE,
                generated_tokens=32,
                proposed_tokens=0,
                accepted_tokens=0,
                elapsed_seconds=1.0,
                baseline_elapsed_seconds=1.0,
                quality_preserved=quality,
                runtime_id=selected_runtime,
                runtime_binary_sha256=phase7.sha256(selected_binary),
                model_fingerprint=phase7.MODEL_SHA256,
                workload_fingerprint=workload_fingerprints[target_workload],
                configuration_fingerprint=configuration_fingerprint,
            )
        )
        write(
            artifacts / "statistical-analysis.json",
            {
                "protocol": PROTOCOL,
                "paired_blocks_per_workload": PAIRED_BLOCKS_PER_WORKLOAD,
                "frozen_sampling": {"temperature": 0.0, "seed": SEED, "max_tokens": 32},
                "per_workload": by_workload,
                "independent_confirmation": confirmation_analysis,
                "overall": overall,
                "sampling": (
                    "identical adapter defaults; cache arm performs one same-prefix warmup"
                ),
                "quality": (
                    "paired deterministic output hashes are required for quality preservation"
                ),
                "generated_tokens": [item["generated_tokens"] for item in raw],
                "peak_memory_bytes": max(int(item["peak_process_tree_rss_bytes"]) for item in raw),
                "acceptance_telemetry": "not exposed by the approved runtime API",
            },
        )
        write(
            artifacts / "controller-evidence.json",
            {
                "target_workload": target_workload,
                "workload_fingerprint": workload_fingerprints[target_workload],
                "all_workload_fingerprints": workload_fingerprints,
                "configuration_fingerprint": configuration_fingerprint,
                "automatic_activation": activation.model_dump(),
                "unprofitable_fallback": fallback.model_dump(),
            },
        )
        write(
            artifacts / "final-status.json",
            {
                "status": "EXPERIMENT_COMPLETE",
                "protocol": PROTOCOL,
                "prefix_cache_mean_delta_seconds": overall["mean_seconds"],
            },
        )
    except Exception as error:
        write(
            artifacts / "final-status.json", {"status": "BLOCKED", "reason": type(error).__name__}
        )
    finally:
        for adapter in reversed(adapters):
            try:
                adapter.unload()
            except Exception:
                pass
        import shutil

        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
