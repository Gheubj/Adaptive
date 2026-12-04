# Placement Planner Specification

Phase 8 adds conservative planning, not a new inference runtime or an acceleration claim.

## Accounting and safety

`adaptive placement plan MODEL --context-length 2048 --json` reads bounded scalar GGUF metadata when present. It separately records weights, per-layer estimate, KV cache, compute buffers and runtime overhead. Unknown values remain unknown. CPU plans reserve the larger of 1 GiB or 10% of live RAM. Dedicated-GPU plans reserve the larger of 512 MiB or 10% of available VRAM.

For an integrated/unified GPU, shared memory is charged to system RAM only. It is never counted as an extra VRAM pool. GPU candidates require valid layer metadata and a verified CUDA runtime capability. A driver, executable, or binary hash alone is not enough. Multi-GPU remains out of scope.

The adapters accept an explicit CUDA backend, one device identifier and positive `gpu_layers` only after CUDA is independently verified. They pass `--gpu-layers` and `--device` to llama-server. `mmap` and NUMA are existing supported controls. Pinned buffers, prefetch and async transfer are not exposed without a verified runtime contract. Missing runtime placement readback remains explicitly unavailable.

## Frozen hardware validation protocol

Run `adaptive placement preflight --json` first. Use byte-identical GGUF model data, fixed chat template, 2048 context, seed and thread budget. Compare CPU-only, GPU-only when safe, and partial GPU layers in eight randomized AB/BA pairs plus a confirmation block. Record cold load, TTFT, TPOT, prefill/decode throughput, end-to-end latency, peak RAM/VRAM, transfer information when observable, token count, quality and cleanup reliability.

Acceptance requires zero OOM/orphan processes/quality failures and either successful hybrid execution of a model larger than dedicated VRAM, or a confidence-interval-supported speed or peak-memory advantage. CPU fallback and pre-load insufficient-resource rejection are mandatory. Results apply only to the recorded model, runtime, hardware and workload fingerprints.

## Tester instructions

Targets: Linux CPU, RTX 1000 Ada (8 GiB VRAM/32 GiB RAM), and RTX 5060 Ti (16 GiB VRAM/32 GiB RAM). Install a reviewed CUDA-enabled llama.cpp/ik_llama.cpp yourself; Adaptive does not install drivers. Use an existing verified GGUF. Larger models or GPU binaries need owner review of repository, immutable revision, license, size, SHA-256 and memory requirements first.

```bash
# Phase 8 is not in the published 0.5.0a1 package. Install the reviewed PR wheel instead:
python -m pip install /absolute/path/adaptive_local-0.6.0a1-py3-none-any.whl
adaptive hardware inspect --json
adaptive placement preflight --json
adaptive placement plan /absolute/path/model.gguf --context-length 2048 --json
```

For a reviewed public source checkout, run the standalone tester first without execution, then with
explicit approval:

```bash
python scripts/run_phase8_placement_validation.py --model /absolute/path/model.gguf --runtime /absolute/path/llama-server --device GPU_DEVICE_ID --gpu-layers N --output phase8-placement-results
python scripts/run_phase8_placement_validation.py --model /absolute/path/model.gguf --runtime /absolute/path/llama-server --device GPU_DEVICE_ID --gpu-layers N --output phase8-placement-results --execute
```

The expected preflight output is `PREFLIGHT COMPLETE`; a successful bounded run prints
`VALIDATION COMPLETE` and retains sanitized JSON files. Press Ctrl-C to cancel; the adapter
terminates only its Adaptive-owned child. Archive only JSON files: never share GGUF data, binaries,
credentials, or system logs. Linux CUDA is the supported tester target. Windows is unverified;
equivalent reviewed CUDA runtime paths must be confirmed in PowerShell before testing.

## MoE research boundary

KTransformers expert placement is not integrated. No compatible reviewed dependency, MoE model, or validated hardware is available on the development host. A future approved experiment must pin its revision, verify licenses and hashes, and use CPU/GPU/hybrid paired blocks. This is a limitation, not support.
