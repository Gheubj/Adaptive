"""Run the frozen, bounded Phase 4 CPU experiment protocol.

This script intentionally uses only already-registered local models and the existing
Benchmark Engine. It never downloads artifacts or enables an unverified accelerator.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from types import SimpleNamespace

from adaptive_local.benchmark.comparison import compare_configurations
from adaptive_local.benchmark.schemas import BenchmarkRun, ExperimentManifest
from adaptive_local.benchmark.storage import read_jsonl
from adaptive_local.benchmark.workloads import EXTENDED, HOLDOUT, QUICK, STANDARD
from adaptive_local.models import ModelRegistry
from adaptive_local.optimization.autotune.evaluator import TrialEvaluator, metrics_for
from adaptive_local.optimization.autotune.objective import normalized_objective
from adaptive_local.optimization.autotune.schemas import CandidateConfiguration, TuneProfile
from adaptive_local.optimization.autotune.strategies import (
    heuristic_order,
    random_order,
    successive_halving,
    tpe_order,
)

SEEDS = (3407, 1729, 8675309)


def candidate(name: str, threads: int, batch: int = 2048, ubatch: int = 512):
    return CandidateConfiguration(
        candidate_id=name,
        threads=threads,
        threads_batch=None if threads == -1 else threads,
        context_size=2048,
        batch_size=batch,
        microbatch_size=ubatch,
        mmap=True,
    )


def pick(items, *names):
    wanted = set(names)
    return tuple(item for item in items if item.workload_id in wanted)


def comparison(directory: Path, baseline: str, selected: str):
    manifest = ExperimentManifest.model_validate_json((directory / "experiment.json").read_text())
    runs = read_jsonl(directory / "runs.jsonl", BenchmarkRun)
    return compare_configurations(manifest, runs, baseline, selected).model_dump(mode="json")


def write(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--registry", type=Path, default=Path("data/local_model_registry.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--resume-search-dir",
        type=Path,
        help="reuse a completed frozen-search directory after an interrupted later stage",
    )
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    registry = ModelRegistry.load(args.registry)
    model = registry.resolve("qwen2.5-0.5b-instruct-q4km")
    evaluator = TrialEvaluator(args.runtime, model, args.output)
    baselines = (
        candidate("runtime-default", -1),
        candidate("adaptive-default", 6),
        candidate("manual-t4", 4),
    )
    search = tuple(
        candidate(f"cpu-t{threads}-b{batch}-u{ubatch}", threads, batch, ubatch)
        for threads in (1, 2, 4, 5, 6, 12)
        for batch, ubatch in ((2048, 512), (512, 128))
    )
    started = time.perf_counter()
    if args.resume_search_dir:
        search_dir = args.resume_search_dir
        records = tuple(
            SimpleNamespace(candidate=item, metrics=metrics_for(search_dir, item.candidate_id))
            for item in baselines + search
        )
    else:
        search_dir, records = evaluator.measure(
            "frozen-search",
            baselines + search,
            pick(STANDARD, "standard.programming"),
            repetitions=1,
            strategy="exhaustive-low-fidelity",
        )
    baseline_metrics = metrics_for(search_dir, "adaptive-default")
    scores = {
        item.candidate.candidate_id: normalized_objective(
            item.metrics, baseline_metrics, TuneProfile.BALANCED
        )
        for item in records
        if item.metrics
    }
    eligible = tuple(item for item in search if scores.get(item.candidate_id) is not None)
    selected = max(eligible, key=lambda item: scores[item.candidate_id] or float("-inf"))
    strategies = []
    for seed in SEEDS:
        orders = {
            "heuristic": heuristic_order(eligible, 6)[:8],
            "random": random_order(eligible, seed)[:8],
            "tpe": tpe_order(
                eligible,
                lambda item: scores[item.candidate_id] or float("-inf"),
                seed=seed,
                maximum_trials=8,
            ),
            "successive_halving": successive_halving(
                eligible,
                lambda item, _fidelity: scores[item.candidate_id],
            ),
        }
        for strategy, order in orders.items():
            best = max(order, key=lambda item: scores[item.candidate_id] or float("-inf"))
            strategies.append(
                {
                    "strategy": strategy,
                    "seed": seed,
                    "order": [item.candidate_id for item in order],
                    "selected": best.candidate_id,
                    "objective": scores[best.candidate_id],
                }
            )
    validation_candidates = baselines + (selected,)
    validation_dir, _ = evaluator.measure(
        "frozen-independent-validation",
        validation_candidates,
        pick(QUICK, "quick.decode64") + HOLDOUT,
        repetitions=10,
        strategy="independent-validation",
    )
    sensitivity_dir, sensitivity_records = evaluator.measure(
        "frozen-workload-sensitivity",
        (baselines[1], selected),
        pick(QUICK, "quick.decode64")
        + pick(STANDARD, "standard.prefill512")
        + pick(EXTENDED, "extended.prefill1024", "extended.decode256"),
        repetitions=3,
        desktop_sentinel=True,
        strategy="sensitivity",
    )
    quality_dir, _ = evaluator.measure(
        "frozen-quality",
        (baselines[1], selected),
        pick(QUICK, "quick.arithmetic", "quick.json")
        + pick(STANDARD, "standard.reasoning", "standard.extraction")
        + HOLDOUT,
        repetitions=3,
        strategy="quality",
    )
    second_model = registry.resolve("smollm2-1.7b-instruct-q4km")
    second_evaluator = TrialEvaluator(args.runtime, second_model, args.output)
    second_dir, _ = second_evaluator.measure(
        "frozen-second-model",
        (baselines[1], selected),
        pick(QUICK, "quick.decode64"),
        repetitions=3,
        strategy="additional-model-validation",
    )
    summary = {
        "elapsed_seconds": time.perf_counter() - started,
        "search_directory": str(search_dir),
        "search_metrics": {
            item.candidate.candidate_id: item.metrics.model_dump(mode="json")
            if item.metrics
            else None
            for item in records
        },
        "balanced_objectives": scores,
        "strategy_replay_on_real_measurements": strategies,
        "selected_from_search_only": selected.model_dump(mode="json"),
        "independent_validation_directory": str(validation_dir),
        "validation_comparisons": {
            item.candidate_id: comparison(validation_dir, "adaptive-default", item.candidate_id)
            for item in validation_candidates
            if item.candidate_id != "adaptive-default"
        },
        "sensitivity_directory": str(sensitivity_dir),
        "sensitivity_metrics": {
            item.candidate.candidate_id: item.metrics.model_dump(mode="json")
            if item.metrics
            else None
            for item in sensitivity_records
        },
        "quality_directory": str(quality_dir),
        "quality_metrics": {
            item.candidate_id: metrics_for(quality_dir, item.candidate_id).model_dump(mode="json")
            for item in (baselines[1], selected)
        },
        "second_model_directory": str(second_dir),
        "second_model_comparison": comparison(
            second_dir, "adaptive-default", selected.candidate_id
        ),
        "energy_measurement": "unavailable on this host; no energy profile selected",
        "gpu_validation": "not run; no verified GPU compute backend",
    }
    write(args.output / "phase4_experiment_summary.json", summary)
    print(args.output / "phase4_experiment_summary.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
