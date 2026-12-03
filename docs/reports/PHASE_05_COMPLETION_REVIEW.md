# Phase 5 Completion Review

## Status

**IN PROGRESS — merge not approved; Phase 6 not started.**

## Review findings and evidence

| Finding | Status | Evidence |
|---|---|---|
| Controller was only preflight | PARTIALLY FIXED | Opt-in runs now start a bounded `ResourceMonitor` after owned runtime startup and stop it before runtime cleanup. The controller receives periodic owned-runtime snapshots during generation. |
| Action labels had no executor | PARTIALLY FIXED | Admission actions are executed as actual ACCEPT/DEFER/REJECT decisions. OS control actions remain intentionally unavailable until ownership, permissions, reversibility, and scope are verified. |
| File size used as memory estimate | PARTIALLY FIXED | Existing runtime `estimate_memory` remains the authoritative next integration point; current admission is still conservative and documented as incomplete. |
| Registration failure after Popen | FIXED | Registration failure terminates only the direct just-created child handle, then fails closed. Regression test covers it. |
| FSM recovery/hysteresis incomplete | PARTIALLY FIXED | Thread-safe immediate manual disable is implemented; separate exit thresholds and full recovery stabilization remain pending. |
| Monitor CLI semantics | FIXED | `--once` emits exactly one sample; otherwise it emits periodic samples at `--interval` until Ctrl-C. Standalone monitor explicitly does not claim visibility into another run. |
| Capability detection incomplete | PARTIALLY FIXED | Detection remains read-only. Actual cgroup/priority/affinity execution is blocked pending verified permission and reversible scope. |
| Persistent manual disable | FIXED | `disable()` is sticky; later observations cannot reactivate the controller. |
| Stateful monitor errors | FIXED | Collector failures are preserved in `ResourceMonitor.error` and stop the bounded thread. |

## Gap checklist

| Roadmap area | Status |
|---|---|
| 5.1 telemetry | PARTIALLY FIXED: RAM/swap/CPU/PSI and owned-runtime RSS/CPU; no invented GPU data. |
| 5.2 own-process controls | PARTIALLY FIXED: identity boundary and direct-child failure cleanup. |
| 5.3 feedback FSM | PARTIALLY FIXED: periodic callback during inference, bounded history, manual disable. |
| 5.4 live/restart boundary | BLOCKED: no verified reversible OS backend. |
| 5.5 A/B/C experiment | BLOCKED: no owner-delegated writable cgroup-v2 child scope; no hardware performance claim. |

## Exact cgroup blocker

Adaptive needs an owner-provided, delegated, writable cgroup-v2 child directory for this process,
with `cgroup.procs` writable and enabled controllers visible. It will not use sudo, modify the root
cgroup or user session, or move any non-Adaptive PID. Until that scope exists, cgroup tests remain
fixture/interface work only.

## Experimental criteria

The pre-registered acceptance criteria remain: at least 20% desktop p95 improvement, no more than
25% decode degradation, zero unauthorised process actions, zero silently lost requests, and no
orphan runtime process. No result is recorded because no real A/B/C run has been performed.
