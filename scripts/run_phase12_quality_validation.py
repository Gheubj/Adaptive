"""Run the frozen bounded Phase 12 instruction-quality diagnostic suite."""

# The fixed protocol strings are intentionally readable as single test cases.
# ruff: noqa: E501

from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from pathlib import Path

import httpx
import psutil

# fmt: off
TASKS = (
    ("arithmetic", "What is 17 + 25? End with <FINAL>number</FINAL>.", "42"),
    ("arithmetic", "A box has 6 rows of 4 apples. How many apples? End with <FINAL>number</FINAL>.", "24"),
    ("classification", "Classify this sentiment as positive, negative, or neutral: 'The service was quick and kind.' End with <FINAL>label</FINAL>.", "positive"),
    ("classification", "Classify this as positive, negative, or neutral: 'The package arrived broken.' End with <FINAL>label</FINAL>.", "negative"),
    ("reading_comprehension", "Mira put the red book on the desk and left. Where is the red book? End with <FINAL>answer</FINAL>.", "desk"),
    ("reading_comprehension", "The train leaves at 8 and arrives at 10. How long is the trip? End with <FINAL>answer</FINAL>.", "2 hours"),
    ("instruction_following", "Write exactly three comma-separated colors and nothing else. End with <FINAL>colors</FINAL>.", "red, blue, green"),
    ("instruction_following", "Reply with the single word READY and nothing else. End with <FINAL>READY</FINAL>.", "ready"),
    ("structured_output", 'Return JSON with keys "name" and "count", values "Ada" and 2. End with <FINAL>json</FINAL>.', '{"name":"Ada","count":2}'),
    ("structured_output", 'Return JSON with keys "ok" and "items", values true and ["a"]. End with <FINAL>json</FINAL>.', '{"ok":true,"items":["a"]}'),
    ("factual", "What is the capital of France? End with <FINAL>answer</FINAL>.", "paris"),
    ("factual", "How many days are in a week? End with <FINAL>number</FINAL>.", "7"),
)


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--candidate", action="append", required=True, metavar="NAME=PATH")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8190)
    parser.add_argument("--context", type=int, default=2048)
    parser.add_argument("--max-tokens", type=int, default=256)
    parser.add_argument("--threads", type=int, default=4)
    return parser.parse_args()


def _score(category: str, expected: str, text: str) -> tuple[bool, str]:
    match = re.findall(r"<FINAL>\s*(.*?)\s*</FINAL>", text, flags=re.IGNORECASE | re.DOTALL)
    answer = match[-1].strip() if match else text.strip()
    if category == "structured_output":
        candidates = [answer, *re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)]
        for candidate in reversed(candidates):
            try:
                return json.loads(candidate) == json.loads(expected), (
                    "scored" if match else "scored_without_marker"
                )
            except json.JSONDecodeError:
                continue
        return False, "invalid_structured_output"
    normalized = " ".join(answer.lower().split()).strip(" .")
    wanted = " ".join(expected.lower().split()).strip(" .")
    if category == "arithmetic":
        numbers = re.findall(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
        normalized = numbers[-1] if numbers else normalized
    elif category in {"classification", "reading_comprehension", "factual"}:
        normalized = " ".join(text.lower().split())
        return wanted in normalized[-240:], "scored" if match else "scored_without_marker"
    return normalized == wanted, "scored" if match else "scored_without_marker"


def _run_candidate(runtime: Path, model: Path, port: int, args: argparse.Namespace) -> dict[str, object]:
    server = subprocess.Popen(
        [str(runtime), "-m", str(model), "--host", "127.0.0.1", "--port", str(port),
         "-t", str(args.threads), "-c", str(args.context), "-ngl", "0"],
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
            observations = []
            for index, (category, prompt, expected) in enumerate(TASKS):
                started = time.perf_counter()
                response = client.post(
                    "/v1/chat/completions",
                    json={"model": "research", "messages": [{"role": "user", "content": prompt}],
                          "temperature": 0, "max_tokens": args.max_tokens},
                )
                elapsed = time.perf_counter() - started
                payload = response.json()
                choice = payload.get("choices", [{}])[0]
                text = choice.get("message", {}).get("content", "")
                correct, reason = _score(category, expected, text)
                finish_reason = choice.get("finish_reason")
                if response.status_code != 200:
                    reason = "http_error"
                elif not text:
                    reason = "invalid_output"
                elif finish_reason == "length":
                    reason = "truncated_generation"
                observations.append({"index": index, "category": category, "expected": expected,
                    "response": text, "correct": correct, "failure_class": reason,
                    "finish_reason": finish_reason, "status": response.status_code,
                    "elapsed_seconds": elapsed, "usage": payload.get("usage"),
                    "timings": payload.get("timings")})
            rss = psutil.Process(server.pid).memory_info().rss
            return {"context": args.context, "max_tokens": args.max_tokens,
                "task_score": sum(item["correct"] for item in observations) / len(observations),
                "peak_or_final_rss_bytes": rss, "observations": observations}
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


def main() -> int:
    args = _args()
    result = {"protocol": "phase12-quality-v1", "tasks": TASKS, "candidates": {}}
    for index, item in enumerate(args.candidate):
        name, raw_model = item.split("=", 1)
        result["candidates"][name] = _run_candidate(args.runtime, Path(raw_model), args.port + index, args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
# fmt: on
