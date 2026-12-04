# Phase 07 report — Multi-Runtime Intelligence

## Decision

**PHASE 7 GO — REAL MULTI-RUNTIME VALIDATION PASSED.**

This decision applies only to the recorded GitHub-hosted Linux x86_64 CPU runner, model bytes,
runtime builds and workload. It makes no claim that either runtime is faster on another machine.
No release, tag or publication was created.

## Reproducible real validation

The manually dispatched isolated workflow
[`runtime-research.yml`](../../.github/workflows/runtime-research.yml) completed in
[GitHub Actions run 47308845274](https://github.com/Gheubj/Adaptive/actions/runs/47308845274)
at commit `2eafc10b09060167d5e754d409e1e3a7e17b1f97`.

- Ephemeral runner: GitHub-hosted Linux x86_64, 4 CPUs, 15,787,298,816 bytes available RAM and
  88,801,058,816 bytes free disk.
- Safety: one build job and one model resident at a time. Runner-local temporary swap was
  provisioned; preflight reported 5,368,700,928 free swap bytes. Its cleanup step succeeded.
- Model: `Qwen/Qwen2.5-0.5B-Instruct-GGUF`, revision
  `9217f5db79a29953eb74d5343926648285ec7e67`, Q4_K_M, Apache-2.0, SHA-256
  `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`.
- Builds: `llama.cpp` `a300a9c33462f23d9d61e951650d249486f2b0f6`, binary SHA-256
  `c4316908d6dd031ab5db521ccf93f190fb176eda925e14ec70b625425c134b45`; `ik_llama.cpp`
  `24152da2357bbf849558d698f567f5c8616008e8`, binary SHA-256
  `1849402d5e6c6b3211a9242bd71edbaa8a7783df24cdad8e7248e96b830bf174`.
- Protocol: `phase7b-frozen-paired-v2`; 8 randomized interleaved blocks per engine; one CPU
  thread; context 2048; 64 requested generation tokens; identical prompt/template/resource budget.

## Real runtime contract

Both actual independently compiled servers passed the shared contract: generation, streaming,
cancellation, timeout, model lifecycle and process cleanup. The exact-answer quality check passed.
Executable discovery or a SHA-256 alone did not establish verification: contract evidence binds
the exact binary, adapter, hardware fingerprint, protocol and successful result.

| Runtime | Contract | Streaming TTFT | Cancellation | Timeout | Cleanup |
|---|---:|---:|---:|---:|---:|
| llama.cpp | PASS | 0.502 s | PASS | PASS | PASS |
| ik_llama.cpp | PASS | 0.170 s | PASS | PASS | PASS |

## Paired benchmark

All 16 samples had finite metrics and non-empty output. Values below are 95% CIs over eight
independent blocks per runtime and include normal cloud-VM variation.

| Runtime | End-to-end mean (95% CI) | TTFT mean | TPOT mean | Prefill / decode throughput | Peak process-tree RSS | Quality / reliability |
|---|---:|---:|---:|---:|---:|---:|
| llama.cpp | 2.271 s (2.256–2.286) | 0.706 s | 0.0340 s | 71.25 / 29.40 tok/s | 622,166,016 B | PASS / PASS |
| ik_llama.cpp | 1.911 s (1.869–1.953) | 0.330 s | 0.0310 s | 90.99 / 32.28 tok/s | 614,207,488 B | PASS / PASS |

The intervals do not overlap under this frozen runner protocol. The production selector therefore
selected `ik_llama.cpp` with `selection_basis: measured_evidence`, not merely because it was
available. Its workload fingerprint is
`59016672f28e6b5e5e12d7c0fb6d139b1491fc84dbfd97902981a6fc512cb2cd`.
The fallback remains verified `llama.cpp` if evidence is absent, stale, malformed, inconclusive or
runtime execution fails.

## Gate matrix

| Requirement | Result | Evidence |
|---|---|---|
| Two real runtimes pass the shared contract | PASS | `contract-results.json`, `contract-evidence.json` |
| Reproducible paired measurements | PASS | `raw-benchmark.jsonl` (16 blocks), `protocol.json` |
| Quality constraints | PASS | `quality-results.json`; exact-answer checks |
| Measured-evidence automatic selection | PASS | `comparative-evidence.json`, `selection-trace.json` |
| Failure and fallback behavior | PASS | contract cancellation/timeout/cleanup and fallback trace |
| Python 3.11 / 3.12 CI | PASS | PR #8 checks for commit `2eafc10` |

## Validation and limitations

Local regression for commit `2eafc10` completed with **181 passed, 1 skipped, 81% coverage**;
Ruff lint and formatting passed. Normal GitHub CI passed on Python 3.11 and 3.12.

The developer's local host remains memory-constrained and does not gain automatic eligibility for
`ik_llama.cpp` from this cloud-runner result. Evidence is deliberately tied to exact hardware,
binary, model and workload fingerprints. Fresh validation is required for a different machine.
There is no claim of universal acceleration, GPU support, or benefit for semantically similar
prompts. Phase 5R remains deferred; AutoTune stays research-only and Resource Manager stays
explicit opt-in.

Earlier runner attempts exposed workflow defects (artifact-directory creation, optional web-UI
build, adapter configuration forwarding). They produced no measurements and are not used as
performance evidence.
