"""Measured-benefit controller for optional decoding acceleration."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from adaptive_local.decoding.compatibility import (
    DecodingCompatibilityRegistry,
    DecodingOptimization,
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DecodeTelemetry(_Strict):
    optimization: DecodingOptimization
    generated_tokens: int = Field(ge=0)
    proposed_tokens: int = Field(default=0, ge=0)
    accepted_tokens: int = Field(default=0, ge=0)
    elapsed_seconds: float = Field(gt=0)
    baseline_elapsed_seconds: float | None = Field(default=None, gt=0)
    draft_overhead_seconds: float = Field(default=0, ge=0)
    quality_preserved: bool | None = None

    @property
    def acceptance_rate(self) -> float | None:
        return self.accepted_tokens / self.proposed_tokens if self.proposed_tokens else None

    @property
    def cost_per_accepted_token_seconds(self) -> float | None:
        if not self.accepted_tokens:
            return None
        return (
            self.elapsed_seconds + self.draft_overhead_seconds
        ) / self.accepted_tokens

    @property
    def speedup(self) -> float | None:
        return (
            self.baseline_elapsed_seconds / self.elapsed_seconds
            if self.baseline_elapsed_seconds
            else None
        )


class DecodingDecision(_Strict):
    optimization: DecodingOptimization
    enabled: bool
    speculation_length: int | None = None
    reason: str


class DecodingController:
    """Select only verified, profitable settings; fallback is always standard."""

    def __init__(
        self, registry: DecodingCompatibilityRegistry, *, minimum_acceptance_rate: float = 0.5
    ):
        if not 0 < minimum_acceptance_rate <= 1:
            raise ValueError("minimum_acceptance_rate must be in (0, 1]")
        self.registry = registry
        self.minimum_acceptance_rate = minimum_acceptance_rate

    def choose(
        self, requested: DecodingOptimization, *, speculation_length: int | None = None
    ) -> DecodingDecision:
        if requested is DecodingOptimization.STANDARD:
            return DecodingDecision(
                optimization=requested, enabled=True, reason="standard baseline"
            )
        if not self.registry.supports(requested, speculation_length=speculation_length):
            return self._fallback(
                "requested optimization lacks exact verified compatibility evidence"
            )
        return DecodingDecision(
            optimization=requested,
            enabled=True,
            speculation_length=speculation_length,
            reason="verified compatibility; measured profitability still required",
        )

    def evaluate(self, telemetry: DecodeTelemetry) -> DecodingDecision:
        if telemetry.optimization is DecodingOptimization.STANDARD:
            return DecodingDecision(
                optimization=telemetry.optimization,
                enabled=True,
                reason="standard baseline",
            )
        acceptance = telemetry.acceptance_rate
        speedup = telemetry.speedup
        if telemetry.quality_preserved is not True:
            return self._fallback("quality is absent or failed")
        if acceptance is not None and acceptance < self.minimum_acceptance_rate:
            return self._fallback("acceptance rate is below the configured threshold")
        if speedup is None or speedup <= 1:
            return self._fallback("no measured end-to-end benefit over standard decoding")
        return DecodingDecision(
            optimization=telemetry.optimization,
            enabled=True,
            reason="verified compatibility and profitable quality-preserving telemetry",
        )

    @staticmethod
    def _fallback(reason: str) -> DecodingDecision:
        return DecodingDecision(
            optimization=DecodingOptimization.STANDARD,
            enabled=False,
            reason=f"fallback to standard decoding: {reason}",
        )
