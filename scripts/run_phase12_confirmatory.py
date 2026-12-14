"""Run a bounded, reproducible Phase 12 CPU candidate comparison.

The runner writes raw per-candidate task observations and a compact summary.
It does not publish artifacts or promote a model. Paths are supplied by the
caller so private caches and model weights remain outside the repository.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from pathlib import Path

import httpx


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--perplexity", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--candidate", action="append", required=True, metavar="NAME=PATH")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chunks", type=int, default=100)
    parser.add_argument("--threads", type=int, default=4)
    return parser.parse_args()


def _rows(dataset: Path) -> list[dict[str, str]]:
    return [json.loads(line) for line in dataset.read_text().splitlines()]


def _score(runtime: Path, model: Path, rows: list[dict[str, str]], port: int, threads: int):
    server = subprocess.Popen(
        [
            str(runtime),
            "-m",
            str(model),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "-t",
            str(threads),
            "-c",
            "512",
            "-ngl",
            "0",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", timeout=45, trust_env=False
        ) as client:
            for _ in range(90):
                try:
                    if client.get("/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(1)
            observations = []
            for index, row in enumerate(rows):
                response = client.post(
                    "/v1/chat/completions",
                    json={
                        "model": "research",
                        "messages": [
                            {
                                "role": "user",
                                "content": row["question"]
                                + "\nAnswer with the final numeric answer.",
                            }
                        ],
                        "temperature": 0,
                        "max_tokens": 64,
                    },
                )
                payload = response.json()
                text = payload.get("choices", [{}])[0].get("message", {}).get("content", "")
                gold = row["answer"].split("####")[-1].strip().replace(",", "")
                numbers = re.findall(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
                prediction = numbers[-1] if numbers else None
                observations.append(
                    {
                        "index": index,
                        "gold": gold,
                        "prediction": prediction,
                        "correct": prediction == gold,
                        "status": response.status_code,
                        "response": text,
                    }
                )
            return observations
    finally:
        server.terminate()
        server.wait(timeout=10)


def main() -> int:
    args = _arguments()
    rows = _rows(args.dataset)
    summary = {"dataset": str(args.dataset), "candidates": {}}
    for index, item in enumerate(args.candidate):
        name, raw_path = item.split("=", 1)
        model = Path(raw_path)
        ppl = subprocess.run(
            [
                str(args.perplexity),
                "-m",
                str(model),
                "-f",
                str(args.dataset.with_suffix(".txt")),
                "-c",
                "512",
                "-t",
                str(args.threads),
                "--chunks",
                str(args.chunks),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        observations = _score(args.runtime, model, rows, 8090 + index, args.threads)
        summary["candidates"][name] = {
            "perplexity_raw": ppl.stdout,
            "task_observations": observations,
            "task_score": sum(item["correct"] for item in observations) / len(observations),
        }
    args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
