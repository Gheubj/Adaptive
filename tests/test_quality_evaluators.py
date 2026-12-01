from __future__ import annotations

import hashlib

import pytest

from adaptive_local.benchmark.quality import evaluate
from adaptive_local.benchmark.schemas import EvaluationMethod, WorkloadManifest


def _workload(
    method: EvaluationMethod,
    expected=None,
    *,
    options: dict | None = None,
) -> WorkloadManifest:
    prompt = "Frozen evaluator control prompt."
    return WorkloadManifest(
        workload_id=f"control.{method.name.lower()}",
        workload_version="1.0",
        suite="quick",
        category="control",
        prompt=prompt,
        prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
        expected_output=expected,
        evaluation_method=method,
        evaluation_options=options or {},
    )


@pytest.mark.parametrize(
    ("method", "expected", "options", "accepted", "rejected"),
    [
        (EvaluationMethod.EXACT, "ready", {}, " ready\n", "Ready"),
        (
            EvaluationMethod.NORMALIZED,
            "Widget K is light.",
            {},
            "widget k IS light!",
            "Widget K is very light.",
        ),
        (EvaluationMethod.MULTIPLE_CHOICE, "A", {}, "A", "B"),
        (EvaluationMethod.JSON_VALID, None, {}, '{"ok":true}', "not json"),
        (
            EvaluationMethod.REQUIRED_FIELDS,
            {"status": "ok"},
            {"required": {"status": "ok"}},
            '{"status":"ok","extra":1}',
            '{"status":"bad"}',
        ),
        (
            EvaluationMethod.JSON_SCHEMA,
            {"count": 3},
            {"required": {"count": 3}},
            '{"count":3}',
            '{"count":"3"}',
        ),
        (
            EvaluationMethod.INSTRUCTION,
            None,
            {"contains": ["?"], "forbidden": ["done"]},
            "Which path?",
            "Done. Which path?",
        ),
        (EvaluationMethod.FACTS, ["Mira", "3"], {}, "Mira ordered 3 pens.", "Mira ordered pens."),
        (
            EvaluationMethod.TOOL_CALL,
            "add",
            {"name": "add", "arguments": {"a": 2, "b": 3}},
            '{"name":"add","arguments":{"a":2,"b":3}}',
            '{"name":"add","arguments":{"a":2,"b":4}}',
        ),
    ],
)
def test_evaluator_positive_and_negative_controls(
    method: EvaluationMethod,
    expected,
    options: dict,
    accepted: str,
    rejected: str,
) -> None:
    workload = _workload(method, expected, options=options)
    assert evaluate("accepted", workload, accepted).passed is True
    assert evaluate("rejected", workload, rejected).passed is False


def test_numeric_evaluator_requires_one_complete_number_and_honors_tolerance() -> None:
    workload = _workload(EvaluationMethod.NUMERIC, 107, options={"tolerance": 0.1})
    assert evaluate("exact", workload, "107").passed is True
    assert evaluate("whitespace", workload, " 107.09\n").passed is True
    assert evaluate("outside", workload, "107.11").passed is False
    embedded = evaluate("embedded", workload, "17 * 6 + 5 = 107")
    assert embedded.passed is False
    assert embedded.invalid is True
    assert evaluate("empty", workload, "").invalid is True


def test_multiple_choice_rejects_explanation_after_choice() -> None:
    workload = _workload(EvaluationMethod.MULTIPLE_CHOICE, "A")
    assert evaluate("whitespace", workload, " A\n").passed is True
    assert evaluate("extra", workload, "A because 7 is larger").passed is False


@pytest.mark.parametrize(
    ("method", "expected", "options", "malformed"),
    [
        (EvaluationMethod.JSON_VALID, None, {}, "```json\n{}\n```"),
        (EvaluationMethod.REQUIRED_FIELDS, {"ok": True}, {}, "[]"),
        (EvaluationMethod.TOOL_CALL, "add", {"name": "add", "arguments": {}}, "{"),
    ],
)
def test_structured_evaluators_reject_malformed_or_wrong_top_level_output(
    method: EvaluationMethod,
    expected,
    options: dict,
    malformed: str,
) -> None:
    result = evaluate("malformed", _workload(method, expected, options=options), malformed)
    assert result.passed is False
    if malformed != "[]":
        assert result.invalid is True


def test_open_text_evaluator_is_explicitly_unscored() -> None:
    result = evaluate("open", _workload(EvaluationMethod.NONE), "Any response")
    assert result.passed is None
    assert result.score is None
    assert result.invalid is False
    assert "no deterministic evaluator" in (result.reason or "")
