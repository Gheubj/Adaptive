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
import statistics
from pathlib import Path

from adaptive_local.models import LocalModel
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter

PHASE7 = Path(__file__).with_name("run_phase7_runtime_research.py")
SPEC = importlib.util.spec_from_file_location("phase7_research", PHASE7)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Phase 7 research helpers are unavailable")
phase7 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(phase7)

PROTOCOL = "phase10-decoding-cpu-v1"
WORKLOADS = (
    ("repetitive", "Write the word adaptive eight times, separated by spaces."),
    (
        "shared_document_prefix",
        "Document: Adaptive records evidence. Question: What does it record?",
    ),
    ("long_prompt", "Evidence " * 120 + "\nSummarize the subject in one sentence."),
    ("general", "Explain why measurements should be repeated, in one concise sentence."),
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
    result = adapter.generate_stream_measured(
        GenerationRequest(prompt, max_tokens=32, timeout_seconds=120)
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
        "output_sha256": hashlib.sha256(result.text.encode()).hexdigest(),
        "output_nonempty": bool(result.text.strip()),
    }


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
        ik = phase7.clone_and_build(
            "https://github.com/ikawrakow/ik_llama.cpp.git", phase7.IK_REVISION, work, "ik"
        )
        flags = ("--lookup-ngram-min", "--lookup-ngram-max")
        support = {
            name: {flag: help_has(binary, flag) for flag in flags}
            for name, binary in (("llama.cpp", llama), ("ik_llama.cpp", ik))
        }
        write(
            artifacts / "runtime-capabilities.json",
            {
                "method": "pinned executable --help plus successful real activation",
                "llama_revision": phase7.LLAMA_REVISION,
                "ik_revision": phase7.IK_REVISION,
                "binaries": {
                    "llama.cpp": phase7.sha256(llama),
                    "ik_llama.cpp": phase7.sha256(ik),
                },
                "ngram_flag_detection": support,
                "prefix_cache": "not enabled: no reviewed, runtime-level isolated cache interface",
                "prompt_lookup": (
                    "not enabled: no separate verified interface in the approved builds"
                ),
            },
        )
        if not all(support["llama.cpp"].values()):
            write(
                artifacts / "final-status.json",
                {"status": "BLOCKED", "reason": "llama.cpp lookup-ngram flags unavailable"},
            )
            return 0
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
        blocks = [("standard", "ngram"), ("ngram", "standard")] * 4
        raw: list[dict[str, object]] = []
        for number, pair in enumerate(blocks, start=1):
            workload, prompt = WORKLOADS[(number - 1) % len(WORKLOADS)]
            for order, variant in enumerate(pair, start=1):
                adapter = LlamaCppAdapter(
                    llama,
                    threads=1,
                    context_length=2048,
                    lookup_ngram_min=2 if variant == "ngram" else None,
                    lookup_ngram_max=4 if variant == "ngram" else None,
                    verified_lookup_ngram=variant == "ngram",
                )
                adapters.append(adapter)
                try:
                    adapter.load(model)
                    item = sample(
                        adapter, block=number, variant=variant, workload=workload, prompt=prompt
                    )
                    item["order"] = order
                    raw.append(item)
                finally:
                    adapter.unload()
        if any(not item["output_nonempty"] for item in raw):
            raise RuntimeError("quality check failed: empty generated output")
        (artifacts / "raw-measurements.jsonl").write_text(
            "".join(json.dumps(item, sort_keys=True) + "\n" for item in raw)
        )
        paired = []
        for block in range(1, 9):
            rows = [item for item in raw if item["block"] == block]
            standard = next(
                float(item["end_to_end_seconds"]) for item in rows if item["variant"] == "standard"
            )
            ngram = next(
                float(item["end_to_end_seconds"]) for item in rows if item["variant"] == "ngram"
            )
            paired.append(standard - ngram)
        mean = statistics.fmean(paired)
        margin = 1.96 * statistics.stdev(paired) / len(paired) ** 0.5
        write(
            artifacts / "statistical-analysis.json",
            {
                "protocol": PROTOCOL,
                "paired_blocks": 8,
                "pair_difference_seconds": "standard minus ngram; positive favors ngram",
                "mean": mean,
                "ci95": [mean - margin, mean + margin],
                "per_block": paired,
                "sampling": (
                    "identical adapter defaults; technique changes only n-gram lookup flags"
                ),
                "quality": "all outputs non-empty; deterministic equivalence is not claimed",
                "generated_tokens": [item["generated_tokens"] for item in raw],
            },
        )
        write(
            artifacts / "final-status.json",
            {
                "status": "EXPERIMENT_COMPLETE",
                "protocol": PROTOCOL,
                "ngram_mean_delta_seconds": mean,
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
