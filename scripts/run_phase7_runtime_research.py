#!/usr/bin/env python3
"""Manual, runner-scoped Phase 7B multi-runtime experiment.

The workflow is deliberately separate from ordinary CI. It runs real measurements
only on an ephemeral GitHub-hosted Linux VM and publishes sanitized evidence;
model bytes, checkouts, binaries, and temporary swap stay outside its artifacts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import random
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import psutil

from adaptive_local.errors import (
    InferenceTimeoutError,
    RuntimeCrashedError,
    RuntimeUnavailableError,
)
from adaptive_local.models import LocalModel
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.errors import GenerationCancelledError
from adaptive_local.runtimes.factory import create_runtime_adapter
from adaptive_local.runtimes.intelligence import (
    ComparativeEvidenceStore,
    RuntimeContractEvidence,
    RuntimeMeasurement,
    RuntimeSelectionStore,
    RuntimeSelector,
    executable_descriptor,
    workload_fingerprint,
)

IK_REVISION = "24152da2357bbf849558d698f567f5c8616008e8"
LLAMA_REVISION = "a300a9c33462f23d9d61e951650d249486f2b0f6"
MODEL_REPO = "Qwen/Qwen2.5-0.5B-Instruct-GGUF"
MODEL_REVISION = "9217f5db79a29953eb74d5343926648285ec7e67"
MODEL_FILE = "qwen2.5-0.5b-instruct-q4_k_m.gguf"
MODEL_SHA256 = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
MODEL_SIZE = 491400032
EXACT_PROMPT = "Reply with exactly: ok"
BENCHMARK_PROMPT = (
    "Explain, in three concise sentences, why deterministic benchmarks need randomized paired "
    "blocks. Use plain English."
)
PROTOCOL = "phase7b-frozen-paired-v3"
CONTRACT_PROTOCOL = "phase7b-real-runtime-contract-v2"
THREADS = 1
CONTEXT_LENGTH = 2048
BLOCKS_PER_RUNTIME = 8
BENCHMARK_TOKENS = 64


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
        args, cwd=cwd, check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    if completed.returncode:
        output = re.sub(r"/(?:[^\s:]+/)+[^\s:]+", "<path>", completed.stdout[-4000:])
        raise RuntimeError(f"command {args[0]!r} failed with exit {completed.returncode}: {output}")
    return completed.stdout[-8000:]


def preflight(root: Path) -> tuple[bool, dict[str, object]]:
    """Verify fixed safety requirements after creating the evidence directory."""
    root.mkdir(parents=True, exist_ok=True)
    memory, swap, disk = psutil.virtual_memory(), psutil.swap_memory(), shutil.disk_usage(root)
    hosted = os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    temporary_swap_provisioned = os.environ.get("PHASE7B_SWAP_PROVISIONED") == "true"
    details: dict[str, object] = {
        "status": "ready",
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "github_hosted_runner": hosted,
        "temporary_swap_provisioned": temporary_swap_provisioned,
        "ram_available_bytes": memory.available,
        "swap_free_bytes": swap.free,
        "disk_free_bytes": disk.free,
        "requirements": {
            "ram_available_bytes": 4 * 1024**3,
            "swap_free_bytes": 1 * 1024**3,
            "disk_free_bytes": 8 * 1024**3,
            "build_jobs": 1,
            "threads": THREADS,
            "context_length": CONTEXT_LENGTH,
        },
    }
    ready = (
        sys.platform == "linux"
        and platform.machine().lower() in {"x86_64", "amd64"}
        and hosted
        and temporary_swap_provisioned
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
        "-DLLAMA_BUILD_UI=OFF",
        "-DLLAMA_USE_PREBUILT_UI=OFF",
        cwd=checkout,
    )
    command(
        "cmake",
        "--build",
        "build",
        "--config",
        "Release",
        "--target",
        "llama-server",
        "-j",
        "1",
        cwd=checkout,
    )
    matches = list((checkout / "build").rglob("llama-server"))
    if not matches:
        raise RuntimeError(f"{label} build did not produce llama-server")
    return matches[0]


def _peak_process_tree_rss(adapter: object, action) -> tuple[object, int]:
    """Sample only the owned server tree while a request runs."""
    stop, peak = threading.Event(), 0

    def sample() -> None:
        nonlocal peak
        while not stop.is_set():
            process = getattr(adapter, "process", None)
            if process is not None and process.poll() is None:
                try:
                    root = psutil.Process(process.pid)
                    peak = max(
                        peak,
                        root.memory_info().rss
                        + sum(child.memory_info().rss for child in root.children(recursive=True)),
                    )
                except (psutil.Error, OSError):
                    pass
            stop.wait(0.02)

    worker = threading.Thread(target=sample, daemon=True)
    worker.start()
    try:
        return action(), peak
    finally:
        stop.set()
        worker.join(timeout=1)


def _stream_sample(adapter, runtime_id: str, block: int) -> dict[str, object]:
    request = GenerationRequest(BENCHMARK_PROMPT, max_tokens=BENCHMARK_TOKENS, timeout_seconds=120)
    result, peak_rss = _peak_process_tree_rss(
        adapter, lambda: adapter.generate_stream_measured(request)
    )
    ttft, tokens = result.first_content_seconds, result.generated_tokens
    decode_seconds = result.elapsed_seconds - ttft if ttft is not None else None
    tpot = (
        decode_seconds / (tokens - 1)
        if decode_seconds is not None and tokens is not None and tokens > 1 and decode_seconds > 0
        else None
    )
    decode_tps = 1 / tpot if tpot else None
    return {
        "runtime_id": runtime_id,
        "block": block,
        "prompt_sha256": hashlib.sha256(BENCHMARK_PROMPT.encode()).hexdigest(),
        "generated_tokens": tokens,
        "prompt_tokens": result.prompt_tokens,
        "ttft_seconds": ttft,
        "tpot_seconds": tpot,
        "prefill_tokens_per_second": result.prompt_tokens_per_second,
        "decode_tokens_per_second": decode_tps,
        "reported_decode_tokens_per_second": result.tokens_per_second,
        "end_to_end_seconds": result.elapsed_seconds,
        "peak_process_tree_rss_bytes": peak_rss,
        "output_nonempty": bool(result.text.strip()),
        "finite_metrics": all(
            value is None or (isinstance(value, (float, int)) and math.isfinite(value))
            for value in (
                ttft,
                tpot,
                result.prompt_tokens_per_second,
                decode_tps,
                result.elapsed_seconds,
            )
        ),
    }


def _real_contract(adapter, model: LocalModel) -> dict[str, object]:
    """Run the shared real-adapter contract plus timeout and cleanup checks."""
    # The checkout deliberately need not make ``tests`` an importable package.
    # Load the shared contract file by its known repository path instead.
    import importlib.util

    path = Path(__file__).parents[1] / "tests" / "runtime_contract.py"
    spec = importlib.util.spec_from_file_location("phase7_shared_runtime_contract", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("shared RuntimeAdapter contract is unavailable")
    contract = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(contract)
    contract.assert_runtime_contract(adapter, model)
    adapter.load(model)
    measured = adapter.generate_stream_measured(
        GenerationRequest(EXACT_PROMPT, max_tokens=8, timeout_seconds=90)
    )
    if measured.text.strip().lower() != "ok" or measured.first_content_seconds is None:
        raise RuntimeError("exact-answer streaming quality/TTFT contract failed")
    cancellation_result: dict[str, str] = {}

    def cancel_stream() -> None:
        try:
            list(
                adapter.stream_events(
                    GenerationRequest(BENCHMARK_PROMPT, max_tokens=256, timeout_seconds=120)
                )
            )
            cancellation_result["result"] = "completed_before_cancel"
        except GenerationCancelledError:
            cancellation_result["result"] = "cancelled"
        except Exception as error:
            cancellation_result["result"] = type(error).__name__

    cancellation_thread = threading.Thread(target=cancel_stream, daemon=True)
    cancellation_thread.start()
    deadline = time.monotonic() + 5
    while (
        time.monotonic() < deadline
        and getattr(adapter.lifecycle.state, "value", "") != "generating"
    ):
        time.sleep(0.02)
    if not adapter.cancel():
        raise RuntimeError("runtime did not enter a cancellable generation state")
    cancellation_thread.join(timeout=10)
    if cancellation_thread.is_alive() or cancellation_result.get("result") != "cancelled":
        raise RuntimeError("runtime cancellation did not complete with owned-process cleanup")
    adapter.load(model)
    timeout_verified = False
    try:
        adapter.generate(GenerationRequest(EXACT_PROMPT, max_tokens=8, timeout_seconds=0.000001))
    except InferenceTimeoutError:
        timeout_verified = True
    if not timeout_verified:
        raise RuntimeError("runtime did not enforce an extremely short request timeout")
    adapter.unload()
    if adapter.metadata().loaded_model is not None:
        raise RuntimeError("runtime cleanup left a model loaded")
    return {
        "contract_result": "passed",
        "exact_answer_quality": "passed",
        "streaming_ttft_observed": measured.first_content_seconds,
        "cancellation_verified": True,
        "timeout_verified": timeout_verified,
        "cleanup_verified": True,
    }


def _mean_ci(values: list[float], *, nonnegative: bool = True) -> tuple[float, list[float]]:
    mean = statistics.fmean(values)
    margin = 1.96 * statistics.stdev(values) / len(values) ** 0.5 if len(values) > 1 else 0.0
    return mean, [max(0.0, mean - margin) if nonnegative else mean - margin, mean + margin]


def randomized_paired_blocks() -> tuple[tuple[str, str], ...]:
    """Freeze eight AB/BA pairs; every block measures both engines exactly once."""
    orders = ["AB"] * (BLOCKS_PER_RUNTIME // 2) + ["BA"] * (BLOCKS_PER_RUNTIME // 2)
    random.Random(3407).shuffle(orders)
    return tuple(
        ("llama.cpp", "ik_llama.cpp") if order == "AB" else ("ik_llama.cpp", "llama.cpp")
        for order in orders
    )


def paired_latency_analysis(raw: list[dict[str, object]]) -> dict[str, object]:
    """Calculate paired llama-minus-ik latency differences from complete AB/BA blocks."""
    by_block: dict[int, dict[str, float]] = {}
    for sample in raw:
        block = sample.get("block")
        runtime_id = sample.get("runtime_id")
        latency = sample.get("end_to_end_seconds")
        if (
            not isinstance(block, int)
            or not isinstance(runtime_id, str)
            or not isinstance(latency, (float, int))
        ):
            raise RuntimeError("paired benchmark sample is malformed")
        by_block.setdefault(block, {})[runtime_id] = float(latency)
    if len(by_block) != BLOCKS_PER_RUNTIME or any(
        set(pair) != {"llama.cpp", "ik_llama.cpp"} for pair in by_block.values()
    ):
        raise RuntimeError(
            "paired benchmark did not contain exactly one result per runtime in each block"
        )
    differences = [
        by_block[block]["llama.cpp"] - by_block[block]["ik_llama.cpp"] for block in sorted(by_block)
    ]
    mean, interval = _mean_ci(differences, nonnegative=False)
    return {
        "direction": "llama.cpp_end_to_end_seconds_minus_ik_llama.cpp_end_to_end_seconds",
        "samples": len(differences),
        "mean_seconds": mean,
        "ci95_seconds": interval,
        "per_block_seconds": differences,
        "interpretation": "positive values favor ik_llama.cpp",
    }


def _verify_selected_failure_and_fallback(
    *,
    selected_runtime: str,
    fallback_runtime: str,
    binaries: dict[str, Path],
    model: LocalModel,
) -> dict[str, object]:
    """Crash the selected owned server, clean its activation, then run the real fallback."""
    selected_adapter = create_runtime_adapter(
        selected_runtime, binaries[selected_runtime], threads=THREADS, context_length=CONTEXT_LENGTH
    )
    fallback_adapter = create_runtime_adapter(
        fallback_runtime, binaries[fallback_runtime], threads=THREADS, context_length=CONTEXT_LENGTH
    )
    try:
        selected_adapter.load(model)
        process = getattr(selected_adapter, "process", None)
        if process is None or process.poll() is not None:
            raise RuntimeError("selected runtime did not create a live owned process")
        process.kill()
        process.wait(timeout=10)
        failure_type = None
        try:
            selected_adapter.generate(
                GenerationRequest(EXACT_PROMPT, max_tokens=8, timeout_seconds=15)
            )
        except (RuntimeCrashedError, RuntimeUnavailableError) as error:
            failure_type = type(error).__name__
        if failure_type is None:
            raise RuntimeError("selected runtime crash was not surfaced to production execution")
        selected_adapter.unload()
        metadata = selected_adapter.metadata()
        if metadata.loaded_model is not None:
            raise RuntimeError("failed selected-runtime activation did not roll back loaded state")
        fallback_adapter.load(model)
        result = fallback_adapter.generate(
            GenerationRequest(EXACT_PROMPT, max_tokens=8, timeout_seconds=90)
        )
        if result.text.strip().lower() != "ok":
            raise RuntimeError("fallback runtime did not satisfy the exact-answer quality check")
        return {
            "selected_runtime": selected_runtime,
            "selected_runtime_failure": failure_type,
            "activation_rollback_verified": True,
            "fallback_runtime": fallback_runtime,
            "fallback_execution_verified": True,
        }
    finally:
        for adapter in (fallback_adapter, selected_adapter):
            try:
                adapter.unload()
            except Exception:
                pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact-dir", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    artifact_dir, work = args.artifact_dir, args.work_dir
    ready, environment = preflight(artifact_dir)
    write(artifact_dir / "environment.json", environment)
    if not ready:
        write(artifact_dir / "final-status.json", {"status": "BLOCKED", "reason": "preflight"})
        return 0
    work.mkdir(parents=True, exist_ok=True)
    adapters = []
    try:
        llama = clone_and_build(
            "https://github.com/ggml-org/llama.cpp.git", LLAMA_REVISION, work, "llama"
        )
        ik = clone_and_build(
            "https://github.com/ikawrakow/ik_llama.cpp.git", IK_REVISION, work, "ik"
        )
        builds = {
            "llama.cpp": {
                "revision": LLAMA_REVISION,
                "license": "MIT",
                "binary_sha256": sha256(llama),
            },
            "ik_llama.cpp": {
                "revision": IK_REVISION,
                "license": "MIT",
                "binary_sha256": sha256(ik),
            },
        }
        write(
            artifact_dir / "runtime-builds.json",
            {
                "compiler": command("c++", "--version").splitlines()[0],
                "cmake": command("cmake", "--version").splitlines()[0],
                "build_jobs": 1,
                "runtimes": builds,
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
        model = LocalModel("phase7-qwen", model_path, "Q4_K_M", file_sha256=MODEL_SHA256)
        binaries = {"llama.cpp": llama, "ik_llama.cpp": ik}
        hardware_fingerprint = hashlib.sha256(
            json.dumps(environment, sort_keys=True).encode()
        ).hexdigest()
        workload = workload_fingerprint(
            prompt=BENCHMARK_PROMPT,
            max_tokens=BENCHMARK_TOKENS,
            temperature=0.0,
            seed=3407,
            context_length=CONTEXT_LENGTH,
            threads=THREADS,
            stream=True,
        )
        configuration = hashlib.sha256(
            b"cpu:threads=1:context=2048:temperature=0.0:seed=3407:stream=true"
        ).hexdigest()
        resource_budget = hashlib.sha256(
            b"runner:one-model-resident:build-jobs=1:temp-swap=2GiB"
        ).hexdigest()
        paired_id = f"{PROTOCOL}:{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
        paired_blocks = randomized_paired_blocks()
        write(
            artifact_dir / "protocol.json",
            {
                "identity": PROTOCOL,
                "paired_experiment_id": paired_id,
                "paired_blocks": BLOCKS_PER_RUNTIME,
                "paired_order": [
                    "AB" if pair[0] == "llama.cpp" else "BA" for pair in paired_blocks
                ],
                "random_seed": 3407,
                "threads": THREADS,
                "context_length": CONTEXT_LENGTH,
                "generation_tokens": BENCHMARK_TOKENS,
                "model_sha256": MODEL_SHA256,
                "same_model_bytes": True,
                "one_model_resident": True,
            },
        )
        contracts: dict[str, object] = {}
        for runtime_id, binary in binaries.items():
            adapter = create_runtime_adapter(
                runtime_id, binary, threads=THREADS, context_length=CONTEXT_LENGTH
            )
            adapters.append(adapter)
            contracts[runtime_id] = _real_contract(adapter, model)
        write(artifact_dir / "contract-results.json", contracts)
        raw: list[dict[str, object]] = []
        for block, pair in enumerate(paired_blocks, start=1):
            pair_order = "AB" if pair[0] == "llama.cpp" else "BA"
            for order_in_pair, runtime_id in enumerate(pair, start=1):
                adapter = create_runtime_adapter(
                    runtime_id, binaries[runtime_id], threads=THREADS, context_length=CONTEXT_LENGTH
                )
                adapters.append(adapter)
                try:
                    adapter.load(model)
                    sample = _stream_sample(adapter, runtime_id, block)
                    sample["sequence"] = len(raw)
                    sample["paired_order"] = pair_order
                    sample["order_in_pair"] = order_in_pair
                    raw.append(sample)
                finally:
                    adapter.unload()
        if any(not item["output_nonempty"] or not item["finite_metrics"] for item in raw):
            raise RuntimeError("benchmark quality or metric validity check failed")
        (artifact_dir / "raw-benchmark.jsonl").write_text(
            "".join(json.dumps(item, sort_keys=True) + "\n" for item in raw)
        )
        analysis: dict[str, object] = {"paired_end_to_end_latency": paired_latency_analysis(raw)}
        evidence_store = ComparativeEvidenceStore(artifact_dir / "comparative-evidence.json")
        contract_records = {
            runtime_id: RuntimeContractEvidence(
                runtime_id=runtime_id,
                binary_sha256=sha256(binary),
                adapter_identity=f"adaptive_local.runtimes.{runtime_id}.adapter.v1",
                hardware_fingerprint=hardware_fingerprint,
                contract_protocol=CONTRACT_PROTOCOL,
                result="passed",
                executed_at_utc=datetime.now(UTC).isoformat(),
                artifact_path="contract-results.json",
            )
            for runtime_id, binary in binaries.items()
        }
        descriptors = tuple(
            executable_descriptor(
                runtime_id,
                binary,
                artifact_id="runner-build",
                contract_evidence=contract_records[runtime_id],
            )
            for runtime_id, binary in binaries.items()
        )
        for runtime_id, binary in binaries.items():
            samples = [item for item in raw if item["runtime_id"] == runtime_id]
            values = [float(item["end_to_end_seconds"]) for item in samples]
            mean, interval = _mean_ci(values)
            analysis[runtime_id] = {
                "samples": len(samples),
                "mean_end_to_end_seconds": mean,
                "end_to_end_latency_ci95_seconds": interval,
                "mean_ttft_seconds": statistics.fmean(
                    float(item["ttft_seconds"])
                    for item in samples
                    if item["ttft_seconds"] is not None
                ),
                "mean_tpot_seconds": statistics.fmean(
                    float(item["tpot_seconds"])
                    for item in samples
                    if item["tpot_seconds"] is not None
                ),
                "peak_process_tree_rss_bytes": max(
                    int(item["peak_process_tree_rss_bytes"]) for item in samples
                ),
                "quality_passed": True,
                "reliability_passed": True,
                "actual_generated_tokens": {
                    "values": [int(item["generated_tokens"]) for item in samples],
                    "total": sum(int(item["generated_tokens"]) for item in samples),
                    "minimum": min(int(item["generated_tokens"]) for item in samples),
                    "maximum": max(int(item["generated_tokens"]) for item in samples),
                },
            }
            evidence_store.register(
                RuntimeMeasurement(
                    runtime_id=runtime_id,
                    runtime_build_identity=f"runner-build:{sha256(binary)}",
                    model_sha256=MODEL_SHA256,
                    hardware_fingerprint=hardware_fingerprint,
                    workload_fingerprint=workload,
                    paired_experiment_id=paired_id,
                    protocol_identity=PROTOCOL,
                    configuration_fingerprint=configuration,
                    resource_budget_fingerprint=resource_budget,
                    artifact_sha256=MODEL_SHA256,
                    observed_at_utc=datetime.now(UTC).isoformat(),
                    sample_count=len(samples),
                    quality_passed=True,
                    reliability_passed=True,
                    validation_status="validated",
                    end_to_end_latency_ci_seconds=tuple(interval),
                    provenance="isolated GitHub-hosted runner randomized paired experiment",
                )
            )
        write(artifact_dir / "statistical-analysis.json", analysis)
        selector = RuntimeSelector(
            descriptors, RuntimeSelectionStore(artifact_dir / "selection.json"), evidence_store
        )
        selected = selector.select(
            model, hardware_fingerprint=hardware_fingerprint, workload_fingerprint=workload
        )
        fallback = selector.select(
            model,
            hardware_fingerprint=hardware_fingerprint,
            workload_fingerprint="unmeasured-workload",
        )
        fallback_runtime = "llama.cpp" if selected.runtime_id == "ik_llama.cpp" else "ik_llama.cpp"
        fallback_trace = _verify_selected_failure_and_fallback(
            selected_runtime=selected.runtime_id,
            fallback_runtime=fallback_runtime,
            binaries=binaries,
            model=model,
        )
        write(
            artifact_dir / "selection-trace.json",
            {
                "workload_fingerprint": workload,
                "selected_runtime": selected.runtime_id,
                "selection_basis": selected.selection_basis,
                "fallback_runtime": fallback.runtime_id,
                "fallback_basis": fallback.selection_basis,
                "fallback_excluded": fallback.excluded,
                "production_discovery": {
                    "descriptor_source": "executable_descriptor with real contract evidence",
                    "hardware_fingerprint": hardware_fingerprint,
                    "workload_fingerprint": workload,
                },
                "real_failure_fallback": fallback_trace,
            },
        )
        write(
            artifact_dir / "contract-evidence.json",
            {
                "contracts": [
                    {
                        "runtime_id": record.runtime_id,
                        "binary_sha256": record.binary_sha256,
                        "adapter_identity": record.adapter_identity,
                        "hardware_fingerprint": record.hardware_fingerprint,
                        "contract_protocol": record.contract_protocol,
                        "result": record.result,
                        "executed_at_utc": record.executed_at_utc,
                        "artifact_path": record.artifact_path,
                    }
                    for record in contract_records.values()
                ]
            },
        )
        write(
            artifact_dir / "quality-results.json",
            {
                "exact_answer": "passed",
                "benchmark_output_nonempty": "passed",
                "finite_metrics": "passed",
                "actual_generated_tokens": {
                    runtime_id: [
                        int(item["generated_tokens"])
                        for item in raw
                        if item["runtime_id"] == runtime_id
                    ]
                    for runtime_id in binaries
                },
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
    finally:
        for adapter in reversed(adapters):
            try:
                adapter.unload()
            except Exception:
                pass
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
