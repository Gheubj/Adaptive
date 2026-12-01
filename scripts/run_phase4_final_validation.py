"""Run the frozen Phase 4 long-workload confirmatory experiment."""

from __future__ import annotations

import argparse
import json
import random
import statistics
from collections import defaultdict
from pathlib import Path

from adaptive_local.benchmark.runner import BenchmarkRunner
from adaptive_local.benchmark.schemas import BenchmarkConfiguration, BenchmarkRun, QualityResult
from adaptive_local.benchmark.storage import read_jsonl
from adaptive_local.benchmark.workloads import EXTENDED
from adaptive_local.models import ModelRegistry


def selected_workloads():
    wanted = {"extended.decode256", "extended.prefill1024"}
    return tuple(item for item in EXTENDED if item.workload_id in wanted)


def configuration(name: str, threads: int) -> BenchmarkConfiguration:
    return BenchmarkConfiguration(
        configuration_id=name,
        threads=threads,
        threads_batch=threads,
        context_length=2048,
        batch_size=2048,
        microbatch_size=512,
        mmap=True,
    )


def percentile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    index = (len(ordered) - 1) * probability
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    weight = index - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def paired_bootstrap(
    baseline: list[float], candidate: list[float], *, seed: int, samples: int = 10_000
) -> dict[str, float]:
    if len(baseline) != len(candidate) or not baseline:
        raise ValueError("paired samples must be non-empty and equal length")
    rng = random.Random(seed)
    ratios = []
    for _ in range(samples):
        indices = [rng.randrange(len(baseline)) for _ in baseline]
        left = statistics.median(baseline[index] for index in indices)
        right = statistics.median(candidate[index] for index in indices)
        ratios.append(right / left)
    observed = statistics.median(candidate) / statistics.median(baseline)
    return {
        "observed_speedup": observed,
        "ci95_low": percentile(ratios, 0.025),
        "ci95_high": percentile(ratios, 0.975),
        "one_sided_bootstrap_p_for_speedup_le_1_05": sum(x <= 1.05 for x in ratios) / len(ratios),
        "bootstrap_samples": samples,
    }


def metric_median(runs: list[BenchmarkRun], field: str):
    values = [getattr(item.metrics, field) for item in runs]
    usable = [value for value in values if value is not None]
    return statistics.median(usable) if usable else None


def summarize(directory: Path, model_id: str) -> list[dict[str, object]]:
    runs = read_jsonl(directory / "runs.jsonl", BenchmarkRun)
    qualities = {
        item.run_id: item for item in read_jsonl(directory / "quality_results.jsonl", QualityResult)
    }
    grouped = defaultdict(list)
    for run in runs:
        if run.run_kind == "warm":
            grouped[(run.workload_id, run.configuration_id)].append(run)
    results = []
    for workload_id in sorted({key[0] for key in grouped}):
        baseline = sorted(grouped[(workload_id, "adaptive-default-t6")], key=lambda x: x.repetition)
        candidate = sorted(grouped[(workload_id, "candidate-t5")], key=lambda x: x.repetition)
        speed = paired_bootstrap(
            [item.metrics.decode_tokens_per_second_runtime for item in baseline],
            [item.metrics.decode_tokens_per_second_runtime for item in candidate],
            seed=424242 + len(results),
        )
        entry = {
            "model_id": model_id,
            "workload_id": workload_id,
            "repetitions": len(baseline),
            "baseline_configuration": "adaptive-default-t6",
            "candidate_configuration": "candidate-t5",
            "baseline": {
                "prompt_tokens_median": metric_median(baseline, "prompt_tokens"),
                "generated_tokens_median": metric_median(baseline, "generated_tokens"),
                "decode_tps_median": metric_median(baseline, "decode_tokens_per_second_runtime"),
                "prefill_tps_median": metric_median(baseline, "prefill_tokens_per_second_runtime"),
                "ttft_seconds_median": metric_median(baseline, "ttft_seconds"),
                "latency_seconds_median": metric_median(baseline, "request_latency_seconds"),
                "peak_rss_bytes": max(
                    (item.metrics.observed_peak_process_rss_bytes or 0 for item in baseline),
                    default=0,
                ),
                "failure_rate": sum(item.status != "success" for item in baseline) / len(baseline),
            },
            "candidate": {
                "prompt_tokens_median": metric_median(candidate, "prompt_tokens"),
                "generated_tokens_median": metric_median(candidate, "generated_tokens"),
                "decode_tps_median": metric_median(candidate, "decode_tokens_per_second_runtime"),
                "prefill_tps_median": metric_median(candidate, "prefill_tokens_per_second_runtime"),
                "ttft_seconds_median": metric_median(candidate, "ttft_seconds"),
                "latency_seconds_median": metric_median(candidate, "request_latency_seconds"),
                "peak_rss_bytes": max(
                    (item.metrics.observed_peak_process_rss_bytes or 0 for item in candidate),
                    default=0,
                ),
                "failure_rate": sum(item.status != "success" for item in candidate)
                / len(candidate),
            },
            "statistics": speed,
            "quality": {
                "method": "none",
                "scored_runs": sum(
                    qualities[item.run_id].score is not None for item in baseline + candidate
                ),
                "status": "unverified for this performance workload",
            },
            "acceptance": "pending familywise correction and all hard gates",
        }
        results.append(entry)
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--registry", type=Path, default=Path("data/local_model_registry.json"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    registry = ModelRegistry.load(args.registry)
    all_results = []
    directories = {}
    for model_id in ("qwen2.5-0.5b-instruct-q4km", "smollm2-1.7b-instruct-q4km"):
        model = registry.resolve(model_id)
        runner = BenchmarkRunner(
            args.runtime,
            model,
            args.output / model_id,
            (configuration("adaptive-default-t6", 6), configuration("candidate-t5", 5)),
            seed=424242,
            sample_interval_seconds=0.1,
            single_resident_model=True,
        )
        directory = runner.run(
            "phase4-final-confirmatory",
            selected_workloads(),
            repetitions=10,
            warmups=1,
            cold_runs=0,
        )
        directories[model_id] = str(directory)
        all_results.extend(summarize(directory, model_id))
    ordered = sorted(
        enumerate(all_results),
        key=lambda item: item[1]["statistics"]["one_sided_bootstrap_p_for_speedup_le_1_05"],
    )
    total = len(ordered)
    previous = 0.0
    for rank, (index, result) in enumerate(ordered, start=1):
        raw = result["statistics"]["one_sided_bootstrap_p_for_speedup_le_1_05"]
        adjusted = max(previous, min(1.0, raw * (total - rank + 1)))
        previous = adjusted
        all_results[index]["statistics"]["holm_adjusted_p"] = adjusted
        hard_gates = (
            result["statistics"]["observed_speedup"] >= 1.05
            and result["statistics"]["ci95_low"] > 1.05
            and adjusted < 0.05
            and result["baseline"]["failure_rate"] == 0
            and result["candidate"]["failure_rate"] == 0
            and result["quality"]["scored_runs"] > 0
            and result["candidate"]["peak_rss_bytes"] <= result["baseline"]["peak_rss_bytes"] * 1.10
            and result["candidate"]["ttft_seconds_median"]
            <= result["baseline"]["ttft_seconds_median"] * 1.20
        )
        all_results[index]["acceptance"] = "accepted" if hard_gates else "rejected"
    summary = {
        "manifest": str(args.output / "confirmatory_manifest.json"),
        "directories": directories,
        "multiple_comparisons": "Holm correction across four one-sided bootstrap hypotheses",
        "results": all_results,
        "accepted_count": sum(item["acceptance"] == "accepted" for item in all_results),
    }
    (args.output / "confirmatory_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n"
    )
    print(args.output / "confirmatory_summary.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
