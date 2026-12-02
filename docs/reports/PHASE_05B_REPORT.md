# Phase 5B — Feedback Controller

## Status

**PHASE 5B COMPLETE — BEHAVIORAL ACCEPTANCE PASSED.** This conclusion is limited to deterministic,
in-process software behavior. It is not real-hardware resource-control evidence, does not validate
the configured thresholds on consumer devices, and does not claim cgroup, scheduler, or OS-level
resource control.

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

## Acceptance matrix

- `tests/test_resources.py::test_controller_requires_sustained_pressure_and_hysteresis` covers a
  transient spike, sustained HIGH evidence, and an exit-band oscillation.
- `tests/test_resources.py::test_critical_bypasses_dwell_and_stale_telemetry_is_fail_closed` covers
  immediate critical escalation and stale telemetry.
- `tests/test_resource_session.py::test_reconciliation_removes_critical_restrictions_on_elevated`
  verifies path-independent effective session policy.
- `tests/test_feedback.py::test_production_feedback_chain_defers_then_recovers_background_work`
  runs the production `FeedbackCoordinator`, `ResourceController`, `ActionExecutor`, and
  `ManagedRuntimeSession` with an instrumented adapter through `NORMAL → transient spike → ELEVATED
  → HIGH → CRITICAL → RECOVERY → NORMAL`. It verifies foreground continuity, background deferral and
  resumption, admission restrictions, reservation release, and clean shutdown.
- `tests/test_phase5b_failure_concurrency.py::test_escalation_failure_fails_closed_and_retries_are_rate_limited`,
  `::test_recovery_restoration_failure_preserves_restrictions_until_a_retry_succeeds`, and
  `::test_manual_disable_restoration_failure_is_truthful_and_retryable` cover escalation,
  recovery, and manual-disable action failures. A failed escalation applies a conservative
  in-process restriction set; automatic failed retries obey cooldown; effective state remains
  truthful until restoration succeeds.
- `tests/test_phase5b_failure_concurrency.py::test_disable_racing_observation_and_action_leaves_no_stale_autonomous_state`,
  `::test_disable_racing_recovery_cannot_reapply_restrictions_after_disable`,
  `::test_late_cancellation_failure_cannot_overwrite_terminal_state_or_next_request`, and
  `::test_shutdown_never_unloads_runtime_while_generation_remains_active` use deterministic
  barriers/events for disable/action/recovery races, late cancellation, and active-generation
  cleanup safety.
- `tests/test_cli.py` contains the managed startup matrix: NORMAL and ELEVATED execution, HIGH
  terminal rejection, CRITICAL and unknown-telemetry preflight rejection, insufficient-memory
  rejection before runtime startup, refusal of a managed-to-unmanaged fallback, and unchanged
  ordinary unmanaged CLI execution.

## Validation results

- Full suite: **116 passed, 1 skipped** (117 collected). This is the actual collection total
  reported by the repository's configured `testpaths = ["tests"]`; the earlier 150-pass figure was
  an incorrect report count, not a removed or skipped test.
- Focused Phase 5B failure/concurrency suite: **7 passed**.
- Ruff lint and formatting checks: **passed**.
- Clean-environment CI command `pytest --cov=adaptive_local --cov-report=term`:
  **116 passed, 1 skipped; 81% total coverage** (Python 3.12).
- Packaging command `python -m build`: **passed**, producing
  `adaptive_local-0.3.0a1-py3-none-any.whl` and `adaptive_local-0.3.0a1.tar.gz`.
- Clean-install command `python -m pip install dist/adaptive_local-0.3.0a1-py3-none-any.whl` in a
  new virtual environment: **passed**. `adaptive --version` printed `adaptive 0.3.0a1`; the safe
  `adaptive monitor --once --json` CLI smoke command also passed.
- Secret-pattern scan and final diff checks: **passed**.
- CI import repair: `TestRuntime` now lives in the dedicated `tests/helpers.py` module and pytest
  receives `pythonpath = ["tests"]`. This fixes collection in clean CI environments while retaining
  the pre-existing legacy test-helper import style.
- GitHub Actions for the repaired commit `f7ed03757bcc65e0785ddc5eed1770b89838b998`:
  [run 46953488850](https://github.com/Gheubj/Adaptive/actions/runs/46953488850) and
  [run 46953473929](https://github.com/Gheubj/Adaptive/actions/runs/46953473929) both **passed**
  their Python 3.11 and Python 3.12 jobs.

## Scientific and operational limitations

- This phase deliberately performs only process-owned, in-memory controls. It does not change OS
  scheduling, cgroups, process priority, or hardware limits.
- The policy thresholds are conservative configuration defaults, not learned values or validated
  performance recommendations.
- Acceptance tests use a deterministic adapter; a separate real-hardware experiment would be
  required before making hardware-performance claims.
