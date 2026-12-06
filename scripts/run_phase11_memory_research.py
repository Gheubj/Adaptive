#!/usr/bin/env python3
"""Bounded real mmap memory calibration on a GitHub-hosted CPU runner."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

from adaptive_local.models import LocalModel
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter

PHASE7 = Path(__file__).with_name("run_phase7_runtime_research.py")
SPEC = importlib.util.spec_from_file_location("phase7_memory", PHASE7)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Phase 7 research helpers unavailable")
phase7 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(phase7)

PROTOCOL = "phase11-mmap-memory-v1"
CONTEXTS = (512, 2048)
PROMPTS = ("Reply with exactly: ok", "Explain memory safety in one concise sentence.")


def write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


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
                for prompt in PROMPTS:
                    result, peak = phase7._peak_process_tree_rss(
                        adapter,
                        lambda adapter=adapter, prompt=prompt: adapter.generate_stream_measured(
                            GenerationRequest(
                                prompt, max_tokens=16, temperature=0, seed=3407, timeout_seconds=120
                            )
                        ),
                    )
                    rows.append(
                        {
                            "context": context,
                            "mmap": mmap,
                            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                            "peak_rss_bytes": peak,
                            "elapsed_seconds": result.elapsed_seconds,
                            "ttft_seconds": result.first_content_seconds,
                            "tokens_per_second": result.tokens_per_second,
                            "generated_tokens": result.generated_tokens,
                            "output_sha256": hashlib.sha256(result.text.encode()).hexdigest(),
                            "output_nonempty": bool(result.text.strip()),
                        }
                    )
            finally:
                adapter.unload()
    write(args.artifact_dir / "raw-measurements.json", rows)
    write(
        args.artifact_dir / "runtime.json",
        {
            "binary_sha256": phase7.sha256(binary),
            "model_sha256": phase7.MODEL_SHA256,
            "model_size": phase7.MODEL_SIZE,
        },
    )
    write(
        args.artifact_dir / "final-status.json",
        {"status": "COMPLETE", "protocol": PROTOCOL, "samples": len(rows)},
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
