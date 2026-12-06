from __future__ import annotations

from adaptive_local.decoding import (
    CachePolicy,
    DecodeTelemetry,
    DecodingCapability,
    DecodingCompatibilityRegistry,
    DecodingController,
    DecodingEvidence,
    DecodingOptimization,
    PrefixCache,
    conservative_runtime_registry,
)
from adaptive_local.runtimes.schemas import SupportStatus


def _registry(status: SupportStatus = SupportStatus.VERIFIED) -> DecodingCompatibilityRegistry:
    return DecodingCompatibilityRegistry(
        runtime_id="llama.cpp",
        runtime_binary_sha256="a" * 64,
        model_fingerprint="b" * 64,
        tokenizer_fingerprint="tokenizer-v1",
        capabilities=(
            DecodingCapability(
                optimization=DecodingOptimization.STANDARD,
                status=SupportStatus.VERIFIED,
                runtime_id="llama.cpp",
            ),
            DecodingCapability(
                optimization=DecodingOptimization.NGRAM,
                status=status,
                runtime_id="llama.cpp",
                max_speculation_length=8,
            ),
        ),
        evidence=(
            DecodingEvidence(
                optimization=DecodingOptimization.NGRAM,
                runtime_id="llama.cpp",
                runtime_binary_sha256="a" * 64,
                model_fingerprint="b" * 64,
                workload_fingerprint="w" * 64,
                configuration_fingerprint="c" * 64,
                quality_preserved=True,
                profitable=True,
                protocol_identity="test-v1",
                sample_count=8,
            ),
        ),
    )


def _telemetry(**changes: object) -> DecodeTelemetry:
    values: dict[str, object] = {
        "optimization": DecodingOptimization.NGRAM,
        "generated_tokens": 10,
        "proposed_tokens": 10,
        "accepted_tokens": 9,
        "elapsed_seconds": 1.1,
        "baseline_elapsed_seconds": 1,
        "quality_preserved": True,
        "runtime_id": "llama.cpp",
        "runtime_binary_sha256": "a" * 64,
        "model_fingerprint": "b" * 64,
        "workload_fingerprint": "w" * 64,
        "configuration_fingerprint": "c" * 64,
    }
    values.update(changes)
    return DecodeTelemetry(**values)


def test_unknown_optimization_fails_closed_and_baseline_registry_has_all_techniques():
    controller = DecodingController(_registry(SupportStatus.DETECTED))
    decision = controller.choose(DecodingOptimization.NGRAM, speculation_length=4)
    assert decision.optimization is DecodingOptimization.STANDARD
    assert not decision.enabled
    baseline = conservative_runtime_registry(runtime_id="llama.cpp", model_fingerprint="c" * 64)
    assert not baseline.supports(DecodingOptimization.PREFIX_CACHE)
    assert baseline.supports(DecodingOptimization.STANDARD)


def test_unprofitable_or_quality_changing_speculation_reverts_to_standard():
    controller = DecodingController(_registry())
    decision = controller.evaluate(_telemetry())
    assert decision.optimization is DecodingOptimization.STANDARD
    assert "no measured" in decision.reason
    quality = controller.evaluate(
        _telemetry(accepted_tokens=10, elapsed_seconds=0.5, quality_preserved=False)
    )
    assert quality.optimization is DecodingOptimization.STANDARD


def test_compatibility_permits_experiment_but_exact_evidence_controls_auto_enablement():
    controller = DecodingController(_registry())
    permitted = controller.choose(DecodingOptimization.NGRAM, speculation_length=4)
    assert permitted.experiment_permitted
    assert not permitted.enabled
    enabled = controller.choose(
        DecodingOptimization.NGRAM,
        speculation_length=4,
        workload_fingerprint="w" * 64,
        configuration_fingerprint="c" * 64,
    )
    assert enabled.enabled
    mismatch = controller.evaluate(_telemetry(workload_fingerprint="different"))
    assert mismatch.optimization is DecodingOptimization.STANDARD
    assert "exact compatibility" in mismatch.reason


def test_prefix_cache_requires_mechanism_telemetry_for_auto_enablement():
    registry = DecodingCompatibilityRegistry(
        runtime_id="llama.cpp",
        runtime_binary_sha256="a" * 64,
        model_fingerprint="b" * 64,
        capabilities=(
            DecodingCapability(
                optimization=DecodingOptimization.PREFIX_CACHE,
                status=SupportStatus.VERIFIED,
                runtime_id="llama.cpp",
            ),
        ),
        evidence=(
            DecodingEvidence(
                optimization=DecodingOptimization.PREFIX_CACHE,
                runtime_id="llama.cpp",
                runtime_binary_sha256="a" * 64,
                model_fingerprint="b" * 64,
                workload_fingerprint="w" * 64,
                configuration_fingerprint="c" * 64,
                quality_preserved=True,
                profitable=True,
                protocol_identity="cache-v3",
                sample_count=8,
                mechanism_telemetry_verified=False,
            ),
        ),
    )
    controller = DecodingController(registry)
    choice = controller.choose(
        DecodingOptimization.PREFIX_CACHE,
        workload_fingerprint="w" * 64,
        configuration_fingerprint="c" * 64,
    )
    assert not choice.enabled
    assert choice.experiment_permitted
    result = controller.evaluate(
        _telemetry(
            optimization=DecodingOptimization.PREFIX_CACHE,
            proposed_tokens=0,
            accepted_tokens=0,
            elapsed_seconds=0.5,
            baseline_elapsed_seconds=1.0,
        )
    )
    assert result.optimization is DecodingOptimization.STANDARD
    assert "exact compatibility" in result.reason


def test_prefix_cache_is_session_and_identity_isolated_with_invalidation():
    cache = PrefixCache(CachePolicy(max_entries=2, max_prefix_bytes=20))
    assert cache.put(
        session_id="a",
        model_fingerprint="m1",
        template_fingerprint="t1",
        prefix="shared",
        handle="h1",
    )
    assert (
        cache.get(
            session_id="a", model_fingerprint="m1", template_fingerprint="t1", prefix="shared"
        )
        == "h1"
    )
    assert (
        cache.get(
            session_id="b", model_fingerprint="m1", template_fingerprint="t1", prefix="shared"
        )
        is None
    )
    assert (
        cache.get(
            session_id="a", model_fingerprint="m2", template_fingerprint="t1", prefix="shared"
        )
        is None
    )
    cache.invalidate_session("a")
    assert (
        cache.get(
            session_id="a", model_fingerprint="m1", template_fingerprint="t1", prefix="shared"
        )
        is None
    )
    assert not cache.put(
        session_id="a",
        model_fingerprint="m1",
        template_fingerprint="t1",
        prefix="x" * 30,
        handle="too-big",
    )
