from adaptive_local.benchmark.schemas import ComparisonResult
from adaptive_local.optimization.autotune.schemas import (
    AcceptanceCriteria,
    TrialMetrics,
    ValidationDecision,
)


def decide(
    comparison: ComparisonResult,
    baseline: TrialMetrics,
    candidate: TrialMetrics,
    criteria: AcceptanceCriteria,
) -> ValidationDecision:
    reasons = []
    metric = comparison.metrics[criteria.primary_metric]
    speedup = metric.get("speedup")
    low = metric.get("speedup_ci95_low")
    high = metric.get("speedup_ci95_high")
    improvement = speedup - 1 if speedup is not None else None
    if not comparison.compatible:
        reasons.append("validation workload sets are incompatible")
    if improvement is None or improvement < criteria.minimum_improvement_fraction:
        reasons.append("practical improvement threshold not met")
    if criteria.require_positive_ci_lower_bound and (
        low is None or low <= 1 + criteria.minimum_improvement_fraction
    ):
        reasons.append("confidence interval lower bound did not clear acceptance threshold")
    quality_passed = (
        candidate.quality_score is not None
        and baseline.quality_score is not None
        and candidate.quality_score >= criteria.minimum_quality_score
        and baseline.quality_score - candidate.quality_score <= criteria.maximum_quality_drop
    )
    if not quality_passed:
        reasons.append("quality gate failed")
    memory_passed = not (
        candidate.peak_ram_bytes
        and baseline.peak_ram_bytes
        and candidate.peak_ram_bytes
        > baseline.peak_ram_bytes * (1 + criteria.maximum_memory_increase_fraction)
    )
    if not memory_passed:
        reasons.append("memory gate failed")
    secondary_passed = not (
        candidate.ttft_seconds
        and baseline.ttft_seconds
        and candidate.ttft_seconds
        > baseline.ttft_seconds * (1 + criteria.maximum_ttft_regression_fraction)
    )
    if not secondary_passed:
        reasons.append("TTFT regression gate failed")
    return ValidationDecision(
        accepted=not reasons,
        candidate_id=comparison.candidate_id,
        baseline_id=comparison.baseline_id,
        median_improvement_fraction=improvement,
        confidence_interval_95=(low, high) if low is not None and high is not None else None,
        quality_passed=quality_passed,
        memory_passed=memory_passed,
        secondary_metrics_passed=secondary_passed,
        reasons=tuple(reasons),
    )
