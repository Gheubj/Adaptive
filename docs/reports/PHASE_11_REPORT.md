# Phase 11 — Advanced Memory Engine

## Status

**PHASE 11 RESEARCH NO-GO — EXPERIMENTAL ONLY.**

The software foundation and its real runner calibration are complete. The
original automatic memory-optimization gate is not met: the tested `mmap` mode
increased observed resident memory, and the production estimator cannot safely
derive this GGUF's KV shape without independently verified architecture data.

## Safety boundaries

- Unknown KV dimensions or runtime buffers fail closed.
- The estimate includes weights, KV cache, concurrency, compute/runtime
  buffers, allocator overhead, and a system reserve.
- RAM and VRAM are accounted separately; offload requires both to be known and
  feasible.
- Only a safe RAM estimate may become an existing Resource Manager reservation.
- Large Model Mode requires both an explicit minimum throughput and a matching
  measured throughput value; it never claims throughput feasibility from a
  requested threshold alone and does not mutate model weights, context,
  sampling, or quantization.
- GPU/VRAM placement and all memory optimizations remain experimental unless
  separately validated on the exact runtime, model, hardware and configuration.

## Real isolated calibration

- GitHub-hosted Linux x86_64 runner: [run 47694442580](https://github.com/Gheubj/Adaptive/actions/runs/47694442580).
- Protocol: `phase11-mmap-memory-v2`; pinned llama.cpp binary SHA-256
  `23cc0e536dc2f95d7c0b2a0c361ea1c636d8531c2e1e242f78285c9941a83f56`.
- Approved Qwen GGUF: 491,400,032 bytes, SHA-256
  `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`.
- Preflight passed with 14.7 GiB available RAM, 5.0 GiB temporary swap and
  82.7 GiB free disk. The runner used one build job and one inference thread.
- Four context-512 calibration and four independent context-2048 validation
  samples covered `mmap` off/on, fixed sampling, PSS/RSS, anonymous/file-backed
  memory estimates, faults, I/O, TTFT, throughput and bounded quality checks.

| Context | Mode | Mean peak RSS | Mean peak PSS | Mean anonymous | Mean file-backed | Mean TTFT | Mean decode tok/s |
|---:|---|---:|---:|---:|---:|---:|---:|
| 512 | no mmap | 547.2 MiB | 542.3 MiB | 528.8 MiB | 18.9 MiB | 0.333 s | 36.0 |
| 512 | mmap | 574.6 MiB | 569.8 MiB | 92.8 MiB | 481.8 MiB | 0.327 s | 39.4 |
| 2048 | no mmap | 565.2 MiB | 560.4 MiB | 546.4 MiB | 18.9 MiB | 0.329 s | 34.9 |
| 2048 | mmap | 592.7 MiB | 587.7 MiB | 110.9 MiB | 481.8 MiB | 0.324 s | 39.9 |

`mmap` moved memory from anonymous to file-backed pages but raised RSS by about
27.4 MiB at both context lengths. It is not enabled as a memory-saving default.
No sampled request had a major page fault or process I/O. All exact-answer
checks passed; other responses were non-empty only, which is not a broad
quality evaluation.

These measurements exercised only the **legacy low-confidence predictor**
(`model size + context allowance + reserve`), not the complete structured
`MemoryEstimator`. The latter correctly refuses this GGUF because independently
verified KV dimensions were unavailable; it was therefore neither calibrated
nor validated by this experiment. The legacy allowance predicted 1.062 GiB at
context 512 and 1.162 GiB at context 2048. Independent validation was
46.5–49.0% below those predictions, with a calibration multiplier of 1.0 and
zero underestimates. The unknown-KV production path was correctly rejected by
admission and Large Model Mode. Sanitized per-sample evidence is in
[`PHASE_11_MEMORY_V2_RAW.json`](PHASE_11_MEMORY_V2_RAW.json); the GitHub
artifact retains full PSS/fault/I/O evidence.

## Gate matrix

| Requirement | Result |
|---|---|
| Conservative estimator and admission bridge | PASS |
| Independent real calibration and validation | PASS, runner-specific |
| Safe unknown-architecture rejection and cleanup | PASS |
| Automatic realistic Large Model Mode for this GGUF | NO-GO: KV shape unavailable |
| Verified memory-saving optimization | NO-GO: `mmap` increased RSS/PSS |
| KV quantization, paging, eviction and offload | Unsupported and disabled |

Phase 5R, Phase 8 and Phase 9 hardware gates remain unchanged. These runner
measurements do not generalize to other hosts, GPU/VRAM or cold-cache use.
