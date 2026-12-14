from __future__ import annotations

import argparse
import hashlib
import json
import logging
import shutil
import sys
import time
from importlib.resources import files
from pathlib import Path

from pydantic import ValidationError

from adaptive_local import __version__
from adaptive_local.api import LocalApiService, load_or_create_token
from adaptive_local.api import serve as serve_api
from adaptive_local.benchmark.comparison import compare_configurations
from adaptive_local.benchmark.reporting import build_report
from adaptive_local.benchmark.runner import BenchmarkRunner
from adaptive_local.benchmark.schemas import (
    BenchmarkConfiguration,
    BenchmarkRun,
    ExperimentManifest,
)
from adaptive_local.benchmark.storage import read_jsonl
from adaptive_local.benchmark.workloads import load_suite
from adaptive_local.config import load_config
from adaptive_local.diagnostics import run_doctor
from adaptive_local.errors import AdaptiveError, InsufficientResourcesError
from adaptive_local.hardware import benchmark_hardware, inspect_hardware
from adaptive_local.hub import ModelHubService, ModelPreferences
from adaptive_local.models import ModelRegistry
from adaptive_local.onboarding import (
    SetupTransaction,
    ensure_token,
    integration_report,
    preflight,
    render_preflight,
    user_paths,
    verify_local_installation,
    write_config,
)
from adaptive_local.optimization.autotune import AutoTuneController, TuneMode, TuneProfile
from adaptive_local.optimization.autotune.cache import ProfileCache
from adaptive_local.optimization.autotune.explanation import explain_profile
from adaptive_local.quantization import Precision, QuantizationPlanner, capability_registry
from adaptive_local.quantization.execution import execute_quantization
from adaptive_local.resources.actions import ActionExecutor
from adaptive_local.resources.admission import AdmissionController
from adaptive_local.resources.capabilities import detect_control_capabilities
from adaptive_local.resources.controller import ResourceController
from adaptive_local.resources.feedback import FeedbackCoordinator
from adaptive_local.resources.linux_controls import LinuxResourceControlBackend
from adaptive_local.resources.monitor import ResourceMonitor, collect_snapshot
from adaptive_local.resources.schemas import AdmissionRequest
from adaptive_local.resources.session import ManagedRuntimeSession, RequestState, SessionRequest
from adaptive_local.runtimes.artifacts import load_catalog, sha256_file
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.cache import RuntimeCache
from adaptive_local.runtimes.errors import RuntimeManagementError
from adaptive_local.runtimes.installer import RuntimeInstaller
from adaptive_local.runtimes.intelligence import (
    ComparativeEvidenceStore,
    RuntimeContractEvidence,
    RuntimeSelectionStore,
    RuntimeSelector,
    builtin_runtime_descriptors,
    executable_descriptor,
    workload_fingerprint,
)
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter
from adaptive_local.runtimes.manager import RuntimeManager
from adaptive_local.runtimes.schemas import RuntimeConfig


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="adaptive",
        description="Adaptive — Local AI, optimized for your hardware.",
    )
    parser.add_argument("--version", action="version", version=f"adaptive {__version__}")
    parser.add_argument("--config", type=Path, help="path to adaptive.toml")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="check local runtime readiness")
    monitor = commands.add_parser(
        "monitor", help="inspect local resource telemetry without control"
    )
    monitor.add_argument("--once", action="store_true", help="collect one bounded sample and exit")
    monitor.add_argument("--json", action="store_true", dest="as_json")
    monitor.add_argument("--interval", type=float, default=1.0)
    hardware = commands.add_parser("hardware", help="inspect and benchmark local hardware")
    hardware_sub = hardware.add_subparsers(dest="hardware_command", required=True)
    inspect_parser = hardware_sub.add_parser("inspect")
    inspect_parser.add_argument("--json", action="store_true", dest="as_json")
    inspect_parser.add_argument("--refresh", action="store_true")
    benchmark_parser = hardware_sub.add_parser("benchmark")
    benchmark_parser.add_argument("--json", action="store_true", dest="as_json")
    benchmark_parser.add_argument("--refresh", action="store_true")
    benchmark_parser.add_argument("--repetitions", type=int, default=5)
    models = commands.add_parser("models", help="inspect registered local models")
    models_sub = models.add_subparsers(dest="models_command", required=True)
    list_parser = models_sub.add_parser("list")
    list_parser.add_argument("--verify-hash", action="store_true")
    import_parser = models_sub.add_parser("import", help="validate and register a local GGUF")
    import_parser.add_argument("path", type=Path)
    import_parser.add_argument("--id", dest="model_id")
    import_parser.add_argument("--json", action="store_true", dest="as_json")
    search = commands.add_parser("search", help="search Hugging Face model metadata")
    search.add_argument("query", nargs="?")
    search.add_argument("--limit", type=int, default=10)
    search.add_argument("--json", action="store_true", dest="as_json")
    recommend = commands.add_parser("recommend", help="recommend compatible GGUF artifacts")
    recommend.add_argument("query", nargs="?")
    recommend.add_argument("--task", default="general chat")
    recommend.add_argument("--language")
    recommend.add_argument(
        "--quality-vs-speed", choices=("quality", "balanced", "speed"), default="balanced"
    )
    recommend.add_argument("--context-length", type=int, default=2048)
    recommend.add_argument("--memory-budget-gib", type=float)
    recommend.add_argument("--disk-budget-gib", type=float)
    recommend.add_argument("--json", action="store_true", dest="as_json")
    pull = commands.add_parser("pull", help="download one reviewed GGUF artifact")
    pull.add_argument("repo_id")
    pull.add_argument("filename")
    pull.add_argument("--id", dest="model_id", required=True)
    pull.add_argument("--revision", required=True, help="exact reviewed immutable commit SHA")
    pull.add_argument("--destination", type=Path, default=Path("data/models"))
    pull.add_argument("--yes", action="store_true", help="confirm the reviewed download")
    pull.add_argument("--accept-gated", action="store_true")
    pull.add_argument("--json", action="store_true", dest="as_json")
    setup = commands.add_parser("setup", help="guided, explicit local-model onboarding")
    setup.add_argument("--query")
    setup.add_argument("--model-repo", help="exact reviewed Hugging Face repository")
    setup.add_argument("--model-filename", help="exact reviewed GGUF filename")
    setup.add_argument("--model-revision", help="exact reviewed immutable model revision")
    setup.add_argument("--task", default="general chat")
    setup.add_argument("--language")
    setup.add_argument(
        "--quality-vs-speed", choices=("quality", "balanced", "speed"), default="balanced"
    )
    setup.add_argument("--context-length", type=int, default=2048)
    setup.add_argument("--memory-budget-gib", type=float)
    setup.add_argument("--disk-budget-gib", type=float)
    setup.add_argument("--destination", type=Path, default=Path("data/models"))
    setup.add_argument("--home", type=Path, help="owner-owned Adaptive storage root")
    setup.add_argument("--runtime-archive", type=Path, help="reviewed runtime archive to install")
    setup.add_argument("--preflight-only", action="store_true")
    setup.add_argument("--model-id")
    setup.add_argument("--model-path", type=Path, help="owner-supplied GGUF to register")
    setup.add_argument(
        "--prepare-only",
        action="store_true",
        help="install and configure without first-inference/API verification",
    )
    setup.add_argument(
        "--verify",
        action="store_true",
        help="run one real inference and an authenticated loopback API smoke test",
    )
    setup.add_argument("--download", action="store_true")
    setup.add_argument("--yes", action="store_true")
    setup.add_argument("--non-interactive", action="store_true")
    setup.add_argument("--skip-download", action="store_true")
    setup.add_argument("--json", action="store_true", dest="as_json")
    integrate = commands.add_parser("integrate", help="prepare private client integration guidance")
    integrate_sub = integrate.add_subparsers(dest="integration_client", required=True)
    for client in ("continue", "open-webui"):
        child = integrate_sub.add_parser(client)
        child.add_argument("--home", type=Path, help="owner-owned Adaptive storage root")
        child.add_argument("--endpoint", default="http://127.0.0.1:8080/v1")
        child.add_argument("--json", action="store_true", dest="as_json")
    quantize = commands.add_parser("quantize", help="plan and run explicit model quantization")
    quantize_sub = quantize.add_subparsers(dest="quantize_command", required=True)
    quantize_caps = quantize_sub.add_parser("capabilities")
    quantize_caps.add_argument("--json", action="store_true", dest="as_json")
    quantize_plan = quantize_sub.add_parser("plan")
    quantize_plan.add_argument("source", type=Path)
    quantize_plan.add_argument(
        "--target", choices=tuple(item.value for item in Precision), required=True
    )
    quantize_plan.add_argument("--disk-budget-gib", type=float)
    quantize_plan.add_argument("--memory-budget-gib", type=float)
    quantize_plan.add_argument("--calibration", action="store_true")
    quantize_plan.add_argument("--json", action="store_true", dest="as_json")
    quantize_run = quantize_sub.add_parser("run")
    quantize_run.add_argument("source", type=Path)
    quantize_run.add_argument("output", type=Path)
    quantize_run.add_argument(
        "--target",
        choices=("q8_0", "q6_k", "q5_k_m", "q4_k_m", "k_quant", "i_quant"),
        required=True,
    )
    quantize_run.add_argument("--tool", type=Path, required=True)
    quantize_run.add_argument("--source-repo")
    quantize_run.add_argument("--source-revision")
    quantize_run.add_argument("--source-commit")
    quantize_run.add_argument("--source-precision", choices=("f32", "f16", "bf16"), required=True)
    quantize_run.add_argument("--expected-tool-sha256", required=True)
    quantize_run.add_argument("--estimated-memory-mib", type=int, required=True)
    quantize_run.add_argument("--yes", action="store_true")
    quantize_run.add_argument("--json", action="store_true", dest="as_json")
    run = commands.add_parser("run", help="run one local model through a verified engine")
    run.add_argument("model", help="registered model ID or path to a .gguf file")
    run.add_argument("--prompt", required=True)
    run.add_argument("--max-tokens", type=int, default=64)
    run.add_argument("--temperature", type=float, default=0.0)
    run.add_argument("--seed", type=int, default=3407)
    run.add_argument("--timeout", type=float)
    run.add_argument("--stream", action="store_true")
    run.add_argument("--threads", type=int)
    run.add_argument("--context-length", type=int)
    run.add_argument("--no-profile", action="store_true")
    run.add_argument(
        "--resource-management",
        action="store_true",
        help="experimental: enable only admission/FSM policy for this owned local run",
    )
    run.add_argument(
        "--managed-affinity-cpus",
        type=int,
        nargs="+",
        help=(
            "experimental opt-in: restrict only Adaptive's verified llama-server child "
            "while feedback reaches HIGH or CRITICAL; requires --resource-management"
        ),
    )
    run.add_argument("--profile", choices=tuple(item.value for item in TuneProfile))
    run.add_argument("--profile-cache", type=Path, default=Path(".adaptive/cache/autotune"))
    run.add_argument("--runtime", type=Path, help="explicit llama-server executable")
    run.add_argument(
        "--engine",
        choices=("auto", "llama.cpp", "ik_llama.cpp"),
        default="auto",
        help="verified engine selection; auto retains the verified llama.cpp default",
    )
    run.add_argument(
        "--runtime-cache",
        type=Path,
        default=Path(".adaptive/cache/runtimes/llamacpp"),
    )
    benchmark = commands.add_parser("benchmark", help="run reproducible local model benchmarks")
    benchmark_sub = benchmark.add_subparsers(dest="benchmark_command", required=True)
    benchmark_run = benchmark_sub.add_parser("run")
    benchmark_run.add_argument("--model", required=True)
    benchmark_run.add_argument("--runtime", type=Path)
    benchmark_run.add_argument(
        "--suite", choices=("quick", "standard", "extended", "holdout"), default="quick"
    )
    benchmark_run.add_argument("--output", type=Path, default=Path("benchmark-results"))
    benchmark_run.add_argument("--threads", type=int, nargs="+", default=[2, 4])
    benchmark_run.add_argument("--context-length", type=int)
    benchmark_run.add_argument("--repetitions", type=int, default=10)
    benchmark_run.add_argument("--warmups", type=int, default=2)
    benchmark_run.add_argument("--cold-runs", type=int, default=5)
    benchmark_run.add_argument("--sample-interval", type=float, default=0.1)
    benchmark_run.add_argument("--no-sampler", action="store_true")
    benchmark_run.add_argument("--workload", action="append", dest="workloads")
    benchmark_run.add_argument("--desktop-sentinel", action="store_true")
    benchmark_list = benchmark_sub.add_parser("list")
    benchmark_list.add_argument("--suite", choices=("quick", "standard", "extended", "holdout"))
    benchmark_list.add_argument("--json", action="store_true", dest="as_json")
    benchmark_report = benchmark_sub.add_parser("report")
    benchmark_report.add_argument("directory", type=Path)
    benchmark_compare = benchmark_sub.add_parser("compare")
    benchmark_compare.add_argument("directory", type=Path)
    benchmark_compare.add_argument("--baseline", required=True)
    benchmark_compare.add_argument("--candidate", required=True)
    runtime = commands.add_parser("runtime", help="inspect and manage local inference runtimes")
    runtime_sub = runtime.add_subparsers(dest="runtime_command", required=True)
    for name in ("list", "inspect"):
        child = runtime_sub.add_parser(name)
        child.add_argument("--cache", type=Path)
    runtime_install = runtime_sub.add_parser("install")
    runtime_install.add_argument("--artifact", required=True)
    runtime_install.add_argument(
        "--archive", type=Path, help="owner-supplied archive; otherwise use verified catalog URL"
    )
    runtime_install.add_argument("--cache", type=Path)
    runtime_install.add_argument("--yes", action="store_true")
    runtime_verify = runtime_sub.add_parser("verify")
    runtime_verify.add_argument("artifact_id")
    runtime_verify.add_argument("--cache", type=Path)
    runtime_rollback = runtime_sub.add_parser("rollback")
    runtime_rollback.add_argument("--cache", type=Path)
    runtime_select = runtime_sub.add_parser(
        "select", help="explain a verified runtime selection without installing anything"
    )
    runtime_select.add_argument("model", help="registered model ID or a local GGUF path")
    runtime_select.add_argument(
        "--engine", choices=("auto", "llama.cpp", "ik_llama.cpp"), default="auto"
    )
    runtime_select.add_argument("--runtime", type=Path, help="explicit llama-server executable")
    runtime_select.add_argument("--cache", type=Path)
    runtime_select.add_argument("--prompt", default="")
    runtime_select.add_argument("--max-tokens", type=int, default=128)
    runtime_select.add_argument("--temperature", type=float, default=0.7)
    runtime_select.add_argument("--seed", type=int, default=3407)
    runtime_select.add_argument("--context-length", type=int)
    runtime_select.add_argument("--threads", type=int)
    runtime_select.add_argument("--stream", action="store_true")
    runtime_select.add_argument("--json", action="store_true", dest="as_json")
    tune = commands.add_parser("tune", help="measure and validate a local inference profile")
    tune.add_argument("model")
    tune.add_argument("--mode", choices=tuple(item.value for item in TuneMode), default="quick")
    tune.add_argument(
        "--profile", choices=tuple(item.value for item in TuneProfile), default="balanced"
    )
    tune.add_argument("--time-budget", type=float)
    tune.add_argument("--max-trials", type=int)
    tune.add_argument("--runtime", type=Path)
    tune.add_argument(
        "--runtime-cache", type=Path, default=Path(".adaptive/cache/runtimes/llamacpp")
    )
    tune.add_argument("--profile-cache", type=Path, default=Path(".adaptive/cache/autotune"))
    tune.add_argument("--output", type=Path, default=Path("autotune-results"))
    compare = commands.add_parser("compare", help="compare two configurations in a benchmark")
    compare.add_argument("directory", type=Path)
    compare.add_argument("--baseline", required=True)
    compare.add_argument("--candidate", required=True)
    explain = commands.add_parser("explain", help="explain a validated tuning profile")
    explain.add_argument("model")
    explain.add_argument("--runtime", type=Path)
    explain.add_argument(
        "--runtime-cache", type=Path, default=Path(".adaptive/cache/runtimes/llamacpp")
    )
    explain.add_argument("--profile-cache", type=Path, default=Path(".adaptive/cache/autotune"))
    explain.add_argument("--context-length", type=int)
    serve = commands.add_parser("serve", help="serve the opt-in loopback OpenAI-compatible API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    serve.add_argument("--token-file", type=Path)
    serve.add_argument("--runtime", type=Path)
    serve.add_argument("--runtime-cache", type=Path)
    serve.add_argument("--threads", type=int)
    serve.add_argument("--context-length", type=int)
    serve.add_argument("--origin", help="optional exact browser Origin allowed by CORS")
    return parser


def _runtime_cache(args: argparse.Namespace) -> RuntimeCache:
    root = args.cache or Path(".adaptive/cache/runtimes/llamacpp")
    return RuntimeCache(root)


def _catalog():
    path = Path(str(files("adaptive_local.runtimes").joinpath("catalog.json")))
    return load_catalog(path)


def _downloadable_runtime_artifact():
    candidates = tuple(
        item
        for item in _catalog()
        if item.download_url is not None and item.provenance_status == "authenticated"
    )
    if len(candidates) != 1:
        raise ValueError(
            "Quick Setup requires exactly one authenticated downloadable CPU runtime artifact"
        )
    return candidates[0]


def _artifact_for_archive(archive: Path):
    if not archive.is_file():
        raise ValueError(f"runtime archive was not found: {archive}")
    digest = sha256_file(archive)
    matches = tuple(item for item in _catalog() if item.sha256 == digest)
    if len(matches) != 1:
        raise ValueError("runtime archive does not match exactly one catalog artifact")
    return matches[0]


def _contract_evidence(
    cache_root: Path, runtime_id: str, binary_sha256: str, hardware_fingerprint: str
) -> RuntimeContractEvidence | None:
    """Load a runner-produced, structured contract record for one exact binary."""
    try:
        payload = json.loads((cache_root / "contract-evidence.json").read_text())
        records = payload.get("contracts") if isinstance(payload, dict) else None
        if not isinstance(records, list):
            return None
        for record in records:
            if not isinstance(record, dict):
                continue
            evidence = RuntimeContractEvidence(**record)
            if evidence.validates(runtime_id, binary_sha256, hardware_fingerprint):
                return evidence
    except (OSError, json.JSONDecodeError, TypeError):
        return None
    return None


def _runtime_selector(
    runtime_path: Path, cache_root: Path, *, hardware_fingerprint: str
) -> RuntimeSelector:
    """Build an evidence-only selector around the already resolved llama runtime.

    Other roadmap runtimes remain visible as unknown or unsupported descriptors until a
    separately verified adapter and executable are available. This function never installs,
    downloads, or converts anything.
    """
    binary_sha256 = _file_sha256(runtime_path)
    discovered = executable_descriptor(
        "llama.cpp",
        runtime_path,
        contract_evidence=_contract_evidence(
            cache_root, "llama.cpp", binary_sha256, hardware_fingerprint
        ),
    )
    descriptors = (discovered,) + tuple(
        item for item in builtin_runtime_descriptors() if item.runtime_id != "llama.cpp"
    )
    return RuntimeSelector(
        descriptors,
        RuntimeSelectionStore(cache_root / "selection.json"),
        ComparativeEvidenceStore(cache_root / "comparative-evidence.json"),
    )


def _runtime_command(args: argparse.Namespace, config) -> int:
    cache = _runtime_cache(args)
    installer = RuntimeInstaller(cache)
    artifacts = {item.artifact_id: item for item in _catalog()}
    if args.runtime_command == "list":
        manager = RuntimeManager(cache.root)
        for item in manager.discover(config.runtime_path):
            print(
                json.dumps(
                    {
                        "source": item.source,
                        "path": str(item.executable),
                        "sha256": item.binary_sha256,
                        "artifact_id": item.artifact_id,
                        "active": item.active,
                    }
                )
            )
        for artifact in artifacts.values():
            print(json.dumps({"available_artifact": artifact.model_dump(mode="json")}))
        for descriptor in builtin_runtime_descriptors():
            print(
                json.dumps(
                    {
                        "runtime_id": descriptor.runtime_id,
                        "verification": descriptor.verification.value,
                        "formats": descriptor.supported_formats,
                        "limitations": descriptor.limitations,
                    }
                )
            )
        return 0
    if args.runtime_command == "inspect":
        executable = RuntimeManager(cache.root).resolve(config.runtime_path)
        runtime = LlamaCppAdapter(executable)
        print(
            json.dumps(
                {
                    "metadata": runtime.metadata().__dict__,
                    "capabilities": [
                        item.model_dump(mode="json") for item in runtime.detect_capabilities()
                    ],
                },
                indent=2,
            )
        )
        return 0
    if args.runtime_command == "install":
        if args.artifact not in artifacts:
            raise ValueError(f"unknown artifact: {args.artifact}")
        plan = installer.plan(artifacts[args.artifact])
        if not args.yes:
            print(
                json.dumps(
                    {
                        "plan": plan.model_dump(mode="json"),
                        "status": "approval_required",
                        "hint": "repeat with --yes after reviewing the plan",
                    },
                    indent=2,
                )
            )
            return 3
        archive = args.archive or installer.download(plan, approved=True)
        installed = installer.install_local_archive(plan, archive, approved=True)
        print(installed.model_dump_json(indent=2))
        return 0
    if args.runtime_command == "verify":
        print(installer.verify_installed(args.artifact_id).model_dump_json(indent=2))
        return 0
    if args.runtime_command == "select":
        model = _registry(config.registry_path).resolve(args.model)
        runtime_path = RuntimeManager(cache.root).resolve(args.runtime or config.runtime_path)
        profile = inspect_hardware(Path("."), runtime_path)
        context_length = args.context_length or getattr(config, "context_length", 2048)
        threads = args.threads or getattr(config, "threads", 1)
        selected = _runtime_selector(
            runtime_path, cache.root, hardware_fingerprint=profile.fingerprint.digest
        ).select(
            model,
            engine=args.engine,
            hardware_fingerprint=profile.fingerprint.digest,
            workload_fingerprint=workload_fingerprint(
                prompt=args.prompt,
                max_tokens=args.max_tokens,
                temperature=args.temperature,
                seed=args.seed,
                context_length=context_length,
                threads=threads,
                stream=args.stream,
            ),
        )
        payload = {
            "runtime_id": selected.runtime_id,
            "path": str(selected.executable),
            "selection_basis": selected.selection_basis,
            "excluded": selected.excluded,
        }
        print(json.dumps(payload, indent=2) if args.as_json else json.dumps(payload))
        return 0
    print(installer.rollback().model_dump_json(indent=2))
    return 0


def _benchmark(args: argparse.Namespace, config) -> int:
    if args.benchmark_command == "list":
        names = (args.suite,) if args.suite else ("quick", "standard", "extended", "holdout")
        for name in names:
            for item in load_suite(name):
                if args.as_json:
                    print(item.model_dump_json())
                else:
                    print(f"{name:8} {item.workload_id:24} {item.category}")
        return 0
    if args.benchmark_command == "report":
        print(build_report(args.directory), end="")
        return 0
    if args.benchmark_command == "compare":
        manifest = ExperimentManifest.model_validate_json(
            (args.directory / "experiment.json").read_text()
        )
        runs = read_jsonl(args.directory / "runs.jsonl", BenchmarkRun)
        result = compare_configurations(manifest, runs, args.baseline, args.candidate)
        print(result.model_dump_json(indent=2))
        return 0 if result.compatible else 1
    registry = _registry(config.registry_path)
    model = registry.resolve(args.model)
    context_length = args.context_length or config.context_length
    configurations = tuple(
        BenchmarkConfiguration(
            configuration_id=f"cpu-t{threads}-ctx{context_length}",
            threads=threads,
            context_length=context_length,
        )
        for threads in args.threads
    )
    runner = BenchmarkRunner(
        args.runtime or config.runtime_path,
        model,
        args.output,
        configurations,
        sample_interval_seconds=None if args.no_sampler else args.sample_interval,
        load_timeout_seconds=config.load_timeout_seconds,
        desktop_sentinel=args.desktop_sentinel,
    )
    workloads = load_suite(args.suite)
    if args.workloads:
        selected = set(args.workloads)
        workloads = tuple(item for item in workloads if item.workload_id in selected)
        missing = selected - {item.workload_id for item in workloads}
        if missing:
            raise ValueError(f"workloads not found in suite: {', '.join(sorted(missing))}")
        if not workloads:
            raise ValueError("at least one workload must be selected")
    directory = runner.run(
        args.suite,
        workloads,
        repetitions=args.repetitions,
        warmups=args.warmups,
        cold_runs=args.cold_runs,
    )
    print(directory)
    return 0


def _loaded(args: argparse.Namespace):
    loaded = load_config(args.config)
    logging.basicConfig(
        level=getattr(logging, loaded.config.log_level.upper(), logging.INFO),
        format="%(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    for warning in loaded.migration_warnings:
        print(f"migration warning: {warning}", file=sys.stderr)
    return loaded


def _monitor(args: argparse.Namespace) -> int:
    if args.interval <= 0:
        raise ValueError("--interval must be positive")
    monitor = ResourceMonitor(interval_seconds=args.interval)

    def emit(snapshot):
        payload = snapshot.model_dump(mode="json")
        payload["resource_management"] = {
            "status": "monitoring_only",
            "detail": "This standalone monitor cannot observe another Adaptive run.",
            "capabilities": [
                item.model_dump(mode="json") for item in detect_control_capabilities()
            ],
        }
        if args.as_json:
            print(json.dumps(payload))
        else:
            print(
                f"available_ram_bytes={snapshot.available_ram_bytes.value} control=monitoring_only"
            )

    try:
        if args.once:
            emit(monitor.sample_once())
        else:
            while True:
                emit(monitor.sample_once())
                time.sleep(args.interval)
    except KeyboardInterrupt:
        return 130
    return 0


def _registry(path: Path) -> ModelRegistry:
    return ModelRegistry.load(path)


def _model_hub_service() -> ModelHubService:
    import psutil

    return ModelHubService(
        available_ram=lambda: psutil.virtual_memory().available,
        disk_free=lambda: shutil.disk_usage(Path(".")).free,
    )


def _hub_payload(model) -> dict[str, object]:
    return {
        "repo_id": model.repo_id,
        "revision": model.revision,
        "tasks": model.tasks,
        "license": model.license,
        "gated": model.gated,
        "files": [item.__dict__ for item in model.files],
    }


def _hub_command(args: argparse.Namespace, config) -> int:
    hub = _model_hub_service()
    if args.command == "models":
        registry = _registry(config.registry_path)
        if args.models_command == "import":
            item = hub.import_gguf(args.path, registry, args.model_id)
            payload = {
                "model_id": item.model_id,
                "path": str(item.path),
                "sha256": item.file_sha256,
            }
            print(
                json.dumps(payload) if args.as_json else f"registered {item.model_id}: {item.path}"
            )
            return 0
        for item in registry.inspect(args.verify_hash):
            print(
                json.dumps(
                    {
                        "model_id": item.model.model_id,
                        "path": str(item.model.path),
                        "quantization": item.model.quantization,
                        "available": item.available,
                        "hash_valid": item.hash_valid,
                        "status": item.message,
                    }
                )
            )
        return 0
    if args.command == "search":
        result = hub.search(args.query, limit=args.limit)
        for item in result:
            print(
                json.dumps(_hub_payload(item))
                if args.as_json
                else f"{item.repo_id}  {item.revision or 'revision unknown'}"
            )
        return 0
    if args.command == "pull":
        model = hub.metadata(args.repo_id)
        if model.revision != args.revision:
            raise ValueError("remote revision differs from the revision you reviewed")
        artifact = next((item for item in model.files if item.name == args.filename), None)
        if artifact is None:
            raise ValueError("requested artifact was not found in model metadata")
        item = hub.pull(
            model,
            artifact,
            destination=args.destination,
            registry=_registry(config.registry_path),
            model_id=args.model_id,
            approved=args.yes,
            accept_gated=args.accept_gated,
        )
        print(
            json.dumps(
                {"model_id": item.model_id, "path": str(item.path), "revision": item.revision}
            )
            if args.as_json
            else f"downloaded and registered {item.model_id}"
        )
        return 0
    preferences = ModelPreferences(
        task=args.task,
        language=getattr(args, "language", None),
        quality_vs_speed=getattr(args, "quality_vs_speed", "balanced"),
        context_length=args.context_length,
        memory_budget_bytes=(
            int(args.memory_budget_gib * 1024**3)
            if getattr(args, "memory_budget_gib", None)
            else None
        ),
        disk_budget_bytes=(
            int(args.disk_budget_gib * 1024**3) if getattr(args, "disk_budget_gib", None) else None
        ),
    )
    if args.command == "setup" and args.preflight_only:
        paths = user_paths(args.home)
        paths["root"].mkdir(parents=True, exist_ok=True)
        runtime_path = config.runtime_path
        if not runtime_path.is_absolute() and not runtime_path.exists():
            runtime_path = (
                paths["runtime_cache"]
                / "installed"
                / "llamacpp-a300a9c-linux-x86_64-cpu-local"
                / "bin"
                / "llama-server"
            )
        facts = preflight(paths["root"], runtime=runtime_path)
        payload = facts.as_dict()
        print(json.dumps(payload, indent=2) if args.as_json else render_preflight(facts))
        return (
            0
            if facts.supported
            and facts.available_ram_bytes > 512 * 1024**2
            and facts.port_available
            else 1
        )
    exact_setup = (
        args.command == "setup" and args.model_repo and args.model_filename and args.model_revision
    )
    models = (
        ()
        if (args.command == "setup" and (args.skip_download or exact_setup))
        else hub.search(getattr(args, "query", None), limit=20)
    )
    recommendations = hub.recommend(models, preferences)
    if args.command == "recommend":
        for item in recommendations:
            payload = {
                "category": item.category,
                "repo_id": item.model.repo_id,
                "filename": item.artifact.name,
                "compatibility": item.compatibility.__dict__,
                "explanation": item.explanation,
            }
            print(
                json.dumps(payload)
                if args.as_json
                else (
                    f"{item.category}: {item.model.repo_id}/{item.artifact.name} — "
                    f"{item.explanation}"
                )
            )
        return 0
    if args.command == "setup":
        reviewed_selection = None
        if args.model_repo or args.model_filename or args.model_revision:
            if not (args.model_repo and args.model_filename and args.model_revision):
                raise ValueError(
                    "reviewed model setup requires --model-repo, --model-filename "
                    "and --model-revision"
                )
            reviewed_model = hub.metadata(args.model_repo)
            if reviewed_model.revision != args.model_revision:
                raise ValueError("remote revision differs from the reviewed model revision")
            reviewed_artifact = next(
                (item for item in reviewed_model.files if item.name == args.model_filename),
                None,
            )
            if reviewed_artifact is None:
                raise ValueError("reviewed GGUF artifact was not found in model metadata")
            reviewed_selection = hub.recommend((reviewed_model,), preferences)
            reviewed_selection = next(
                (
                    item
                    for item in reviewed_selection
                    if item.artifact.name == reviewed_artifact.name
                ),
                None,
            )
            if reviewed_selection is None:
                raise ValueError("reviewed GGUF artifact is not compatible with this host")
        paths = user_paths(args.home)
        paths["root"].mkdir(parents=True, exist_ok=True)
        transaction = SetupTransaction(paths)

        def verify_setup(**kwargs):
            try:
                return verify_local_installation(**kwargs)
            except Exception:
                transaction.rollback()
                raise

        def commit_setup() -> None:
            try:
                transaction.commit()
            except Exception:
                transaction.rollback()
                raise

        # Setup is the one command allowed to create the stable per-user layout.  An
        # explicit destination remains supported for existing scripted workflows.
        setup_destination = (
            args.destination if args.destination != Path("data/models") else paths["models"]
        )
        runtime_path = config.runtime_path
        if not runtime_path.is_absolute() and not runtime_path.exists():
            runtime_path = (
                paths["runtime_cache"]
                / "installed"
                / "llamacpp-a300a9c-linux-x86_64-cpu-local"
                / "bin"
                / "llama-server"
            )
        if args.runtime_archive:
            if not args.yes:
                raise ValueError("runtime installation requires --yes after reviewing the archive")
            artifact = _artifact_for_archive(args.runtime_archive)
            installer = RuntimeInstaller(RuntimeCache(paths["runtime_cache"]))
            installed = installer.install_local_archive(
                installer.plan(artifact),
                args.runtime_archive,
                approved=True,
            )
            runtime_path = installed.installation_path / artifact.executable_path
        if not runtime_path.is_file() and args.download and args.yes:
            artifact = _downloadable_runtime_artifact()
            installer = RuntimeInstaller(RuntimeCache(paths["runtime_cache"]))
            plan = installer.plan(artifact)
            archive = installer.download(plan, approved=True)
            installed = installer.install_local_archive(plan, archive, approved=True)
            runtime_path = installed.installation_path / artifact.executable_path
        facts = preflight(paths["root"], runtime=runtime_path)
        if args.preflight_only:
            payload = facts.as_dict()
            print(json.dumps(payload, indent=2) if args.as_json else render_preflight(facts))
            transaction.rollback()
            return (
                0
                if facts.supported
                and facts.available_ram_bytes > 512 * 1024**2
                and facts.port_available
                else 1
            )
        if not facts.supported:
            transaction.rollback()
            raise ValueError("Quick Setup supports Linux x86_64 CPU only")
        if args.as_json and not args.non_interactive:
            args.non_interactive = True
        interactive = sys.stdin.isatty() and not args.as_json and not args.non_interactive
        if interactive:
            if not runtime_path.is_file():
                consent = (
                    input("Install the reviewed Adaptive CPU runtime now? [yes/no]: ")
                    .strip()
                    .lower()
                )
                if consent != "yes":
                    print("Setup paused; runtime was not installed.")
                    return 0
                artifact = _downloadable_runtime_artifact()
                installer = RuntimeInstaller(RuntimeCache(paths["runtime_cache"]))
                plan = installer.plan(artifact)
                archive = installer.download(plan, approved=True)
                installed = installer.install_local_archive(plan, archive, approved=True)
                runtime_path = installed.installation_path / artifact.executable_path
                facts = preflight(paths["root"], runtime=runtime_path)
            profile = inspect_hardware(Path("."), config.runtime_path)
            print(
                f"Detected available RAM: {profile.available_ram_bytes / 1024**3:.2f} GiB. "
                "Press Enter to keep each shown default."
            )
            args.task = input(f"Task [{args.task}]: ").strip() or args.task
            args.language = input("Preferred language [any]: ").strip() or None
            context = input(f"Context length [{args.context_length}]: ").strip()
            args.context_length = int(context) if context else args.context_length
            quality = input(f"Quality/speed [{args.quality_vs_speed}]: ").strip()
            args.quality_vs_speed = quality or args.quality_vs_speed
            preferences = ModelPreferences(
                task=args.task,
                language=args.language,
                context_length=args.context_length,
                quality_vs_speed=args.quality_vs_speed,
            )
            recommendations = hub.recommend(models, preferences)
            if not recommendations:
                print(
                    "No verified-compatible recommendation. You can import your own GGUF instead."
                )
                return 1
            for index, item in enumerate(recommendations, start=1):
                print(
                    f"{index}. {item.model.repo_id}/{item.artifact.name} | license="
                    f"{item.model.license or 'unknown'} | "
                    f"revision={item.model.revision or 'unknown'} | "
                    f"size={item.artifact.size_bytes or 'unknown'}"
                )
            choice = input("Select number, or q to cancel: ").strip().lower()
            if choice == "q" or not choice:
                print("Setup cancelled; no model was downloaded.")
                return 0
            selected = recommendations[int(choice) - 1]
            confirmation = (
                input("Type yes to download this exact reviewed artifact: ").strip().lower()
            )
            if confirmation != "yes":
                print("Setup cancelled; no model was downloaded.")
                return 0
            item = hub.pull(
                selected.model,
                selected.artifact,
                destination=setup_destination,
                registry=_registry(transaction.registry),
                model_id=args.model_id or selected.artifact.name.rsplit(".", 1)[0],
                approved=True,
            )
            print(
                f"Downloaded and registered {item.model_id}. "
                "Run `adaptive doctor` before first inference."
            )
            write_config(
                transaction.config,
                registry=transaction.registry,
                runtime=runtime_path,
                context_length=args.context_length,
            )
            ensure_token(transaction.token)
            if not args.prepare_only:
                payload = {
                    "model_id": item.model_id,
                    "verification": verify_setup(
                        registry_path=transaction.registry,
                        runtime=runtime_path,
                        token_path=transaction.token,
                        context_length=args.context_length,
                        model_id=item.model_id,
                        threads=config.threads,
                        resource_policy=config.resource_policy,
                    ),
                }
            commit_setup()
            return 0
        payload = {
            "hardware_detected": True,
            "preflight": facts.as_dict(),
            "recommendations": [
                {
                    "category": item.category,
                    "repo_id": item.model.repo_id,
                    "filename": item.artifact.name,
                }
                for item in recommendations
            ],
            "downloaded": False,
            "next_step": "review a recommendation then use adaptive pull ... --yes",
        }
        if args.skip_download:
            payload["next_step"] = "import your own GGUF with adaptive models import PATH"
            write_config(
                transaction.config,
                registry=transaction.registry,
                runtime=runtime_path,
                context_length=args.context_length,
            )
            ensure_token(transaction.token)
            payload["config"] = str(paths["config"])
            if args.model_path:
                item = hub.import_gguf(
                    args.model_path, _registry(transaction.registry), args.model_id
                )
                payload["model_id"] = item.model_id
            if args.verify:
                payload["verification"] = verify_setup(
                    registry_path=transaction.registry,
                    runtime=runtime_path,
                    token_path=transaction.token,
                    context_length=args.context_length,
                    model_id=payload.get("model_id"),
                    threads=config.threads,
                    resource_policy=config.resource_policy,
                )
            commit_setup()
        elif args.download:
            if not args.yes:
                raise ValueError("noninteractive setup download requires --yes")
            if not recommendations and reviewed_selection is None:
                raise ValueError("no compatible model recommendation is available")
            chosen = reviewed_selection or recommendations[0]
            item = hub.pull(
                chosen.model,
                chosen.artifact,
                destination=setup_destination,
                registry=_registry(transaction.registry),
                model_id=getattr(args, "model_id", None) or chosen.artifact.name.rsplit(".", 1)[0],
                approved=True,
            )
            write_config(
                transaction.config,
                registry=transaction.registry,
                runtime=runtime_path,
                context_length=args.context_length,
            )
            ensure_token(transaction.token)
            payload.update(
                {"downloaded": True, "model_id": item.model_id, "config": str(paths["config"])}
            )
            if not args.prepare_only:
                payload["verification"] = verify_setup(
                    registry_path=transaction.registry,
                    runtime=runtime_path,
                    token_path=transaction.token,
                    context_length=args.context_length,
                    model_id=item.model_id,
                    threads=config.threads,
                    resource_policy=config.resource_policy,
                )
            commit_setup()
        elif not args.skip_download:
            write_config(
                transaction.config,
                registry=transaction.registry,
                runtime=runtime_path,
                context_length=args.context_length,
            )
            ensure_token(transaction.token)
            payload["config"] = str(paths["config"])
            commit_setup()
        print(json.dumps(payload, indent=2) if args.as_json else payload["next_step"])
        return 0
    raise ValueError(f"unsupported model hub command: {args.command}")


def _integration_command(args: argparse.Namespace) -> int:
    home = args.home or user_paths()["root"]
    payload = integration_report(args.integration_client, root=home, endpoint=args.endpoint)
    print(
        json.dumps(payload, indent=2)
        if args.as_json
        else (
            f"{args.integration_client}: {payload['endpoint']}\n"
            f"Token file: {payload['token_file']}\n"
            "Capabilities: text chat and streaming; tools/function calling disabled\n"
            f"Proxy exclusions: {', '.join(payload['proxy_exclusions'])}\n"
            f"{payload['instructions']}"
        )
    )
    return 0


def _quantize_command(args: argparse.Namespace) -> int:
    if args.quantize_command == "capabilities":
        payload = [item.model_dump(mode="json") for item in capability_registry()]
        print(
            json.dumps(payload, indent=2)
            if args.as_json
            else "\n".join(
                f"{item['name']}: {item['status']} ({item['artifact_format']})" for item in payload
            )
        )
        return 0
    if args.quantize_command == "plan":
        import psutil

        planner = QuantizationPlanner(available_ram_bytes=psutil.virtual_memory().available)
        plan = planner.plan(
            args.source,
            target=Precision(args.target),
            disk_budget_bytes=(
                int(args.disk_budget_gib * 1024**3) if args.disk_budget_gib else None
            ),
            memory_budget_bytes=(
                int(args.memory_budget_gib * 1024**3) if args.memory_budget_gib else None
            ),
            calibration=args.calibration,
        )
        print(json.dumps(plan.model_dump(mode="json"), indent=2) if args.as_json else plan)
        return 0 if plan.compatible else 2
    if not args.yes:
        raise ValueError("quantization requires --yes after reviewing the plan")
    import psutil

    planner = QuantizationPlanner(available_ram_bytes=psutil.virtual_memory().available)
    plan = planner.plan(
        args.source,
        target=Precision(args.target),
        source_precision=Precision(args.source_precision),
        tool_sha256=args.expected_tool_sha256,
        explicit_research_approval=True,
        expected_temporary_bytes=args.source.stat().st_size * 2,
        estimated_memory_bytes=args.estimated_memory_mib * 1024**2,
    )
    if not plan.compatible:
        raise ValueError("quantization plan rejected: " + "; ".join(plan.reasons))
    manifest_path = args.output.with_suffix(args.output.suffix + ".manifest.json")
    manifest = execute_quantization(
        args.source,
        args.output,
        target=Precision(args.target),
        quantize_tool=args.tool,
        source_commit=args.source_commit,
        source_repo=args.source_repo,
        source_revision=args.source_revision,
        source_precision=Precision(args.source_precision),
        expected_tool_sha256=args.expected_tool_sha256,
        approved=True,
        plan=plan,
        manifest_path=manifest_path,
        estimated_memory_bytes=args.estimated_memory_mib * 1024**2,
    )
    payload = {
        "output": str(args.output),
        "manifest": str(manifest_path),
        "sha256": manifest.output_sha256,
    }
    print(json.dumps(payload, indent=2) if args.as_json else f"quantized {args.output}")
    return 0


def _profile_application_allowed(args: argparse.Namespace, config_source: Path | None) -> bool:
    """Return true only for an explicit, unambiguous research-profile opt-in."""
    explicit_execution_config = (
        args.threads is not None or args.context_length is not None or config_source is not None
    )
    return args.profile is not None and not args.no_profile and not explicit_execution_config


def _run(args: argparse.Namespace, config, config_source: Path | None = None) -> int:
    registry = _registry(config.registry_path)
    model = registry.resolve(args.model)
    if not model.path.is_file():
        raise FileNotFoundError(f"model file not found: {model.path}")
    requested_runtime = args.runtime or config.runtime_path
    monitor: ResourceMonitor | None = None
    try:
        runtime_path = RuntimeManager(args.runtime_cache).resolve(requested_runtime)
    except Exception as error:
        compatible = [item.artifact_id for item in _catalog()]
        raise ValueError(
            f"no usable runtime found ({error}); compatible catalog artifacts: "
            f"{', '.join(compatible) or 'none'}. Review `adaptive runtime install` and approve "
            "the exact local archive or verified download before retrying"
        ) from error
    requested_context = args.context_length or config.context_length
    requested_threads = args.threads or config.threads
    profile = None
    hardware = inspect_hardware(Path("."), runtime_path)
    selector = _runtime_selector(
        runtime_path, args.runtime_cache, hardware_fingerprint=hardware.fingerprint.digest
    )
    selection = selector.select(
        model,
        engine=getattr(args, "engine", "auto"),
        hardware_fingerprint=hardware.fingerprint.digest,
        workload_fingerprint=workload_fingerprint(
            prompt=args.prompt,
            max_tokens=args.max_tokens,
            temperature=args.temperature,
            seed=args.seed,
            context_length=requested_context,
            threads=requested_threads,
            stream=args.stream,
        ),
    )
    runtime_path = selection.executable
    if _profile_application_allowed(args, config_source):
        profiles = ProfileCache(args.profile_cache).compatible_profiles(
            hardware_fingerprint=hardware.fingerprint.digest,
            model_sha256=_file_sha256(model.path),
            runtime_sha256=_file_sha256(runtime_path),
            required_context=requested_context,
            available_ram_bytes=hardware.available_ram_bytes,
        )
        wanted = TuneProfile(args.profile or TuneProfile.BALANCED)
        profile = next((item for item in profiles if item.key.objective == wanted), None)
        if profile:
            requested_threads = profile.selected.threads
            requested_context = profile.selected.context_size
            print(
                f"adaptive: using validated profile {wanted.value}: "
                f"{profile.selected.candidate_id}",
                file=sys.stderr,
            )
    reserve = 512 * 1024**2
    if model.path.stat().st_size + reserve > hardware.available_ram_bytes:
        raise InsufficientResourcesError(
            "not enough currently available RAM for a conservative Phase 0 load: "
            f"need at least {(model.path.stat().st_size + reserve) / 1024**3:.2f} GiB, "
            f"available {hardware.available_ram_bytes / 1024**3:.2f} GiB"
        )
    managed_affinity_cpus = tuple(getattr(args, "managed_affinity_cpus", ()) or ())
    if managed_affinity_cpus and not args.resource_management:
        raise ValueError("--managed-affinity-cpus requires --resource-management")
    policy = config.resource_policy.model_copy(update={"enabled": args.resource_management})
    admission = AdmissionController(policy)
    if policy.enabled:
        estimate = LlamaCppAdapter(
            runtime_path,
            threads=requested_threads,
            context_length=requested_context,
        ).estimate_memory(
            RuntimeConfig(
                model_id=model.model_id,
                model_path=model.path,
                cpu_threads=requested_threads,
                context_size=requested_context,
                startup_timeout=config.load_timeout_seconds,
                request_timeout=args.timeout or config.timeout_seconds,
            )
        )
        if estimate.maximum_bytes is None:
            raise InsufficientResourcesError(
                f"resource policy deferred: runtime memory estimate is unknown ({estimate.source})"
            )
        snapshot = collect_snapshot()
        controller = ResourceController(policy)
        event = controller.observe(snapshot)
        decision = admission.decide(
            AdmissionRequest(
                request_id="local-run",
                estimated_memory_bytes=estimate.maximum_bytes,
            ),
            available_bytes=snapshot.available_ram_bytes.value,
            pressure=controller.classify(snapshot),
            active_requests=0,
            pending_requests=0,
        )
        if decision.status.value != "accept":
            raise InsufficientResourcesError(
                f"resource policy {decision.status.value}: {decision.reason}"
            )
        if event:
            print(f"adaptive: resource state={event.current_state.value}", file=sys.stderr)
    request = GenerationRequest(
        prompt=args.prompt,
        max_tokens=args.max_tokens,
        temperature=args.temperature,
        seed=args.seed,
        timeout_seconds=args.timeout or config.timeout_seconds,
    )
    if policy.enabled and args.stream:
        raise ValueError("streaming is not yet supported with managed resource sessions")
    try:
        with LlamaCppAdapter(
            runtime_path,
            threads=requested_threads,
            threads_batch=profile.selected.threads_batch if profile else None,
            context_length=requested_context,
            batch_size=profile.selected.batch_size if profile else None,
            microbatch_size=profile.selected.microbatch_size if profile else None,
            mmap=profile.selected.mmap if profile else None,
            load_timeout_seconds=config.load_timeout_seconds,
        ) as runtime:
            runtime.load(model)
            session: ManagedRuntimeSession | None = None
            executor: ActionExecutor | None = None
            coordinator: FeedbackCoordinator | None = None
            if policy.enabled and runtime.process and isinstance(runtime.process.pid, int):
                session = ManagedRuntimeSession(
                    runtime,
                    model,
                    policy,
                    available_bytes=snapshot.available_ram_bytes.value or 0,
                )
                session.start()
                if managed_affinity_cpus:
                    identity = runtime.owned_process_identity()
                    if identity is None:
                        raise RuntimeError(
                            "managed affinity requires a verified Adaptive-owned llama-server child"
                        )
                    registry, _owned = identity

                    def owned_runtime_provider(adapter):
                        evidence = adapter.owned_process_identity()
                        return evidence[1] if evidence is not None else None

                    session.configure_owned_os_controls(
                        LinuxResourceControlBackend(registry),
                        owned_runtime_provider,
                        affinity_cpu_ids=managed_affinity_cpus,
                    )
                executor = ActionExecutor(session)
                coordinator = FeedbackCoordinator(controller, executor, session)
                # Initial preflight may already have placed the controller in a restrictive state.
                coordinator.observe(snapshot)
                coordinator.start_watchdog()

                def feedback(resource_snapshot):
                    coordinator.observe(resource_snapshot)

                def monitor_failed(error: str) -> None:
                    session.update_telemetry(None, healthy=False)
                    print(
                        f"adaptive: resource monitor failed; new work rejected: {error}",
                        file=sys.stderr,
                    )

                monitor = ResourceMonitor(
                    interval_seconds=policy.sampling_interval_seconds,
                    history_size=policy.history_size,
                    runtime_pid=runtime.process.pid,
                    on_snapshot=feedback,
                    on_error=monitor_failed,
                )
                rebind_monitor = getattr(monitor, "rebind_runtime_pid", None)
                if callable(rebind_monitor):
                    session.set_runtime_rebind_callback(rebind_monitor)
                monitor.start()
            if policy.enabled and session is None:
                raise RuntimeError(
                    "managed resource execution requires a running local runtime process; "
                    "refusing unmanaged fallback"
                )
            if policy.enabled and session:
                submitted = session.submit(
                    SessionRequest(
                        request_id="local-run",
                        generation=request,
                        estimated_memory_bytes=estimate.maximum_bytes,
                        deadline_monotonic=time.monotonic() + request.timeout_seconds,
                    )
                )
                if submitted not in {RequestState.ADMITTED, RequestState.DEFERRED}:
                    raise InsufficientResourcesError(f"session admission: {submitted.value}")
                while True:
                    current = session.status("local-run")
                    if current and current.state in {
                        RequestState.COMPLETED,
                        RequestState.FAILED,
                        RequestState.CANCELLED,
                        RequestState.REJECTED,
                        RequestState.TIMED_OUT,
                    }:
                        break
                    time.sleep(0.01)
                if current is None or current.state != RequestState.COMPLETED or not current.result:
                    raise RuntimeError(current.error if current else "managed request lost")
                result = current.result
                print(result.text)
            elif args.stream:
                for piece in runtime.stream(request):
                    print(piece, end="", flush=True)
                print()
            else:
                result = runtime.generate(request)
                print(result.text)
                print(
                    json.dumps(
                        {
                            "model": model.model_id,
                            "elapsed_seconds": result.elapsed_seconds,
                            "prompt_tokens": result.prompt_tokens,
                            "generated_tokens": result.generated_tokens,
                            "tokens_per_second": result.tokens_per_second,
                        },
                        indent=2,
                    ),
                    file=sys.stderr,
                )
        selector.record_success(
            selection,
            model,
            hardware_fingerprint=hardware.fingerprint.digest,
        )
    finally:
        if monitor:
            monitor.stop()
        if "coordinator" in locals() and coordinator:
            coordinator.shutdown()
        if "session" in locals() and session:
            session.shutdown()
        admission.release("local-run")
    return 0


def _file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _tune(args: argparse.Namespace, config) -> int:
    model = _registry(config.registry_path).resolve(args.model)
    runtime = RuntimeManager(args.runtime_cache).resolve(args.runtime or config.runtime_path)
    controller = AutoTuneController(
        runtime,
        model,
        args.output,
        args.profile_cache,
        load_timeout=config.load_timeout_seconds,
    )
    profile, summary = controller.tune(
        mode=TuneMode(args.mode),
        objective_profile=TuneProfile(args.profile),
        required_context=config.context_length,
        maximum_trials=args.max_trials,
        time_budget=args.time_budget,
    )
    print("AUTOMATIC TUNING COMPLETE")
    print(json.dumps(summary, indent=2))
    print("Profile: validated and cached" if profile else "Profile: fallback to default")
    return 0 if profile else 4


def _compare_user(args: argparse.Namespace) -> int:
    manifest = ExperimentManifest.model_validate_json(
        (args.directory / "experiment.json").read_text()
    )
    runs = read_jsonl(args.directory / "runs.jsonl", BenchmarkRun)
    result = compare_configurations(manifest, runs, args.baseline, args.candidate)
    print(result.model_dump_json(indent=2))
    return 0 if result.compatible else 1


def _explain(args: argparse.Namespace, config) -> int:
    model = _registry(config.registry_path).resolve(args.model)
    runtime = RuntimeManager(args.runtime_cache).resolve(args.runtime or config.runtime_path)
    context = args.context_length or config.context_length
    hardware = inspect_hardware(Path("."), runtime)
    profiles = ProfileCache(args.profile_cache).compatible_profiles(
        hardware_fingerprint=hardware.fingerprint.digest,
        model_sha256=_file_sha256(model.path),
        runtime_sha256=_file_sha256(runtime),
        required_context=context,
        available_ram_bytes=hardware.available_ram_bytes,
    )
    if not profiles:
        print("No compatible validated profile; Adaptive will use the safe default.")
        return 1
    print(explain_profile(profiles[0]))
    return 0


def _serve(args: argparse.Namespace, config) -> int:
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("adaptive serve is loopback-only; LAN binding requires a security review")
    paths = user_paths()
    runtime_cache = args.runtime_cache or paths["runtime_cache"]
    token_file = args.token_file or paths["token"]
    runtime_path = RuntimeManager(runtime_cache).resolve(args.runtime or config.runtime_path)
    threads = args.threads or config.threads
    context_length = args.context_length or config.context_length
    token = load_or_create_token(token_file)
    registry = _registry(config.registry_path)
    import psutil

    def runtime_factory(model):
        return LlamaCppAdapter(
            runtime_path,
            threads=threads,
            context_length=context_length,
            load_timeout_seconds=config.load_timeout_seconds,
        )

    service = LocalApiService(
        registry,
        runtime_factory,
        token=token,
        policy=config.resource_policy,
        available_bytes=psutil.virtual_memory().available,
        context_length=context_length,
    )
    print(f"adaptive: local API listening on http://{args.host}:{args.port}", file=sys.stderr)
    print(f"adaptive: bearer token stored in {token_file}", file=sys.stderr)
    serve_api(service, args.host, args.port, allowed_origin=args.origin)
    return 0


def _unknown(value, transform=str) -> str:
    return "unknown" if value is None else transform(value)


def _gib(value: int) -> str:
    return f"{value / 1024**3:.2f} GiB"


def _celsius(value: float) -> str:
    return f"{value:.1f} C"


def _hardware_text(profile, include_benchmarks: bool = False) -> str:
    cpu = profile.cpu
    lines = [
        "ADAPTIVE HARDWARE PROFILE",
        "",
        "CPU",
        f"  Model: {_unknown(cpu.model)}",
        f"  Architecture: {cpu.architecture}",
        f"  Physical cores: {_unknown(cpu.physical_cores)}",
        f"  Logical threads: {_unknown(cpu.logical_threads)}",
        f"  Current temperature: {_unknown(profile.snapshot.cpu_temperature_celsius, _celsius)}",
        f"  Process CPU affinity: {','.join(map(str, cpu.affinity_cpu_ids)) or 'unknown'}",
        f"  SIMD/features: {', '.join(cpu.process_flags) or 'unknown'}",
        "",
        "MEMORY",
        f"  Total RAM: {_gib(profile.memory.total_bytes)}",
        f"  Available RAM: {_gib(profile.snapshot.available_ram_bytes)}",
        "  Swap used/total: "
        f"{_gib(profile.snapshot.swap_used_bytes)} / "
        f"{_gib(profile.memory.swap_total_bytes)}",
        "",
        "GPU / ACCELERATORS",
    ]
    if profile.gpus:
        for gpu in profile.gpus:
            lines.append(
                f"  {gpu.device_id}: {gpu.vendor or 'unknown'} {gpu.name or 'unknown'}; "
                f"type={gpu.kind}; VRAM={_unknown(gpu.dedicated_vram_bytes, _gib)}; "
                f"unified_memory={_unknown(gpu.unified_memory)}"
            )
    else:
        lines.append("  No GPU detected")
    lines.extend(["", "COMPUTE CAPABILITIES"])
    for capability in profile.capabilities:
        detail = f" ({capability.failure_reason})" if capability.failure_reason else ""
        lines.append(
            f"  {capability.capability_id.upper()}: {capability.availability_status.value}; "
            f"probe={capability.probe_status.value}{detail}"
        )
    lines.extend(
        [
            "",
            f"Fingerprint: {profile.fingerprint.digest}",
            f"Snapshot: {profile.snapshot.measured_at.isoformat()}",
        ]
    )
    if include_benchmarks:
        lines.extend(["", "HARDWARE MICROBENCHMARKS"])
        for result in profile.benchmark_results:
            value = (
                f"{result.median / 1024**3:.2f} GiB/s"
                if result.median is not None and result.unit == "bytes_per_second"
                else result.reason or result.status
            )
            lines.append(f"  {result.benchmark_id}: {result.status}; {value}")
    if profile.collection_errors:
        lines.extend(
            ["", "COLLECTION WARNINGS", *[f"  {item}" for item in profile.collection_errors]]
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    loaded = _loaded(args)
    config = loaded.config
    if args.command == "doctor":
        checks = run_doctor(config)
        for item in checks:
            print(f"{item.status:4} {item.name}: {item.detail}")
        return 1 if any(item.status == "FAIL" for item in checks) else 0
    if args.command == "monitor":
        return _monitor(args)
    if args.command == "hardware":
        if args.hardware_command == "inspect":
            profile = inspect_hardware(Path("."), config.runtime_path, refresh=args.refresh)
            print(
                json.dumps(profile.to_dict(), indent=2) if args.as_json else _hardware_text(profile)
            )
        else:
            profile = benchmark_hardware(
                Path("."),
                config.runtime_path,
                refresh=args.refresh,
                repetitions=args.repetitions,
            )
            print(
                json.dumps(profile.to_dict(), indent=2)
                if args.as_json
                else _hardware_text(profile, include_benchmarks=True)
            )
        return 0
    if args.command in {"models", "search", "recommend", "pull", "setup"}:
        return _hub_command(args, config)
    if args.command == "integrate":
        return _integration_command(args)
    if args.command == "quantize":
        return _quantize_command(args)
    if args.command == "run":
        return _run(args, config, loaded.source)
    if args.command == "benchmark":
        return _benchmark(args, config)
    if args.command == "runtime":
        return _runtime_command(args, config)
    if args.command == "tune":
        return _tune(args, config)
    if args.command == "compare":
        return _compare_user(args)
    if args.command == "explain":
        return _explain(args, config)
    if args.command == "serve":
        return _serve(args, config)
    return 2


def entrypoint() -> int:
    try:
        return main()
    except RuntimeManagementError as error:
        context = f" context={json.dumps(error.context, sort_keys=True)}" if error.context else ""
        print(
            f"adaptive: error [{error.code}]: {error}; remediation={error.remediation}{context}",
            file=sys.stderr,
        )
        return 2
    except (AdaptiveError, FileNotFoundError, ValueError, ValidationError) as error:
        print(f"adaptive: error: {error}", file=sys.stderr)
        return 2
