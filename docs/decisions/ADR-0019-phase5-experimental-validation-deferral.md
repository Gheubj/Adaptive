# ADR-0019: Phase 5 Experimental Validation Deferral

**Status:** Accepted

## Decision

The owner explicitly authorizes proceeding to Phase 6 while accepting Phase 5 software work and
deferring its experimental hardware validation. The recorded status is:

> **PHASE 5 — SOFTWARE ACCEPTED / EXPERIMENTAL VALIDATION DEFERRED**

This changes execution order only. It does not edit or supersede `MASTER_ROADMAP.md`, lower the
original Phase 5 acceptance criteria, or authorize a performance claim.

## Preserved evidence and requirements

- Phase 5A–5D behavioural/software acceptance remains complete.
- Phase 5E control hardening and the real llama.cpp lifecycle smoke remain evidence of functional
  safety, not resource-manager performance.
- The accepted baseline is 146 passed, 1 skipped, and 81% coverage.
- All negative results and environmental limitations remain visible.
- The original roadmap requirement for a reproducible comparison of default/static, fixed cgroup,
  and adaptive feedback control remains mandatory.

## Reason for deferral

The host lacks all prerequisites for a safe complete experiment:

1. no dedicated, exclusive writable delegated cgroup-v2 child scope with required controllers;
2. insufficient safe RAM and swap headroom for bounded competing work;
3. no runnable production A/B/C benchmark harness that creates/uses the delegated child, verifies
   effective kernel state, and verifies restoration.

No hardware comparison was fabricated or substituted with affinity-only evidence.

## Boundaries

- Resource management remains explicit opt-in.
- Unmanaged inference remains unchanged.
- Unverified cgroup controls remain unavailable for production execution.
- AutoTune remains research-only.
- No desktop-latency, throughput, memory-saving, or validated OS-control claim follows from this
  decision.

## Resumption conditions

The deferred **Phase 5R — Resource Management Experimental Validation** milestone must provide:

1. a dedicated delegated cgroup-v2 environment with exclusive owned-process membership;
2. real kernel control application, readback, and restoration evidence;
3. a frozen randomized independent-block A/B/C protocol with identical artifacts and budgets;
4. quality, recovery, restoration, safety, and no-loss evidence;
5. Desktop Sentinel p95 improvement of at least 20% versus baseline, and decode plus end-to-end
   throughput degradation no greater than 25%, with uncertainty reported.

Only then may Adaptive claim validated Resource Manager performance or consider OS controls for
production defaults.
