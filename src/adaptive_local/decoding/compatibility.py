"""Strict compatibility records for decoding and cache optimizations."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from adaptive_local.runtimes.schemas import SupportStatus


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DecodingOptimization(StrEnum):
    STANDARD = "standard"
    DRAFT_MODEL = "draft_model_speculation"
    NGRAM = "ngram_speculation"
    PROMPT_LOOKUP = "prompt_lookup_speculation"
    EAGLE = "eagle"
    MTP = "mtp"
    DFLASH = "dflash"
    PREFIX_CACHE = "prefix_cache"
    RADIX_CACHE = "radix_cache"
    CHUNKED_PREFILL = "chunked_prefill"
    CONTINUOUS_BATCHING = "continuous_batching"
    OPTIMIZED_ATTENTION = "optimized_attention"
    CUDA_GRAPHS = "cuda_graphs"


class DecodingCapability(_Strict):
    optimization: DecodingOptimization
    status: SupportStatus
    runtime_id: str
    runtime_version: str | None = None
    model_architecture: str | None = None
    tokenizer_fingerprint: str | None = None
    max_speculation_length: int | None = Field(default=None, ge=1)
    memory_overhead_bytes: int | None = Field(default=None, ge=0)
    evidence: tuple[str, ...] = ()
    limitation: str | None = None

    @property
    def eligible(self) -> bool:
        return (
            self.optimization is DecodingOptimization.STANDARD
            or self.status is SupportStatus.VERIFIED
        )


class DecodingEvidence(_Strict):
    """A reviewed result from one exact optimization experiment.

    A capability proves that a runtime *can* run a technique.  This record is
    deliberately separate: it is the permission to select that technique
    automatically for one binary, model, workload and configuration only.
    """

    optimization: DecodingOptimization
    runtime_id: str
    runtime_binary_sha256: str | None = None
    model_fingerprint: str
    workload_fingerprint: str
    configuration_fingerprint: str
    quality_preserved: bool
    profitable: bool
    protocol_identity: str
    sample_count: int = Field(ge=1)
    mechanism_telemetry_verified: bool = False


class DecodingCompatibilityRegistry(_Strict):
    """Exact runtime/model records; unknown capability is never selected."""

    runtime_id: str
    runtime_binary_sha256: str | None = None
    model_fingerprint: str
    model_architecture: str | None = None
    tokenizer_fingerprint: str | None = None
    capabilities: tuple[DecodingCapability, ...]
    evidence: tuple[DecodingEvidence, ...] = ()

    def capability(self, optimization: DecodingOptimization) -> DecodingCapability | None:
        return next((row for row in self.capabilities if row.optimization is optimization), None)

    def supports(
        self, optimization: DecodingOptimization, *, speculation_length: int | None = None
    ) -> bool:
        capability = self.capability(optimization)
        if capability is None or not capability.eligible:
            return False
        if speculation_length is not None and capability.max_speculation_length is not None:
            return speculation_length <= capability.max_speculation_length
        return True

    def has_matching_evidence(
        self,
        *,
        optimization: DecodingOptimization,
        workload_fingerprint: str,
        configuration_fingerprint: str,
    ) -> bool:
        """Return true only for a reviewed, profitable exact experiment."""
        return any(
            row.optimization is optimization
            and row.runtime_id == self.runtime_id
            and row.runtime_binary_sha256 == self.runtime_binary_sha256
            and row.model_fingerprint == self.model_fingerprint
            and row.workload_fingerprint == workload_fingerprint
            and row.configuration_fingerprint == configuration_fingerprint
            and row.quality_preserved
            and row.profitable
            and (
                optimization is not DecodingOptimization.PREFIX_CACHE
                or row.mechanism_telemetry_verified
            )
            for row in self.evidence
        )


def conservative_runtime_registry(
    *,
    runtime_id: str,
    model_fingerprint: str,
    runtime_binary_sha256: str | None = None,
    model_architecture: str | None = None,
    tokenizer_fingerprint: str | None = None,
) -> DecodingCompatibilityRegistry:
    """Create the baseline for a runtime with no verified acceleration evidence.

    It deliberately records all requested Phase 10 techniques as unknown rather
    than inferring support from a runtime name or a command-line help string.
    """
    techniques = tuple(
        item for item in DecodingOptimization if item is not DecodingOptimization.STANDARD
    )
    return DecodingCompatibilityRegistry(
        runtime_id=runtime_id,
        runtime_binary_sha256=runtime_binary_sha256,
        model_fingerprint=model_fingerprint,
        model_architecture=model_architecture,
        tokenizer_fingerprint=tokenizer_fingerprint,
        capabilities=(
            DecodingCapability(
                optimization=DecodingOptimization.STANDARD,
                status=SupportStatus.VERIFIED,
                runtime_id=runtime_id,
                evidence=("baseline generation path",),
            ),
            *tuple(
                DecodingCapability(
                    optimization=item,
                    status=SupportStatus.UNKNOWN,
                    runtime_id=runtime_id,
                    limitation="requires exact runtime/model compatibility and real evidence",
                )
                for item in techniques
            ),
        ),
    )
