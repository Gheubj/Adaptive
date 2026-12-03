# Phase 5E — Experimental Resource-Control Gate

## Status

**PHASE 5E COMPLETE — EXPERIMENTAL GATE BLOCKED.** Phase 5 remains **IN PROGRESS**. This report
does not claim an A/B/C performance result or a Phase 5 GO decision.

## Control-integration corrections

| Requirement | Status | Evidence |
|---|---|---|
| Opt-in production feedback path | PASS | `adaptive run --resource-management --managed-affinity-cpus CPU [CPU ...]` configures a backend only for the verified `llama-server` child; HIGH/CRITICAL apply and NORMAL/DISABLED restore it. Default runs remain unmanaged. |
| Worker affinity verification and restoration | PASS | `LinuxResourceControlBackend` captures and readbacks real worker-thread affinity for the psutil-backed adapter; Phase 5D short-lived owned-child test remains regression coverage. |
| Exclusive delegated cgroup ownership | PASS (software) | Foreign process members and populated descendant cgroups are rejected before any write. |
| Partial write/readback rollback | PASS (software) | Focused fixture tests cover write failure and post-write readback failure, with verified rollback attempts. |
| Original cgroup values across updates | PASS (software) | The first pre-control values are retained and restored after repeated changes. |
| Blocked restoration remains unresolved | PASS | `ManagedRuntimeSession` and `ActionExecutor` surface both `failed` and `blocked` restoration as failure. |

Focused Phase 5E regressions: **28 passed** (`test_cli.py`, `test_linux_controls.py`, and
`test_phase5d_controls.py`) with Ruff check and format check passing. Full local regression:
**146 passed, 1 skipped, 81% coverage** on Python 3.12.

## Environment preflight (read-only)

| Check | Result |
|---|---|
| Runtime | Existing `/home/gheubj/Documents/ChatGPT/AdaptiveAI/vendor/llama.cpp/build/bin/llama-server`, llama.cpp `1.0.0-dev`, commit `a300a9c`, Linux x86_64. |
| Selected model | Existing `Qwen2.5-0.5B-Instruct-Q4_K_M.gguf`; SHA-256 `6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653`. |
| Additional model found | Existing SmolLM2-1.7B Q4_K_M; SHA-256 `77665ea4815999596525c636fbeb56ba8b080b46ae85efef4f0d986a139834d7`. It was not loaded. |
| Available memory | Approximately 2.4 GiB available at preflight; swap was effectively full. The smoke used only the smaller existing model and no competing workload. |
| CPU affinity | Current process allowance `0-11`; kernel affinity API available. |
| PSI | CPU and memory PSI files readable. |
| Cgroup v2 | Controllers detected, but the current scope had no writable cgroup root or owner-provided dedicated delegated child scope. |
| Supported controls | Affinity is eligible only for a verified owned child. Nice/ionice stay blocked. Cgroup controls are unavailable for real use without delegation. |

No model, runtime archive, cache, package, or external data was downloaded.

## Real lifecycle smoke

The existing runtime and selected model completed exactly this bounded sequence:

1. load;
2. `Reply with exactly: ok`, maximum 2 tokens → `ok` (0.342 s);
3. unload and verify no runtime process reference;
4. reload;
5. identical 2-token request → `ok` (0.332 s);
6. unload and verify cleanup.

The check found no remaining `llama-server` process. This smoke validates only load/generate/unload/
reload cleanup, not quality, memory savings, latency targets, or throughput.

## Frozen measurement protocol (not executed)

The same checked model, SHA, runtime build, context length 512, two runtime threads, deterministic
prompts, generation settings, resource budget, and bounded competing workload must be used for every
randomized independent block:

| Arm | Configuration | Status |
|---|---|---|
| A | Default/static execution, no Adaptive OS control | BLOCKED pending a complete three-arm run |
| B | Fixed `cpu.weight`, `cpu.max`, `memory.high`, and/or `io.weight` in a dedicated exclusive delegated child cgroup | **BLOCKED**: no delegated scope supplied |
| C | Feedback controller with the same resource budget; explicit owned-process controls only | BLOCKED because the mandatory B comparator is unavailable |

For each block, record Desktop Sentinel p50/p95 (labelled separately from GUI latency), CPU/memory
PSI, TTFT, TPOT, decode throughput, end-to-end latency, requests queued/completed/failed, memory,
controller action/restoration evidence, quality checks, and controller overhead. The predeclared
acceptance target is Desktop Sentinel p95 improvement of at least 20% versus A, decode degradation
no greater than 25%, a recorded end-to-end throughput limit, no unacceptable quality change, zero
unauthorized process changes, zero silent request losses, zero orphan runtimes, and verified recovery
plus manual disable. Uncertainty must be reported across independent randomized blocks.

## Mandatory roadmap gate

| Roadmap criterion | Status |
|---|---|
| Resource signals and supported mechanisms (5.1) | PASS for implemented telemetry and guarded capability detection; no claim for unavailable controls. |
| Manage only Adaptive-owned processes; admission/unload (5.2) | PASS in software and bounded runtime smoke. |
| FSM/hysteresis/cooldown/explanations (5.3) | PASS in deterministic acceptance tests. |
| Safe restart and explicit terminal request outcomes (5.4) | PASS in deterministic acceptance tests. |
| Compare default, fixed cgroup, and feedback under reproducible competing load (5.5) | **BLOCKED**: no dedicated writable delegated cgroup. |
| Demonstrated desktop latency/pressure reduction, bounded AI degradation, no other-app failures, recovery/manual disable | **BLOCKED**: mandatory experiment cannot run safely. |

## Required owner setup before rerun

1. Provide a dedicated writable cgroup-v2 child scope delegated to this user, containing only the
   Adaptive-owned runtime child and no populated descendants.
2. Keep enough free RAM and swap headroom for the chosen model plus the declared competing workload.
3. Confirm the exact model/runtime paths and hashes above, or supply replacement paths and hashes.
4. Authorize the frozen bounded A/B/C experiment after the cgroup preflight succeeds.

No resource-safety failure occurred, no unrelated process was changed, and no Phase 6 work began.
