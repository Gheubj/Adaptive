from __future__ import annotations

from adaptive_local.optimization.autotune.schemas import TrialMetrics, TuneProfile


def normalized_objective(
    metrics: TrialMetrics,
    baseline: TrialMetrics,
    profile: TuneProfile,
) -> float | None:
    if (
        metrics.decode_tokens_per_second_runtime is None
        or baseline.decode_tokens_per_second_runtime in {None, 0}
        or metrics.error_rate > 0
    ):
        return None
    speed = metrics.decode_tokens_per_second_runtime / baseline.decode_tokens_per_second_runtime
    latency = (
        baseline.request_latency_seconds / metrics.request_latency_seconds
        if baseline.request_latency_seconds and metrics.request_latency_seconds
        else 1.0
    )
    ttft = (
        baseline.ttft_seconds / metrics.ttft_seconds
        if baseline.ttft_seconds and metrics.ttft_seconds
        else 1.0
    )
    memory = (
        baseline.peak_ram_bytes / metrics.peak_ram_bytes
        if baseline.peak_ram_bytes and metrics.peak_ram_bytes
        else 1.0
    )
    desktop = (
        baseline.desktop_latency_seconds / metrics.desktop_latency_seconds
        if baseline.desktop_latency_seconds and metrics.desktop_latency_seconds
        else 1.0
    )
    weights = {
        TuneProfile.SPEED: (0.65, 0.20, 0.15, 0.0, 0.0),
        TuneProfile.BALANCED: (0.40, 0.20, 0.15, 0.15, 0.10),
        TuneProfile.DESKTOP: (0.20, 0.10, 0.10, 0.20, 0.40),
        TuneProfile.ENERGY: (0.20, 0.10, 0.10, 0.10, 0.50),
    }[profile]
    if profile == TuneProfile.ENERGY:
        if not metrics.energy_joules or not baseline.energy_joules:
            return None
        desktop = baseline.energy_joules / metrics.energy_joules
    return sum(
        value * weight
        for value, weight in zip((speed, latency, ttft, memory, desktop), weights, strict=True)
    )


def hard_constraints(
    metrics: TrialMetrics,
    baseline: TrialMetrics,
    *,
    minimum_quality: float,
    maximum_memory_increase_fraction: float,
) -> tuple[str, ...]:
    failures = []
    if metrics.error_rate > 0:
        failures.append("non-zero error rate")
    if metrics.quality_score is not None and metrics.quality_score < minimum_quality:
        failures.append("quality threshold failed")
    if (
        metrics.peak_ram_bytes
        and baseline.peak_ram_bytes
        and metrics.peak_ram_bytes
        > baseline.peak_ram_bytes * (1 + maximum_memory_increase_fraction)
    ):
        failures.append("memory increase exceeded")
    return tuple(failures)
