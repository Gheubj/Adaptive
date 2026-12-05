# Phase 08 Report

## Status

**PHASE 8 EXTERNAL TESTER PACKAGED — HARDWARE VALIDATION PENDING**

### External tester preparation

The PR now contains a frozen external-tester protocol (`phase8-external-placement-paired-v1`) and
a local-only portable-package builder. It records eight randomized CPU/CUDA paired blocks,
confirmation measurements, actual generated-token counts, TTFT, TPOT, throughput, cold-load and
end-to-end timing, effective runtime layer readback, and RAM/VRAM snapshots. It requires explicit
consent and generates a sanitized diagnostic archive on success, rejection, failure, or operator
cancellation.

The owner approved the restricted payload set. On 2026-12-05, the isolated Windows GitHub Actions
workflow built `Adaptive-GPU-Tester-Windows.zip` from the reviewed PR revision, verified each
llama.cpp/CUDA and Qwen artifact against its pinned size and SHA-256, and verified the CPython
embedded distribution's detached official signature. The resulting Actions artifact is
1,929,716,773 bytes. The workflow also extracted it to a directory containing a space and Cyrillic
characters, imported Adaptive from the embedded interpreter, and checked its safe no-NVIDIA-GPU
diagnostic and local result archive.

This package build is not CUDA evidence: the GitHub-hosted Windows runner has no NVIDIA GPU. It
does not establish compatibility, performance, offload, memory savings, or an optimal placement
for RTX 5060 Ti, RTX 1000 Ada, or any other target device.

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

## Distribution evidence

- Final package source SHA: `5f07a5b1d0f834e6755290560dd45547a39db1e6`
- Windows workflow: `47451907659` (success)
- Standard Python 3.11/3.12 CI: `47451907648` (success)
- Artifact: `Adaptive-GPU-Tester-Windows`, retained by GitHub Actions; it contains model and
  runtime payloads and is deliberately excluded from Git history.
- Independent local ZIP SHA-256 was not recorded: the maintainer-side 1.9 GiB artifact download
  encountered a TLS transport timeout. The artifact must be downloaded from the successful
  workflow and its checksum calculated by the distributor before sending it onward.
