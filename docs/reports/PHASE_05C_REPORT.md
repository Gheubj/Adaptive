# Phase 5C — Idle Unloading and Safe Runtime Restart

## Status

**PHASE 5C COMPLETE — BEHAVIORAL ACCEPTANCE PASSED.** This is deterministic software acceptance evidence only. It does not measure real memory savings, hardware performance, or model quality.

## Implemented behavior

- `ManagedRuntimeSession` is the single owner of runtime load, idle unload, reload, restart and rollback.
- `ResourcePolicy` has opt-in idle timeout and unload-cooldown settings. Unload requires a safe request boundary, verifies adapter evidence where available, clears resident accounting, and leaves the session usable for later work.
- Runtime adapters classify a proposed change as live-supported, restart-required, unsupported or unknown. The llama.cpp adapter uses its declared capabilities; unknown/unsupported changes are rejected, while model/context/quality-sensitive settings remain non-autonomous.
- Restart pauses admission, preserves queued requests and deadlines, waits for active generation and cancellation, verifies the replacement runtime, and rebinds monitoring to its verified process identity.
- A failed replacement records diagnostics and attempts one rollback. If rollback also fails, the session enters an explicit failure state, rejects new unsafe work, and fails queued work with an explicit reason.
- Feedback-controller manual disable invalidates pending autonomous lifecycle work without cancelling a running generation.

## Acceptance matrix

| Scenario | Evidence |
|---|---|
| A–B: idle unload and eligible-work reload | `tests/test_phase5c_lifecycle.py::test_idle_timeout_unloads_inactive_runtime_and_reloads_for_eligible_work` |
| C: active or eligible pending work prevents unload; pressure unload keeps the same boundary | `::test_active_generation_and_eligible_pending_work_prevent_idle_unload`, `::test_pressure_requests_safe_boundary_unload_without_waiting_for_idle_timeout` |
| D–E: restart waits and keeps queued deadline-bound work | `::test_restart_waits_for_safe_boundary_and_preserves_pending_request_deadline` |
| F: failed restart rolls back | `::test_failed_restart_rolls_back_to_previous_verified_runtime` |
| G: failed rollback becomes explicit safe failure | `::test_failed_restart_and_failed_rollback_enters_explicit_safe_failure` |
| H: shutdown, cancellation and restart do not conflict | `::test_shutdown_cancellation_and_restart_do_not_overlap_runtime_operations` |
| I: controller disable blocks autonomous lifecycle work | `tests/test_feedback.py::test_coordinator_disable_is_sticky_and_tick_fails_closed`, `tests/test_phase5c_lifecycle.py::test_manual_disable_blocks_stale_autonomous_idle_or_restart_work` |
| J: monitoring follows verified replacement identity | `tests/test_phase5c_lifecycle.py::test_monitor_is_rebound_to_verified_replacement_runtime_identity` |
| K: prior Phase 5A/5B behavior remains | full configured suite |

## Validation

- Focused lifecycle/configuration suite: **21 passed**.
- Full configured suite: **127 passed, 1 skipped; 81% coverage** on Python 3.12.
- Real runtime smoke test: **BLOCKED**. The configured `vendor/llama.cpp/build/bin/llama-server` and configured local GGUF paths are absent. No runtime archive or model weight was downloaded, and no synthetic test is presented as a memory-saving measurement.
- Final lint, format, package, clean-wheel installation, CLI-smoke, secret scan and GitHub Actions results are recorded with the final commit/CI verification for this PR.

## Limitations

- No cgroups, affinity, scheduler, priority, GPU/VRAM or global-system control is implemented.
- Idle unloading is opt-in; its timeout and cooldown are policy values, not hardware-validated optima.
- AutoTune remains research-only and is not used by lifecycle orchestration.
