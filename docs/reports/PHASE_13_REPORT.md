# Phase 13 — Adaptive Kernels Research Report

## Current status

**In progress — first GPU pilot complete; optimization remains experimental and no production acceleration is approved.**

Phase 13 started from merged main `1542896b0ab45e09d42997836ad48ae09b50aea4`.
The accepted Phase 12 quantization status remains SOFTWARE ACCEPTED /
RESEARCH NO-GO / EXPERIMENTAL ONLY. No Phase 12 result is reinterpreted here.

## First real GPU pilot — preserved negative result

The pilot was executed on NVIDIA Tesla T4 (SM 7.5), CUDA 13.0, PyTorch 2.11.0
and Triton 3.6.0 using source commit `572e8b65fef3cfa573f59c1ecb64b42dc2bfe75a`.
Correctness passed 30/30 under the pilot tolerances, and unsupported hidden
dimension rejection passed for both operations. The run contained 300
randomized benchmark pairs. RMSNorm speedup was 0.631–0.678x and fused
residual RMSNorm speedup was 0.844–0.872x; therefore no configuration showed
a median improvement. Fallback, profiling, autotuning and model-level E2E
were NOT_TESTED. These negative performance results are retained and no
production acceleration or dispatch eligibility is claimed.

The next bounded iteration separates public wrapper latency from prevalidated,
preallocated kernel execution, records profiler traces where available,
compares FP32 residual-add semantics with native add-plus-RMSNorm, and keeps
development/validation shapes separate. Its executable protocol is
`notebooks/phase13_gpu_optimization.ipynb`; its output archive is
`phase13-gpu-optimization-results.zip`.

## Host and runtime evidence

The development host is Linux 7.0.0-31-generic, x86_64, AMD Ryzen 5 PRO 6650U,
6 cores / 12 threads, 14 GiB RAM. `perf` is installed but the host reports
`perf_event_paranoid=4`; hardware-counter access is therefore restricted until
the owner provides an approved measurement environment. NVIDIA/CUDA,
ROCm/rocprofiler, Triton, TileLang, PyTorch and NumPy were not detected.

The pinned local CPU runtime and Q4 GGUF are reused, not rebuilt or committed:

| Artifact | Identity |
|---|---|
| Runtime | existing llama.cpp build under the owner-local E1 runtime directory |
| Model | `qwen2.5-0.5b-instruct-q4_k_m.gguf` |
| Model SHA-256 | `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db` |

The runtime-level profiler is `scripts/profile_phase13_cpu.py`. It records
actual loopback request timings and runtime usage/timing fields when exposed.
It does not attribute those results to a custom kernel.

An actual 9-request profile (3 repetitions x 3 prompts, 48-token cap, zero
temperature) against the pinned loopback runtime completed successfully. The
median wall time was 0.8338 s and the p95 was 4.4352 s. The first three
observations produced 16, 45 and 48 completion tokens; the last was correctly
reported as `length`. These are runtime-level CPU observations only. The host
did not provide usable hardware-counter attribution (`perf_event_paranoid=4`),
so no operation-level bottleneck percentage is claimed.

## Implemented research infrastructure

- `adaptive_local.kernel_research.reference`: RMSNorm, fused residual+RMSNorm,
  and interleaved RoPE reference operations.
- `VectorView`: explicit shape, finite-value, boundary and stride validation,
  including non-contiguous views.
- `benchmark_pair`: warmup, paired samples, median, p95, mean and standard
  error summaries.
- `kernel_registry`: reference-only descriptors and fail-closed safe fallback;
  no production dispatch or automatic optimization profile.
- `DispatchKey` and `KernelEvidence`: exact architecture/shape/dtype/runtime
  binding with correctness, fallback, quality and end-to-end gates; incomplete
  or unapproved evidence cannot become eligible for reviewed dispatch.
- `triton_backend`: optional real RMSNorm and fused residual+RMSNorm kernels
  with explicit CUDA, dtype and contiguous-layout checks. GPU execution was not
  available on the development host, so this code has not been claimed as
  correctness- or performance-verified.
- `tests/test_kernel_research.py`: deterministic outputs, invalid inputs,
  non-contiguous views, registry fallback and uncertainty reporting.

## Acceptance status

Correctness tests pass for the implemented reference operations. No GPU backend
was available, so Triton/TileLang correctness, strong-baseline comparison,
autotuning, hardware-counter attribution and end-to-end GPU improvement are
**NOT TESTED / BLOCKED**, not simulated. CPU reference microbenchmarks are not
an optimization GO. Runtime integration remains research-only until a real
backend and exact dispatch evidence exist.

The portable execution protocol is `notebooks/phase13_gpu_research.ipynb`.
It checks GPU identity before execution, pins the source commit, separates
warmup from synchronized timing, compares against native PyTorch, records raw
observations and packages a results archive without model weights or private
files. A no-GPU environment terminates with a blocker artifact.
