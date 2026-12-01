"""Execute the pre-frozen Phase 4 closure sanity suite on local GGUF models."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from adaptive_local.benchmark.runner import BenchmarkRunner
from adaptive_local.benchmark.schemas import (
    BenchmarkConfiguration,
    BenchmarkRun,
    EvaluationMethod,
    QualityResult,
    SamplingParameters,
    WorkloadManifest,
)
from adaptive_local.benchmark.storage import read_jsonl
from adaptive_local.models import ModelRegistry


def _load_frozen(path: Path):
    body = json.loads(path.read_text())
    config = BenchmarkConfiguration(**body["configuration"])
    workloads = tuple(
        WorkloadManifest(
            workload_id=item["workload_id"],
            workload_version="1.0",
            suite="quick",
            category=item["category"],
            prompt=item["prompt"],
            prompt_sha256=hashlib.sha256(item["prompt"].encode()).hexdigest(),
            expected_output=item["expected_output"],
            evaluation_method=EvaluationMethod(item["evaluation_method"]),
            evaluation_options=item["evaluation_options"],
            sampling=SamplingParameters(
                seed=body["seed"],
                temperature=body["temperature"],
                max_output_tokens=item["max_output_tokens"],
            ),
            development=True,
        )
        for item in body["tasks"]
    )
    return body, config, workloads


def _summarize(directory: Path, model_id: str) -> dict:
    runs = {run.run_id: run for run in read_jsonl(directory / "runs.jsonl", BenchmarkRun)}
    grouped = defaultdict(list)
    raw = []
    for result in read_jsonl(directory / "quality_results.jsonl", QualityResult):
        run = runs[result.run_id]
        if run.run_kind == "warmup":
            continue
        grouped[result.workload_id].append(result)
        raw.append(
            {
                "workload_id": result.workload_id,
                "repetition": run.repetition,
                "status": run.status,
                "response": result.response_text,
                "passed": result.passed,
                "invalid": result.invalid,
                "reason": result.reason,
            }
        )
    tasks = {}
    for workload_id, results in sorted(grouped.items()):
        tasks[workload_id] = {
            "evaluated": len(results),
            "passed": sum(result.passed is True for result in results),
            "invalid": sum(result.invalid for result in results),
            "accuracy": sum(result.passed is True for result in results) / len(results),
        }
    total = sum(item["evaluated"] for item in tasks.values())
    passed = sum(item["passed"] for item in tasks.values())
    return {
        "model_id": model_id,
        "evaluated": total,
        "passed": passed,
        "accuracy": passed / total if total else None,
        "tasks": tasks,
        "raw_results": raw,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--registry", type=Path, default=Path("data/local_model_registry.json"))
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("docs/reports/artifacts/phase04/closure/sanity_manifest.json"),
    )
    parser.add_argument(
        "--output", type=Path, default=Path("docs/reports/artifacts/phase04/closure/runs")
    )
    args = parser.parse_args()
    frozen, config, workloads = _load_frozen(args.manifest)
    registry = ModelRegistry.load(args.registry)
    results = []
    directories = {}
    for model_id in frozen["models"]:
        runner = BenchmarkRunner(
            args.runtime,
            registry.resolve(model_id),
            args.output / model_id,
            (config,),
            seed=frozen["seed"],
            single_resident_model=True,
        )
        directory = runner.run(
            "phase4-closure-sanity",
            workloads,
            repetitions=frozen["repetitions"],
            warmups=frozen["warmups"],
            cold_runs=0,
        )
        directories[model_id] = str(directory)
        results.append(_summarize(directory, model_id))
    summary = {
        "manifest": str(args.manifest),
        "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
        "diagnostic_only": True,
        "directories": directories,
        "results": results,
    }
    output = args.manifest.parent / "sanity_summary.json"
    output.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
