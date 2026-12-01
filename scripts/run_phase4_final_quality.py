"""Run the frozen Phase 4 final quality audit."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from adaptive_local.benchmark.runner import BenchmarkRunner
from adaptive_local.benchmark.schemas import BenchmarkConfiguration, BenchmarkRun, QualityResult
from adaptive_local.benchmark.storage import read_jsonl
from adaptive_local.benchmark.workloads import HOLDOUT, QUICK, STANDARD
from adaptive_local.models import ModelRegistry


def config(name: str, threads: int):
    return BenchmarkConfiguration(
        configuration_id=name,
        threads=threads,
        threads_batch=None if threads == -1 else threads,
        context_length=2048,
        batch_size=2048,
        microbatch_size=512,
        mmap=True,
    )


def workloads():
    wanted = {
        "quick.arithmetic",
        "quick.json",
        "standard.reasoning",
        "standard.extraction",
        "holdout.numeric",
    }
    by_id = {item.workload_id: item for item in QUICK + STANDARD + HOLDOUT}
    return tuple(by_id[item] for item in sorted(wanted))


def summarize(directory: Path, model_id: str):
    runs = {item.run_id: item for item in read_jsonl(directory / "runs.jsonl", BenchmarkRun)}
    grouped = defaultdict(list)
    invalid = defaultdict(int)
    for quality in read_jsonl(directory / "quality_results.jsonl", QualityResult):
        run = runs[quality.run_id]
        if run.run_kind != "warm":
            continue
        key = (run.configuration_id, run.workload_id)
        if run.status != "success" or quality.score is None:
            invalid[key] += 1
        else:
            grouped[key].append(quality.score)
            if quality.invalid:
                invalid[key] += 1
    output = []
    for configuration_id in sorted({key[0] for key in grouped | invalid}):
        categories = {}
        scores = []
        failed = []
        for workload_id in sorted({key[1] for key in grouped | invalid}):
            values = grouped[(configuration_id, workload_id)]
            scores.extend(values)
            passed = sum(value >= 1.0 for value in values)
            if passed != len(values):
                failed.append(workload_id)
            categories[workload_id] = {
                "evaluated": len(values),
                "passed": passed,
                "accuracy": passed / len(values) if values else None,
                "invalid": invalid[(configuration_id, workload_id)],
            }
        output.append(
            {
                "model_id": model_id,
                "configuration_id": configuration_id,
                "evaluated_tasks": len(scores),
                "accuracy": sum(value >= 1.0 for value in scores) / len(scores) if scores else None,
                "category_results": categories,
                "failed_workloads": failed,
                "invalid_responses": sum(invalid[(configuration_id, key)] for key in categories),
            }
        )
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--registry", type=Path, default=Path("data/local_model_registry.json"))
    args = parser.parse_args()
    registry = ModelRegistry.load(args.registry)
    all_results = []
    directories = {}
    plans = {
        "qwen2.5-0.5b-instruct-q4km": (
            config("runtime-default", -1),
            config("adaptive-default-t6", 6),
            config("manual-t4", 4),
            config("candidate-t5", 5),
        ),
        "smollm2-1.7b-instruct-q4km": (
            config("adaptive-default-t6", 6),
            config("candidate-t5", 5),
        ),
    }
    for model_id, configurations in plans.items():
        runner = BenchmarkRunner(
            args.runtime,
            registry.resolve(model_id),
            args.output / f"quality-{model_id}",
            configurations,
            seed=5150,
            single_resident_model=True,
        )
        directory = runner.run(
            "phase4-final-quality", workloads(), repetitions=3, warmups=1, cold_runs=0
        )
        directories[model_id] = str(directory)
        all_results.extend(summarize(directory, model_id))
    by_model = defaultdict(dict)
    for item in all_results:
        by_model[item["model_id"]][item["configuration_id"]] = item
    for configurations in by_model.values():
        baseline = configurations["adaptive-default-t6"]["accuracy"]
        for item in configurations.values():
            item["quality_degradation"] = baseline - item["accuracy"]
            item["acceptance"] = (
                "pass-no-observed-drop" if item["accuracy"] >= baseline else "reject-quality-drop"
            )
    summary = {
        "directories": directories,
        "results": all_results,
        "limitation": (
            "Three repeats over five deterministic checks cannot prove general quality equivalence."
        ),
    }
    (args.output / "quality_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n"
    )
    print(args.output / "quality_summary.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
