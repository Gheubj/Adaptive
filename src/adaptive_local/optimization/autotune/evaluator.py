from __future__ import annotations

import statistics
import time
import uuid
from pathlib import Path

from adaptive_local.benchmark.runner import BenchmarkRunner
from adaptive_local.benchmark.schemas import (
    BenchmarkConfiguration,
    BenchmarkRun,
    QualityResult,
    WorkloadManifest,
)
from adaptive_local.benchmark.storage import read_jsonl
from adaptive_local.models import LocalModel
from adaptive_local.optimization.autotune.objective import normalized_objective
from adaptive_local.optimization.autotune.schemas import (
    CandidateConfiguration,
    TrialMetrics,
    TrialRecord,
    TuneProfile,
)


def benchmark_configuration(candidate: CandidateConfiguration) -> BenchmarkConfiguration:
    return BenchmarkConfiguration(
        configuration_id=candidate.candidate_id,
        threads=candidate.threads,
        threads_batch=candidate.threads_batch,
        affinity_cpu_ids=candidate.affinity_cpu_ids,
        context_length=candidate.context_size,
        gpu_layers=candidate.gpu_layers,
        batch_size=candidate.batch_size,
        microbatch_size=candidate.microbatch_size,
        flash_attention=candidate.flash_attention,
        kv_cache=candidate.kv_cache_type,
        mmap=candidate.mmap,
        numa=candidate.numa,
    )


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def metrics_for(directory: Path, candidate_id: str) -> TrialMetrics:
    runs = [
        item
        for item in read_jsonl(directory / "runs.jsonl", BenchmarkRun)
        if item.configuration_id == candidate_id and item.run_kind == "warm"
    ]
    successful = [item for item in runs if item.status == "success"]
    quality_by_run = {
        item.run_id: item for item in read_jsonl(directory / "quality_results.jsonl", QualityResult)
    }
    scored = [
        quality_by_run[item.run_id].score
        for item in successful
        if quality_by_run[item.run_id].score is not None
    ]
    desktop = [
        value
        for item in successful
        if item.desktop
        for value in item.desktop.cpu_task_latencies_seconds
    ]
    return TrialMetrics(
        decode_tokens_per_second_runtime=_median(
            [
                value
                for item in successful
                if (value := item.metrics.decode_tokens_per_second_runtime) is not None
            ]
        ),
        prefill_tokens_per_second_runtime=_median(
            [
                value
                for item in successful
                if (value := item.metrics.prefill_tokens_per_second_runtime) is not None
            ]
        ),
        ttft_seconds=_median(
            [value for item in successful if (value := item.metrics.ttft_seconds) is not None]
        ),
        request_latency_seconds=_median(
            [
                value
                for item in successful
                if (value := item.metrics.request_latency_seconds) is not None
            ]
        ),
        peak_ram_bytes=max(
            (
                value
                for item in successful
                if (value := item.metrics.observed_peak_process_rss_bytes) is not None
            ),
            default=None,
        ),
        desktop_latency_seconds=_median(desktop),
        quality_score=statistics.fmean(scored) if scored else None,
        error_rate=(len(runs) - len(successful)) / len(runs) if runs else 1,
    )


class TrialEvaluator:
    def __init__(self, runtime: Path, model: LocalModel, output: Path, *, load_timeout: float = 60):
        self.runtime = runtime
        self.model = model
        self.output = output
        self.load_timeout = load_timeout

    def measure(
        self,
        label: str,
        candidates: tuple[CandidateConfiguration, ...],
        workloads: tuple[WorkloadManifest, ...],
        *,
        repetitions: int,
        warmups: int = 1,
        desktop_sentinel: bool = False,
        seed: int = 3407,
        baseline: TrialMetrics | None = None,
        profile: TuneProfile = TuneProfile.BALANCED,
        strategy: str = "measurement",
    ) -> tuple[Path, tuple[TrialRecord, ...]]:
        started = time.perf_counter()
        runner = BenchmarkRunner(
            self.runtime,
            self.model,
            self.output / label,
            tuple(benchmark_configuration(item) for item in candidates),
            seed=seed,
            sample_interval_seconds=0.1,
            load_timeout_seconds=self.load_timeout,
            desktop_sentinel=desktop_sentinel,
            single_resident_model=True,
        )
        directory = runner.run(
            label, workloads, repetitions=repetitions, warmups=warmups, cold_runs=0
        )
        elapsed = time.perf_counter() - started
        records = []
        for candidate in candidates:
            metrics = metrics_for(directory, candidate.candidate_id)
            objective = normalized_objective(metrics, baseline, profile) if baseline else None
            records.append(
                TrialRecord(
                    trial_id=str(uuid.uuid4()),
                    strategy=strategy,
                    candidate=candidate,
                    status="success" if metrics.error_rate == 0 else "runtime_failure",
                    metrics=metrics,
                    objective=objective,
                    elapsed_seconds=elapsed / len(candidates),
                    benchmark_directory=directory,
                )
            )
        return directory, tuple(records)
