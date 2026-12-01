from __future__ import annotations

from adaptive_local.benchmark.schemas import BenchmarkRun, ComparisonResult, ExperimentManifest
from adaptive_local.benchmark.statistics import bootstrap_median_ci, summarize


def compare_configurations(
    manifest: ExperimentManifest, runs: list[BenchmarkRun], baseline_id: str, candidate_id: str
) -> ComparisonResult:
    ids = {item.configuration_id for item in manifest.configurations}
    if baseline_id not in ids or candidate_id not in ids:
        raise ValueError("configuration not present in experiment")
    warnings = []
    successful = [run for run in runs if run.status == "success" and run.run_kind == "warm"]
    baseline_workloads = {
        run.workload_id for run in successful if run.configuration_id == baseline_id
    }
    candidate_workloads = {
        run.workload_id for run in successful if run.configuration_id == candidate_id
    }
    compatible = baseline_workloads == candidate_workloads and bool(baseline_workloads)
    if not compatible:
        warnings.append("configuration workload sets differ; direct speedup is invalid")
    fields = {
        "decode_tokens_per_second_runtime": "decode_tokens_per_second_runtime",
        "ttft_seconds": "ttft_seconds",
        "request_latency_seconds": "request_latency_seconds",
        "observed_peak_process_rss_bytes": "observed_peak_process_rss_bytes",
    }
    metrics = {}
    for name, field in fields.items():
        base = [
            float(value)
            for run in successful
            if run.configuration_id == baseline_id
            and (value := getattr(run.metrics, field)) is not None
        ]
        candidate = [
            float(value)
            for run in successful
            if run.configuration_id == candidate_id
            and (value := getattr(run.metrics, field)) is not None
        ]
        base_summary, candidate_summary = summarize(name, base), summarize(name, candidate)
        base_median, candidate_median = base_summary.median, candidate_summary.median
        speedup = (
            candidate_median / base_median
            if compatible and base_median and "per_second" in name
            else None
        )
        reduction = (
            (base_median - candidate_median) / base_median
            if compatible and base_median and ("seconds" in name or "bytes" in name)
            else None
        )
        metrics[name] = {
            "baseline": base_median,
            "candidate": candidate_median,
            "speedup": speedup,
            "reduction": reduction,
        }
        if compatible and "per_second" in name:
            base_by_run = {
                (run.workload_id, run.repetition): getattr(run.metrics, field)
                for run in successful
                if run.configuration_id == baseline_id
            }
            candidate_by_run = {
                (run.workload_id, run.repetition): getattr(run.metrics, field)
                for run in successful
                if run.configuration_id == candidate_id
            }
            paired_ratios = [
                float(candidate_by_run[key]) / float(base_value)
                for key, base_value in base_by_run.items()
                if base_value and candidate_by_run.get(key) is not None
            ]
            interval = bootstrap_median_ci(paired_ratios)
            metrics[name]["speedup_ci95_low"] = interval[0] if interval else None
            metrics[name]["speedup_ci95_high"] = interval[1] if interval else None
    return ComparisonResult(
        compatible=compatible,
        warnings=tuple(warnings),
        baseline_id=baseline_id,
        candidate_id=candidate_id,
        metrics=metrics,
    )
