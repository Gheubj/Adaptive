from __future__ import annotations

import math
import random
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BenchmarkSummary:
    samples: int
    median_seconds: float
    p95_seconds: float
    mean_seconds: float
    standard_error_seconds: float


def _summary(samples: list[float]) -> BenchmarkSummary:
    if not samples or any(sample < 0 for sample in samples):
        raise ValueError("benchmark samples must be non-empty and non-negative")
    mean = statistics.fmean(samples)
    error = statistics.stdev(samples) / math.sqrt(len(samples)) if len(samples) > 1 else 0.0
    p95 = statistics.quantiles(samples, n=20)[18] if len(samples) >= 2 else samples[0]
    return BenchmarkSummary(len(samples), statistics.median(samples), p95, mean, error)


def benchmark_pair(
    reference: Callable[..., Any],
    candidate: Callable[..., Any],
    args: tuple[Any, ...],
    *,
    warmup: int = 2,
    samples: int = 9,
    seed: int = 0,
) -> tuple[BenchmarkSummary, BenchmarkSummary]:
    """Run paired measurements; correctness is checked separately by the caller."""

    if warmup < 0 or samples < 2:
        raise ValueError("warmup must be non-negative and samples must be at least two")
    for _ in range(warmup):
        reference(*args)
        candidate(*args)
    reference_times: list[float] = []
    candidate_times: list[float] = []
    order = random.Random(seed)
    for _ in range(samples):
        measurements = ((reference, reference_times), (candidate, candidate_times))
        if order.randrange(2):
            measurements = (measurements[1], measurements[0])
        for operation, destination in measurements:
            start = time.perf_counter()
            operation(*args)
            destination.append(time.perf_counter() - start)
    return _summary(reference_times), _summary(candidate_times)
