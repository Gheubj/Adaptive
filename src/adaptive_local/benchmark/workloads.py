from __future__ import annotations

import hashlib
import json

from adaptive_local.benchmark.schemas import EvaluationMethod, SamplingParameters, WorkloadManifest


def workload(
    workload_id: str,
    suite: str,
    category: str,
    prompt: str,
    *,
    max_tokens: int = 64,
    expected=None,
    method: EvaluationMethod = EvaluationMethod.NONE,
    options: dict | None = None,
    target_input_tokens: int | None = None,
    development: bool = True,
) -> WorkloadManifest:
    return WorkloadManifest(
        workload_id=workload_id,
        workload_version="1.0",
        suite=suite,
        category=category,
        prompt=prompt,
        prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
        target_input_tokens=target_input_tokens,
        expected_output=expected,
        evaluation_method=method,
        evaluation_options=options or {},
        sampling=SamplingParameters(max_output_tokens=max_tokens),
        development=development,
    )


_PREFIX = (
    "Adaptive is a local-only experimental tool. It measures observable behavior and never sends "
    "private prompts to a cloud service. "
)


QUICK = (
    workload(
        "quick.decode64",
        "quick",
        "interactive",
        "Write a concise numbered list of practical ways to organize a small programming project. "
        "Use at least eight items and no code blocks.",
        max_tokens=96,
    ),
    workload(
        "quick.arithmetic",
        "quick",
        "arithmetic",
        "Reply with only the integer result of 17 * 6 + 5.",
        max_tokens=16,
        expected=107,
        method=EvaluationMethod.NUMERIC,
        options={"tolerance": 0},
    ),
    workload(
        "quick.json",
        "quick",
        "structured_output",
        'Return only valid JSON with keys "status" and "count". '
        'status must be "ok" and count must be 3.',
        max_tokens=48,
        expected={"status": "ok", "count": 3},
        method=EvaluationMethod.REQUIRED_FIELDS,
        options={"required": {"status": "ok", "count": 3}},
    ),
)

STANDARD = QUICK + (
    workload(
        "standard.prefill128",
        "standard",
        "prefill",
        _PREFIX * 10 + "Summarize in one sentence.",
        target_input_tokens=128,
        max_tokens=48,
    ),
    workload(
        "standard.prefill512",
        "standard",
        "prefill",
        _PREFIX * 42 + "Summarize in one sentence.",
        target_input_tokens=512,
        max_tokens=48,
    ),
    workload(
        "standard.programming",
        "standard",
        "programming",
        "Explain why a binary search requires sorted input. Give one short example.",
        max_tokens=96,
    ),
    workload(
        "standard.reasoning",
        "standard",
        "reasoning",
        "All blue widgets are light. Widget K is blue. "
        "State the logically required conclusion only.",
        max_tokens=32,
        expected="Widget K is light.",
        method=EvaluationMethod.NORMALIZED,
    ),
    workload(
        "standard.extraction",
        "standard",
        "document_extraction",
        "Text: Mira ordered 3 red pens on Tuesday for 12 dollars. Return only the quantity.",
        max_tokens=16,
        expected=3,
        method=EvaluationMethod.NUMERIC,
    ),
    workload(
        "standard.translation",
        "standard",
        "translation",
        "Translate 'Good morning' to Spanish. Reply only with the translation.",
        max_tokens=16,
        expected="Buenos días",
        method=EvaluationMethod.NORMALIZED,
    ),
    workload(
        "standard.tool_call",
        "standard",
        "tool_calling",
        'Return only a JSON tool call with name "add" and arguments {"a":2,"b":3}.',
        max_tokens=64,
        expected="add",
        method=EvaluationMethod.TOOL_CALL,
        options={"name": "add", "arguments": {"a": 2, "b": 3}},
    ),
    workload(
        "standard.agent_turn",
        "standard",
        "agent_style",
        "Fixed scenario: the user wants a file renamed but has not provided the path. "
        "Reply with one clarifying question and do not claim the rename happened.",
        max_tokens=64,
        expected="?",
        method=EvaluationMethod.INSTRUCTION,
        options={"contains": ["?"], "forbidden": ["renamed successfully"]},
    ),
)

EXTENDED = STANDARD + (
    workload(
        "extended.prefill1024",
        "extended",
        "prefill",
        _PREFIX * 85 + "Summarize in two sentences.",
        target_input_tokens=1024,
        max_tokens=64,
    ),
    workload(
        "extended.prefill2048",
        "extended",
        "prefill",
        _PREFIX * 170 + "Summarize in two sentences.",
        target_input_tokens=2048,
        max_tokens=64,
    ),
    workload(
        "extended.decode256",
        "extended",
        "decode",
        "Write a detailed but compact guide to debugging a small Python command-line program.",
        max_tokens=256,
    ),
)

HOLDOUT = (
    workload(
        "holdout.numeric",
        "holdout",
        "arithmetic",
        "Reply only with the result of 19 + 23.",
        max_tokens=16,
        expected=42,
        method=EvaluationMethod.NUMERIC,
        development=False,
    ),
)


def load_suite(name: str) -> tuple[WorkloadManifest, ...]:
    suites = {"quick": QUICK, "standard": STANDARD, "extended": EXTENDED, "holdout": HOLDOUT}
    if name not in suites:
        raise ValueError(f"unknown suite: {name}")
    return suites[name]


def suite_checksum(items: tuple[WorkloadManifest, ...]) -> str:
    body = json.dumps(
        [item.model_dump(mode="json") for item in items], sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(body.encode()).hexdigest()
