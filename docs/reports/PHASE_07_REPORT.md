# Phase 07 report — Multi-Runtime Intelligence

## Decision

**PHASE 7 GO — REAL MULTI-RUNTIME VALIDATION PASSED.**

The conclusion is limited to one recorded GitHub-hosted Linux x86_64 CPU runner, the exact two
runtime builds, model bytes, resource budget and workload fingerprints below. It is not a claim of
an advantage on other machines or prompts. No release, tag or publication was created.

## Corrected paired experiment

The original successful runner measurement remains preserved as historical evidence, but did not
express its sixteen observations as eight explicit AB/BA pairs. The final acceptance run corrected
that design and completed successfully in [GitHub Actions run 47319236700](https://github.com/Gheubj/Adaptive/actions/runs/47319236700)
at commit `860f127244f9f25e269a1ffa456036a4cefb7282`.

The original sanitized observations remain in
[`PHASE_07B_HISTORICAL_V2_RAW.jsonl`](PHASE_07B_HISTORICAL_V2_RAW.jsonl); they are retained for
traceability and are not used for the final paired estimate.

- Protocol: `phase7b-frozen-paired-v3`, paired experiment
  `phase7b-frozen-paired-v3:20261204T112043Z`.
- Eight independent blocks: four `BA` then four `AB` in deterministic randomized order (seed
  3407). Every block contains exactly one run of each runtime; only one model is resident.
- Identical CPU constraints: one thread, context 2048, 64 requested output tokens, fixed prompt,
  template, model bytes and resource budget.
- Runner preflight: GitHub-hosted Linux x86_64, 4 CPUs, 15,765,258,240 B available RAM,
  5,368,700,928 B free swap after temporary runner-only provisioning and 88,801,153,024 B free disk.
  The workflow cleanup removed the temporary swap after the experiment.
- Model: `Qwen/Qwen2.5-0.5B-Instruct-GGUF`, revision
  `9217f5db79a29953eb74d5343926648285ec7e67`, Q4_K_M, Apache-2.0, SHA-256
  `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`.
- Builds: `llama.cpp` `a300a9c33462f23d9d61e951650d249486f2b0f6`, binary SHA-256
  `c4316908d6dd031ab5db521ccf93f190fb176eda925e14ec70b625425c134b45`; `ik_llama.cpp`
  `24152da2357bbf849558d698f567f5c8616008e8`, binary SHA-256
  `1849402d5e6c6b3211a9242bd71edbaa8a7783df24cdad8e7248e96b830bf174`.

## Real runtime contract

Both independently compiled real servers passed the shared RuntimeAdapter contract: load,
generation, streaming, cancellation, timeout, cleanup and lifecycle handling. Verification is
bound to the executable SHA-256, adapter identity, protocol and runner hardware fingerprint; an
executable path or checksum alone is not verification.

| Runtime | Contract | Streaming TTFT | Cancellation | Timeout | Cleanup |
|---|---:|---:|---:|---:|---:|
| llama.cpp | PASS | 0.502 s | PASS | PASS | PASS |
| ik_llama.cpp | PASS | 0.168 s | PASS | PASS | PASS |

## Paired results

All 16 observations had finite metrics and non-empty output. The exact-answer quality check passed
for both engines. Actual benchmark outputs were 47 tokens for each llama.cpp run (376 total) and
52 for each ik_llama.cpp run (416 total); those counts are recorded rather than assumed from the
requested maximum.

| Runtime | End-to-end mean (95% CI) | TTFT mean | TPOT mean | Peak process-tree RSS | Quality / reliability |
|---|---:|---:|---:|---:|---:|
| llama.cpp | 2.260 s (2.253–2.267) | 0.704 s | 0.0338 s | 622,153,728 B | PASS / PASS |
| ik_llama.cpp | 1.863 s (1.856–1.870) | 0.324 s | 0.0302 s | 614,215,680 B | PASS / PASS |

The paired difference is **llama.cpp minus ik_llama.cpp = 0.397 s** (95% CI **0.388–0.405 s**,
8 pairs). Positive values favour ik_llama.cpp. This is a runner-specific observation, not a
generalized claim of acceleration.

The durable sanitized raw record is
[`PHASE_07B_PAIRED_V3_RAW.jsonl`](PHASE_07B_PAIRED_V3_RAW.jsonl). It contains the exact paired
order, generated-token counts, TTFT, TPOT, throughput, end-to-end time, RSS, prompt hash and
quality/finite-metric flags. It deliberately excludes downloaded weights, build trees, swap files,
signed URLs, credentials and runner-local paths.

## Discovery, selection and failure recovery

Production `executable_descriptor` discovery consumed the recorded real-contract evidence. The
selector received the actual hardware fingerprint
`c5482989ed8ade6abd845c3975e7e45febbeaeb0b612f2132cc61e1f523f4fa5` and workload fingerprint
`59016672f28e6b5e5e12d7c0fb6d139b1491fc84dbfd97902981a6fc512cb2cd`, then selected
`ik_llama.cpp` with `selection_basis: measured_evidence`.

The selected ik_llama.cpp server was deliberately terminated after a verified load. Production
execution surfaced `RuntimeUnavailableError`; its activation state was cleaned up, and the verified
`llama.cpp` fallback loaded and returned the exact `ok` response. This confirms runtime activation
rollback and a real fallback request without pretending that a stale or unmeasured workload has
comparative evidence.

## Gate matrix

| Requirement | Result | Evidence |
|---|---|---|
| Two real runtimes pass the shared contract | PASS | workflow `contract-results.json` |
| Eight explicit randomized AB/BA pairs | PASS | `protocol.json`, durable JSONL |
| Paired differences, confidence interval and actual token counts | PASS | `statistical-analysis.json`, durable JSONL |
| Quality and finite-metric checks | PASS | `quality-results.json` |
| Production discovery and measured-evidence selection | PASS | `selection-trace.json` |
| Selected-runtime failure, rollback and fallback | PASS | `selection-trace.json` |
| Sanitized durable raw evidence | PASS | `PHASE_07B_PAIRED_V3_RAW.jsonl` |
| Standard Python 3.11 / 3.12 CI | Pending final commit | PR #8 checks |

## Limitations

The local developer host remains memory-constrained; the GitHub runner result cannot install or
verify ik_llama.cpp on it. New hardware, binary, model, resource budget or workload requires fresh
evidence. No GPU, multi-GPU, global best-runtime, quality-superiority or universal performance
claim follows from this experiment. Phase 5R remains deferred; AutoTune stays research-only and
the Resource Manager remains explicit opt-in.
