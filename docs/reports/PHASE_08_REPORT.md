# Phase 08 Report

## Status

**PHASE 8 SOFTWARE READY — HARDWARE VALIDATION PENDING**

### External tester preparation

The PR now contains a frozen external-tester protocol (`phase8-external-placement-paired-v1`) and
a local-only portable-package builder. It records eight randomized CPU/CUDA paired blocks,
confirmation measurements, actual generated-token counts, TTFT, TPOT, throughput, cold-load and
end-to-end timing, effective runtime layer readback, and RAM/VRAM snapshots. It requires explicit
consent and generates a sanitized diagnostic archive on success, rejection, failure, or operator
cancellation.

No external CUDA binary, portable Python distribution, or new model weight has been downloaded or
packaged. The manifest is deliberately pending owner approval for those artifacts. Therefore this
is preparation for external validation, not real CUDA evidence and not Phase 8 GO.

The package implements CPU/GPU/shared-memory planning, bounded GGUF metadata inspection, CUDA-gated layer-offload controls, pre-load rejection, and a reproducible hardware protocol. No real hybrid GPU benchmark ran on this host. No acceleration, CUDA compatibility, memory-saving, or optimal-placement claim is made.

## Software evidence

- Shared/unified memory is charged once to live system RAM, never added as VRAM.
- Unknown layer/KV metadata blocks unsafe partial offload.
- CUDA candidates require a verified backend, not executable discovery or hashing alone.
- CPU fallback is returned only when reserve-aware RAM fits.
- GPU activation needs a restart boundary and declares placement readback unavailable unless the runtime supplies it.

The original roadmap gate remains pending: a real hybrid benchmark must run a model larger than dedicated VRAM acceptably or demonstrate a measured speed/memory advantage. The protocol and commands are in `docs/PLACEMENT_SPEC.md`. Synthetic tests are software evidence only.

The executable tester is `scripts/run_phase8_placement_validation.py`. Its preflight is read-only;
bounded CPU/CUDA inference requires explicit `--execute`, an existing reviewed GGUF, and a reviewed
CUDA llama-server. It records runtime/model hashes and runtime offload diagnostics, but discovery,
`nvidia-smi`, a driver string, or a supplied flag cannot independently verify CUDA. External testers
must use a wheel built from this PR rather than published 0.5.0a1.

Phase 5R remains deferred; Resource Manager is opt-in; AutoTune remains research-only.
