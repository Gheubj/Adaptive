from adaptive_local.optimization.autotune.schemas import TrialRecord


def pareto_frontier(records: tuple[TrialRecord, ...]) -> tuple[TrialRecord, ...]:
    usable = [item for item in records if item.status == "success" and item.metrics]

    def dominates(left: TrialRecord, right: TrialRecord) -> bool:
        assert left.metrics and right.metrics
        left_values = (
            left.metrics.decode_tokens_per_second_runtime or 0,
            -(left.metrics.request_latency_seconds or float("inf")),
            -(left.metrics.peak_ram_bytes or float("inf")),
            -(left.metrics.desktop_latency_seconds or float("inf")),
        )
        right_values = (
            right.metrics.decode_tokens_per_second_runtime or 0,
            -(right.metrics.request_latency_seconds or float("inf")),
            -(right.metrics.peak_ram_bytes or float("inf")),
            -(right.metrics.desktop_latency_seconds or float("inf")),
        )
        return all(a >= b for a, b in zip(left_values, right_values, strict=True)) and any(
            a > b for a, b in zip(left_values, right_values, strict=True)
        )

    return tuple(
        item
        for item in usable
        if not any(dominates(other, item) for other in usable if other != item)
    )
