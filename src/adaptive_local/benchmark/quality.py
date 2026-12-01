from __future__ import annotations

import json
import math
import re

from adaptive_local.benchmark.schemas import EvaluationMethod, QualityResult, WorkloadManifest


def _normalized(value: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", value.casefold()).split())


def evaluate(run_id: str, workload: WorkloadManifest, response: str) -> QualityResult:
    method = workload.evaluation_method
    passed: bool | None = None
    invalid = False
    reason = None
    try:
        if method == EvaluationMethod.NONE:
            reason = "no deterministic evaluator for this open-text task"
        elif method == EvaluationMethod.EXACT:
            passed = response.strip() == str(workload.expected_output).strip()
        elif method == EvaluationMethod.NORMALIZED:
            passed = _normalized(response) == _normalized(str(workload.expected_output))
        elif method == EvaluationMethod.NUMERIC:
            numeric = re.fullmatch(r"\s*([-+]?\d+(?:\.\d+)?)\s*", response)
            if numeric is None:
                raise ValueError("numeric response must contain only one number")
            number = float(numeric.group(1))
            passed = math.isclose(
                number,
                float(workload.expected_output),
                abs_tol=float(workload.evaluation_options.get("tolerance", 0)),
            )
        elif method == EvaluationMethod.MULTIPLE_CHOICE:
            answer = response.strip().upper()
            expected = str(workload.expected_output).strip().upper()
            passed = len(answer) == 1 and answer == expected
        elif method == EvaluationMethod.JSON_VALID:
            json.loads(response)
            passed = True
        elif method in {EvaluationMethod.REQUIRED_FIELDS, EvaluationMethod.JSON_SCHEMA}:
            body = json.loads(response)
            required = workload.evaluation_options.get("required", workload.expected_output or {})
            passed = isinstance(body, dict) and all(
                body.get(key) == value for key, value in required.items()
            )
        elif method == EvaluationMethod.INSTRUCTION:
            folded = response.casefold()
            passed = all(
                x.casefold() in folded for x in workload.evaluation_options.get("contains", [])
            ) and not any(
                x.casefold() in folded for x in workload.evaluation_options.get("forbidden", [])
            )
        elif method == EvaluationMethod.FACTS:
            folded = response.casefold()
            passed = all(str(x).casefold() in folded for x in workload.expected_output)
        elif method == EvaluationMethod.TOOL_CALL:
            body = json.loads(response)
            passed = body.get("name") == workload.evaluation_options.get("name") and body.get(
                "arguments"
            ) == workload.evaluation_options.get("arguments")
    except (AttributeError, TypeError, ValueError, json.JSONDecodeError) as error:
        invalid = True
        passed = False
        reason = f"invalid output for {method.value}: {error}"
    if passed is False and reason is None:
        reason = "output did not satisfy the frozen deterministic evaluator"
    return QualityResult(
        run_id=run_id,
        workload_id=workload.workload_id,
        category=workload.category,
        method=method,
        passed=passed,
        invalid=invalid,
        score=None if passed is None else float(passed),
        reason=reason,
        response_text=response,
    )
