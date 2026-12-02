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
policy values, not hardware-validated optimal thresholds. The controller only reconciles in-process
session restrictions and never changes OS scheduling or cgroups.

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

## Ownership and controls

Adaptive records PID, creation time, and process group only for a `Popen` child it started. Before
signalling that child, it revalidates PID plus creation time to prevent PID-reuse mistakes. It does
not discover, reprioritize, stop, or otherwise manage unrelated processes.

The monitor detects cgroup v2, nice/ionice, and affinity availability without changing anything.
Detection is not permission to control: cgroup delegation, writable child scope, and restoration
would need separate verified evidence. No cgroup, priority, ionice, affinity, scheduler, driver,
or global-system setting is changed in this release.

## Boundaries and limitations

- No GPU/VRAM, thermal, battery, or network telemetry is claimed as supported control input.
- The model memory estimate is conservative and not a runtime-reported allocation.
- Foreground priority can starve background work under sustained foreground load; callers should use
  bounded deadlines for background work.
- The controller is not a trained model and does not promise lower latency or higher throughput.
- This code has unit tests and local telemetry validation, not a completed real-hardware A/B/C
  resource-control experiment. It must not be presented as an experimentally validated optimizer.
