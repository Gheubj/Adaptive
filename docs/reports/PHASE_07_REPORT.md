# Phase 07 report — Multi-Runtime Intelligence

## Status

**SOFTWARE FOUNDATION IMPLEMENTED / REAL MULTI-RUNTIME GATE BLOCKED.**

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

## Actual environment evidence and blocker

One existing local llama.cpp executable and existing Qwen GGUF artifact are available from prior
accepted work. No `ik_llama.cpp`, ExLlamaV3, MLX-LM, vLLM, SGLang or KTransformers installation was
found or acquired. The host also has low available RAM and exhausted swap headroom, making the
frozen real paired protocol unsafe and non-reproducible at this time.

No external runtime, model weight, driver, package or benchmark was downloaded or executed for this
phase. There are therefore **not two real runtimes contract-tested**, and there are **no paired
quality/TTFT/TPOT/throughput/resource measurements**.

## Phase 7B preflight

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
process lock plus atomic replacement. An executable hash produces `DETECTED`; `VERIFIED` requires
separate recorded successful real-adapter contract evidence.

## Gate matrix

| Phase 7 requirement | Result | Evidence |
|---|---|---|
| Runtime registry and compatibility facts | PASS (software) | `runtimes/intelligence.py`; compatibility matrix |
| Common adapter contract | PASS (software) | `tests/runtime_contract.py`, `tests/test_runtime_contract.py` |
| Fail-closed CLI engine selection | PASS (software) | `tests/test_runtime_intelligence.py`, `tests/test_cli.py` |
| Two real runtimes contract-tested | BLOCKED | only llama.cpp is locally verified |
| Paired real measurements | BLOCKED | no second runtime; unsafe memory/swap headroom |
| Quality-normalized selection evidence | BLOCKED | paired quality evidence does not exist |
| LKG and validated optimization-pack safety | PASS (software) | `tests/test_runtime_intelligence.py` |
| Comparative-evidence selection guard | PASS (software) | `tests/test_runtime_intelligence.py` |

## Local validation

On 2026-12-03, the full local regression run completed with **174 passed, 1 skipped** and **81%**
coverage on Python 3.12. Focused runtime/CLI/contract checks completed with **26 passed**. Ruff
lint and formatting checks passed. A wheel and sdist for `adaptive-local 0.6.0a1` built successfully;
the wheel installed into a fresh virtual environment with declared dependencies, reported
`adaptive 0.6.0a1`, accepted `adaptive runtime --help`, and passed `pip check`. `twine check` was
not run because Twine is not a declared development dependency in the isolated test environment.

## Conditions to resume

Before real validation, free at least 4 GiB of available RAM and restore usable swap headroom without
terminating unrelated processes through Adaptive. Then re-run preflight, clone only the reviewed
upstream revision into an Adaptive-managed isolated location, record the source and built-binary
SHA-256 values, build with bounded parallelism, and validate the adapter against the frozen contract
and paired protocol. Record failures as evidence; do not silently substitute a backend or declare
mock results to be benchmark results.

Phase 5R stays deferred under ADR-0019. AutoTune remains research-only and Resource Manager stays
explicit opt-in.
