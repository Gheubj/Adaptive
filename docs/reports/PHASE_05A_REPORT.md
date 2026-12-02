# Phase 5A — Final Hardening Report

## Status

**PHASE 5A COMPLETE — BEHAVIORAL ACCEPTANCE PASSED.** This is a software-only
acceptance result. Phase 5 remains `IN PROGRESS`.

## Independent-review findings

| Finding | Status | Source and regression evidence |
|---|---|---|
| Incompatible controller action strings | FIXED | `resources/actions.py` owns `CONTROLLER_ACTIONS`; `controller.py` emits only compatible action values; `test_controller_events_are_executable_for_each_state` covers normal, elevated, high, critical, recovery, and disabled. |
| Session policy did not update admission | FIXED | `AdmissionController.update_policy()` and `ManagedRuntimeSession.apply_action()` update the same effective policy under locks. |
| Active work counted as zero | FIXED | `session.py:submit()` passes actual active and pending counts. The one-worker scheduler uses queue capacity as its executable concurrency boundary. |
| Cancellation could be overwritten | FIXED | `CANCELLING`, immutable terminal states, delayed reservation release, and `test_cancel_active_preserves_terminal_state_and_reservation`. |
| Shutdown could unload below a live worker | FIXED | `shutdown()` joins before unload, records an error and raises on timeout; repeated successful shutdown is idempotent. |
| Queue capacity and priority incomplete | FIXED | Queue capacity is atomic; foreground is selected before background while preserving FIFO within a class. `test_queue_capacity_and_foreground_priority` covers a held active worker and full queue. |
| Queued/deferred deadlines leaked | FIXED | `TIMED_OUT` terminal state and reservation cleanup are checked by `test_expired_deferred_request_releases_reservation`. |
| Initial memory observation was reused | FIXED | `update_telemetry()` receives fresh monitor observations; telemetry failure rejects future work conservatively. |
| Stateful process CPU sampling | FIXED | `ResourceMonitor` retains its `psutil.Process` across samples. |
| Registration-cleanup retry was incomplete | FIXED | `llamacpp/adapter.py` retries only the exact retained direct child; the regression uses `subprocess.TimeoutExpired`. |

## Executed evidence

The targeted Phase 5A suite passed after the fixes: **23 passed** (`test_resource_session.py`,
`test_resources.py`, and `test_runtime.py`). It includes a real software control chain of
controller event → typed action → executor → managed session → deterministic RuntimeAdapter.
No model weights, cgroups, or external inference were used.

## Important limits

- The runtime has one generation worker. `SET_ADMISSION_LIMIT` above one is therefore reported
  as skipped rather than falsely claiming increased executable concurrency.
- Llama.cpp cancellation stops its backend. The session never claims a request can continue after
  that cancellation; a future restart/recovery policy belongs to Phase 5B+.
- Memory estimates remain low-confidence planning values, not exact allocations or OOM guarantees.
- A monitor error fails closed for future admissions. It does not perform OS-level control.

## Remaining Phase 5 work

Phase 5B–5E still need the full hysteresis/recovery design, backend restart orchestration, idle
unload policy, affinity/cgroup work where delegation exists, and real hardware A/B/C validation.
Those items are not implemented or claimed here.
