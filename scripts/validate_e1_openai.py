"""Exercise live model discovery and both generation modes through OpenAI SDK."""

from __future__ import annotations

import argparse
import os
import time

from openai import OpenAI

PROMPT = "Reply with exactly: ok"


def validate(base_url: str, token: str, model: str) -> dict[str, object]:
    with OpenAI(base_url=base_url, api_key=token, timeout=150, max_retries=0) as client:
        if model not in {item.id for item in client.models.list().data}:
            raise RuntimeError("SDK model discovery failed")
        options = {
            "model": model,
            "messages": [{"role": "user", "content": PROMPT}],
            "max_tokens": 8,
            "temperature": 0.0,
            "seed": 3407,
        }
        start = time.perf_counter()
        response = client.chat.completions.create(**options)
        nonstream_elapsed = time.perf_counter() - start
        text = response.choices[0].message.content
        if text is None or text.strip().lower() != "ok":
            raise RuntimeError("SDK nonstream exact-answer check failed")
        if response.choices[0].finish_reason not in {"stop", "length"}:
            raise RuntimeError("SDK nonstream terminal state missing")
        pieces = []
        first = None
        finish = None
        stream_usage = None
        start = time.perf_counter()
        with client.chat.completions.create(
            **options, stream=True, stream_options={"include_usage": True}
        ) as streamed:
            for chunk in streamed:
                if stream_usage is not None:
                    raise RuntimeError("SDK received a chunk after terminal usage")
                if chunk.usage is not None:
                    if chunk.choices or finish is None:
                        raise RuntimeError("SDK usage must follow the terminal choice")
                    stream_usage = chunk.usage
                for choice in chunk.choices:
                    if choice.delta.content:
                        if first is None:
                            first = time.perf_counter() - start
                        pieces.append(choice.delta.content)
                    if choice.finish_reason is not None:
                        finish = choice.finish_reason
        elapsed = time.perf_counter() - start
        if "".join(pieces).strip().lower() != "ok" or finish not in {"stop", "length"}:
            raise RuntimeError("SDK streaming exact-answer or terminal check failed")
        if (
            stream_usage is None
            or stream_usage.prompt_tokens <= 0
            or stream_usage.completion_tokens <= 0
        ):
            raise RuntimeError("SDK streaming token usage missing or invalid")
        token_total = stream_usage.prompt_tokens + stream_usage.completion_tokens
        if stream_usage.total_tokens != token_total:
            raise RuntimeError("SDK streaming token usage total is inconsistent")
        return {
            "model_discovery": True,
            "nonstream_exact_answer": True,
            "stream_exact_answer": True,
            "stream_finish_reason": finish,
            "stream_usage": {
                "prompt_tokens": stream_usage.prompt_tokens,
                "completion_tokens": stream_usage.completion_tokens,
                "total_tokens": stream_usage.total_tokens,
            },
            "nonstream_elapsed_seconds": nonstream_elapsed,
            "stream_elapsed_seconds": elapsed,
            "stream_ttft_seconds": first,
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080/v1")
    args = parser.parse_args()
    token = os.environ.get("ADAPTIVE_E1_TOKEN")
    if not token:
        parser.error("ADAPTIVE_E1_TOKEN is required")
    validate(args.base_url, token, args.model)
    print("Live OpenAI SDK validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
