# Phase 5 Resource Manager Specification

## Scope and defaults

Phase 5 is a local, Linux-oriented, safety-first resource-management foundation. Its default is
observation only. `adaptive monitor --once --json` collects bounded local telemetry and never
modifies a process or global system configuration.

`adaptive run --resource-management` is an explicit experimental opt-in. It uses the current
resource snapshot, deterministic pressure FSM, and in-memory reservation accounting before a
local run. The default `adaptive run` behavior is unchanged.

## Signals and provenance

The sampler records CPU percentage, available RAM, swap use, load average, current-process usage,
and Linux PSI from `/proc/pressure/{cpu,memory,io}`. Every metric has a source and availability
status. Missing or malformed PSI is surfaced as unavailable; it is not silently treated as zero.

## Admission and controller

Admission returns `accept`, `defer`, or `reject`. Accepted requests reserve their estimated model
memory atomically and preserve a configurable RAM reserve. Reservations are always released when
the run exits. Unknown pressure is fail-safe and rejects new work.

The controller has `normal`, `elevated`, `high`, `critical`, `recovery`, and `disabled` states.
Thresholds, dwell time, and transition-rate limits live in `ResourcePolicy`. It produces an
explainable event rather than performing an implicit operating-system action.

Manual disable is sticky for that controller instance: later observations cannot reactivate it.
During an explicit managed run, the bounded monitor observes the owned runtime PID while it exists;
the standalone monitor never claims to inspect another Adaptive process.

## Feedback-controller checkpoint

The Phase 5B controller uses CPU/memory PSI and optional I/O PSI plus available-memory reserve as
validated evidence. Ordinary changes require consecutive samples and state-dependent exit thresholds;
critical or stale/missing mandatory telemetry follows a fail-closed path. These defaults are software
policy values, not hardware-validated optimal thresholds. By default the controller only reconciles
in-process session restrictions. An OS control is reachable only through a separate explicit,
owned-process opt-in described below; no ordinary command enables one implicitly.

## Managed session and actions

The opt-in run path uses an internal, process-local `ManagedRuntimeSession`: one worker executes
requests through the existing RuntimeAdapter while a bounded queue tracks explicit request states.
Foreground work is selected before eligible background work (FIFO within each class); a running
generation is never interrupted for priority. Deferred background work remains queued until a
`RESUME_BACKGROUND` action. Pending/deferred requests with elapsed monotonic deadlines become
`timed_out` and release their reservation.

`ActionExecutor` changes only in-process session state. A single typed mapping connects controller
states to actions: normal/disabled restore controller-owned restrictions, elevated defers background,
high/recovery pause admission, and critical rejects new requests. Fresh telemetry updates future
admission; a monitor failure rejects future work rather than appearing healthy. Cancellation retains
its reservation until the worker has stopped, and shutdown refuses to unload below a live worker.
The one-worker runtime cannot provide meaningful concurrency above one, so such a request is skipped
rather than overstated. It performs no operating-system control. Accounting is not coordinated across
separate Adaptive CLI processes.

## Runtime lifecycle: idle unload and managed restart

An owned managed session tracks the last completed activity and runtime residency. If explicitly
configured with a positive idle timeout, it may unload only at a safe boundary: no active generation,
no cancellation operation, and no eligible queued request. A pressure-triggered maintenance call may
use the same safe boundary without waiting for the normal timeout. The session verifies unload through
adapter metadata when that capability exists, clears its in-process resident-memory accounting, and
applies a cooldown to avoid unload/reload oscillation. Eligible later work lazily reloads the preserved
model identity and configuration; load or unload failures remain visible in bounded diagnostics.

Configuration changes are adapter-classified as `live_supported`, `restart_required`, `unsupported`,
or `unknown`. Unknown and unsupported changes are rejected. Model identity, context, and other
quality-sensitive changes require explicit authorization and are never autonomous. A restart-required
change validates the candidate, pauses new execution, waits for running/cancelling work, preserves
queued request deadlines, replaces the owned runtime, verifies health and effective configuration, then
resumes eligible work. The same session is the sole lifecycle owner and rebinds process monitoring only
after replacement verification.

One failed replacement produces diagnostic evidence and one rollback attempt to the last verified
configuration. If rollback fails, the session enters an explicit failed state, rejects unsafe new work,
and resolves queued requests with an explicit failure rather than replaying them. Manual controller
disable invalidates pending autonomous lifecycle work but does not interrupt a live generation. These
are deterministic software controls, not claims of measured memory savings or real-device performance.

## Ownership and controls

Adaptive records PID, creation time, and process group only for a `Popen` child it started. Before
signalling that child, it revalidates PID plus creation time to prevent PID-reuse mistakes. It does
not discover, reprioritize, stop, or otherwise manage unrelated processes.

The monitor detects cgroup v2, nice/ionice, and affinity availability without changing anything.
Detection is not permission to control. The opt-in Linux control backend is limited to a process
Adaptive launched and revalidated by PID plus creation time immediately before mutation and readback.
CPU affinity can only restrict within the owned child's original allowed CPU set, verifies the live
runtime worker threads, and restores their captured affinity. The CLI exposes this experimental path
only with both `--resource-management` and `--managed-affinity-cpus CPU [CPU ...]`; the feedback
executor applies it only in HIGH or CRITICAL and restores it in NORMAL or DISABLED. Cgroup changes
require an explicitly supplied dedicated writable delegated cgroup-v2 child scope, exactly one
member (the owned PID), no populated descendants, supported control files, effective readback, and
verified restoration. Original cgroup values are retained across repeated updates; a failed write or
readback triggers a readback-verified rollback and a blocked restoration remains unresolved. Only
`cpu.weight`, `cpu.max`, `memory.high`, and `io.weight` are supported when verified. Fixture tests
are software evidence, not kernel delegation evidence. Nice/ionice remain blocked pending a reversible
verified implementation. No unrelated-process, scheduler, driver, or global-system setting is changed.

## Boundaries and limitations

- No GPU/VRAM, thermal, battery, or network telemetry is claimed as supported control input.
- The model memory estimate is conservative and not a runtime-reported allocation.
- Foreground priority can starve background work under sustained foreground load; callers should use
  bounded deadlines for background work.
- The controller is not a trained model and does not promise lower latency or higher throughput.
- This code has unit tests and local telemetry validation, not a completed real-hardware A/B/C
  resource-control experiment. It must not be presented as an experimentally validated optimizer.
