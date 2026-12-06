# ADR-0023: Phase 9 software work while Phase 8 hardware validation is pending

## Status

Accepted by explicit owner authorization on the `codex/adaptive-phase9` development branch.

## Decision

Phase 9 software may be developed in parallel with the still-pending external
hardware validation of Phase 8. This is a sequencing exception only. It does
not close, replace, weaken, or reinterpret either hardware gate.

Phase 8 remains **SOFTWARE READY — HARDWARE VALIDATION PENDING**. Its tester
package and external GPU protocol are not changed by this decision.

Phase 9 remains unable to claim completion until a real multi-GPU system has
validated at least two feasible strategies and compared Adaptive with the
runtime default and a manual split. Synthetic topologies are limited to
software correctness. A candidate marked `pending_validation` is never a
performance recommendation or a verified execution mode.

## Consequences

- Multi-GPU configuration is explicit and restart-scoped.
- A runtime must have exact, verified multi-GPU evidence before it can load a
  multi-device candidate.
- Unknown communication, memory, topology, or runtime support fails closed.
- Single-GPU and CPU fallback remain available and are not changed by this ADR.
- Real results, including no improvement or a failure, must be preserved when
  the external multi-GPU experiment is run.

## Resumption conditions

Run the frozen Phase 9 paired protocol on a suitable multi-GPU host, retain
raw sanitized data and runtime readback, then evaluate the original roadmap
gate without altering its thresholds.
