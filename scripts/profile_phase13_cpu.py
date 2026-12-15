"""Profile a pinned local llama.cpp CPU endpoint without claiming kernel speedups.

The endpoint must be loopback-only and already configured by the caller.  This
script records request-level prefill/decode telemetry when the runtime exposes
it, plus wall-clock timings.  It never changes Adaptive dispatch settings.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

import httpx


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", default="http://127.0.0.1:18080/v1")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, default=5)
    args = parser.parse_args()
    if args.repetitions < 2:
        raise SystemExit("--repetitions must be at least 2")
    prompts = (
        "Compute 17 + 25 and answer with the integer.",
        "Explain RMSNorm in one short sentence.",
        "List three properties of a safe fallback.",
    )
    rows: list[dict[str, object]] = []
    with httpx.Client(base_url=args.endpoint, timeout=120.0, trust_env=False) as client:
        models = client.get("/models")
        models.raise_for_status()
        model = models.json()["data"][0]["id"]
        for repetition in range(args.repetitions):
            for prompt in prompts:
                started = time.perf_counter()
                response = client.post(
                    "/chat/completions",
                    json={
                        "model": model,
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": 48,
                        "temperature": 0,
                        "stream": False,
                    },
                )
                elapsed = time.perf_counter() - started
                response.raise_for_status()
                payload = response.json()
                usage = payload.get("usage", {})
                timings = payload.get("timings", {})
                rows.append(
                    {
                        "repetition": repetition,
                        "prompt": prompt,
                        "elapsed_seconds": elapsed,
                        "prompt_tokens": usage.get("prompt_tokens"),
                        "completion_tokens": usage.get("completion_tokens"),
                        "finish_reason": payload.get("choices", [{}])[0].get("finish_reason"),
                        "timings": timings,
                    }
                )
    elapsed_values = [float(row["elapsed_seconds"]) for row in rows]
    document = {
        "protocol": "phase13-cpu-profile-v1",
        "endpoint": args.endpoint,
        "model": model,
        "repetitions": args.repetitions,
        "requests": len(rows),
        "median_wall_seconds": statistics.median(elapsed_values),
        "p95_wall_seconds": statistics.quantiles(elapsed_values, n=20)[18],
        "rows": rows,
        "limitations": [
            "Request timings are runtime-level evidence, not proof of a custom kernel speedup.",
            "Kernel attribution requires perf/Nsight/rocprofiler traces and symbols.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(document, indent=2) + "\n")


if __name__ == "__main__":
    main()
