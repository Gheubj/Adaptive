"""Measured-benefit controller for optional decoding acceleration."""

from __future__ import annotations

import math

from pydantic import BaseModel, ConfigDict, Field, model_validator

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
    runtime_id: str
    runtime_binary_sha256: str | None = None
    model_fingerprint: str
    workload_fingerprint: str
    configuration_fingerprint: str

    @model_validator(mode="after")
    def validate_measurement(self) -> DecodeTelemetry:
        values = (self.elapsed_seconds, self.draft_overhead_seconds, self.baseline_elapsed_seconds)
        if any(value is not None and not math.isfinite(value) for value in values):
            raise ValueError("telemetry metrics must be finite")
        if self.accepted_tokens > self.proposed_tokens:
            raise ValueError("accepted tokens cannot exceed proposed tokens")
        return self

    @property
    def acceptance_rate(self) -> float | None:
        return self.accepted_tokens / self.proposed_tokens if self.proposed_tokens else None

    @property
    def cost_per_accepted_token_seconds(self) -> float | None:
        if not self.accepted_tokens:
            return None
        return (self.elapsed_seconds + self.draft_overhead_seconds) / self.accepted_tokens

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
    experiment_permitted: bool = False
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
        self,
        requested: DecodingOptimization,
        *,
        speculation_length: int | None = None,
        workload_fingerprint: str | None = None,
        configuration_fingerprint: str | None = None,
    ) -> DecodingDecision:
        if requested is DecodingOptimization.STANDARD:
            return DecodingDecision(
                optimization=requested,
                enabled=True,
                experiment_permitted=True,
                reason="standard baseline",
            )
        if not self.registry.supports(requested, speculation_length=speculation_length):
            return self._fallback(
                "requested optimization lacks exact verified compatibility evidence"
            )
        permitted = True
        if not workload_fingerprint or not configuration_fingerprint:
            return DecodingDecision(
                optimization=requested,
                enabled=False,
                experiment_permitted=permitted,
                speculation_length=speculation_length,
                reason="verified compatibility permits an experiment, not automatic enablement",
            )
        if not self.registry.has_matching_evidence(
            optimization=requested,
            workload_fingerprint=workload_fingerprint,
            configuration_fingerprint=configuration_fingerprint,
        ):
            return DecodingDecision(
                optimization=requested,
                enabled=False,
                experiment_permitted=permitted,
                speculation_length=speculation_length,
                reason=(
                    "verified compatibility permits an experiment; "
                    "exact profitable evidence is absent"
                ),
            )
        return DecodingDecision(
            optimization=requested,
            enabled=True,
            experiment_permitted=permitted,
            speculation_length=speculation_length,
            reason="exact verified compatibility and profitable evidence",
        )

    def evaluate(self, telemetry: DecodeTelemetry) -> DecodingDecision:
        if not self._matches(telemetry):
            return self._fallback("telemetry does not match the exact compatibility evidence")
        if telemetry.optimization is DecodingOptimization.STANDARD:
            return DecodingDecision(
                optimization=telemetry.optimization,
                enabled=True,
                experiment_permitted=True,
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
            experiment_permitted=True,
            reason="verified compatibility and profitable quality-preserving telemetry",
        )

    @staticmethod
    def _fallback(reason: str) -> DecodingDecision:
        return DecodingDecision(
            optimization=DecodingOptimization.STANDARD,
            enabled=False,
            experiment_permitted=False,
            reason=f"fallback to standard decoding: {reason}",
        )

    def _matches(self, telemetry: DecodeTelemetry) -> bool:
        return (
            telemetry.runtime_id == self.registry.runtime_id
            and telemetry.runtime_binary_sha256 == self.registry.runtime_binary_sha256
            and telemetry.model_fingerprint == self.registry.model_fingerprint
            and self.registry.has_matching_evidence(
                optimization=telemetry.optimization,
                workload_fingerprint=telemetry.workload_fingerprint,
                configuration_fingerprint=telemetry.configuration_fingerprint,
            )
        )
