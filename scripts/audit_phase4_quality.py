"""Derive a corrected, non-destructive audit from frozen Phase 4 quality records."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from adaptive_local.benchmark.schemas import BenchmarkRun, QualityResult
from adaptive_local.benchmark.storage import read_jsonl


def _audit(directory: Path, model_id: str) -> dict:
    runs = {run.run_id: run for run in read_jsonl(directory / "runs.jsonl", BenchmarkRun)}
    records = []
    for result in read_jsonl(directory / "quality_results.jsonl", QualityResult):
        run = runs[result.run_id]
        if run.run_kind == "warmup":
            continue
        records.append(
            {
                "configuration_id": run.configuration_id,
                "workload_id": result.workload_id,
                "repetition": run.repetition,
                "response": result.response_text,
                "score": result.score,
                "passed": result.passed,
                "invalid_recorded_by_v1_0": result.invalid,
                "reason": result.reason,
            }
        )
    return {"model_id": model_id, "source": str(directory), "records": records}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--qwen", type=Path, required=True)
    parser.add_argument("--smollm", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    body = {
        "audit_type": "non-destructive reinterpretation of immutable evaluator-v1.0 evidence",
        "numeric_defect": (
            "v1.0 extracted the first number from arbitrary text; v1.1 requires a complete "
            "single-number response. Historical scores are not overwritten."
        ),
        "models": [
            _audit(args.qwen, "qwen2.5-0.5b-instruct-q4km"),
            _audit(args.smollm, "smollm2-1.7b-instruct-q4km"),
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(body, indent=2, sort_keys=True) + "\n")
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
