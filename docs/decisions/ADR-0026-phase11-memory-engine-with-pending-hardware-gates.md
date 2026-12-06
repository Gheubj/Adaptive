# ADR-0026: Phase 11 memory engine while Phase 8 and 9 hardware gates are pending

## Status

Accepted by owner authorization.

## Decision

Phase 11 may implement conservative memory estimation and explicit planning
without changing the Phase 8 GPU or Phase 9 multi-GPU acceptance criteria.
Unknown architecture, KV-cache, runtime-buffer, live-RAM, or VRAM information
is not a safe estimate and cannot enter admission. Large Model Mode is explicit
and cannot alter weights, context, quantization, or sampling.

## Consequences

The estimator is only calibrated after two or more independently measured runs
bound to the runtime binary, model, and configuration. Runtime optimizations
remain unavailable unless their capabilities and effects are measured. No claim
about memory savings, GPU execution, or large-model feasibility is made before
the Phase 11 experiment completes.
