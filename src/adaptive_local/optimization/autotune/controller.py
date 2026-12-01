from __future__ import annotations

import hashlib
import time
from datetime import UTC, datetime
from pathlib import Path

import psutil

from adaptive_local.benchmark.comparison import compare_configurations
from adaptive_local.benchmark.schemas import BenchmarkRun, ExperimentManifest
from adaptive_local.benchmark.storage import read_jsonl
from adaptive_local.benchmark.workloads import HOLDOUT, QUICK, STANDARD
from adaptive_local.hardware import inspect_hardware
from adaptive_local.models import LocalModel
from adaptive_local.optimization.autotune.budgets import budget_for_mode
from adaptive_local.optimization.autotune.cache import ProfileCache
from adaptive_local.optimization.autotune.evaluator import TrialEvaluator, metrics_for
from adaptive_local.optimization.autotune.schemas import (
    AcceptanceCriteria,
    CandidateConfiguration,
    ProfileKey,
    TunedProfile,
    TuneMode,
    TuneProfile,
)
from adaptive_local.optimization.autotune.search_space import generate_search_space
from adaptive_local.optimization.autotune.strategies import heuristic_order
from adaptive_local.optimization.autotune.validation import decide


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class AutoTuneController:
    def __init__(
        self,
        runtime: Path,
        model: LocalModel,
        output: Path,
        profile_cache: Path,
        *,
        load_timeout: float = 60,
    ):
        self.runtime = runtime
        self.model = model
        self.output = output
        self.cache = ProfileCache(profile_cache)
        self.evaluator = TrialEvaluator(runtime, model, output, load_timeout=load_timeout)

    def tune(
        self,
        *,
        mode: TuneMode,
        objective_profile: TuneProfile,
        required_context: int,
        maximum_trials: int | None = None,
        time_budget: float | None = None,
    ) -> tuple[TunedProfile | None, dict[str, object]]:
        started = time.perf_counter()
        budget = budget_for_mode(mode)
        if maximum_trials is not None:
            budget = budget.model_copy(update={"maximum_trials": maximum_trials})
        if time_budget is not None:
            budget = budget.model_copy(update={"maximum_wall_seconds": time_budget})
        hardware = inspect_hardware(Path("."), self.runtime, refresh=True)
        runtime_hash, model_hash = _sha256(self.runtime), _sha256(self.model.path)
        space = generate_search_space(
            hardware,
            runtime_sha256=runtime_hash,
            model_sha256=model_hash,
            model_id=self.model.model_id,
            required_context=required_context,
            model_context_limit=self.model.context_length,
        )
        self.output.mkdir(parents=True, exist_ok=True)
        (self.output / "search_space.json").write_text(space.model_dump_json(indent=2) + "\n")
        baseline = CandidateConfiguration(
            candidate_id=f"adaptive-default-t6-ctx{required_context}",
            threads=6,
            threads_batch=6,
            context_size=required_context,
            batch_size=2048,
            microbatch_size=512,
            mmap=True,
        )
        eligible = tuple(
            item
            for item in space.candidates
            if not (
                item.threads == baseline.threads
                and item.batch_size == baseline.batch_size
                and item.microbatch_size == baseline.microbatch_size
            )
        )
        search_order = heuristic_order(eligible, hardware.cpu.physical_cores or 1)
        selected = tuple(search_order[: budget.maximum_trials])
        search_workload = tuple(
            item for item in STANDARD if item.workload_id == "standard.programming"
        )
        baseline_dir, baseline_records = self.evaluator.measure(
            "baseline-search",
            (baseline,),
            search_workload,
            repetitions=budget.search_repetitions,
            strategy="baseline",
        )
        baseline_metrics = baseline_records[0].metrics
        assert baseline_metrics is not None
        search_dir, records = self.evaluator.measure(
            "heuristic-search",
            selected,
            search_workload,
            repetitions=budget.search_repetitions,
            baseline=baseline_metrics,
            profile=objective_profile,
            strategy="heuristic",
        )
        valid = [item for item in records if item.objective is not None and item.metrics]
        candidate = max(valid, key=lambda item: item.objective or float("-inf")).candidate
        validation_workloads = (
            next(item for item in QUICK if item.workload_id == "quick.decode64"),
            *HOLDOUT,
        )
        validation_dir, _ = self.evaluator.measure(
            "independent-validation",
            (baseline, candidate),
            validation_workloads,
            repetitions=budget.validation_repetitions,
            strategy="independent-validation",
            desktop_sentinel=objective_profile == TuneProfile.DESKTOP,
        )
        manifest = ExperimentManifest.model_validate_json(
            (validation_dir / "experiment.json").read_text()
        )
        runs = read_jsonl(validation_dir / "runs.jsonl", BenchmarkRun)
        comparison = compare_configurations(
            manifest, runs, baseline.candidate_id, candidate.candidate_id
        )
        baseline_validation = metrics_for(validation_dir, baseline.candidate_id)
        candidate_validation = metrics_for(validation_dir, candidate.candidate_id)
        criteria = AcceptanceCriteria(minimum_quality_score=0.0)
        decision = decide(comparison, baseline_validation, candidate_validation, criteria)
        profile = None
        if decision.accepted:
            key = ProfileKey(
                hardware_fingerprint=hardware.fingerprint.digest,
                model_sha256=model_hash,
                runtime_sha256=runtime_hash,
                runtime_version=str(hardware.system.llama_cpp_version or "unknown"),
                backend="cpu",
                workload_identity="interactive-batch1-v1",
                required_context=required_context,
                objective=objective_profile,
                driver_versions=tuple(
                    f"{item.name}:{item.version or 'unknown'}" for item in hardware.drivers
                ),
            )
            profile = TunedProfile(
                created_at=datetime.now(UTC),
                key=key,
                selected=candidate,
                baseline=baseline,
                validation=decision,
                metrics=candidate_validation,
                applicability_minimum_available_ram_bytes=max(
                    self.model.path.stat().st_size + 512 * 1024**2,
                    candidate_validation.peak_ram_bytes or 0,
                ),
                source_manifest=validation_dir / "experiment.json",
                limitations=("validated on one Linux CPU host",),
            )
            self.cache.save(profile)
        summary = {
            "mode": mode.value,
            "objective": objective_profile.value,
            "budget": budget.model_dump(mode="json"),
            "baseline_directory": str(baseline_dir),
            "search_directory": str(search_dir),
            "validation_directory": str(validation_dir),
            "candidate": candidate.model_dump(mode="json"),
            "decision": decision.model_dump(mode="json"),
            "elapsed_seconds": time.perf_counter() - started,
            "available_ram_at_decision": psutil.virtual_memory().available,
        }
        (self.output / "tune_summary.json").write_text(
            __import__("json").dumps(summary, indent=2, sort_keys=True) + "\n"
        )
        return profile, summary
