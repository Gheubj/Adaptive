"""Real CPU smoke, cold CLI/API and warm core/API pairs, and HTTP lifecycle checks.

This is not a full E1 acceptance test or a pure transport overhead benchmark.
No external client compatibility is inferred from this protocol.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import signal
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import httpx
import psutil
from run_phase7_runtime_research import (
    CONTRACT_PROTOCOL,
    LLAMA_REVISION,
    MODEL_REVISION,
    MODEL_SHA256,
    MODEL_SIZE,
    _real_contract,
    sha256,
    write,
)

from adaptive_local.hardware.inspect import inspect_hardware
from adaptive_local.models import LocalModel
from adaptive_local.runtimes.intelligence import RuntimeContractEvidence
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter

MODEL_ID = "approved"
PROMPT = "Explain in one short sentence why repeatable measurements matter."
BLOCKS = 4
SEED = 3407
TOKENS = 24


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class TreeMemory:
    def __init__(self, process: subprocess.Popen):
        self.process = process
        self.peak = 0
        self.children = {}
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.sample, daemon=True)

    def sample(self):
        while not self.stop.is_set():
            try:
                root = psutil.Process(self.process.pid)
                children = root.children(recursive=True)
                self.children.update({(p.pid, p.create_time()): p for p in children})
                self.peak = max(self.peak, sum(p.memory_info().rss for p in [root, *children]))
            except (psutil.Error, OSError):
                pass
            self.stop.wait(0.02)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_args):
        self.stop.set()
        self.thread.join(timeout=2)

    def surviving_children(self):
        result = []
        for (_pid, created), process in self.children.items():
            try:
                if process.is_running() and process.create_time() == created:
                    if process.status() != psutil.STATUS_ZOMBIE:
                        result.append(process)
            except psutil.Error:
                pass
        return result


def stop_owned(process, memory, *, require_success=True):
    forced_shutdown = False
    if process.poll() is None:
        process.send_signal(signal.SIGINT)
        try:
            process.wait(timeout=45)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            forced_shutdown = True
    survivors = memory.surviving_children()
    if survivors:
        # Only exact descendants observed during this isolated research run.
        for child in survivors:
            try:
                child.terminate()
            except psutil.Error:
                pass
        _, alive = psutil.wait_procs(survivors, timeout=5)
        for child in alive:
            try:
                child.kill()
            except psutil.Error:
                pass
        raise RuntimeError("owned descendants survived service shutdown")
    if forced_shutdown or (require_success and process.returncode != 0):
        raise RuntimeError("service exited unsuccessfully or needed forced shutdown")


def verify_artifacts(work: Path):
    evidence = json.loads((work / "provisioned.json").read_text())
    runtime = Path(evidence["runtime"]).resolve()
    model = Path(evidence["model"]).resolve()
    if not runtime.is_relative_to(work) or not model.is_relative_to(work):
        raise RuntimeError("artifact escaped the temporary workspace")
    if (
        evidence["runtime_revision"] != LLAMA_REVISION
        or evidence["model_revision"] != MODEL_REVISION
        or evidence["model_sha256"] != MODEL_SHA256
        or not runtime.is_file()
        or not os.access(runtime, os.X_OK)
        or sha256(runtime) != evidence["runtime_sha256"]
        or model.stat().st_size != MODEL_SIZE
        or sha256(model) != MODEL_SHA256
    ):
        raise RuntimeError("artifact identity verification failed")
    return runtime, model, evidence


class ResearchFailure(RuntimeError):
    """Export only controlled diagnostic codes, never raw subprocess output."""

    def __init__(self, code: str, *, exit_code: int | None = None):
        super().__init__(code)
        self.code = code
        self.exit_code = exit_code


def verify_runtime_contract(runtime: Path, model: Path, private: Path):
    """The CLI requires actual contract evidence for this binary AND host."""
    fingerprint = inspect_hardware(Path("."), runtime).fingerprint.digest
    local_model = LocalModel(MODEL_ID, model, file_sha256=MODEL_SHA256)
    with LlamaCppAdapter(runtime, threads=1, context_length=2048) as adapter:
        result = _real_contract(adapter, local_model)
    if result.get("contract_result") != "passed":
        raise ResearchFailure("runtime_contract_not_passed")
    record = RuntimeContractEvidence(
        runtime_id="llama.cpp",
        binary_sha256=sha256(runtime),
        adapter_identity="adaptive_local.runtimes.llama.cpp.adapter.v1",
        hardware_fingerprint=fingerprint,
        contract_protocol=CONTRACT_PROTOCOL,
        result="passed",
        executed_at_utc=datetime.now(UTC).isoformat(),
        artifact_path="measurements.json#runtime_contract",
    )
    write(private / "runtime-cache" / "contract-evidence.json", {"contracts": [asdict(record)]})
    return {"result": result, "evidence": asdict(record)}


def cli_failure_code(stderr: str) -> str:
    if "runtime verification is detected" in stderr:
        return "cli_runtime_contract_missing_or_invalid"
    if "not enough currently available RAM" in stderr:
        return "cli_insufficient_available_ram"
    if "not eligible" in stderr:
        return "cli_engine_not_eligible"
    if "unrecognized arguments" in stderr:
        return "cli_invalid_arguments"
    return "cli_nonzero_exit"


def config_files(private: Path, runtime: Path, model: Path):
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    registry = private / "registry.json"
    registry.write_text(json.dumps({"models": [{"model_id": MODEL_ID, "path": str(model)}]}))
    config = private / "adaptive.toml"
    config.write_text(
        f"[adaptive]\nregistry_path={json.dumps(str(registry))}\n"
        f"runtime_path={json.dumps(str(runtime))}\nthreads=1\ncontext_length=2048\n"
    )
    return config


@contextmanager
def running_api(config: Path, private: Path):
    port = free_port()
    token_file = private / "token"
    base = f"http://127.0.0.1:{port}"
    start = time.perf_counter()
    with (private / "service.log").open("w") as log:
        process = subprocess.Popen(
            [
                "adaptive",
                "--config",
                str(config),
                "serve",
                "--port",
                str(port),
                "--token-file",
                str(token_file),
            ],
            stdout=log,
            stderr=log,
        )
        with TreeMemory(process) as memory:
            try:
                deadline = time.monotonic() + 30
                with httpx.Client(timeout=150, trust_env=False) as client:
                    while time.monotonic() < deadline:
                        if process.poll() is not None:
                            raise RuntimeError("API exited before readiness")
                        if token_file.is_file():
                            token = token_file.read_text().strip()
                            if len(token) >= 32:
                                client.headers["Authorization"] = f"Bearer {token}"
                                try:
                                    health = client.get(base + "/health", timeout=1)
                                    if (
                                        health.status_code == 200
                                        and health.json()["status"] == "ok"
                                    ):
                                        break
                                except (httpx.HTTPError, ValueError, KeyError):
                                    pass
                        time.sleep(0.1)
                    else:
                        raise RuntimeError("authenticated readiness timed out")
                    yield client, base, token, memory, start
            finally:
                stop_owned(process, memory)


def check_http(client, base):
    models = client.get(base + "/v1/models")
    models.raise_for_status()
    if {item["id"] for item in models.json()["data"]} != {MODEL_ID}:
        raise RuntimeError("registered model discovery failed")
    with httpx.Client(trust_env=False, timeout=5) as unauthenticated:
        if unauthenticated.get(base + "/v1/models").status_code != 401:
            raise RuntimeError("authentication rejection failed")
    denied = client.get(base + "/v1/models", headers={"Origin": "https://invalid.example"})
    if denied.status_code != 403:
        raise RuntimeError("origin rejection failed")
    response = client.post(
        base + "/v1/chat/completions",
        json={
            "model": "not-registered.gguf",
            "messages": [{"role": "user", "content": "ok"}],
        },
    )
    if response.status_code != 404:
        raise RuntimeError("unregistered model rejection failed")
    return {"authentication": True, "origin": True, "registered_models_only": True}


def hash_output(text):
    return hashlib.sha256(text.strip().encode()).hexdigest()


def sample_api(config, private):
    with running_api(config, private) as (client, base, _, memory, started):
        request_start = time.perf_counter()
        response = client.post(
            base + "/v1/chat/completions",
            json={
                "model": MODEL_ID,
                "messages": [{"role": "user", "content": PROMPT}],
                "max_tokens": TOKENS,
                "temperature": 0,
                "seed": SEED,
            },
        )
        response.raise_for_status()
        body = response.json()
        elapsed = time.perf_counter() - request_start
        text = body["choices"][0]["message"]["content"]
        if not text.strip():
            raise RuntimeError("empty API response")
        return {
            "mode": "api",
            "request_seconds": elapsed,
            "cold_wall_seconds": time.perf_counter() - started,
            "completion_tokens": body["usage"]["completion_tokens"],
            "peak_tree_rss_bytes": memory.peak,
            "output_sha256": hash_output(text),
        }


def sample_cli(config, private):
    start = time.perf_counter()
    with (private / "cli.out").open("w+") as stdout, (private / "cli.err").open("w+") as stderr:
        process = subprocess.Popen(
            [
                "adaptive",
                "--config",
                str(config),
                "run",
                MODEL_ID,
                "--prompt",
                PROMPT,
                "--threads",
                "1",
                "--context-length",
                "2048",
                "--max-tokens",
                str(TOKENS),
                "--temperature",
                "0",
                "--seed",
                str(SEED),
                "--no-profile",
                "--engine",
                "llama.cpp",
                "--runtime-cache",
                str(private / "runtime-cache"),
            ],
            stdout=stdout,
            stderr=stderr,
        )
        with TreeMemory(process) as memory:
            try:
                process.wait(timeout=150)
            except subprocess.TimeoutExpired as error:
                try:
                    stop_owned(process, memory)
                except RuntimeError as cleanup_error:
                    raise ResearchFailure("cli_timeout_cleanup_failed") from cleanup_error
                raise ResearchFailure("cli_timeout") from error
            stderr.seek(0)
            diagnostic = stderr.read()
            if process.returncode != 0:
                # Preserve the actual CLI error category while checking for owned children.
                try:
                    stop_owned(process, memory, require_success=False)
                except RuntimeError as error:
                    raise ResearchFailure("cli_cleanup_failed") from error
                raise ResearchFailure(cli_failure_code(diagnostic), exit_code=process.returncode)
            stop_owned(process, memory)
            elapsed = time.perf_counter() - start
            stdout.seek(0)
            text = stdout.read().strip()
            stderr.seek(0)
            diagnostic = stderr.read()
            if not text:
                raise ResearchFailure("cli_empty_response")
            # The CLI emits JSON timings after its answer; ignore preceding diagnostics.
            decoder = json.JSONDecoder()
            usage = None
            for offset, char in enumerate(diagnostic):
                if char == "{":
                    try:
                        obj, _ = decoder.raw_decode(diagnostic[offset:])
                        if isinstance(obj, dict) and "generated_tokens" in obj:
                            usage = obj
                    except ValueError:
                        continue
            if usage is None:
                raise ResearchFailure("cli_timing_metadata_unavailable")
            return {
                "mode": "cli",
                "cold_wall_seconds": elapsed,
                "request_seconds": usage["elapsed_seconds"],
                "completion_tokens": usage["generated_tokens"],
                "peak_tree_rss_bytes": memory.peak,
                "output_sha256": hash_output(text),
            }


def main() -> int:
    from e1_live_checks import (
        cancel_and_recover,
        check_clients,
        check_resource_rejection,
        warm_pairs,
    )
    from validate_e1_openai import validate

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    work = args.work_dir.resolve()
    output = args.output.resolve()
    if output.is_relative_to(work) or work.is_relative_to(output):
        raise RuntimeError("public evidence and private workspace must be disjoint")
    output.mkdir(parents=True, exist_ok=True)
    evidence = {
        "protocol": "e1-real-cpu-v2",
        "status": "FAILED",
        "stage": "artifact_check",
        "open_webui": "NOT_TESTED",
        "continue": "NOT_TESTED",
        "pairs": [],
    }
    try:
        runtime, model, identity = verify_artifacts(work)
        evidence["identity"] = {
            key: identity[key]
            for key in (
                "runtime_revision",
                "runtime_sha256",
                "model_revision",
                "model_sha256",
                "model_size",
                "environment",
            )
        }
        private = work / "private"
        config = config_files(private, runtime, model)
        evidence["stage"] = "http_and_sdk"
        with running_api(config, private) as (client, base, token, _, _):
            evidence["http"] = check_http(client, base)
            evidence["openai_sdk"] = validate(base + "/v1", token, MODEL_ID)
        evidence["stage"] = "runtime_contract"
        evidence["runtime_contract"] = verify_runtime_contract(runtime, model, private)
        evidence["stage"] = "cold_pair_benchmark"
        orders = [("cli", "api")] * (BLOCKS // 2) + [("api", "cli")] * (BLOCKS // 2)
        random.Random(SEED).shuffle(orders)
        for block, order in enumerate(orders, 1):
            rows = {}
            pair = {"block": block, "order": order, "rows": rows, "output_equivalent": None}
            evidence["pairs"].append(pair)
            for mode in order:
                evidence["active_sample"] = {"block": block, "mode": mode}
                rows[mode] = (sample_cli if mode == "cli" else sample_api)(config, private)
            same = rows["cli"]["output_sha256"] == rows["api"]["output_sha256"]
            pair["output_equivalent"] = same
            if not same:
                raise ResearchFailure("cli_api_output_equivalence_failed")
        evidence.pop("active_sample", None)
        evidence["stage"] = "warm_core_api_pairs"
        evidence["warm_pairs"] = []
        warm_pairs(runtime, model, config, private, running_api, evidence["warm_pairs"])
        evidence["stage"] = "api_lifecycle"
        with running_api(config, private) as (client, base, token, memory, _):
            evidence["concurrent_clients"] = check_clients(client, base, token)
            evidence["api_cancel"] = cancel_and_recover(client, base, memory, disconnect=False)
            evidence["api_disconnect"] = cancel_and_recover(client, base, memory, disconnect=True)
        evidence["stage"] = "api_resource_rejection"
        evidence["api_resource_rejection"] = check_resource_rejection(config, private, running_api)
        evidence["status"] = "CPU_EXTENDED_PROTOCOL_PASSED"
        evidence["stage"] = "complete"
        return 0
    except Exception as error:
        evidence["error_type"] = type(error).__name__
        if isinstance(error, ResearchFailure):
            evidence["error_code"] = error.code
            if error.exit_code is not None:
                evidence["exit_code"] = error.exit_code
        elif isinstance(error, httpx.HTTPStatusError):
            evidence["http_status"] = error.response.status_code
        elif isinstance(error, RuntimeError) and str(error) in {
            "unexpected_stream_error",
            "mixed_request_ids",
            "incomplete_stream",
            "invalid_finish_reason",
            "empty_answer",
            "expected_one_owned_runtime",
            "cancelled_runtime_survived",
            "no_cancellable_stream",
            "no_cancellable_content",
            "cancel_not_accepted",
            "cancel_reported_success",
            "cancel_terminal_error_missing",
            "recovery_answer_failed",
            "request_id_reused",
            "stale_cancel_accepted",
            "isolation_control_quality",
            "concurrent_output_mismatch",
            "mixed_client_ids",
            "core_stream_error",
            "core_stream_incomplete",
            "invalid_warm_sample",
            "warm_output_mismatch",
            "resource_rejection_not_http_503",
            "wrong_error_type",
            "runtime_started_after_rejection",
        }:
            evidence["error_code"] = str(error)
        print(
            f"E1 real validation failed in {evidence['stage']}: "
            f"{evidence.get('error_code', type(error).__name__)}"
        )
        return 1
    finally:
        write(output / "measurements.json", evidence)


if __name__ == "__main__":
    raise SystemExit(main())
