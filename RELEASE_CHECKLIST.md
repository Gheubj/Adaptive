# Adaptive through Phase 4 Release Checklist

Publication is not authorized by this checklist.

- [x] Approved Master Roadmap 2.0 preserved in the repository.
- [x] Baseline commit and test results recorded.
- [x] Recoverable local legacy branch created.
- [x] Old cloud/routing/research components excluded from active package.
- [x] Product, CLI, distribution, and import naming reviewed for conflicts.
- [x] Required dependencies reduced to HTTPX, Pydantic, and psutil.
- [x] Public HTTP server and Python API client removed from active package.
- [x] Apache-2.0 LICENSE preserved without relicensing.
- [x] Runtime dependency and external artifact notices updated.
- [x] Active unit and integration tests pass on available Python 3.12; CI retains Python 3.11/3.12.
- [x] CLI doctor/hardware/models/run smoke tests pass.
- [x] Real local GGUF inference succeeds and is documented.
- [x] Timeout, crash, streaming, unload, and configuration tests pass.
- [x] Wheel and sdist build and wheel installs cleanly in a new environment.
- [x] Wheel/sdist contain no cloud code, research data, weights, caches, secrets, or vendor binary.
- [x] Final secret scan is clean.
- [x] Final diff and documentation links are reviewed.
- [x] Runtime installation requires explicit approval and uses an isolated cache.
- [x] Pinned archive and executable checksums, probe, safe extraction and activation pass.
- [x] Real streaming cancellation, cleanup, reload and offline reuse pass.
- [x] Corrupted candidates are rejected and rollback preserves a verified runtime.
- [x] Final wheel includes the artifact catalog but no runtime binary, model or cache.
- [x] Phase 3 report distinguishes local-build integrity from upstream authenticity.
- [x] AutoTune search and independent validation evidence are stored separately.
- [x] Search winner is rejected when practical-effect/uncertainty gates fail.
- [x] Missing quality evidence cannot activate a profile.
- [x] Corrupt, stale, incompatible or memory-inadmissible profiles are ignored.
- [x] Explicit user execution configuration and `--no-profile` override cached tuning.
- [x] Ordinary `adaptive run` never applies an experimental profile automatically.
- [x] Profile use requires explicit `--profile`; rejected profiles remain unavailable.
- [x] Evaluator positive, negative, malformed and boundary controls pass under protocol 1.1.
- [x] Frozen Qwen/SmolLM2 sanity evidence is diagnostic only and preserves the research NO-GO.
- [x] Optuna TPE is optional and the dependency-free failure path is tested.
- [x] No unverified GPU, energy, affinity or cross-platform claim is made.
- [ ] Owner decides whether and where to publish; no automatic publication.
