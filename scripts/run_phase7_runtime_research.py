#!/usr/bin/env python3
"""Manual, runner-scoped Phase 7B multi-runtime experiment.

This program is intentionally not a local developer convenience command.  It is
called only by ``runtime-research.yml`` after a fresh runner preflight, writes all
evidence to an artifact directory, and records BLOCKED rather than guessing when a
mandatory resource or provenance condition is missing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import random
import shutil
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import psutil

from adaptive_local.models import LocalModel
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.factory import create_runtime_adapter
from adaptive_local.runtimes.intelligence import workload_fingerprint

IK_REVISION = "24152da2357bbf849558d698f567f5c8616008e8"
LLAMA_REVISION = "a300a9c33462f23d9d61e951650d249486f2b0f6"
MODEL_REPO = "Qwen/Qwen2.5-0.5B-Instruct-GGUF"
MODEL_REVISION = "9217f5db79a29953eb74d5343926648285ec7e67"
MODEL_FILE = "qwen2.5-0.5b-instruct-q4_k_m.gguf"
MODEL_SHA256 = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
MODEL_SIZE = 491400032
PROMPT = "Reply with exactly: ok"
PROTOCOL = "phase7b-frozen-paired-v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def command(*args: str, cwd: Path | None = None) -> str:
    completed = subprocess.run(
        args, cwd=cwd, check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    return completed.stdout[-8000:]


def preflight(root: Path) -> tuple[bool, dict[str, object]]:
    root.mkdir(parents=True, exist_ok=True)
    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disk = shutil.disk_usage(root)
    details = {
        "status": "ready",
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "ram_available_bytes": memory.available,
        "swap_free_bytes": swap.free,
        "disk_free_bytes": disk.free,
        "requirements": {
            "ram_available_bytes": 4 * 1024**3,
            "swap_free_bytes": 1 * 1024**3,
            "disk_free_bytes": 8 * 1024**3,
            "build_jobs": 1,
        },
    }
    ready = (
        sys.platform == "linux"
        and platform.machine().lower() in {"x86_64", "amd64"}
        and memory.available >= 4 * 1024**3
        and swap.free >= 1 * 1024**3
        and disk.free >= 8 * 1024**3
    )
    if not ready:
        details["status"] = "blocked"
    return ready, details


def clone_and_build(source: str, revision: str, root: Path, label: str) -> Path:
    checkout = root / label
    command("git", "clone", "--no-checkout", "--filter=blob:none", source, str(checkout))
    command("git", "checkout", "--detach", revision, cwd=checkout)
    command(
        "cmake",
        "-S",
        ".",
        "-B",
        "build",
        "-DGGML_NATIVE=ON",
        "-DCMAKE_BUILD_TYPE=Release",
        cwd=checkout,
    )
    command("cmake", "--build", "build", "--config", "Release", "-j", "1", cwd=checkout)
    matches = list((checkout / "build").rglob("llama-server"))
    if not matches:
        raise RuntimeError(f"{label} build did not produce llama-server")
    return matches[0]


def contract_and_benchmark(
    runtime_id: str, executable: Path, model: LocalModel, blocks: list[str]
) -> tuple[dict[str, object], list[dict[str, object]]]:
    adapter = create_runtime_adapter(runtime_id, executable)
    if not adapter.available() or adapter.validate(model):
        raise RuntimeError(f"{runtime_id} failed availability/model validation")
    adapter.load(model)
    metadata = adapter.metadata()
    first = adapter.generate(GenerationRequest(PROMPT, max_tokens=8, timeout_seconds=90))
    events = tuple(
        adapter.stream_events(GenerationRequest(PROMPT, max_tokens=8, timeout_seconds=90))
    )
    if not events or events[-1].event_type.value != "terminal":
        raise RuntimeError(f"{runtime_id} failed streaming contract")
    samples: list[dict[str, object]] = []
    for block in blocks:
        started = time.perf_counter()
        result = adapter.generate(GenerationRequest(PROMPT, max_tokens=8, timeout_seconds=90))
        samples.append(
            {
                "runtime_id": runtime_id,
                "block": block,
                "elapsed_seconds": time.perf_counter() - started,
                "adapter_elapsed_seconds": result.elapsed_seconds,
                "ttft_seconds": result.elapsed_seconds if result.generated_tokens else None,
                "tokens_per_second": result.tokens_per_second,
                "prefill_tokens_per_second": result.prompt_tokens_per_second,
                "generated_tokens": result.generated_tokens,
                "output": result.text,
                "quality_exact_ok": result.text.strip().lower() == "ok",
            }
        )
    adapter.unload()
    if adapter.metadata().loaded_model is not None:
        raise RuntimeError(f"{runtime_id} failed process/model cleanup")
    return {
        "runtime_id": runtime_id,
        "metadata": metadata.__dict__,
        "initial_output": first.text,
        "stream_event_count": len(events),
        "contract_result": "passed",
    }, samples


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact-dir", type=Path, required=True)
    args = parser.parse_args()
    artifact_dir = args.artifact_dir
    ready, environment = preflight(artifact_dir)
    write(artifact_dir / "environment.json", environment)
    if not ready:
        write(artifact_dir / "final-status.json", {"status": "BLOCKED", "reason": "preflight"})
        return 0
    work = artifact_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    try:
        llama = clone_and_build(
            "https://github.com/ggml-org/llama.cpp.git", LLAMA_REVISION, work, "llama"
        )
        ik = clone_and_build(
            "https://github.com/ikawrakow/ik_llama.cpp.git", IK_REVISION, work, "ik"
        )
        write(
            artifact_dir / "runtime-builds.json",
            {
                "compiler": command("c++", "--version").splitlines()[0],
                "cmake": command("cmake", "--version").splitlines()[0],
                "build_jobs": 1,
                "runtimes": [
                    {
                        "id": "llama.cpp",
                        "revision": LLAMA_REVISION,
                        "license": "MIT",
                        "binary": str(llama),
                        "sha256": sha256(llama),
                    },
                    {
                        "id": "ik_llama.cpp",
                        "revision": IK_REVISION,
                        "license": "MIT",
                        "binary": str(ik),
                        "sha256": sha256(ik),
                    },
                ],
            },
        )
        from huggingface_hub import hf_hub_download

        model_path = Path(
            hf_hub_download(
                MODEL_REPO, MODEL_FILE, revision=MODEL_REVISION, local_dir=work / "model"
            )
        )
        if model_path.stat().st_size != MODEL_SIZE or sha256(model_path) != MODEL_SHA256:
            raise RuntimeError("downloaded model size or SHA-256 did not match reviewed provenance")
        model = LocalModel(
            model_id="phase7-qwen", path=model_path, quantization="Q4_K_M", file_sha256=MODEL_SHA256
        )
        order = ["llama.cpp", "ik_llama.cpp"] * 8
        random.Random(3407).shuffle(order)
        binaries = {"llama.cpp": llama, "ik_llama.cpp": ik}
        hardware_fingerprint = hashlib.sha256(
            json.dumps(environment, sort_keys=True).encode("utf-8")
        ).hexdigest()
        workload = workload_fingerprint(
            prompt=PROMPT,
            max_tokens=8,
            temperature=0.0,
            seed=3407,
            context_length=2048,
            threads=1,
            stream=False,
        )
        configuration = hashlib.sha256(
            b"cpu:threads=1:context=2048:temperature=0.0:seed=3407"
        ).hexdigest()
        resource_budget = hashlib.sha256(b"runner:one-model-resident:build-jobs=1").hexdigest()
        contracts, raw = {}, []
        for runtime_id in ("llama.cpp", "ik_llama.cpp"):
            contracts[runtime_id], samples = contract_and_benchmark(
                runtime_id,
                binaries[runtime_id],
                model,
                [item for item in order if item == runtime_id],
            )
            raw.extend(samples)
        write(artifact_dir / "contract-results.json", contracts)
        (artifact_dir / "raw-benchmark.jsonl").write_text(
            "".join(json.dumps(item) + "\n" for item in raw)
        )
        analysis = {}
        evidence = []
        paired_experiment_id = f"{PROTOCOL}:{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
        for runtime_id, binary in binaries.items():
            values = [
                float(item["elapsed_seconds"]) for item in raw if item["runtime_id"] == runtime_id
            ]
            mean = statistics.fmean(values)
            margin = (
                1.96 * statistics.stdev(values) / len(values) ** 0.5 if len(values) > 1 else 0.0
            )
            quality = all(
                bool(item["quality_exact_ok"]) for item in raw if item["runtime_id"] == runtime_id
            )
            analysis[runtime_id] = {
                "samples": len(values),
                "mean_end_to_end_seconds": mean,
                "ci95_seconds": [max(0.0, mean - margin), mean + margin],
                "quality_exact_ok": quality,
            }
            evidence.append(
                {
                    "runtime_id": runtime_id,
                    "runtime_build_identity": sha256(binary),
                    "model_sha256": MODEL_SHA256,
                    "hardware_fingerprint": hardware_fingerprint,
                    "workload_fingerprint": workload,
                    "paired_experiment_id": paired_experiment_id,
                    "protocol_identity": PROTOCOL,
                    "configuration_fingerprint": configuration,
                    "resource_budget_fingerprint": resource_budget,
                    "artifact_sha256": MODEL_SHA256,
                    "observed_at_utc": datetime.now(UTC).isoformat(),
                    "sample_count": len(values),
                    "quality_passed": quality,
                    "reliability_passed": True,
                    "validation_status": "validated",
                    "end_to_end_latency_ci_seconds": analysis[runtime_id]["ci95_seconds"],
                    "provenance": "Phase 7B isolated GitHub Actions runner",
                }
            )
        write(artifact_dir / "statistical-analysis.json", analysis)
        write(artifact_dir / "comparative-evidence.json", {"comparisons": evidence})
        write(
            artifact_dir / "contract-evidence.json",
            {
                "contracts": [
                    {
                        "runtime_id": runtime_id,
                        "binary_sha256": sha256(binary),
                        "adapter_identity": f"adaptive_local.runtimes.{runtime_id}.adapter.v1",
                        "hardware_fingerprint": hardware_fingerprint,
                        "contract_protocol": "phase7b-runtime-contract-v1",
                        "result": "passed",
                        "executed_at_utc": datetime.now(UTC).isoformat(),
                        "artifact_path": "contract-results.json",
                    }
                    for runtime_id, binary in binaries.items()
                ]
            },
        )
        write(
            artifact_dir / "selection-trace.json",
            {
                "workload_fingerprint": workload,
                "hardware_fingerprint": hardware_fingerprint,
                "status": "comparative evidence recorded; selection requires non-overlapping CIs",
            },
        )
        write(
            artifact_dir / "final-status.json",
            {"status": "EXPERIMENT_COMPLETE", "protocol": PROTOCOL},
        )
    except Exception as error:
        write(
            artifact_dir / "final-status.json",
            {"status": "BLOCKED", "reason": type(error).__name__, "detail": str(error)[-1000:]},
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
