# Phase 5 — Adaptive Resource Management Report

## Status

**IN PROGRESS; Phase 5E mandatory experimental gate is BLOCKED; performance validation is not
claimed.**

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
Consequently, there is no GO claim for performance or desktop-impact improvement.

The follow-up review and corrective-action matrix is in
[PHASE_05_COMPLETION_REVIEW.md](PHASE_05_COMPLETION_REVIEW.md).

## Remaining work before a resource-control claim

1. Obtain a delegated, owner-approved cgroup-v2 child scope and verify cleanup/rollback.
2. Pre-register a real-hardware A/B/C protocol with idle baseline and rollback criteria.
3. Measure throughput, latency, RAM/swap/PSI, thermal and desktop impact under bounded load.
4. Keep any resulting OS controls opt-in, owned-process-only, and reversible.
