# ADR-0027: close Phase 11 memory optimization research as experimental-only

## Context

Phase 11 implemented a conservative estimator, admission bridge and explicit
Large Model Mode. The owner authorized isolated real CPU calibration with the
approved Qwen GGUF and pinned llama.cpp runtime.

## Decision

Accept the safety software and runner-specific calibration, but classify the
memory-optimization hypothesis as **RESEARCH NO-GO — EXPERIMENTAL ONLY**.
`mmap` shifted memory toward file-backed mappings yet raised measured RSS/PSS
at both tested contexts. The production estimator also correctly refuses to
estimate unknown KV dimensions, so it cannot automatically admit this artifact
or activate Large Model Mode from incomplete architecture data.

No automatic memory profile, KV-cache quantization, paging, eviction or
offload capability is enabled by this decision. Existing explicit safe
admission behavior remains in force.

## Evidence

GitHub Actions run 47694442580 completed the frozen `phase11-mmap-memory-v2`
protocol with independent context-2048 validation and zero underestimates by
the **legacy low-confidence allowance**. It did not calibrate or validate the
new structured `MemoryEstimator`: verified KV dimensions were unavailable, so
that estimator correctly failed closed. See `docs/reports/PHASE_11_REPORT.md`
and its sanitized raw measurement file. The result is specific to that
GitHub-hosted CPU runner and does not imply a result on the developer host or
GPU configurations.

## Consequences

Phase 5R, Phase 8 and Phase 9 gates are not changed. Future work must obtain
verified architecture metadata and independently demonstrate memory or
execution-success improvement before promotion of any memory optimization.
Large Model Mode must additionally have measured throughput meeting its
explicit threshold before it can claim throughput feasibility.
