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

## Local validation

On 2026-12-03, the full local regression run completed with **169 passed, 1 skipped** and **81%**
coverage on Python 3.12. Focused runtime/CLI/contract checks completed with **26 passed**. Ruff
lint and formatting checks passed. A wheel and sdist for `adaptive-local 0.6.0a1` built successfully;
the wheel installed into a fresh virtual environment with declared dependencies, reported
`adaptive 0.6.0a1`, accepted `adaptive runtime --help`, and passed `pip check`. `twine check` was
not run because Twine is not a declared development dependency in the isolated test environment.

## Conditions to resume

Before real validation, the owner must authorize a specific second runtime after review of its
upstream provenance, license, immutable revision, build/dependency chain, supported model formats,
and resource requirements. Prepare a quiet host with sufficient free RAM and swap, retain the
existing verified model/runtime evidence, then run the frozen paired protocol in an isolated local
environment. Record failures as evidence; do not silently substitute a backend or declare mock
results to be benchmark results.

Phase 5R stays deferred under ADR-0019. AutoTune remains research-only and Resource Manager stays
explicit opt-in.
