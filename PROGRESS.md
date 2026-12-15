# Adaptive Progress

Current completed phase: **Phase 5 — Adaptive Resource Management software closure**
Status: **SOFTWARE ACCEPTED / EXPERIMENTAL VALIDATION DEFERRED**

| Phase | Name | Status |
|---:|---|---|
| 0 | Project Reboot | GO |
| 1 | Hardware Intelligence | GO |
| 2 | Benchmark Engine | GO |
| 3 | Runtime Management | GO |
| 4 | Automatic Inference Tuning | GO / RESEARCH NO-GO |
| 5 | Adaptive Resource Management | SOFTWARE ACCEPTED / EXPERIMENTAL VALIDATION DEFERRED (Phase 5R) |
| 6 | Model Hub & Hugging Face | GO — END-TO-END ACCEPTANCE PASSED |
| 7 | Multi-Runtime Intelligence | GO — corrected eight-pair real validation passed on the recorded GitHub-hosted Linux CPU runner |
| 8 | Heterogeneous Computing | NOT STARTED |
| 9 | Multi-GPU Optimization | NOT STARTED |
| 10 | Advanced Decoding & Caching | RESEARCH NO-GO — experimental only; mechanism telemetry unavailable |
| 11 | Advanced Memory Engine | RESEARCH NO-GO — experimental only; real runner calibration complete |
| 12 | Quantization Toolkit | NOT STARTED |
| 13 | Adaptive Kernels | NOT STARTED |
| 14 | Adaptive Native Runtime | NOT STARTED |
| 15 | Workload-Aware Acceleration | NOT STARTED |
| 16 | Context Optimization | NOT STARTED |
| 17 | Local Agent Acceleration | NOT STARTED |
| 18 | Distributed Inference | NOT STARTED |
| 19 | Community Benchmark Database | NOT STARTED |
| 20 | Production Experience & Adaptive 1.0 | NOT STARTED |

Phase 0 checkpoint `7792649` completed its technical gate on the tested Linux/CPU host: approved roadmap restored,
baseline measured, legacy branch created, name conflict checked, active architecture reduced to
local runtime components, tests/build/clean installation passed, and real Qwen GGUF inference
succeeded. Phase 1 adds typed hardware discovery, provenance, capability states/probes, stable
fingerprint, dynamic snapshot, atomic cache, explicit safe microbenchmarks and CLI output. Phase 2
is now implemented with real llama.cpp measurements, deterministic quality, uncertainty summaries,
resource/desktop measurements, compatibility checks and JSONL report regeneration. Phase 3 adds a
strict RuntimeAdapter v1 lifecycle, pinned artifact catalog, consent-gated isolated installation,
integrity checks, rollback and offline reuse. Real clean-wheel inference, cancellation, recovery
and benchmark regression passed. Phase 4 adds measured CPU search, four strategies, independent
acceptance gates, Pareto analysis, safe profile caching and CLI integration. Its low-fidelity winner
failed independent validation (0.990x, 95% CI 0.975–1.058), so the default was correctly retained.
A pre-registered final validation of two long workloads on Qwen and SmolLM2 accepted 0/4
hypotheses. The owner accepted the technically complete and safety-preserving infrastructure while
closing the acceleration hypothesis as unconfirmed. AutoTune is research-only, never activates in
ordinary `adaptive run`, and requires explicit profile opt-in. Phase 5A–5E software acceptance is
complete: it includes deterministic admission/FSM/session/lifecycle acceptance, explicit
ownership-scoped controls, and a bounded real llama.cpp load → generate → unload → reload → generate
lifecycle smoke using an existing local model. The full experimental resource-manager gate is
deliberately deferred as **Phase 5R**: the host did not provide a dedicated delegated cgroup-v2 scope,
safe memory/swap headroom, or a runnable production A/B/C cgroup benchmark harness. This is not a
Phase 5 performance GO and makes no desktop-latency, throughput, memory-saving, or OS-control-default
claim. The owner explicitly authorized proceeding to Phase 6 while preserving all original Phase 5
criteria; see ADR-0019 and `docs/ROADMAP_ADDENDUM.md`.

Phase 7 completed corrected runner-scoped validation in GitHub Actions run 47319236700 at commit
`860f127`. Both independently compiled CPU runtimes passed the shared contract, including streaming,
cancellation, timeout and cleanup. The frozen v3 protocol ran eight explicit AB/BA pairs with the
same Qwen GGUF bytes, context, thread budget and generation settings. On that specific GitHub-hosted
Linux x86_64 VM, the paired latency difference (llama.cpp minus ik_llama.cpp) was 0.397 s (95% CI
0.388–0.405), and the production selector used `measured_evidence` for the exact hardware and
workload fingerprints. A deliberate selected-runtime failure rolled back its activation and then
completed an actual fallback request with llama.cpp. This is not a claim about other hardware or
workloads: the local host remains memory-constrained and needs its own validated evidence before
auto-selection can use a second runtime. See `docs/reports/PHASE_07_REPORT.md` for provenance,
durable raw evidence, results and limitations.

Phase 10 completed real GitHub-hosted CPU research in Actions runs
`47663586976` and `47666272057`. The final controlled confirmation found a
cache-associated warm-request latency benefit and exact repeated output
equivalence for the two tested workloads. However, the approved runtime API did
not expose cached-token reuse telemetry or token IDs, so the required internal
cache mechanism cannot be verified. This is a research NO-GO -- experimental
only, not a general acceleration claim or an automatic default. Exact
fingerprint-bound evidence can activate only the matching verified
shared-prefix workload; mismatched or unprofitable telemetry falls back to
standard decoding. See `docs/reports/PHASE_10_REPORT.md` and
`docs/decisions/ADR-0025-phase10-experimental-prefix-cache-closure.md`; Phase
8 and Phase 9 gates are unchanged.

Phase 11 completed isolated CPU mmap calibration in GitHub Actions run
`47694442580`. The conservative estimator produced no independent validation
underestimates, and unknown KV architecture correctly failed closed through
admission and Large Model Mode. However, mmap increased observed RSS/PSS on
the tested runner while shifting pages from anonymous to file-backed memory.
The experimental memory-saving hypothesis is therefore a research NO-GO; no
automatic memory profile is enabled. See `docs/reports/PHASE_11_REPORT.md`.

## E1 ecosystem integration closure — 2026-12-13

E1 is formally **ACCEPTED / CLOSED** at pre-merge HEAD
`c2595e5d926dab0d6061e4f71d491e066672ce5f`, with owner-confirmed Continue
validation and PR #14 authorized for merge. Hosted CI recorded 237 passed, 1
skipped, 82% coverage, successful lint/formatting/packaging, API checks and
real Linux x86_64 CPU validation. The accepted client scope is the text-only
OpenAI-compatible local API, the existing Open WebUI installation and Continue.

The E1 safety boundary remains unchanged: 512 MiB reserve, loopback-only API,
strict rejection of non-empty tool definitions, no function calling, no Agent
Mode/autocomplete validation, and no prompt-cache reuse (`cache_prompt=False`).
Phase 8, Phase 9, Quick Setup and Phase 12 remain outside this closure.

## Adaptive Quick Setup implementation — ACCEPTED / CLOSED

Started from merged E1 `92b2506` on branch `codex/adaptive-quick-setup` after explicit
owner authorization. The current increment adds stable `~/.adaptive` storage, Linux
x86_64 preflight diagnostics, atomic config generation, mode-600 token creation,
private Continue/Open WebUI guidance, resumable verified runtime downloads and an
authenticated-provenance gate for network runtime artifacts. The producer-side
runtime workflow emits deterministic candidate archives but deliberately leaves
external signing pending; the checked-in E1 runtime remains local-only.

Focused and full regression checks pass: `250 passed, 1 skipped`; Ruff lint and
formatting pass; wheel/sdist build and clean wheel installation pass. The hosted
portable-runtime workflow passed on commit `3afa41e` (run
`49148027895`), including `GGML_NATIVE=OFF`, bundled shared libraries, license
notice and GitHub build attestation. A real clean installation with a
distributable authenticated runtime/model was subsequently completed through
the owner-authorized prerelease. Managed first inference and authenticated loopback API verification passed locally with the
512 MiB reserve.

Quick Setup distribution evidence is now complete for the approved Linux x86_64 CPU scope. The
runtime-only prerelease is
`https://github.com/Gheubj/Adaptive/releases/tag/runtime-llama.cpp-a300a9c-linux-x86_64-cpu-20261213`.
The verified archive SHA-256 is
`bbc5aaca2135c2bf30bb52099b8843c47cf34b0b04045d75b3cdf4c9aab394a3` and the executable SHA-256
is `9d72ac6d631654d1d6f4c04994d58b03376867d0070720bf0a9f490ff69f020b`. A clean consumer run
installed the wheel and declared dependencies, downloaded that runtime through the public release
redirect and downloaded the pinned Qwen artifact (`491400032` bytes,
`74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`) from revision
`9217f5db79a29953eb74d5343926648285ec7e67`; setup took `135s`, managed first inference and
authenticated API generation passed, and the repeated setup took `4s` without changing artifact
timestamps or sizes. Token mode was `0600`; no model weights are included in the release.

The final safety fix stages configuration, registry and token state and restores the previous
working state when first-inference or authenticated API verification fails. Verification uses the
configured thread count and resource policy while enforcing the 512 MiB reserve and requiring
non-empty generated content. The final local regression suite is `252 passed, 1 skipped`; Ruff,
formatting, wheel/sdist build and clean-wheel installation pass. Scope remains Linux x86_64 CPU,
text-only OpenAI-compatible API, Open WebUI and Continue. Windows, macOS, GPU, Agent Mode,
autocomplete, function calling and PyPI publication are not supported or claimed.

## Phase 12 Quantization Toolkit — RESEARCH NO-GO

Started from main `8a158b62f19790d7fc02ca576d70c2ff04fc91df` on the owner-authorized
branch `codex/adaptive-phase12`. The implementation is fail-closed and reuses the
existing model registry, runtime identity and artifact hashing. The pinned CPU pilot
uses llama.cpp `a300a9c33462f23d9d61e951650d249486f2b0f6`; its quantize and perplexity
utilities were built in the existing runtime build without changing the source checkout.

The first immutable source is Qwen2.5-0.5B-Instruct revision
`7ae557604adf67be50417f59c2c2f167def9a775` under Apache-2.0. The real pilot completed
the path `BF16 safetensors → F16 GGUF → Q4_K_M`; the generated artifact loaded and
generated text. Perplexity stayed within the proposed 10% research limit, but the
separate deterministic task score fell from 1/4 for F16 to 0/4 for generated Q4,
failing the proposed five-percentage-point limit. The original Phase 12 completion
gate is not met. The new planner, staged execution, quality/Pareto analysis and
registry rollback tests pass; no generated capability is verified or promoted.
See `docs/PHASE_12_QUANTIZATION_PROTOCOL.md` and
`docs/reports/PHASE_12_REPORT.md`.

The engineering-corrections checkpoint is complete locally: execution now
requires a current approved plan, trusted tool digest, explicit source
precision, resource admission and non-destructive artifact/manifest
publication. Invalid quality metrics fail closed. The full local suite is
`263 passed, 1 skipped`; Ruff, formatting and packaging checks pass. The
authorized Q8/Q6/Q5 pilot was not run because the external F16 input artifact
was absent; no additional result is claimed and the original Q4 NO-GO remains.

The source was subsequently recovered into `~/.adaptive/research/phase12` and
the approved Q8_0, Q6_K, Q5_K_M and regenerated Q4_K_M matrix was converted on
real Linux CPU. The 100-task held-out scorer recorded F16 `3/100`, Q8/Q6/Q5/Q4
`2/100` with zero HTTP errors. The 8-chunk development PPL pilot remained
within 1% relative to F16, but baseline competence was inadequate for a
confirmatory quality claim. No candidate is promoted; raw evidence remains
outside Git and Phase 12 is still RESEARCH NO-GO.

## Phase 12 final bounded quality validation — RESEARCH NO-GO

The old numeric-only evaluator was diagnosed without deleting its raw results.
A frozen six-category development protocol and randomized paired CPU benchmark
were executed on F16, Q8_0, Q6_K, Q5_K_M, regenerated Q4_K_M and official Q4.
Scores were 75.0%, 91.7%, 83.3%, 83.3%, 83.3% and 83.3%; the benchmark has 36
measurements with TTFT, TPOT, decode, end-to-end latency, RSS and uncertainty.
The HF/F16/official-Q4 sanity comparison was successful, but the historical
544-byte F16 provenance discrepancy remains. No held-out acceptance claim or
candidate promotion is made. The completed toolkit remains experimental-only.

Execution is now fail-closed for explicit plans, actual disk space, GGUF
precision metadata, positive memory estimates, negative throughput and complete
temporary cleanup. The final local suite is `270 passed, 1 skipped`, coverage
80%, with Ruff, formatting, packaging and clean-wheel installation passing.
Raw outputs remain in `~/.adaptive/research/phase12`.

## Phase 12 closure and Phase 13 start — 2026-12-15

Phase 12 was merged into `main` as `1542896b0ab45e09d42997836ad48ae09b50aea4`.
Its status is **SOFTWARE ACCEPTED / RESEARCH NO-GO / EXPERIMENTAL ONLY**; the
512 MiB reserve, provenance requirements and negative quality evidence remain
unchanged. Phase 8 and Phase 9 refs were verified unchanged.

Phase 13 started on `codex/adaptive-phase13`. The host inventory found Linux
x86_64/AMD Ryzen 5 PRO 6650U with `perf` installed, but no CUDA/ROCm/Triton/
TileLang/PyTorch/NumPy. RMSNorm, fused residual+RMSNorm and RoPE reference
operations, strided correctness tests, a paired benchmark harness and
fail-closed reference-only registry are implemented. A real pinned-runtime
profile completed 9 loopback requests (median 0.8338 s, p95 4.4352 s). GPU
validation and hardware-counter attribution are blocked on this host; no
acceleration claim is made.

## Phase 13 first GPU pilot — 2026-12-15

Owner-provided Tesla T4 evidence at source `572e8b65fef3cfa573f59c1ecb64b42dc2bfe75a`
passed 30/30 correctness cases and unsupported-dimension rejection. The 300
randomized pairs measured 0.631–0.678x RMSNorm and 0.844–0.872x fused residual
RMSNorm speedup; no median improvement was found. Fallback, profiling,
autotuning and model-level E2E remain NOT_TESTED. The negative result is
preserved and the bounded optimization notebook is now prepared without
enabling production dispatch.
