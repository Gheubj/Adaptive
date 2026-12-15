# Phase 13 — Kernel Development

Phase 13 is an evidence-gated research subsystem. The ordinary Adaptive
inference path remains unchanged and always has a safe fallback. A descriptor
with `reference_only` status is not a production optimization profile.

## Host inventory

The initial inventory on 2026-12-15 found Linux x86_64 on an AMD Ryzen 5 PRO
6650U (6 cores / 12 threads), with `perf` installed. No NVIDIA driver/CUDA,
ROCm/rocprofiler, Triton, TileLang, PyTorch or NumPy was available. Therefore
the GPU acceptance gate cannot be run on this host and no GPU result is claimed.

The pinned CPU runtime is the existing llama.cpp build at
`/home/gheubj/Adaptive-E1-Runtime/llama-e1/build/bin/llama-server`; the tested
Q4 model digest is recorded in the Phase 13 report. These paths are local
examples only and are not required package paths.

## Selected candidates

Profiling starts with RMSNorm and RoPE. The repository contains deterministic
Python reference implementations, strided-vector correctness coverage and a
paired benchmark harness. Fused residual+RMSNorm is included as a related
reference operation. There is no Triton/CUDA dependency and no automatic
dispatch. A future backend must provide exact architecture/shape/dtype/runtime
evidence, correctness and fallback evidence before it can be considered.

An optional Triton implementation is provided in
`src/adaptive_local/kernel_research/triton_backend.py`. It accepts only
contiguous CUDA tensors with matching FP32/FP16/BF16 inputs and raises clearly
for unsupported environments or layouts. It is not imported by the ordinary
Adaptive path.

For a real GPU, run `notebooks/phase13_gpu_research.ipynb` in Kaggle or
Google Colab. Set `ADAPTIVE_PHASE13_COMMIT` to the exact reviewed commit when
needed. The notebook records environment, correctness, raw synchronized
benchmark samples and a results archive; without a CUDA GPU it writes a
truthful blocker file and stops.

## Measurement protocol

Use `scripts/profile_phase13_cpu.py` against a loopback-only pinned runtime.
Collect warmup and randomized paired measurements, median/p95 latency,
throughput where token counts are available, peak memory and any runtime
timings. Use `perf` only when the host permits hardware counters. Microbenchmark
results alone cannot satisfy the roadmap gate; an end-to-end inference result
is required.
