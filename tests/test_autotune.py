from argparse import Namespace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from adaptive_local.benchmark.schemas import ComparisonResult
from adaptive_local.cli.main import _profile_application_allowed
from adaptive_local.hardware.schemas import (
    AvailabilityStatus,
    CapabilityRecord,
    CPUInfo,
    HardwareFingerprint,
    HardwareProfile,
    MemoryInfo,
    ProbeStatus,
    ResourceSnapshot,
    SystemInfo,
)
from adaptive_local.optimization.autotune.budgets import budget_for_mode
from adaptive_local.optimization.autotune.cache import ProfileCache
from adaptive_local.optimization.autotune.constraints import BudgetState, validate_candidate
from adaptive_local.optimization.autotune.explanation import explain_profile
from adaptive_local.optimization.autotune.objective import hard_constraints, normalized_objective
from adaptive_local.optimization.autotune.pareto import pareto_frontier
from adaptive_local.optimization.autotune.schemas import (
    AcceptanceCriteria,
    CandidateConfiguration,
    ProfileKey,
    TrialMetrics,
    TrialRecord,
    TunedProfile,
    TuneMode,
    TuneProfile,
    ValidationDecision,
)
from adaptive_local.optimization.autotune.search_space import generate_search_space
from adaptive_local.optimization.autotune.strategies import (
    heuristic_order,
    random_order,
    successive_halving,
    tpe_order,
)
from adaptive_local.optimization.autotune.validation import decide


def profile() -> HardwareProfile:
    now = datetime.now(UTC)
    return HardwareProfile(
        collected_at=now,
        cpu=CPUInfo(
            architecture="x86_64",
            physical_cores=6,
            logical_threads=12,
            affinity_cpu_ids=tuple(range(12)),
            smt=True,
        ),
        memory=MemoryInfo(
            total_bytes=16 << 30,
            available_bytes=8 << 30,
            used_bytes=8 << 30,
            swap_total_bytes=0,
            swap_used_bytes=0,
        ),
        system=SystemInfo(
            operating_system="Linux",
            kernel_version="test",
            architecture="x86_64",
            python_version="3.12",
        ),
        capabilities=(
            CapabilityRecord(
                capability_id="cpu",
                hardware_present=True,
                software_present=True,
                probe_status=ProbeStatus.PASSED,
                availability_status=AvailabilityStatus.VERIFIED,
                measured_at=now,
            ),
        ),
        fingerprint=HardwareFingerprint(digest="a" * 64),
        snapshot=ResourceSnapshot(
            measured_at=now,
            available_ram_bytes=8 << 30,
            used_ram_bytes=8 << 30,
            swap_used_bytes=0,
        ),
    )


def candidate(name: str, threads: int, batch: int = 2048) -> CandidateConfiguration:
    return CandidateConfiguration(
        candidate_id=name,
        threads=threads,
        threads_batch=max(1, threads),
        context_size=2048,
        batch_size=batch,
        microbatch_size=min(512, batch),
        mmap=True,
    )


def metrics(speed: float, latency: float = 1, memory: int = 100) -> TrialMetrics:
    return TrialMetrics(
        decode_tokens_per_second_runtime=speed,
        request_latency_seconds=latency,
        ttft_seconds=0.1,
        peak_ram_bytes=memory,
        quality_score=1,
    )


def test_search_space_is_dynamic_conditional_and_context_preserving():
    space = generate_search_space(
        profile(),
        runtime_sha256="b" * 64,
        model_sha256="c" * 64,
        model_id="model",
        required_context=2048,
        model_context_limit=4096,
    )
    assert {item.threads for item in space.candidates} >= {1, 2, 5, 6, 12}
    assert all(item.context_size == 2048 and item.backend == "cpu" for item in space.candidates)
    assert "gpu_layers" in space.unavailable_parameters
    with pytest.raises(ValueError, match="model context"):
        generate_search_space(
            profile(),
            runtime_sha256="b" * 64,
            model_sha256="c" * 64,
            model_id="model",
            required_context=8192,
            model_context_limit=4096,
        )


def test_invalid_candidate_and_compatibility_filtering():
    with pytest.raises(ValidationError, match="microbatch"):
        candidate("bad", 4, 128).model_copy(update={"microbatch_size": 512}).model_validate(
            {**candidate("bad", 4, 128).model_dump(), "microbatch_size": 512}
        )
    invalid = candidate("gpu", 4).model_copy(update={"backend": "cuda"})
    reasons = validate_candidate(
        invalid,
        required_context=2048,
        allowed_cpu_ids=tuple(range(12)),
        gpu_backend_verified=False,
    )
    assert "unverified" in reasons[0]


def test_budget_admission_memory_trials_time_and_cancel():
    budget = budget_for_mode(TuneMode.QUICK).model_copy(
        update={"maximum_trials": 1, "maximum_wall_seconds": 1}
    )
    state = BudgetState.create(budget)
    assert state.admit(available_ram_bytes=1000, estimated_memory_bytes=2000) == (
        "insufficient memory budget"
    )
    assert state.admit(available_ram_bytes=1000, estimated_memory_bytes=500) is None
    assert state.admit(available_ram_bytes=1000, estimated_memory_bytes=500) == (
        "trial budget exceeded"
    )
    state.cancel()
    assert state.admit(available_ram_bytes=1000, estimated_memory_bytes=1) == "user cancellation"
    timed = BudgetState.create(budget)
    timed.started -= 2
    assert timed.admit(available_ram_bytes=1000, estimated_memory_bytes=1) == (
        "time budget exceeded"
    )
    unknown = BudgetState.create(budget)
    assert unknown.admit(available_ram_bytes=1000, estimated_memory_bytes=None) == (
        "memory estimate unavailable"
    )


def test_objective_normalization_constraints_and_missing_metrics():
    baseline = metrics(50, latency=2, memory=100)
    faster = metrics(60, latency=1.5, memory=105)
    assert normalized_objective(faster, baseline, TuneProfile.BALANCED) > 1
    assert normalized_objective(TrialMetrics(), baseline, TuneProfile.SPEED) is None
    assert not hard_constraints(
        faster, baseline, minimum_quality=1, maximum_memory_increase_fraction=0.1
    )
    assert "memory increase exceeded" in hard_constraints(
        metrics(70, memory=120),
        baseline,
        minimum_quality=1,
        maximum_memory_increase_fraction=0.1,
    )


def test_search_strategies_are_reproducible_and_halving_eliminates():
    items = tuple(candidate(f"c{value}", value) for value in (1, 2, 4, 6))
    assert heuristic_order(items, 6)[0].threads == 6
    assert random_order(items, 7) == random_order(items, 7)
    calls = []

    def evaluate(item, fidelity):
        calls.append((item.candidate_id, fidelity))
        return float(item.threads)

    order = successive_halving(items, evaluate)
    assert order and len(calls) == 6


def test_tpe_gracefully_requires_optional_dependency(monkeypatch):
    import builtins

    original = builtins.__import__

    def missing(name, *args, **kwargs):
        if name == "optuna":
            raise ImportError("missing")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing)
    with pytest.raises(RuntimeError, match="optional"):
        tpe_order((candidate("c", 1),), lambda _item: 1, seed=1, maximum_trials=1)


def test_tpe_integration_is_seeded_when_optional_dependency_is_installed():
    pytest.importorskip("optuna")
    items = tuple(candidate(f"c{value}", value) for value in (1, 2, 4, 6))

    def run():
        return tuple(
            item.candidate_id
            for item in tpe_order(
                items, lambda item: float(item.threads), seed=3407, maximum_trials=4
            )
        )

    assert run() == run()


def test_pareto_frontier():
    records = tuple(
        TrialRecord(
            trial_id=name,
            strategy="test",
            candidate=candidate(name, thread),
            status="success",
            metrics=metrics(speed, latency, memory),
            elapsed_seconds=1,
        )
        for name, thread, speed, latency, memory in (
            ("fast", 4, 60, 1, 100),
            ("slow", 2, 50, 2, 120),
            ("light", 1, 45, 1.5, 80),
        )
    )
    assert {item.trial_id for item in pareto_frontier(records)} == {"fast", "light"}


def test_independent_validation_accepts_and_falls_back():
    comparison = ComparisonResult(
        compatible=True,
        warnings=(),
        baseline_id="base",
        candidate_id="new",
        metrics={
            "decode_tokens_per_second_runtime": {
                "baseline": 50,
                "candidate": 60,
                "speedup": 1.2,
                "reduction": None,
                "speedup_ci95_low": 1.1,
                "speedup_ci95_high": 1.3,
            }
        },
    )
    accepted = decide(comparison, metrics(50), metrics(60), AcceptanceCriteria())
    assert accepted.accepted
    rejected = decide(
        comparison.model_copy(
            update={
                "metrics": {
                    "decode_tokens_per_second_runtime": {
                        "speedup": 1.02,
                        "speedup_ci95_low": 0.98,
                        "speedup_ci95_high": 1.06,
                    }
                }
            }
        ),
        metrics(50),
        metrics(51),
        AcceptanceCriteria(),
    )
    assert not rejected.accepted and rejected.reasons
    missing_quality = decide(
        comparison,
        metrics(50).model_copy(update={"quality_score": None}),
        metrics(60).model_copy(update={"quality_score": None}),
        AcceptanceCriteria(),
    )
    assert not missing_quality.accepted
    assert "quality gate failed" in missing_quality.reasons


def test_profile_cache_roundtrip_invalidation_and_corruption(tmp_path: Path):
    key = ProfileKey(
        hardware_fingerprint="a" * 64,
        model_sha256="b" * 64,
        runtime_sha256="c" * 64,
        runtime_version="1",
        backend="cpu",
        workload_identity="test",
        required_context=2048,
        objective=TuneProfile.BALANCED,
    )
    decision = ValidationDecision(
        accepted=True,
        candidate_id="new",
        baseline_id="base",
        median_improvement_fraction=0.1,
        confidence_interval_95=(0.06, 0.14),
        quality_passed=True,
        memory_passed=True,
        secondary_metrics_passed=True,
        reasons=(),
    )
    tuned = TunedProfile(
        created_at=datetime.now(UTC),
        key=key,
        selected=candidate("new", 4),
        baseline=candidate("base", 6),
        validation=decision,
        metrics=metrics(60),
        applicability_minimum_available_ram_bytes=100,
        source_manifest=Path("manifest.json"),
    )
    cache = ProfileCache(tmp_path)
    path = cache.save(tuned)
    assert cache.load(key, available_ram_bytes=100) == tuned
    assert cache.load(key, available_ram_bytes=99) is None
    path.write_text("corrupt")
    assert cache.load(key, available_ram_bytes=100) is None


def test_profile_cache_compatible_lookup_rejection_and_explanation(tmp_path: Path):
    key = ProfileKey(
        hardware_fingerprint="a" * 64,
        model_sha256="b" * 64,
        runtime_sha256="c" * 64,
        runtime_version="1",
        backend="cpu",
        workload_identity="test",
        required_context=2048,
        objective=TuneProfile.BALANCED,
    )
    decision = ValidationDecision(
        accepted=True,
        candidate_id="new",
        baseline_id="base",
        median_improvement_fraction=0.1,
        confidence_interval_95=(1.06, 1.14),
        quality_passed=True,
        memory_passed=True,
        secondary_metrics_passed=True,
        reasons=(),
    )
    tuned = TunedProfile(
        created_at=datetime.now(UTC),
        key=key,
        selected=candidate("new", 4),
        baseline=candidate("base", 6),
        validation=decision,
        metrics=metrics(60),
        applicability_minimum_available_ram_bytes=100,
        source_manifest=Path("manifest.json"),
        limitations=("test scope",),
    )
    cache = ProfileCache(tmp_path)
    cache.save(tuned)
    found = cache.compatible_profiles(
        hardware_fingerprint="a" * 64,
        model_sha256="b" * 64,
        runtime_sha256="c" * 64,
        required_context=2048,
        available_ram_bytes=100,
    )
    assert found == (tuned,)
    assert "Independent validation: accepted" in explain_profile(found[0])
    assert not cache.compatible_profiles(
        hardware_fingerprint="different",
        model_sha256="b" * 64,
        runtime_sha256="c" * 64,
        required_context=2048,
        available_ram_bytes=100,
    )
    rejected = tuned.model_copy(
        update={"validation": decision.model_copy(update={"accepted": False})}
    )
    other = ProfileCache(tmp_path / "rejected")
    other.save(rejected)
    assert other.load(key, available_ram_bytes=100) is None


@pytest.mark.parametrize(
    ("profile", "no_profile", "threads", "context_length", "config_source", "allowed"),
    [
        ("balanced", False, None, None, None, True),
        (None, False, None, None, None, False),
        ("balanced", True, None, None, None, False),
        ("balanced", False, 4, None, None, False),
        ("balanced", False, None, 4096, None, False),
        ("balanced", False, None, None, Path("adaptive.toml"), False),
    ],
)
def test_run_profile_application_requires_explicit_unambiguous_opt_in(
    profile: str | None,
    no_profile: bool,
    threads: int | None,
    context_length: int | None,
    config_source: Path | None,
    allowed: bool,
) -> None:
    args = Namespace(
        profile=profile,
        no_profile=no_profile,
        threads=threads,
        context_length=context_length,
    )
    assert _profile_application_allowed(args, config_source) is allowed
