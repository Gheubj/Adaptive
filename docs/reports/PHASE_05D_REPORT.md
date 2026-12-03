# Phase 5D — Reversible Linux Resource Controls

## Status

**PHASE 5D COMPLETE — SOFTWARE ACCEPTANCE PASSED.** Phase 5 remains **IN PROGRESS** pending its separate experimental hardware gate.

## Evidence

- Typed controls distinguish detection, support, verification, blocking, apply, restore, failure, and skip.
- CPU affinity is owned-process-only, subset-bounded, read-back verified, and reversible. A fresh short-lived Adaptive-owned child was restricted, restored, and terminated; no user or system process was touched.
- Cgroup fixture tests cover explicit delegated scope validation, membership, controls, write/readback, restore, and partial-failure rollback.
- ActionExecutor restores controller-owned OS restrictions on NORMAL/manual DISABLED; replacement runtime binding invalidates the prior identity.
- Nice/ionice are truthfully blocked because reversible verified control is not implemented.

## Limits

- Real cgroup validation is **BLOCKED**: no owner-provided dedicated writable delegated cgroup-v2 scope exists. No real cgroup was changed.
- Real model-runtime smoke remains blocked by absent configured llama.cpp and GGUF artifacts; no download occurred.
- OS controls are explicit opt-in. Unmanaged inference remains unchanged. No hardware-performance, quality, desktop-latency, or memory-saving claim is made.
