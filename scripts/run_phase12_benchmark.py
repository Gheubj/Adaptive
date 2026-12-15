"""Run small randomized paired CPU timing measurements."""

# ruff: noqa: E501
from __future__ import annotations

import argparse
import json
import random
import subprocess
import time
from pathlib import Path

import httpx
import psutil

# fmt: off
PROMPTS = (
    "Explain in one short sentence why the sky appears blue.",
    "Calculate 19 multiplied by 7 and give the answer.",
    "List two primary colors, separated by a comma.",
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--candidate", action="append", required=True, metavar="NAME=PATH")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=2)
    args = parser.parse_args()
    candidates = [item.split("=", 1) for item in args.candidate]
    rng = random.Random(12)
    measurements = []
    for round_index in range(args.rounds):
        order = list(range(len(candidates)))
        rng.shuffle(order)
        for order_index, candidate_index in enumerate(order):
            name, raw_model = candidates[candidate_index]
            port = 8390 + round_index * len(candidates) + order_index
            server = subprocess.Popen(
                [str(args.runtime), "-m", raw_model, "--host", "127.0.0.1", "--port", str(port),
                 "-t", "4", "-c", "2048", "-ngl", "0"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            try:
                with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=90, trust_env=False) as client:
                    for _ in range(120):
                        try:
                            if client.get("/health").status_code == 200:
                                break
                        except httpx.HTTPError:
                            pass
                        time.sleep(0.5)
                    else:
                        raise RuntimeError(f"runtime did not become ready on port {port}")
                    for prompt_index, prompt in enumerate(PROMPTS):
                        started = time.perf_counter()
                        response = client.post(
                            "/v1/chat/completions",
                            json={"model": "research", "messages": [{"role": "user", "content": prompt}],
                                  "temperature": 0, "max_tokens": 96},
                        )
                        elapsed = time.perf_counter() - started
                        payload = response.json()
                        timings = payload.get("timings") or {}
                        measurements.append({"round": round_index, "order": order_index,
                            "candidate": name, "prompt": prompt_index,
                            "end_to_end_ms": elapsed * 1000, "ttft_ms": timings.get("prompt_ms"),
                            "tpit_ms": timings.get("predicted_per_token_ms"),
                            "decode_tokens_per_second": timings.get("predicted_per_second"),
                            "peak_memory_bytes": psutil.Process(server.pid).memory_info().rss})
            finally:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"seed": 12, "measurements": measurements}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
# fmt: on
