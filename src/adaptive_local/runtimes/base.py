from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

from adaptive_local.models import LocalModel
from adaptive_local.runtimes.errors import UnsupportedOperationError
from adaptive_local.runtimes.schemas import (
    MemoryEstimate,
    RuntimeCapability,
    RuntimeConfig,
    RuntimeConfigurationChange,
    RuntimeConfigurationChangeAssessment,
    ValidatedRuntimeConfig,
)


@dataclass(frozen=True)
class GenerationRequest:
    prompt: str
    max_tokens: int = 64
    temperature: float = 0.0
    seed: int = 3407
    timeout_seconds: float = 120.0
    messages: tuple[tuple[str, str], ...] | None = None


@dataclass(frozen=True)
class GenerationResult:
    text: str
    prompt_tokens: int | None
    generated_tokens: int | None
    elapsed_seconds: float
    tokens_per_second: float | None
    prompt_tokens_per_second: float | None = None
    finish_reason: str | None = None


@dataclass(frozen=True)
class StreamingGenerationResult:
    text: str
    prompt_tokens: int | None
    generated_tokens: int | None
    elapsed_seconds: float
    first_content_seconds: float | None
    content_chunk_times_seconds: tuple[float, ...]
    tokens_per_second: float | None
    prompt_tokens_per_second: float | None = None
    chunks_may_contain_multiple_tokens: bool = True


@dataclass(frozen=True)
class RuntimeMetadata:
    runtime_id: str
    version: str | None
    executable: str
    capabilities: tuple[str, ...]
    loaded_model: str | None
    build: str | None = None
    binary_sha256: str | None = None
    lifecycle_state: str | None = None
    effective_configuration: dict[str, object] | None = None


class StreamEventType(StrEnum):
    TEXT = "text"
    TERMINAL = "terminal"
    ERROR = "error"


@dataclass(frozen=True)
class StreamEvent:
    sequence: int
    event_type: StreamEventType
    text: str = ""
    finish_reason: str | None = None
    elapsed_seconds: float | None = None
    error: str | None = None
    prompt_tokens: int | None = None
    generated_tokens: int | None = None


class RuntimeAdapter(ABC):
    def detect_capabilities(self) -> tuple[RuntimeCapability, ...]:
        raise UnsupportedOperationError("runtime capability detection is unsupported")

    def validate_configuration(self, config: RuntimeConfig) -> ValidatedRuntimeConfig:
        raise UnsupportedOperationError("runtime configuration validation is unsupported")

    def estimate_memory(self, config: RuntimeConfig) -> MemoryEstimate:
        raise UnsupportedOperationError("runtime memory estimation is unsupported")

    def classify_configuration_change(
        self, current: RuntimeConfig, candidate: RuntimeConfig
    ) -> RuntimeConfigurationChangeAssessment:
        """Classify a change using adapter evidence rather than assumptions."""
        changed = tuple(
            name
            for name in RuntimeConfig.model_fields
            if getattr(current, name) != getattr(candidate, name)
        )
        if not changed:
            return RuntimeConfigurationChangeAssessment(
                change=RuntimeConfigurationChange.LIVE_SUPPORTED,
                reason="candidate matches the current effective configuration",
            )
        return RuntimeConfigurationChangeAssessment(
            change=RuntimeConfigurationChange.UNKNOWN,
            changed_fields=changed,
            reason="adapter does not declare configuration change capabilities",
        )

    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def validate(self, model: LocalModel) -> tuple[str, ...]: ...

    @abstractmethod
    def load(self, model: LocalModel) -> None: ...

    def load_model(self, model: LocalModel) -> None:
        self.load(model)

    @abstractmethod
    def generate(self, request: GenerationRequest) -> GenerationResult: ...

    @abstractmethod
    def stream(self, request: GenerationRequest) -> Iterator[str]: ...

    def stream_events(self, request: GenerationRequest) -> Iterator[StreamEvent]:
        started = __import__("time").perf_counter()
        for sequence, text in enumerate(self.stream(request)):
            yield StreamEvent(sequence, StreamEventType.TEXT, text=text)
        yield StreamEvent(
            sequence=sequence + 1 if "sequence" in locals() else 0,
            event_type=StreamEventType.TERMINAL,
            finish_reason="stop",
            elapsed_seconds=__import__("time").perf_counter() - started,
        )

    def benchmark(self, *_args: object, **_kwargs: object) -> object:
        raise UnsupportedOperationError("use the Adaptive Benchmark Engine")

    def update_resources(self, **_changes: object) -> None:
        raise UnsupportedOperationError("dynamic resource updates are unsupported")

    def cancel(self) -> bool:
        raise UnsupportedOperationError("runtime cancellation is unsupported")

    def health_check(self) -> bool:
        raise UnsupportedOperationError("runtime health checks are unsupported")

    @abstractmethod
    def stop(self) -> None: ...

    @abstractmethod
    def unload(self) -> None: ...

    def unload_model(self) -> None:
        self.unload()

    def shutdown(self) -> None:
        self.unload()

    @abstractmethod
    def metadata(self) -> RuntimeMetadata: ...
