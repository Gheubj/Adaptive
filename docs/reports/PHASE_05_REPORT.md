# Phase 5 — Adaptive Resource Management Report

## Status

**PHASE 5 — SOFTWARE ACCEPTED / EXPERIMENTAL VALIDATION DEFERRED.** The owner explicitly authorized
proceeding to Phase 6 before the original experimental gate is complete. This is not a Phase 5
performance GO and no measured improvement is claimed.

This phase adds safe local resource observation, deterministic admission, ownership protection,
and an opt-in run preflight. It does not claim that automatic OS-level control improves inference.

## Implemented

- Bounded `psutil` and Linux PSI observation with explicit metric provenance.
- `adaptive monitor --once --json --interval 1` in monitoring-only mode.
- Atomic memory reservations and ACCEPT/DEFER/REJECT decisions.
- Deterministic FSM with fail-safe unknown-pressure behaviour, dwell time, and rate limiting.
- PID plus creation-time validation for Adaptive-owned llama.cpp child processes.
- Reversible, ownership-scoped affinity control with process and worker-thread readback/restore,
  reachable only through the explicit managed affinity CLI opt-in.
- Conservative cgroup-v2 fixture implementation: an explicit delegated child must contain exactly
  the owned process, no populated descendants, and preserve original values across repeated updates.
- Explicit `adaptive run --resource-management` admission preflight; default runs are unaffected.

## Validation

Deterministic Phase 5A–5E acceptance tests cover PSI parsing and absence, admission release and
duplicate protection, FSM unknown-pressure behavior, monitor snapshots, lifecycle/restart safety,
ownership rejection, cgroup rollback, and JSON/managed CLI behavior. Phase 5E also performed a
bounded local runtime lifecycle smoke with an existing Qwen2.5-0.5B Q4_K_M file: load → 2-token
generation (`ok`) → unload → reload → 2-token generation (`ok`) → verified process cleanup. This
is functionality evidence, not a throughput or quality benchmark.

## A/B/C evidence status

| Arm | Result |
|---|---|
| A: default/static | BLOCKED: the frozen comparison is not run without all mandatory arms |
| B: fixed cgroup policy | BLOCKED: no verified delegated writable cgroup child scope |
| C: feedback control | BLOCKED: mandatory cgroup comparator B is unavailable; no performance claim is made from affinity-only evidence |

No Phase 5E benchmark, stress test, model download, or paid/external inference was performed.
Consequently, there is no GO claim for performance or desktop-impact improvement. The remaining
experimental work is preserved as **Phase 5R — Resource Management Experimental Validation**.

The follow-up review and corrective-action matrix is in
[PHASE_05_COMPLETION_REVIEW.md](PHASE_05_COMPLETION_REVIEW.md).

## Remaining work before a resource-control claim

1. Obtain a delegated, owner-approved cgroup-v2 child scope and verify cleanup/rollback.
2. Pre-register a real-hardware A/B/C protocol with idle baseline and rollback criteria.
3. Measure throughput, latency, RAM/swap/PSI, thermal and desktop impact under bounded load.
4. Keep any resulting OS controls opt-in, owned-process-only, and reversible.

## Closure decision and deferred gate

Phase 5A–5D software acceptance, Phase 5E hardening, and the real local lifecycle smoke are
accepted. The recorded baseline is **146 passed, 1 skipped, 81% coverage**. Negative results and
environment limitations remain part of the evidence: the host has no dedicated delegated cgroup-v2
scope, insufficient safe memory/swap headroom for the competing-workload experiment, and no runnable
production A/B/C cgroup harness. The original roadmap gate is preserved, not relaxed.

Before any validated Resource Manager performance claim or production-default OS control, Phase 5R
must provide a delegated environment, a real control/readback/restoration harness, frozen randomized
A/B/C measurements, uncertainty, a Desktop Sentinel p95 improvement of at least 20%, and no more
than 25% decode or end-to-end throughput degradation. See
[ADR-0019](../decisions/ADR-0019-phase5-experimental-validation-deferral.md) and
[Roadmap Addendum](../ROADMAP_ADDENDUM.md).
