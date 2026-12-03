# Phase 07 report — Multi-Runtime Intelligence

## Status

**SOFTWARE FOUNDATION IMPLEMENTED / REAL MULTI-RUNTIME VALIDATION PENDING AUTHORIZED RUNNER EXECUTION.**

Phase 7 is not complete and makes no claim that Adaptive has selected the fastest or highest-quality
runtime. The release target is development version `0.6.0a1`; no tag, release, or publication was
created by this work.

## Implemented software foundation

- A typed runtime descriptor records executable presence, verification state, version/build identity,
  platform/architecture, model-format and backend facts, plus limitations.
- `adaptive runtime list` shows verified, unknown and unsupported runtimes distinctly.
- `adaptive runtime select MODEL --engine auto|llama.cpp|ik_llama.cpp` explains selection without
  installing, downloading or running an engine.
- Automatic selection fails closed: it accepts only a verified executable compatible with the local
  GGUF model and host. Explicit selection cannot turn an unknown engine into an eligible one.
- The last-known-good store is atomically persisted and keyed by model SHA-256, hardware fingerprint,
  runtime ID and build identity. A mismatched host or runtime build is not reused.
- Optimization packs are stored atomically and require `validated` status and non-empty provenance.
- A small runtime factory exposes only implemented adapters. Unknown roadmap runtimes raise a clear
  error rather than receiving a fallback adapter.
- A shared runtime-adapter contract covers availability, validation, capability reporting, load,
  generation, streaming event sequencing, metadata and unload cleanup. The current llama.cpp unit
  fixture exercises the mechanics; it is not real-runtime evidence.

## Local environment evidence and blocker

One existing local llama.cpp executable and existing Qwen GGUF artifact are available from prior
accepted work. No `ik_llama.cpp`, ExLlamaV3, MLX-LM, vLLM, SGLang or KTransformers installation was
found or acquired. The host also has low available RAM and exhausted swap headroom, making the
frozen real paired protocol unsafe and non-reproducible at this time.

No external runtime, model weight, driver, package or benchmark was downloaded or executed for this
phase. There are therefore **not two real runtimes contract-tested**, and there are **no paired
quality/TTFT/TPOT/throughput/resource measurements**.

## Phase 7B runner-scoped validation strategy

Repeated local preflight attempts remain blocked by memory and swap headroom. They are not a reason
to relax the paired-measurement gate. `.github/workflows/runtime-research.yml` is a manually
dispatched, isolated Linux x86_64 GitHub Actions workflow with read-only repository permission, a
55-minute bound, one build job, no credentials or publishing, and a reproducible artifact upload.
It records **BLOCKED** without compiling or downloading a model if the runner lacks at least 4 GiB
available RAM, 1 GiB free swap, or 8 GiB free disk. The updated workflow first verifies that it is
an ephemeral GitHub-hosted Linux VM, provisions up to 2 GiB temporary runner-local swap when
supported, confirms usable swap in preflight, and removes that swap at job completion. Any result
applies only to that runner.

It pins `llama.cpp` to `a300a9c33462f23d9d61e951650d249486f2b0f6` and `ik_llama.cpp` to
`24152da2357bbf849558d698f567f5c8616008e8`; it records compiler/CMake versions, source revisions,
binary SHA-256 values, operating-system facts and model provenance. The only downloadable artifact
is the reviewed public Qwen GGUF: `Qwen/Qwen2.5-0.5B-Instruct-GGUF`, revision
`9217f5db79a29953eb74d5343926648285ec7e67`, SHA-256
`74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`, 491,400,032 bytes,
Apache-2.0. A mismatch blocks the run.

Two manual workflow attempts on 2026-12-03 stopped before compilation, model download, inference or
artifact creation. The immediate cause was a workflow-script defect: it called `disk_usage()` on the
artifact directory before creating that directory (`FileNotFoundError`). Commit `99f776d` fixes this
by creating the directory at the start of preflight. This is an infrastructure defect, not a hardware
limitation or an experimental result.

The first fixed workflow ran on 2026-12-03 at [GitHub Actions run 47186165364](https://github.com/Gheubj/Adaptive/actions/runs/47186165364),
for branch SHA `5dd1ac03f2ace1d7ddd4088bd06e2799e4e69848`. It completed safely and uploaded its
environment artifact. The preflight correctly returned `BLOCKED`: Linux x86_64 runner, 4 CPUs,
15,554,957,312 bytes available RAM and 94,388,133,888 bytes free disk met the frozen requirements,
but `swap_free_bytes` was `0`, below the required 1,073,741,824 bytes. The script therefore did not
clone or build either runtime, download the GGUF, load a model, issue inference, or create comparative
measurements. This is a verified runner capability limitation, not evidence about either runtime.

The next authorized runner execution uses frozen protocol `phase7b-frozen-paired-v2`: it runs
eight randomized, interleaved blocks per engine; measures real streaming TTFT, derived TPOT,
prefill/decode throughput, end-to-end time, and peak owned process-tree RSS; runs the shared real
adapter contract; and verifies the production evidence selector plus its conservative fallback.
Only sanitized JSON/JSONL evidence is uploaded. A green workflow means it completed safely, not
that the experiment passed.

The first `v2` run, [GitHub Actions run 47196862903](https://github.com/Gheubj/Adaptive/actions/runs/47196862903),
proved that the temporary-swap procedure works: it was a GitHub-hosted x86_64 VM with about
15.8 GiB available RAM, about 82.7 GiB free disk and 5 GiB usable swap. It then stopped during
`cmake --build` with exit code 2, before model acquisition, contract execution or inference. The
artifact contained only environment and final-status files; its first implementation omitted the
compiler-output tail, so that exit code is not enough to identify the build limitation. The focused
diagnostic repair now sanitizes and preserves that tail for the one rerun of the same pinned scope.
That rerun identified the concrete cause: the `all` build target attempted optional embedded web-UI
asset generation and found incomplete `bundle[hash].js/css` assets. The measured runtime uses only
the loopback OpenAI-compatible server, so the focused repair explicitly disables the optional UI and
builds the documented `llama-server` target only. This preserves the runtime contract and benchmark
protocol; it does not hide a runtime build failure.

## Phase 7B local preflight

The owner authorized a bounded `ik_llama.cpp` acquisition and validation attempt. The official
upstream is [ikawrakow/ik_llama.cpp](https://github.com/ikawrakow/ik_llama.cpp), public under MIT;
its documented CPU build needs CMake and a functional C++17 compiler, and the project identifies
CPU AVX2-or-better as a fully functional backend. The reviewed immutable `main` revision is
`24152da2357bbf849558d698f567f5c8616008e8`. No source, binary, dependency or installation script
was downloaded or executed.

The fresh read-only host preflight on 2026-12-03 found 14 GiB RAM with about 1.6 GiB available, a
4 GiB swap space fully used, about 30 GiB free disk, active desktop/Codex/browser workloads, and
non-zero memory PSI (`some avg10=0.51`, `full avg10=0.32`).
The CPU is an x86_64 AMD Ryzen 5 PRO 6650U with AVX2. Disk and CPU are sufficient for a future
isolated build, but memory and swap headroom are not sufficient for safe runtime loading or paired
measurements. Per the frozen safety rule, no build, runtime execution, model loading, contract run,
or benchmark was attempted; no unrelated process or system setting was changed.

Phase 7B additionally implements an atomic comparative-evidence store. Automatic selection can use
`measured_evidence` only after two exact-match records are validated, quality- and reliability-gated,
include provenance, contain at least eight samples, and show a non-overlapping latency confidence
interval. Synthetic tests verify this guard, but no synthetic record is persisted as host evidence.

The Phase 7B review hardening adds a concrete workload fingerprint from the prompt digest and actual
generation/context/thread/stream settings; LKG is now a fallback after comparative evidence rather
than a selection lock. Each comparative record records a paired-experiment ID, protocol identity,
configuration and resource-budget fingerprints, artifact hash and timestamp. Stale (over 30 days),
malformed, non-finite or mismatched records are ignored. Local file persistence now uses an advisory
process lock plus atomic replacement. An executable hash produces `DETECTED`; `VERIFIED` requires a
structured, recent successful contract record bound to exact binary SHA-256, adapter identity,
hardware fingerprint, protocol, result and artifact path. Narrative strings and executable presence
cannot verify a runtime. Linux uses an advisory process lock around evidence updates; platforms
without `fcntl` retain in-process atomic persistence but do not claim cross-process locking. Exact
prompt hashing protects prompt text but only proves an exact workload match; it does not generalize
results to semantically similar prompts.

## Gate matrix

| Phase 7 requirement | Result | Evidence |
|---|---|---|
| Runtime registry and compatibility facts | PASS (software) | `runtimes/intelligence.py`; compatibility matrix |
| Common adapter contract | PASS (software) | `tests/runtime_contract.py`, `tests/test_runtime_contract.py` |
| Fail-closed CLI engine selection | PASS (software) | `tests/test_runtime_intelligence.py`, `tests/test_cli.py` |
| Two real runtimes contract-tested | PENDING | authorized workflow has not yet completed the corrected protocol |
| Paired real measurements | PENDING | no real measurements exist until the corrected runner job completes |
| Quality-normalized selection evidence | PENDING | no paired quality evidence exists |
| LKG and validated optimization-pack safety | PASS (software) | `tests/test_runtime_intelligence.py` |
| Comparative-evidence selection guard | PASS (software) | `tests/test_runtime_intelligence.py` |

## Local validation

On 2026-12-03, the full local regression run completed with **180 passed, 1 skipped** and **81%**
coverage on Python 3.12. Focused runtime-intelligence and research-workflow checks completed with
**17 passed**. Ruff lint and formatting checks passed. A wheel and sdist for `adaptive-local 0.6.0a1` built successfully;
the wheel installed into a fresh virtual environment with declared dependencies, reported
`adaptive 0.6.0a1`, accepted `adaptive runtime --help`, and passed `pip check`. `twine check` was
not run because Twine is not a declared development dependency in the isolated test environment.

## Verified limitation and conditions to resume

Phase 7B software work can continue, but the original Phase 7 completion gate cannot be claimed
until the real validation runs. PR #8 includes the preflight repair, regression test and
runner-local temporary-swap procedure. Its future GitHub-hosted runner still must meet the frozen
4 GiB RAM, 1 GiB usable-swap and 8 GiB disk thresholds after provisioning. Clone only the reviewed
upstream revisions, record source and binary SHA-256 values, build with bounded parallelism, and
validate both adapters against the frozen contract and paired protocol. Record failures as evidence;
do not silently substitute a backend or declare mock results to be benchmark results.

Phase 5R stays deferred under ADR-0019. AutoTune remains research-only and Resource Manager stays
explicit opt-in.
