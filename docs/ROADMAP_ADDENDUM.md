# Roadmap Addendum — Version 1.0

**Date:** 2026-12-03
**Status:** Accepted owner sequencing decision

## Scope

This addendum records an execution-order exception. It preserves the original `MASTER_ROADMAP.md`
unchanged, including Phase 5 requirements and its experimental acceptance gate.

## Decision

The owner authorizes Phase 6 to proceed after Phase 5 software acceptance while deferring the
hardware experiment to **Phase 5R — Resource Management Experimental Validation**.

Phase 5 status is **SOFTWARE ACCEPTED / EXPERIMENTAL VALIDATION DEFERRED**. This is not a full
experimental GO, not evidence of measured improvement, and not an authorization to make OS controls
the default.

## Preserved gate

Phase 5R must complete the original static/default vs fixed-cgroup vs adaptive-feedback experiment
in a safe delegated environment. It must retain all original criteria, including the Desktop Sentinel
p95 target of at least 20% improvement, decode and end-to-end throughput degradation of no more than
25%, quality checks, uncertainty, restoration/recovery, and safety verification.

## Boundaries

Resource management remains explicit opt-in; unmanaged inference is unchanged; unverified cgroup
controls remain unavailable for production execution; AutoTune remains research-only. No historical
result is changed by this addendum.
