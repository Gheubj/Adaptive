from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class CandidateMetrics:
    name: str
    perplexity: float
    task_score: float
    peak_memory_bytes: int
    decode_tokens_per_second: float


@dataclass(frozen=True)
class QualityGate:
    max_perplexity_increase_ratio: float = 0.10
    min_task_score_delta: float = -0.05

    def evaluate(
        self, baseline: CandidateMetrics, candidate: CandidateMetrics
    ) -> tuple[bool, tuple[str, ...]]:
        reasons: list[str] = []
        for label, metrics in (("baseline", baseline), ("candidate", candidate)):
            if not math.isfinite(metrics.perplexity) or metrics.perplexity <= 0:
                reasons.append(f"{label} perplexity must be finite and positive")
            if not math.isfinite(metrics.task_score) or not 0 <= metrics.task_score <= 1:
                reasons.append(f"{label} task score must be finite and bounded")
            if (
                metrics.peak_memory_bytes < 0
                or not math.isfinite(metrics.decode_tokens_per_second)
                or metrics.decode_tokens_per_second < 0
            ):
                reasons.append(f"{label} resource metrics are invalid")
        if reasons:
            return False, tuple(reasons)
        if candidate.perplexity > baseline.perplexity * (1 + self.max_perplexity_increase_ratio):
            reasons.append("perplexity degradation exceeds the frozen 10% limit")
        if candidate.task_score < baseline.task_score + self.min_task_score_delta:
            reasons.append("task score degradation exceeds the frozen 5 percentage-point limit")
        return not reasons, tuple(reasons) or ("quality gate passed",)


def pareto_frontier(candidates: tuple[CandidateMetrics, ...]) -> tuple[CandidateMetrics, ...]:
    result: list[CandidateMetrics] = []
    for candidate in candidates:
        dominated = any(
            other is not candidate
            and other.perplexity <= candidate.perplexity
            and other.task_score >= candidate.task_score
            and other.peak_memory_bytes <= candidate.peak_memory_bytes
            and other.decode_tokens_per_second >= candidate.decode_tokens_per_second
            and (
                other.perplexity < candidate.perplexity
                or other.task_score > candidate.task_score
                or other.peak_memory_bytes < candidate.peak_memory_bytes
                or other.decode_tokens_per_second > candidate.decode_tokens_per_second
            )
            for other in candidates
        )
        if not dominated:
            result.append(candidate)
    return tuple(result)
