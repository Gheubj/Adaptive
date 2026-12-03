from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from adaptive_local.models import LocalModel
from adaptive_local.runtimes.errors import RuntimeNotFoundError
from adaptive_local.runtimes.factory import create_runtime_adapter
from adaptive_local.runtimes.intelligence import (
    ComparativeEvidenceStore,
    OptimizationPack,
    OptimizationPackRegistry,
    RuntimeContractEvidence,
    RuntimeDescriptor,
    RuntimeMeasurement,
    RuntimeSelectionStore,
    RuntimeSelector,
    RuntimeVerification,
    builtin_runtime_descriptors,
    executable_descriptor,
    workload_fingerprint,
)


def _model(tmp_path: Path) -> LocalModel:
    path = tmp_path / "model.gguf"
    path.write_bytes(b"GGUF")
    return LocalModel(
        model_id="qwen",
        path=path,
        quantization="Q4_K_M",
        file_sha256="a" * 64,
    )


def _descriptor(
    runtime_id: str,
    executable: Path,
    *,
    verification: RuntimeVerification = RuntimeVerification.VERIFIED,
    formats: tuple[str, ...] = ("gguf",),
) -> RuntimeDescriptor:
    return RuntimeDescriptor(
        runtime_id=runtime_id,
        display_name=runtime_id,
        executable=executable,
        verification=verification,
        version="test",
        build_identity="test-build",
        supported_platforms=("linux",),
        supported_architectures=("x86_64",),
        supported_formats=formats,
        supported_quantizations=("Q4_K_M",),
        supported_backends=("cpu",),
        limitations=(),
    )


def _measurement(
    runtime_id: str,
    model: LocalModel,
    interval: tuple[float, float],
    *,
    experiment: str = "paired-1",
) -> RuntimeMeasurement:
    digest = "b" * 64
    return RuntimeMeasurement(
        runtime_id=runtime_id,
        runtime_build_identity="test-build",
        model_sha256=model.file_sha256 or "",
        hardware_fingerprint="host-a",
        workload_fingerprint=digest,
        paired_experiment_id=experiment,
        protocol_identity="frozen-protocol-v1",
        configuration_fingerprint=digest,
        resource_budget_fingerprint=digest,
        artifact_sha256=model.file_sha256 or "",
        observed_at_utc=datetime.now(UTC).isoformat(),
        sample_count=8,
        quality_passed=True,
        reliability_passed=True,
        validation_status="validated",
        end_to_end_latency_ci_seconds=interval,
        provenance="randomized paired test",
    )


def test_builtin_runtime_descriptors_keep_unavailable_runtimes_explicit() -> None:
    descriptors = {item.runtime_id: item for item in builtin_runtime_descriptors()}
    assert {
        "llama.cpp",
        "ik_llama.cpp",
        "exllamav3",
        "mlx-lm",
        "vllm",
        "sglang",
        "ktransformers",
    } <= set(descriptors)
    assert descriptors["llama.cpp"].supported_formats == ("gguf",)
    assert descriptors["ik_llama.cpp"].verification == RuntimeVerification.UNKNOWN
    assert descriptors["vllm"].verification == RuntimeVerification.UNKNOWN


def test_auto_selection_excludes_unknown_and_uses_verified_candidate(tmp_path: Path) -> None:
    executable = tmp_path / "llama-server"
    executable.write_text("runtime")
    executable.chmod(0o755)
    selected = RuntimeSelector(
        (
            _descriptor("llama.cpp", executable),
            _descriptor("ik_llama.cpp", executable, verification=RuntimeVerification.UNKNOWN),
        ),
        RuntimeSelectionStore(tmp_path / "selection.json"),
    ).select(_model(tmp_path), engine="auto", platform_name="linux", architecture="x86_64")
    assert selected.runtime_id == "llama.cpp"
    assert selected.selection_basis == "verified_default"
    assert selected.excluded["ik_llama.cpp"] == "runtime verification is unknown"


def test_explicit_engine_rejects_unknown_or_incompatible_runtime(tmp_path: Path) -> None:
    executable = tmp_path / "runtime"
    executable.write_text("runtime")
    executable.chmod(0o755)
    selector = RuntimeSelector(
        (_descriptor("ik_llama.cpp", executable, verification=RuntimeVerification.UNKNOWN),),
        RuntimeSelectionStore(tmp_path / "selection.json"),
    )
    with pytest.raises(RuntimeNotFoundError, match="not eligible"):
        selector.select(
            _model(tmp_path), engine="ik_llama.cpp", platform_name="linux", architecture="x86_64"
        )


def test_last_known_good_fallback_is_keyed_to_model_and_runtime_identity(tmp_path: Path) -> None:
    executable = tmp_path / "runtime"
    executable.write_text("runtime")
    executable.chmod(0o755)
    model = _model(tmp_path)
    store = RuntimeSelectionStore(tmp_path / "selection.json")
    descriptor = _descriptor("llama.cpp", executable)
    selector = RuntimeSelector((descriptor,), store)
    first = selector.select(model, engine="auto", platform_name="linux", architecture="x86_64")
    selector.record_success(first, model, hardware_fingerprint="host-a")
    selected = selector.select(
        model,
        engine="auto",
        platform_name="linux",
        architecture="x86_64",
        hardware_fingerprint="host-a",
    )
    assert selected.selection_basis == "last_known_good"
    other_host = selector.select(
        model,
        engine="auto",
        platform_name="linux",
        architecture="x86_64",
        hardware_fingerprint="host-b",
    )
    assert other_host.selection_basis == "verified_default"


def test_optimization_pack_requires_validated_exact_provenance(tmp_path: Path) -> None:
    registry = OptimizationPackRegistry(tmp_path / "packs.json")
    pack = OptimizationPack(
        pack_id="cpu-threads",
        runtime_id="llama.cpp",
        runtime_build_identity="build-a",
        model_sha256="a" * 64,
        validation_status="validated",
        settings={"threads": 4},
        provenance="paired measurement test",
    )
    registry.register(pack)
    assert registry.compatible("llama.cpp", "build-a", "a" * 64) == (pack,)
    assert registry.compatible("llama.cpp", "build-b", "a" * 64) == ()


def test_factory_exposes_the_implemented_ik_adapter(tmp_path: Path) -> None:
    executable = tmp_path / "runtime"
    executable.write_text("runtime")
    executable.chmod(0o755)
    assert (
        create_runtime_adapter("ik_llama.cpp", executable).metadata().runtime_id == "ik_llama.cpp"
    )


def test_auto_selection_uses_only_clear_validated_comparative_evidence(tmp_path: Path) -> None:
    llama = tmp_path / "llama-server"
    ik = tmp_path / "ik-llama-server"
    for executable in (llama, ik):
        executable.write_text("runtime")
        executable.chmod(0o755)
    model = _model(tmp_path)
    evidence = ComparativeEvidenceStore(tmp_path / "evidence.json")
    for runtime_id, interval in (("llama.cpp", (2.0, 2.5)), ("ik_llama.cpp", (1.0, 1.5))):
        evidence.register(_measurement(runtime_id, model, interval))
    selector = RuntimeSelector(
        (_descriptor("llama.cpp", llama), _descriptor("ik_llama.cpp", ik)),
        RuntimeSelectionStore(tmp_path / "selection.json"),
        evidence,
    )
    selected = selector.select(
        model,
        platform_name="linux",
        architecture="x86_64",
        hardware_fingerprint="host-a",
        workload_fingerprint="b" * 64,
    )
    assert selected.runtime_id == "ik_llama.cpp"
    assert selected.selection_basis == "measured_evidence"


def test_overlapping_evidence_cannot_change_verified_default(tmp_path: Path) -> None:
    llama = tmp_path / "llama-server"
    ik = tmp_path / "ik-llama-server"
    for executable in (llama, ik):
        executable.write_text("runtime")
        executable.chmod(0o755)
    model = _model(tmp_path)
    evidence = ComparativeEvidenceStore(tmp_path / "evidence.json")
    for runtime_id, interval in (("llama.cpp", (1.0, 2.0)), ("ik_llama.cpp", (1.5, 2.5))):
        evidence.register(_measurement(runtime_id, model, interval))
    selected = RuntimeSelector(
        (_descriptor("llama.cpp", llama), _descriptor("ik_llama.cpp", ik)),
        RuntimeSelectionStore(tmp_path / "selection.json"),
        evidence,
    ).select(
        model,
        platform_name="linux",
        architecture="x86_64",
        hardware_fingerprint="host-a",
        workload_fingerprint="b" * 64,
    )
    assert selected.runtime_id == "llama.cpp"
    assert selected.selection_basis == "verified_default"


def test_valid_measurement_precedes_last_known_good_fallback(tmp_path: Path) -> None:
    llama = tmp_path / "llama-server"
    ik = tmp_path / "ik-llama-server"
    for executable in (llama, ik):
        executable.write_text("runtime")
        executable.chmod(0o755)
    model = _model(tmp_path)
    store = RuntimeSelectionStore(tmp_path / "selection.json")
    evidence = ComparativeEvidenceStore(tmp_path / "evidence.json")
    for runtime_id, interval in (("llama.cpp", (2.0, 2.5)), ("ik_llama.cpp", (1.0, 1.5))):
        evidence.register(_measurement(runtime_id, model, interval))
    selector = RuntimeSelector(
        (_descriptor("llama.cpp", llama), _descriptor("ik_llama.cpp", ik)), store, evidence
    )
    store.record(model.file_sha256, "host-a", _descriptor("llama.cpp", llama))
    selected = selector.select(
        model,
        platform_name="linux",
        architecture="x86_64",
        hardware_fingerprint="host-a",
        workload_fingerprint="b" * 64,
    )
    assert selected.runtime_id == "ik_llama.cpp"
    assert selected.selection_basis == "measured_evidence"


def test_mismatched_experiment_or_malformed_measurement_is_rejected(tmp_path: Path) -> None:
    model = _model(tmp_path)
    evidence = ComparativeEvidenceStore(tmp_path / "evidence.json")
    invalid = _measurement("llama.cpp", model, (float("nan"), 1.0))
    with pytest.raises(ValueError, match="comparative evidence"):
        evidence.register(invalid)
    assert evidence.records(model.file_sha256, "host-a", "b" * 64) == ()


def test_mismatched_paired_experiment_cannot_change_default(tmp_path: Path) -> None:
    llama = tmp_path / "llama-server"
    ik = tmp_path / "ik-llama-server"
    for executable in (llama, ik):
        executable.write_text("runtime")
        executable.chmod(0o755)
    model = _model(tmp_path)
    evidence = ComparativeEvidenceStore(tmp_path / "evidence.json")
    evidence.register(_measurement("llama.cpp", model, (2.0, 2.5), experiment="first"))
    evidence.register(_measurement("ik_llama.cpp", model, (1.0, 1.5), experiment="second"))
    selected = RuntimeSelector(
        (_descriptor("llama.cpp", llama), _descriptor("ik_llama.cpp", ik)),
        RuntimeSelectionStore(tmp_path / "selection.json"),
        evidence,
    ).select(
        model,
        platform_name="linux",
        architecture="x86_64",
        hardware_fingerprint="host-a",
        workload_fingerprint="b" * 64,
    )
    assert selected.selection_basis == "verified_default"


def test_executable_hash_is_detected_not_verified_without_contract_evidence(tmp_path: Path) -> None:
    executable = tmp_path / "runtime"
    executable.write_text("runtime")
    executable.chmod(0o755)
    assert (
        executable_descriptor("ik_llama.cpp", executable).verification
        == RuntimeVerification.DETECTED
    )
    digest = executable_descriptor("ik_llama.cpp", executable).build_identity.split(":", 1)[1]
    evidence = RuntimeContractEvidence(
        runtime_id="ik_llama.cpp",
        binary_sha256=digest,
        adapter_identity="adaptive.ik_llamacpp.v1",
        hardware_fingerprint="host-a",
        contract_protocol="shared-contract-v1",
        result="passed",
        executed_at_utc=datetime.now(UTC).isoformat(),
        artifact_path="contract-results.json",
    )
    assert (
        executable_descriptor("ik_llama.cpp", executable, contract_evidence=evidence).verification
        == RuntimeVerification.VERIFIED
    )
    assert (
        executable_descriptor(
            "ik_llama.cpp",
            executable,
            contract_evidence=evidence.__class__(**{**evidence.__dict__, "result": "failed"}),
        ).verification
        == RuntimeVerification.DETECTED
    )


def test_comparative_store_ignores_invalid_json_shapes_and_entries(tmp_path: Path) -> None:
    store = ComparativeEvidenceStore(tmp_path / "evidence.json")
    store.path.write_text('["not", "a", "mapping"]')
    assert store.records("a" * 64, "host-a", "b" * 64) == ()
    store.path.write_text('{"comparisons": {"bad": ["not-a-record", {"runtime_id": 4}]}}')
    assert store.records("a" * 64, "host-a", "b" * 64) == ()


def test_workload_fingerprint_changes_with_actual_inference_settings() -> None:
    base = workload_fingerprint(
        prompt="private prompt",
        max_tokens=8,
        temperature=0.0,
        seed=1,
        context_length=512,
        threads=2,
        stream=False,
    )
    changed = workload_fingerprint(
        prompt="private prompt",
        max_tokens=9,
        temperature=0.0,
        seed=1,
        context_length=512,
        threads=2,
        stream=False,
    )
    assert len(base) == 64
    assert base != changed
