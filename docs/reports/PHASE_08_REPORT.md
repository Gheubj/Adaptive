# Phase 08 Report

## Status

**PHASE 8 SOFTWARE READY — HARDWARE VALIDATION PENDING**

The package implements CPU/GPU/shared-memory planning, bounded GGUF metadata inspection, CUDA-gated layer-offload controls, pre-load rejection, and a reproducible hardware protocol. No real hybrid GPU benchmark ran on this host. No acceleration, CUDA compatibility, memory-saving, or optimal-placement claim is made.

## Software evidence

- Shared/unified memory is charged once to live system RAM, never added as VRAM.
- Unknown layer/KV metadata blocks unsafe partial offload.
- CUDA candidates require a verified backend, not executable discovery or hashing alone.
- CPU fallback is returned only when reserve-aware RAM fits.
- GPU activation needs a restart boundary and declares placement readback unavailable unless the runtime supplies it.

The original roadmap gate remains pending: a real hybrid benchmark must run a model larger than dedicated VRAM acceptably or demonstrate a measured speed/memory advantage. The protocol and commands are in `docs/PLACEMENT_SPEC.md`. Synthetic tests are software evidence only.

Phase 5R remains deferred; Resource Manager is opt-in; AutoTune remains research-only.
