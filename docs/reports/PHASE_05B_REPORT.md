# Phase 5B — Feedback Controller

## Status

**IN PROGRESS.** The controller foundation and deterministic traces are implemented; Phase 5 remains
`IN PROGRESS`. This report must not be read as real-hardware resource-control evidence.

## Implemented software controls

- `ResourcePolicy` v2 validates ordered CPU, memory and I/O PSI severity thresholds, bounded
  consecutive-sample requirements, cooldown-related durations, telemetry age, and hysteresis exit
  ratios. Defaults are conservative starting values, not empirically optimal thresholds.
- `ResourceController` classifies CPU contention, memory pressure, I/O contention, combined pressure,
  or unknown telemetry and includes threshold evidence in its bounded event history.
- Ordinary transitions require sustained observations. Critical telemetry evidence bypasses ordinary
  dwell/rate limiting for safe in-process restrictions only. Recovery is explicit and monotonic-time
  stabilized.
- `ActionExecutor.reconcile_controller_state()` applies the complete desired session restriction set
  for each controller state, preventing stale CRITICAL restrictions from surviving a later ELEVATED
  state.
- Managed sessions reject untracked admission deferrals, suspend queued scheduling during unavailable
  telemetry, and preserve active work.
- `resources/feedback.py` provides the single in-process coordination boundary used by the managed
  CLI path. It serializes observations, cooldown-aware reconciliation, telemetry-silence ticks and
  manual disable. Disable restores only controller-owned restrictions; telemetry fail-closed state
  remains active until valid telemetry is observed.

## Deterministic evidence

- `tests/test_resources.py::test_controller_requires_sustained_pressure_and_hysteresis` covers a
  transient spike, sustained HIGH evidence, and an exit-band oscillation.
- `tests/test_resources.py::test_critical_bypasses_dwell_and_stale_telemetry_is_fail_closed` covers
  immediate critical escalation and stale telemetry.
- `tests/test_resource_session.py::test_reconciliation_removes_critical_restrictions_on_elevated`
  verifies path-independent effective session policy.
- `tests/test_feedback.py` uses the production coordinator with a deterministic clock to verify
  initial reconciliation, critical cooldown bypass, sticky disable, telemetry silence, duplicate
  timestamps and future telemetry behavior.

## Remaining Phase 5B work before completion

CLI-level synthetic startup/recovery traces, action-cooldown diagnostics, manual-disable race traces,
and the complete end-to-end feedback scenario still require implementation and evidence. No Phase 5B
completion claim is made by this checkpoint.
