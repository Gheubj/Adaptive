# Changelog

All notable public-facing changes are documented here. This is a development snapshot, not a
published release.

## 0.3.0a1 — Foundation & Experimental AutoTune (unreleased alpha)

- Rebooted the active project as local-first Adaptive.
- Added hardware profiling, capability evidence, resource snapshots, and microbenchmarks.
- Added reproducible benchmarking, statistical comparison, resource measurements, and quality
  evaluation.
- Added managed llama.cpp runtime integrity checks, lifecycle management, streaming, cancellation,
  offline reuse, and rollback.
- Added experimental AutoTune search, Pareto profiles, independent validation, and safe fallback.
- Fixed numeric and multiple-choice evaluator full-response semantics.
- Closed Phase 4 as GO / RESEARCH NO-GO: confirmatory speedup was not established.
- Verified Linux x86_64 CPU with llama.cpp and local GGUF only.

Known limitations: no validated GPU or non-Linux support, no model downloading or recommendation,
no multi-runtime or multi-GPU support, and no guaranteed AutoTune speedup.
