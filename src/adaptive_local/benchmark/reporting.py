from __future__ import annotations

import json
from pathlib import Path

from adaptive_local.benchmark.comparison import compare_configurations
from adaptive_local.benchmark.schemas import BenchmarkRun, ExperimentManifest, QualityResult
from adaptive_local.benchmark.statistics import summarize
from adaptive_local.benchmark.storage import atomic_json, read_jsonl


def build_report(directory: Path) -> str:
    manifest = ExperimentManifest.model_validate_json((directory / "experiment.json").read_text())
    runs = read_jsonl(directory / "runs.jsonl", BenchmarkRun)
    quality = read_jsonl(directory / "quality_results.jsonl", QualityResult)
    successful = [run for run in runs if run.status == "success" and run.run_kind == "warm"]
    summaries = {}
    for config in manifest.configurations:
        selected = [run for run in successful if run.configuration_id == config.configuration_id]
        summaries[config.configuration_id] = {
            "request_latency_seconds": summarize(
                "request_latency_seconds",
                [
                    run.metrics.request_latency_seconds
                    for run in selected
                    if run.metrics.request_latency_seconds is not None
                ],
            ).model_dump(mode="json"),
            "decode_tokens_per_second_runtime": summarize(
                "decode_tokens_per_second_runtime",
                [
                    run.metrics.decode_tokens_per_second_runtime
                    for run in selected
                    if run.metrics.decode_tokens_per_second_runtime is not None
                ],
            ).model_dump(mode="json"),
            "ttft_seconds": summarize(
                "ttft_seconds",
                [
                    run.metrics.ttft_seconds
                    for run in selected
                    if run.metrics.ttft_seconds is not None
                ],
            ).model_dump(mode="json"),
            "error_rate": 1
            - len(selected)
            / max(
                1,
                len(
                    [
                        run
                        for run in runs
                        if run.configuration_id == config.configuration_id
                        and run.run_kind == "warm"
                    ]
                ),
            ),
            "quality_accuracy": sum(
                item.passed is True
                for item in quality
                if any(
                    run.run_id == item.run_id and run.configuration_id == config.configuration_id
                    for run in runs
                )
            )
            / max(
                1,
                sum(
                    item.passed is not None
                    for item in quality
                    if any(
                        run.run_id == item.run_id
                        and run.configuration_id == config.configuration_id
                        for run in runs
                    )
                ),
            ),
        }
    comparison = None
    if len(manifest.configurations) == 2:
        comparison = compare_configurations(
            manifest,
            runs,
            manifest.configurations[0].configuration_id,
            manifest.configurations[1].configuration_id,
        )
    summary = {
        "experiment_id": manifest.experiment_id,
        "run_count": len(runs),
        "successful_warm_runs": len(successful),
        "configurations": summaries,
        "comparison": comparison.model_dump(mode="json") if comparison else None,
    }
    atomic_json(directory / "summary.json", summary)
    lines = [
        f"# Benchmark Report — {manifest.experiment_id}",
        "",
        f"Suite: `{manifest.suite_id}`",
        f"Model: `{manifest.model.model_id}`",
        f"Runtime: `{manifest.runtime.runtime}` {manifest.runtime.version or 'unknown'}",
        "",
        "## Results",
        "",
    ]
    for config_id, values in summaries.items():
        lines.extend(
            [
                f"### {config_id}",
                "",
                f"- Warm runs: {values['request_latency_seconds']['count']}",
                f"- Median latency: {values['request_latency_seconds']['median']}",
                "- Median runtime decode tok/s: "
                f"{values['decode_tokens_per_second_runtime']['median']}",
                f"- Median TTFT: {values['ttft_seconds']['median']}",
                f"- Error rate: {values['error_rate']:.3f}",
                f"- Deterministic quality accuracy: {values['quality_accuracy']:.3f}",
                "",
            ]
        )
    if comparison:
        lines.extend(
            [
                "## Comparison",
                "",
                "```json",
                json.dumps(comparison.model_dump(mode="json"), indent=2),
                "```",
                "",
            ]
        )
    lines.extend(
        [
            "## Limitations",
            "",
            "TTFT is client-observed. Chunk intervals are not token-level ITL when chunks "
            "contain multiple tokens. Runtime-reported prefill/decode metrics remain distinct. "
            "Periodic memory peaks are observed peaks.",
        ]
    )
    report = "\n".join(lines) + "\n"
    (directory / "report.md").write_text(report)
    return report
