from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from adaptive_local.benchmark.comparison import compare_configurations
from adaptive_local.benchmark.quality import evaluate
from adaptive_local.benchmark.sampling import ResourceSampler
from adaptive_local.benchmark.schemas import (
    BenchmarkConfiguration,
    BenchmarkRun,
    ExperimentManifest,
    InferenceMetrics,
    ModelProvenance,
    RuntimeProvenance,
)
from adaptive_local.benchmark.sentinel import (
    run_application_scenario,
    run_cpu_sentinel,
    run_io_sentinel,
)
from adaptive_local.benchmark.statistics import (
    bootstrap_median_ci,
    randomized_blocks,
    summarize,
)
from adaptive_local.benchmark.storage import ExperimentStore, read_jsonl
from adaptive_local.benchmark.workloads import load_suite, suite_checksum


def _manifest() -> ExperimentManifest:
    configs = (
        BenchmarkConfiguration(configuration_id="t2", threads=2, context_length=2048),
        BenchmarkConfiguration(configuration_id="t4", threads=4, context_length=2048),
    )
    return ExperimentManifest(
        experiment_id="test",
        created_at=datetime.now(UTC),
        suite_id="quick",
        suite_checksum="0" * 64,
        model=ModelProvenance(
            model_id="model",
            path="/model.gguf",
            file_sha256="1" * 64,
            size_bytes=1,
            family="test",
            quantization="Q4",
        ),
        runtime=RuntimeProvenance(
            runtime="test",
            compute_backend="cpu",
            parameters={},
            evidence={},
        ),
        configurations=configs,
        randomization_seed=1,
        primary_metrics=("ttft_seconds",),
        invalid_run_reasons=("timeout",),
        protocol_notes=(),
    )


def _run(config: str, workload: str, speed: float) -> BenchmarkRun:
    return BenchmarkRun(
        run_id=f"{config}-{workload}",
        experiment_id="test",
        configuration_id=config,
        workload_id=workload,
        repetition=0,
        run_kind="warm",
        started_at=datetime.now(UTC),
        status="success",
        response_text="ok",
        metrics=InferenceMetrics(
            request_latency_seconds=1,
            ttft_seconds=0.1,
            decode_tokens_per_second_runtime=speed,
            observed_peak_process_rss_bytes=100,
        ),
    )


def test_frozen_workloads_have_stable_hashes() -> None:
    quick = load_suite("quick")
    assert len(quick) == 3
    assert len(suite_checksum(quick)) == 64
    payload = quick[0].model_dump()
    payload["prompt"] += "changed"
    with pytest.raises(ValidationError, match="prompt_sha256"):
        type(quick[0]).model_validate(payload)


def test_quality_and_statistics_are_deterministic() -> None:
    arithmetic = load_suite("quick")[1]
    assert evaluate("run", arithmetic, "107").passed is True
    assert evaluate("run", arithmetic, "not a number").invalid is True
    summary = summarize("latency", [1.0, 2.0, 3.0])
    assert summary.median == 2.0
    blocks = randomized_blocks(("a", "b"), 4, 7)
    assert blocks == randomized_blocks(("a", "b"), 4, 7)
    assert len(blocks) == 4
    assert all(set(block) == {"a", "b"} for block in blocks)
    assert bootstrap_median_ci([1.0, 2.0, 3.0]) == bootstrap_median_ci([1.0, 2.0, 3.0])


def test_sampler_stops_and_bounds_samples() -> None:
    sampler = ResourceSampler("run", None, interval_seconds=0.02, maximum_samples=2)
    sampler.start()
    time.sleep(0.08)
    samples = sampler.stop()
    assert 1 <= len(samples) <= 2
    assert not sampler._thread.is_alive()


def test_desktop_sentinels_are_bounded_and_cleanup() -> None:
    cpu = run_cpu_sentinel(0.1, interval_seconds=0.02)
    io = run_io_sentinel(operations=2, size_bytes=32)
    assert cpu.cpu_scheduling_delays_seconds
    assert len(io.io_read_latencies_seconds) == 2
    assert run_application_scenario() >= 0


def test_storage_rejects_corruption_and_overwrite(tmp_path: Path) -> None:
    directory = tmp_path / "experiment"
    store = ExperimentStore(directory)
    run = _run("t2", "w", 1)
    store.append("runs.jsonl", run)
    assert read_jsonl(directory / "runs.jsonl", BenchmarkRun) == [run]
    store.write_manifest("nested.json", (_manifest(),))
    assert json.loads((directory / "nested.json").read_text())[0]["experiment_id"] == "test"
    with pytest.raises(FileExistsError):
        ExperimentStore(directory)
    (directory / "broken.jsonl").write_text(json.dumps(run.model_dump(mode="json")) + "\n{")
    with pytest.raises(ValueError, match="invalid JSONL"):
        read_jsonl(directory / "broken.jsonl", BenchmarkRun)


def test_comparison_requires_matching_workloads() -> None:
    compatible = compare_configurations(
        _manifest(), [_run("t2", "w", 10), _run("t4", "w", 20)], "t2", "t4"
    )
    assert compatible.compatible
    assert compatible.metrics["decode_tokens_per_second_runtime"]["speedup"] == 2
    assert compatible.metrics["decode_tokens_per_second_runtime"]["speedup_ci95_low"] is None
    incompatible = compare_configurations(
        _manifest(), [_run("t2", "a", 10), _run("t4", "b", 20)], "t2", "t4"
    )
    assert not incompatible.compatible
    assert incompatible.metrics["decode_tokens_per_second_runtime"]["speedup"] is None
