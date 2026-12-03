from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path

from adaptive_local.models import LocalModel
from adaptive_local.runtimes.errors import RuntimeNotFoundError

try:  # Windows does not provide fcntl; the in-process lock remains available there.
    import fcntl
except ImportError:  # pragma: no cover - exercised on Windows runners.
    fcntl = None  # type: ignore[assignment]


@contextmanager
def _process_lock(path: Path):
    """Serialize read-modify-write persistence across local processes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as stream:
        if fcntl is not None:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def workload_fingerprint(
    *,
    prompt: str,
    max_tokens: int,
    temperature: float,
    seed: int,
    context_length: int,
    threads: int,
    stream: bool,
) -> str:
    """Hash actual inference settings without persisting the prompt text."""
    payload = {
        "context_length": context_length,
        "max_tokens": max_tokens,
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "seed": seed,
        "stream": stream,
        "temperature": temperature,
        "threads": threads,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


class RuntimeVerification(StrEnum):
    VERIFIED = "verified"
    DETECTED = "detected"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class RuntimeContractEvidence:
    """Structured evidence from a real shared RuntimeAdapter contract run.

    It deliberately binds verification to a binary and host.  A path, a checksum, or
    a narrative report by itself is discovery information, never verification.
    """

    runtime_id: str
    binary_sha256: str
    adapter_identity: str
    hardware_fingerprint: str
    contract_protocol: str
    result: str
    executed_at_utc: str
    artifact_path: str

    def validates(
        self, runtime_id: str, binary_sha256: str, hardware_fingerprint: str | None = None
    ) -> bool:
        try:
            executed = datetime.fromisoformat(self.executed_at_utc.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return False
        return (
            self.runtime_id == runtime_id
            and self.binary_sha256 == binary_sha256
            and (hardware_fingerprint is None or self.hardware_fingerprint == hardware_fingerprint)
            and self.result == "passed"
            and bool(self.adapter_identity.strip())
            and bool(self.hardware_fingerprint.strip())
            and bool(self.contract_protocol.strip())
            and bool(self.artifact_path.strip())
            and executed.tzinfo is not None
            and datetime.now(UTC) >= executed
            and datetime.now(UTC) - executed <= timedelta(days=30)
        )


@dataclass(frozen=True)
class RuntimeDescriptor:
    """Observed runtime facts; unverified facts never authorize auto-selection."""

    runtime_id: str
    display_name: str
    executable: Path | None
    verification: RuntimeVerification
    version: str | None
    build_identity: str | None
    supported_platforms: tuple[str, ...]
    supported_architectures: tuple[str, ...]
    supported_formats: tuple[str, ...]
    supported_quantizations: tuple[str, ...] = ()
    supported_backends: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    def eligibility_reason(
        self, model: LocalModel, *, platform_name: str, architecture: str
    ) -> str | None:
        if self.verification != RuntimeVerification.VERIFIED:
            return f"runtime verification is {self.verification.value}"
        if (
            self.executable is None
            or not self.executable.is_file()
            or not os.access(self.executable, os.X_OK)
        ):
            return "verified runtime executable is unavailable"
        if platform_name.lower() not in self.supported_platforms:
            return f"platform {platform_name} is unsupported"
        if architecture.lower() not in self.supported_architectures:
            return f"architecture {architecture} is unsupported"
        model_format = model.path.suffix.removeprefix(".").lower()
        if model_format not in self.supported_formats:
            return f"model format {model_format or 'unknown'} is unsupported"
        if (
            model.quantization != "unknown"
            and self.supported_quantizations
            and model.quantization not in self.supported_quantizations
        ):
            return f"quantization {model.quantization} is not verified"
        return None


@dataclass(frozen=True)
class RuntimeSelection:
    runtime_id: str
    executable: Path
    selection_basis: str
    excluded: dict[str, str]


@dataclass(frozen=True)
class OptimizationPack:
    pack_id: str
    runtime_id: str
    runtime_build_identity: str
    model_sha256: str
    validation_status: str
    settings: dict[str, object]
    provenance: str


@dataclass(frozen=True)
class RuntimeMeasurement:
    """A validated, quality-gated observation for one runtime configuration."""

    runtime_id: str
    runtime_build_identity: str
    model_sha256: str
    hardware_fingerprint: str
    workload_fingerprint: str
    paired_experiment_id: str
    protocol_identity: str
    configuration_fingerprint: str
    resource_budget_fingerprint: str
    artifact_sha256: str
    observed_at_utc: str
    sample_count: int
    quality_passed: bool
    reliability_passed: bool
    validation_status: str
    end_to_end_latency_ci_seconds: tuple[float, float]
    provenance: str

    def eligible(self) -> bool:
        try:
            low, high = self.end_to_end_latency_ci_seconds
            observed_at = datetime.fromisoformat(self.observed_at_utc.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return False
        return (
            self.validation_status == "validated"
            and self.sample_count >= 8
            and self.quality_passed
            and self.reliability_passed
            and bool(self.provenance.strip())
            and all(
                len(value) == 64
                for value in (
                    self.model_sha256,
                    self.workload_fingerprint,
                    self.configuration_fingerprint,
                    self.resource_budget_fingerprint,
                    self.artifact_sha256,
                )
            )
            and bool(self.paired_experiment_id.strip())
            and bool(self.protocol_identity.strip())
            and observed_at.tzinfo is not None
            and datetime.now(UTC) - observed_at <= timedelta(days=30)
            and datetime.now(UTC) >= observed_at
            and all(math.isfinite(value) for value in (low, high))
            and 0 <= low <= high
        )


class ComparativeEvidenceStore:
    """Atomic local store for quality-gated comparative runtime evidence."""

    _lock = threading.Lock()

    def __init__(self, path: Path):
        self.path = path

    @staticmethod
    def _key(
        model_sha256: str | None, hardware_fingerprint: str | None, workload_fingerprint: str
    ) -> str | None:
        if not model_sha256 or not hardware_fingerprint:
            return None
        return f"{model_sha256}:{hardware_fingerprint}:{workload_fingerprint}"

    def records(
        self,
        model_sha256: str | None,
        hardware_fingerprint: str | None,
        workload_fingerprint: str,
    ) -> tuple[RuntimeMeasurement, ...]:
        key = self._key(model_sha256, hardware_fingerprint, workload_fingerprint)
        if key is None or not self.path.is_file():
            return ()
        try:
            payload = json.loads(self.path.read_text())
            if not isinstance(payload, dict):
                return ()
            comparisons = payload.get("comparisons")
            if not isinstance(comparisons, dict):
                return ()
            values = comparisons.get(key, ())
            if not isinstance(values, list):
                return ()
            measurements = []
            for item in values:
                if not isinstance(item, dict):
                    continue
                try:
                    measurements.append(RuntimeMeasurement(**item))
                except TypeError:
                    continue
            return tuple(measurements)
        except (OSError, json.JSONDecodeError, TypeError, AttributeError):
            return ()

    def register(self, measurement: RuntimeMeasurement) -> None:
        if not measurement.eligible():
            raise ValueError("comparative evidence must be validated, quality-gated and bounded")
        key = self._key(
            measurement.model_sha256,
            measurement.hardware_fingerprint,
            measurement.workload_fingerprint,
        )
        assert key is not None
        with self._lock, _process_lock(self.path.with_suffix(self.path.suffix + ".lock")):
            current: dict[str, object] = {"comparisons": {}}
            if self.path.is_file():
                try:
                    current = json.loads(self.path.read_text())
                except (OSError, json.JSONDecodeError):
                    return
            comparisons = current.setdefault("comparisons", {})
            if not isinstance(comparisons, dict):
                return
            existing = [
                item
                for item in comparisons.get(key, [])
                if not (
                    item.get("runtime_id") == measurement.runtime_id
                    and item.get("runtime_build_identity") == measurement.runtime_build_identity
                )
            ]
            existing.append(asdict(measurement))
            comparisons[key] = existing
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(self.path.suffix + ".tmp")
            with temporary.open("w") as stream:
                json.dump(current, stream, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)


class RuntimeSelectionStore:
    """Atomic last-known-good evidence store; records only completed requests."""

    _lock = threading.Lock()

    def __init__(self, path: Path):
        self.path = path

    @staticmethod
    def _key(model_sha256: str | None, hardware_fingerprint: str | None) -> str | None:
        if not model_sha256 or not hardware_fingerprint:
            return None
        return f"{model_sha256}:{hardware_fingerprint}"

    def get(
        self, model_sha256: str | None, hardware_fingerprint: str | None
    ) -> dict[str, str] | None:
        key = self._key(model_sha256, hardware_fingerprint)
        if key is None or not self.path.is_file():
            return None
        try:
            payload = json.loads(self.path.read_text())
            value = payload.get("last_known_good", {}).get(key)
            return value if isinstance(value, dict) else None
        except (OSError, json.JSONDecodeError):
            return None

    def record(
        self,
        model_sha256: str | None,
        hardware_fingerprint: str | None,
        descriptor: RuntimeDescriptor,
    ) -> None:
        key = self._key(model_sha256, hardware_fingerprint)
        if key is None or descriptor.build_identity is None:
            return
        with self._lock, _process_lock(self.path.with_suffix(self.path.suffix + ".lock")):
            current: dict[str, object] = {"last_known_good": {}}
            if self.path.is_file():
                try:
                    current = json.loads(self.path.read_text())
                except (OSError, json.JSONDecodeError):
                    return
            entries = current.setdefault("last_known_good", {})
            if not isinstance(entries, dict):
                return
            entries[key] = {
                "runtime_id": descriptor.runtime_id,
                "build_identity": descriptor.build_identity,
            }
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(self.path.suffix + ".tmp")
            with temporary.open("w") as stream:
                json.dump(current, stream, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)


class OptimizationPackRegistry:
    _lock = threading.Lock()

    def __init__(self, path: Path):
        self.path = path

    def _load(self) -> tuple[OptimizationPack, ...]:
        if not self.path.is_file():
            return ()
        try:
            payload = json.loads(self.path.read_text())
            return tuple(OptimizationPack(**item) for item in payload.get("packs", ()))
        except (OSError, json.JSONDecodeError, TypeError):
            return ()

    def register(self, pack: OptimizationPack) -> None:
        if pack.validation_status != "validated":
            raise ValueError("only validated optimization packs can be registered")
        if not pack.provenance.strip():
            raise ValueError("optimization packs require provenance")
        with self._lock, _process_lock(self.path.with_suffix(self.path.suffix + ".lock")):
            packs = {item.pack_id: item for item in self._load()}
            packs[pack.pack_id] = pack
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(self.path.suffix + ".tmp")
            with temporary.open("w") as stream:
                json.dump({"packs": [asdict(item) for item in packs.values()]}, stream, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)

    def compatible(
        self, runtime_id: str, runtime_build_identity: str, model_sha256: str
    ) -> tuple[OptimizationPack, ...]:
        return tuple(
            item
            for item in self._load()
            if item.validation_status == "validated"
            and item.runtime_id == runtime_id
            and item.runtime_build_identity == runtime_build_identity
            and item.model_sha256 == model_sha256
        )


class RuntimeSelector:
    def __init__(
        self,
        descriptors: tuple[RuntimeDescriptor, ...],
        store: RuntimeSelectionStore,
        evidence_store: ComparativeEvidenceStore | None = None,
    ):
        self.descriptors = descriptors
        self.store = store
        self.evidence_store = evidence_store

    def select(
        self,
        model: LocalModel,
        *,
        engine: str = "auto",
        platform_name: str | None = None,
        architecture: str | None = None,
        hardware_fingerprint: str | None = None,
        workload_fingerprint: str = "default",
    ) -> RuntimeSelection:
        platform_name = (platform_name or platform.system()).lower()
        architecture = (architecture or platform.machine()).lower()
        excluded = {
            item.runtime_id: reason
            for item in self.descriptors
            if (
                reason := item.eligibility_reason(
                    model, platform_name=platform_name, architecture=architecture
                )
            )
            is not None
        }
        eligible = {
            item.runtime_id: item for item in self.descriptors if item.runtime_id not in excluded
        }
        if engine != "auto":
            selected = eligible.get(engine)
            if selected is None or selected.executable is None:
                reason = excluded.get(engine, "runtime is not registered")
                raise RuntimeNotFoundError(f"requested engine {engine!r} is not eligible: {reason}")
            return RuntimeSelection(engine, selected.executable, "explicit", excluded)

        measured = self._measured_winner(
            eligible,
            model.file_sha256,
            hardware_fingerprint,
            workload_fingerprint,
        )
        if measured is not None and measured.executable is not None:
            return RuntimeSelection(
                measured.runtime_id, measured.executable, "measured_evidence", excluded
            )
        known_good = self.store.get(model.file_sha256, hardware_fingerprint)
        if known_good:
            runtime_id = known_good.get("runtime_id")
            selected = eligible.get(runtime_id or "")
            if selected and selected.build_identity == known_good.get("build_identity"):
                return RuntimeSelection(
                    selected.runtime_id, selected.executable, "last_known_good", excluded
                )
        selected = eligible.get("llama.cpp") or next(iter(eligible.values()), None)
        if selected is None or selected.executable is None:
            detail = "; ".join(f"{name}: {reason}" for name, reason in sorted(excluded.items()))
            raise RuntimeNotFoundError(f"no verified compatible runtime is available ({detail})")
        return RuntimeSelection(
            selected.runtime_id, selected.executable, "verified_default", excluded
        )

    def _measured_winner(
        self,
        eligible: dict[str, RuntimeDescriptor],
        model_sha256: str | None,
        hardware_fingerprint: str | None,
        workload_fingerprint: str,
    ) -> RuntimeDescriptor | None:
        if self.evidence_store is None:
            return None
        evidence = {
            item.runtime_id: item
            for item in self.evidence_store.records(
                model_sha256, hardware_fingerprint, workload_fingerprint
            )
            if item.eligible()
            and item.runtime_id in eligible
            and eligible[item.runtime_id].build_identity == item.runtime_build_identity
            and item.artifact_sha256 == model_sha256
        }
        if len(evidence) < 2:
            return None
        paired_experiment_ids = {item.paired_experiment_id for item in evidence.values()}
        protocol_ids = {item.protocol_identity for item in evidence.values()}
        configuration_ids = {item.configuration_fingerprint for item in evidence.values()}
        resource_budget_ids = {item.resource_budget_fingerprint for item in evidence.values()}
        artifact_ids = {item.artifact_sha256 for item in evidence.values()}
        if (
            len(paired_experiment_ids) != 1
            or len(protocol_ids) != 1
            or len(configuration_ids) != 1
            or len(resource_budget_ids) != 1
            or len(artifact_ids) != 1
        ):
            return None
        candidate = min(evidence.values(), key=lambda item: item.end_to_end_latency_ci_seconds[1])
        candidate_high = candidate.end_to_end_latency_ci_seconds[1]
        other_lows = [
            item.end_to_end_latency_ci_seconds[0]
            for runtime_id, item in evidence.items()
            if runtime_id != candidate.runtime_id
        ]
        if other_lows and candidate_high < min(other_lows):
            return eligible[candidate.runtime_id]
        return None

    def record_success(
        self, selection: RuntimeSelection, model: LocalModel, *, hardware_fingerprint: str
    ) -> None:
        descriptor = next(
            item for item in self.descriptors if item.runtime_id == selection.runtime_id
        )
        self.store.record(model.file_sha256, hardware_fingerprint, descriptor)


def executable_descriptor(
    runtime_id: str,
    executable: Path,
    *,
    artifact_id: str | None = None,
    contract_evidence: RuntimeContractEvidence | None = None,
) -> RuntimeDescriptor:
    """Describe an executable; only recorded contract evidence can verify it."""
    with executable.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    verified = contract_evidence is not None and contract_evidence.validates(runtime_id, digest)
    return RuntimeDescriptor(
        runtime_id=runtime_id,
        display_name=runtime_id,
        executable=executable,
        verification=(RuntimeVerification.VERIFIED if verified else RuntimeVerification.DETECTED),
        version=None,
        build_identity=f"{artifact_id or 'explicit'}:{digest}",
        supported_platforms=("linux",),
        supported_architectures=("x86_64",),
        supported_formats=("gguf",),
        supported_backends=("cpu",),
        limitations=(
            "Verification requires recorded successful real-adapter contract evidence."
            if not verified
            else _contract_limitations(contract_evidence)
        ),
    )


def _contract_limitations(evidence: RuntimeContractEvidence) -> str:
    return "; ".join(
        (
            f"Verified by shared adapter contract {evidence.contract_protocol}",
            f"adapter={evidence.adapter_identity}",
            f"hardware={evidence.hardware_fingerprint}",
            f"artifact={evidence.artifact_path}.",
        )
    )


def builtin_runtime_descriptors() -> tuple[RuntimeDescriptor, ...]:
    """Roadmap runtimes are visible, but unavailable runtimes are never implied to work."""
    unknown = RuntimeVerification.UNKNOWN
    return (
        RuntimeDescriptor(
            "llama.cpp",
            "llama.cpp",
            None,
            unknown,
            None,
            None,
            ("linux", "windows", "darwin"),
            ("x86_64", "arm64", "aarch64"),
            ("gguf",),
            supported_backends=("cpu",),
            limitations=("A discovered executable is required before this runtime is eligible.",),
        ),
        RuntimeDescriptor(
            "ik_llama.cpp",
            "ik_llama.cpp",
            None,
            unknown,
            None,
            None,
            (),
            (),
            (),
            limitations=("Not installed or independently verified on this host.",),
        ),
        RuntimeDescriptor(
            "exllamav3",
            "ExLlamaV3",
            None,
            unknown,
            None,
            None,
            (),
            (),
            (),
            limitations=("No supported CUDA runtime has been verified.",),
        ),
        RuntimeDescriptor(
            "mlx-lm",
            "MLX-LM",
            None,
            RuntimeVerification.UNSUPPORTED,
            None,
            None,
            ("darwin",),
            ("arm64",),
            (),
            limitations=("This Linux x86_64 host cannot validate MLX-LM.",),
        ),
        RuntimeDescriptor(
            "vllm",
            "vLLM",
            None,
            unknown,
            None,
            None,
            (),
            (),
            (),
            limitations=(
                "No supported runtime installation or accelerator evidence is available.",
            ),
        ),
        RuntimeDescriptor(
            "sglang",
            "SGLang",
            None,
            unknown,
            None,
            None,
            (),
            (),
            (),
            limitations=(
                "No supported runtime installation or accelerator evidence is available.",
            ),
        ),
        RuntimeDescriptor(
            "ktransformers",
            "KTransformers",
            None,
            unknown,
            None,
            None,
            (),
            (),
            (),
            limitations=("No supported runtime installation or hardware evidence is available.",),
        ),
    )
