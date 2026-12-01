# Phase 03 — Runtime Management Report

Date: 2026-12-01. Scope: the validated Linux x86_64 CPU host only.

## 1. Executive Summary

Phase 3 is **GO** for the required Linux/CPU gate. A pinned llama.cpp build can be planned,
installed from an owner-supplied verified archive, probed, activated, reused offline, verified and
rolled back. Real GGUF streaming, cancellation, recovery, clean-wheel inference and benchmark
regression all passed. This is runtime management, not automatic tuning.

## 2. Phase 2 Preflight

Phase 2 tests, real workloads, statistical comparison and documentation were complete before this
work. Its gate remained intact.

## 3. Git Checkpoint

Phase 2 is preserved in local commit `6a6af21` (`feat: add reproducible benchmark engine`). Phase 3
uses branch `codex/adaptive-phase3`. `planning/` was not modified or staged.

## 4. Baseline

The host already contained official-source checkout commit
`a300a9c33462f23d9d61e951650d249486f2b0f6`, CPU-native build, and the registered
Qwen2.5-0.5B-Instruct Q4_K_M model. No model or runtime download was performed.

## 5. RuntimeAdapter v1

The versioned contract now covers capability evidence, configuration validation, memory estimate,
lifecycle, generation/stream events, cancellation, health, metadata and unsupported operations.

## 6. Runtime capabilities

GGUF, text generation, loopback transport and streaming are real-tested. Cancellation is verified
through owned-process termination and requires reload. Dynamic resource mutation is unsupported.

## 7. llama.cpp implementation

`LlamaCppAdapter` starts only the selected executable, binds `127.0.0.1`, probes health, keeps
bounded diagnostics, reports version/hash/effective configuration and cleans up its process group.

## 8. Lifecycle state machine

The finite-state machine rejects illegal transitions. A controlled unexpected-exit experiment found
and fixed cleanup from a dead `ready` process; regression coverage now exercises that path.

## 9. Streaming and cancellation

Real streaming returned `ok`. A longer stream was cancelled after one content chunk; PID 3947946
was no longer alive. Reload produced `ok`, and shutdown left PID 3948021 dead. Evidence:
`artifacts/phase03/runtime_lifecycle.json`.

## 10. Runtime artifact registry

The strict catalog contains one compatible pinned Linux x86_64 CPU artifact. Other platforms and
GPU builds are not claimed.

## 11. Artifact provenance and checksums

Archive: 8,729,109 bytes, SHA-256
`9da442dba8d059824a1edc157b7ae7f71e75c37ee183ffa0312f977acfddb723`. Executable SHA-256:
`3a7ed1635fdec807020093daccbf02f1d0c6d5d9218fa9f23e3289c1facf3b7f`.
It is a local archive of a pinned source build, not an upstream-signed binary.

## 12. Compatibility validation

Platform, machine architecture, backend and declared CPU requirements are checked before planning.
The current host passed Linux/x86_64/CPU checks.

## 13. Runtime Installer

The lifecycle is plan → approval → verify archive → safe staging extraction → verify executable →
probe commit → atomic activation → metadata. Network support is HTTPS-only, non-redirecting,
bounded and checksum-verified, but the current local-build artifact intentionally has no download
URL.

## 14. Cache and offline reuse

Installed artifacts, archives, metadata and staging are isolated. Offline validation allowed only
loopback sockets in the test process and observed no external attempts. Evidence:
`artifacts/phase03/offline_reuse.json`.

## 15. Rollback

A controlled candidate was activated, rollback restored the prior verified entry, and a corrupted
candidate did not replace it. The two entries intentionally represent the same pinned build, not a
claim of cross-version validation. Evidence: `artifacts/phase03/integrity_rollback.json`.

## 16. Unified RuntimeConfig

Strict Pydantic schema v1 records requested settings. Validation exposes effective CPU settings and
rejects unsupported GPU/runtime-specific fields; unknown fields are forbidden.

## 17. Model compatibility

The bounded GGUF check confirmed v3, 290 tensors and 38 metadata entries. Architecture, tokenizer
and template are unknown without full metadata parsing. Actual llama.cpp load provides the final
compatibility proof.

## 18. CLI

Added `runtime list`, `inspect`, `install`, `verify`, and `rollback`. `run` accepts an explicit
runtime/cache and uses a verified active managed runtime before an explicit configured path. Missing
runtime errors show compatible artifact IDs and require consent before installation.

## 19. Security validation

No sudo, global PATH changes, driver installation, public bind, shell archive scripts or arbitrary
process termination. Traversal, absolute paths, unsafe links, expansion, partial download, redirect,
size, checksum and executable integrity have tests. Checksums do not replace source trust.

## 20. Real installation results

PASS. A clean Python 3.12 venv installed the built wheel and its declared dependencies. A separate
empty cache installed and reprobed the local pinned archive. Evidence:
`artifacts/phase03/clean_install.json`.

## 21. Real inference results

PASS. From the clean installed wheel and managed cache, `adaptive run ... --stream` returned exactly
`ok` using the local Qwen GGUF model.

## 22. Cancellation results

PASS. Cancellation stopped the owned backend, left no orphan PID, and inference succeeded after
reload.

## 23. Integrity rejection results

PASS. Modified archive size/checksum was rejected before extraction/execution; the active runtime
remained verified. Unit tests also reject a corrupted installed executable.

## 24. Rollback results

PASS. Previous verified metadata was restored without a network request or deleting the working
installation.

## 25. Offline reuse results

PASS. Metadata and executable were reverified, loopback inference returned `ok`, and the instrumented
process made no non-loopback socket connection.

## 26. Benchmark regression

PASS. Frozen `quick.decode64`, 4 threads, 2 warmups + 10 measured runs: 10/10 successful; median
decode 54.1922 tok/s (95% bootstrap CI 52.1851–54.5669), median latency 1.7948 s, median TTFT
0.03951 s. Phase 2 median was 54.35 tok/s, a −0.29% difference, not a material regression relative
to observed variability. Resource JSONL, quality JSONL and report were produced under
`artifacts/phase03/benchmark/quick-20261201T092025Z-e861cfea/`.

## 27. Tests and coverage

PASS. `41 passed`; Ruff lint and format checks pass. Coverage is 79% (2,067/2,632 statements), with
real end-to-end evidence used for critical lifecycle behavior rather than treating coverage as the
gate.

## 28. Packaging

PASS. Final wheel SHA-256 is
`13e6ed83c3fcf1656f7cebd7b5d11b570c355b78896008fd8ab50e0af8e1b951`; sdist SHA-256 is
`1e9c071afecae0f608b99cbe6b721f8691bde03be09d654132bfd089b3616f27`. The wheel includes the JSON
catalog but no runtime binary, model, cache, research dataset or experiment artifacts.

## 29. Dependencies

No new dependency was added. Runtime management uses the standard library, existing HTTPX,
Pydantic and psutil.

## 30. Gate checklist

| Criterion | Status | Evidence |
|---|---|---|
| Clean installation | PASS | clean wheel venv + isolated cache |
| Real inference | PASS | clean-installed CLI returned `ok` |
| Real cancellation | PASS | owned PID stopped; reload succeeded |
| Corrupted artifact/binary rejection | PASS | integration + unit tests |
| Rollback | PASS | active metadata restored and verified |
| Offline cache reuse | PASS | loopback-only monitored run |
| Health, timeout, crash cleanup | PASS | real and controlled tests |
| Benchmark Engine preserved | PASS | 10/10 regression runs |
| Tests/lint/build | PASS | 41 tests, Ruff, wheel/sdist |
| Roadmap unchanged / Phase 4 not started | PASS | repository diff review |

## 31. Known limitations

Only Linux x86_64 CPU was tested. The artifact is locally built, not upstream signed. No catalog
network download is offered. Cancellation restarts the server. GGUF metadata parsing is bounded.
Memory estimation is low-confidence. Stale install locks require manual review. No automatic
runtime/model performance selection or tuning exists.

## 32. Changed files

Runtime schemas/errors/cache/registry/installer/manager, GGUF inspection, llama.cpp adapter,
CLI, validation scripts, tests, catalog, specifications, project documentation and Phase 3 evidence.

## 33. Roadmap compliance

`MASTER_ROADMAP.md` and `planning/` were not changed. AutoTune, recommendations, extra engines,
model downloads, GPU planning and all Phase 4+ features remain absent.

## 34. Final status

**GO** for Phase 3 on the tested Linux/CPU scope.

## 35. Next step

The roadmap names Phase 4 — Automatic Inference Tuning. It is not started and requires separate
owner authorization.
