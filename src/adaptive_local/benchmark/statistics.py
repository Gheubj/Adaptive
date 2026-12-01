from __future__ import annotations

import random
import statistics

from adaptive_local.benchmark.schemas import StatisticalSummary


def percentile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[upper] * fraction


def bootstrap_ci(
    values: list[float], *, seed: int = 3407, resamples: int = 2000
) -> tuple[float, float] | None:
    if len(values) < 2:
        return None
    rng = random.Random(seed)
    means = [statistics.fmean(rng.choices(values, k=len(values))) for _ in range(resamples)]
    return percentile(means, 0.025), percentile(means, 0.975)


def bootstrap_median_ci(
    values: list[float], *, seed: int = 3407, resamples: int = 2000
) -> tuple[float, float] | None:
    if len(values) < 2:
        return None
    rng = random.Random(seed)
    medians = [statistics.median(rng.choices(values, k=len(values))) for _ in range(resamples)]
    return percentile(medians, 0.025), percentile(medians, 0.975)


def summarize(metric: str, values: list[float]) -> StatisticalSummary:
    if not values:
        return StatisticalSummary(metric=metric, count=0, warning="no valid observations")
    mean = statistics.fmean(values)
    deviation = statistics.stdev(values) if len(values) > 1 else 0.0
    warning = (
        "p95/p99 are exploratory with fewer than 100 observations" if len(values) < 100 else None
    )
    return StatisticalSummary(
        metric=metric,
        count=len(values),
        mean=mean,
        median=statistics.median(values),
        standard_deviation=deviation,
        minimum=min(values),
        maximum=max(values),
        coefficient_of_variation=deviation / mean if mean else None,
        p50=percentile(values, 0.5),
        p95=percentile(values, 0.95) if len(values) >= 5 else None,
        p99=percentile(values, 0.99) if len(values) >= 100 else None,
        confidence_interval_95=bootstrap_ci(values),
        warning=warning,
    )


def randomized_blocks(
    configuration_ids: tuple[str, ...], repetitions: int, seed: int
) -> tuple[tuple[str, ...], ...]:
    rng = random.Random(seed)
    result = []
    for _ in range(repetitions):
        block = list(configuration_ids)
        rng.shuffle(block)
        result.append(tuple(block))
    return tuple(result)
