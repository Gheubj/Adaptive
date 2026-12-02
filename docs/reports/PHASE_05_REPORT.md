# Phase 5 — Adaptive Resource Management Report

## Status

**IN PROGRESS; mandatory gate not passed; performance validation not claimed.**

This phase adds safe local resource observation, deterministic admission, ownership protection,
and an opt-in run preflight. It does not claim that automatic OS-level control improves inference.

## Implemented

- Bounded `psutil` and Linux PSI observation with explicit metric provenance.
- `adaptive monitor --once --json --interval 1` in monitoring-only mode.
- Atomic memory reservations and ACCEPT/DEFER/REJECT decisions.
- Deterministic FSM with fail-safe unknown-pressure behaviour, dwell time, and rate limiting.
- PID plus creation-time validation for Adaptive-owned llama.cpp child processes.
- Read-only cgroup v2 / priority / affinity capability detection.
- Explicit `adaptive run --resource-management` admission preflight; default runs are unaffected.

## Validation

Unit tests cover PSI parsing and absence, admission release and duplicate protection, FSM unknown
pressure behavior, monitor snapshots, ownership rejection for unknown identities, and JSON CLI
output. Ruff lint is run for the affected code.

## A/B/C evidence status

| Arm | Result |
|---|---|
| A: default | Not run in this implementation gate |
| B: fixed cgroup policy | Blocked: no verified delegated writable cgroup child scope |
| C: feedback control | Not run: no safe OS control backend is enabled |

No benchmark, stress test, model download, or paid/external inference was performed. Consequently,
there is no GO claim for performance or desktop-impact improvement.

The follow-up review and corrective-action matrix is in
[PHASE_05_COMPLETION_REVIEW.md](PHASE_05_COMPLETION_REVIEW.md).

## Remaining work before a resource-control claim

1. Obtain a delegated, owner-approved cgroup-v2 child scope and verify cleanup/rollback.
2. Pre-register a real-hardware A/B/C protocol with idle baseline and rollback criteria.
3. Measure throughput, latency, RAM/swap/PSI, thermal and desktop impact under bounded load.
4. Keep any resulting OS controls opt-in, owned-process-only, and reversible.
