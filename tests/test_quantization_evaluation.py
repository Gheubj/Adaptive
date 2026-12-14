import math

from adaptive_local.quantization import CandidateMetrics, QualityGate, pareto_frontier


def metric(name: str, ppl: float, score: float, memory: int, speed: float) -> CandidateMetrics:
    return CandidateMetrics(name, ppl, score, memory, speed)


def test_quality_gate_uses_frozen_limits() -> None:
    baseline = metric("f16", 10.0, 0.90, 100, 10.0)
    assert QualityGate().evaluate(baseline, metric("q4", 10.9, 0.86, 60, 12.0))[0]
    assert not QualityGate().evaluate(baseline, metric("bad", 11.1, 0.84, 60, 12.0))[0]


def test_pareto_frontier_excludes_dominated_candidate() -> None:
    candidates = (
        metric("baseline", 10.0, 0.90, 100, 10.0),
        metric("dominated", 11.0, 0.85, 110, 9.0),
        metric("small", 10.5, 0.89, 60, 9.5),
    )
    assert {item.name for item in pareto_frontier(candidates)} == {"baseline", "small"}


def test_quality_gate_rejects_non_finite_and_invalid_metrics() -> None:
    baseline = metric("f16", 10.0, 0.90, 100, 10.0)
    accepted, reasons = QualityGate().evaluate(baseline, metric("bad", math.nan, 0.90, 100, 10.0))
    assert not accepted
    assert "finite" in " ".join(reasons)


def test_quality_gate_rejects_out_of_range_task_score() -> None:
    baseline = metric("f16", 10.0, 0.90, 100, 10.0)
    accepted, reasons = QualityGate().evaluate(baseline, metric("bad", 10.0, 1.1, 100, 10.0))
    assert not accepted
    assert "bounded" in " ".join(reasons)


def test_quality_gate_rejects_negative_decode_throughput() -> None:
    baseline = metric("f16", 10.0, 0.90, 100, 10.0)
    accepted, reasons = QualityGate().evaluate(baseline, metric("bad", 10.0, 0.90, 100, -1.0))
    assert not accepted
    assert "resource metrics are invalid" in " ".join(reasons)
