"""Validate the live E1 service through the official OpenAI Python client."""

from __future__ import annotations

import argparse
import os


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument(
        "--base-url",
        default=os.getenv("ADAPTIVE_E1_BASE_URL", "http://127.0.0.1:8080/v1"),
    )
    parser.add_argument("--token", default=os.getenv("ADAPTIVE_E1_TOKEN"))
    args = parser.parse_args()
    if not args.token:
        parser.error("--token or ADAPTIVE_E1_TOKEN is required")
    try:
        from openai import OpenAI
    except ImportError as error:
        raise SystemExit("install requirements/e1-validation.txt first") from error

    client = OpenAI(base_url=args.base_url, api_key=args.token)
    models = client.models.list()
    ids = {item.id for item in models.data}
    if args.model not in ids:
        raise SystemExit(f"model {args.model!r} was not advertised by /v1/models")
    response = client.chat.completions.create(
        model=args.model,
        messages=[{"role": "user", "content": "Reply with exactly: ok"}],
        max_tokens=8,
    )
    if not response.choices or not response.choices[0].message.content:
        raise SystemExit("OpenAI SDK returned no assistant content")
    streamed = client.chat.completions.create(
        model=args.model,
        messages=[{"role": "user", "content": "Reply with exactly: ok"}],
        max_tokens=8,
        stream=True,
    )
    text = "".join(chunk.choices[0].delta.content or "" for chunk in streamed)
    if not text:
        raise SystemExit("OpenAI SDK stream returned no content")
    print(
        f"OpenAI SDK validation passed: model={args.model} "
        f"nonstream={bool(response.choices[0].message.content)} stream={bool(text)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
