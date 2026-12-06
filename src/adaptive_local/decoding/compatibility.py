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


class DecodingCompatibilityRegistry(_Strict):
    """Exact runtime/model records; unknown capability is never selected."""

    runtime_id: str
    runtime_binary_sha256: str | None = None
    model_fingerprint: str
    model_architecture: str | None = None
    tokenizer_fingerprint: str | None = None
    capabilities: tuple[DecodingCapability, ...]

    def capability(
        self, optimization: DecodingOptimization
    ) -> DecodingCapability | None:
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


def conservative_runtime_registry(
    *,
    runtime_id: str,
    model_fingerprint: str,
    runtime_binary_sha256: str | None = None,
    model_architecture: str | None = None, tokenizer_fingerprint: str | None = None,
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
