# Phase 10 — Advanced Decoding & Caching

## Status

**SOFTWARE FOUNDATION COMPLETE — REAL ACCELERATION VALIDATION PENDING**

## Implemented boundaries

- Compatibility records cover draft-model, n-gram, prompt lookup, EAGLE, MTP,
  DFlash, prefix/radix caching, chunked prefill, continuous batching, optimized
  attention and CUDA graphs.
- The baseline registry verifies only standard decoding. Every other technique
  remains unknown until exact runtime/model/tokenizer evidence exists.
- The controller falls back for low acceptance, missing speedup or any quality
  uncertainty. It does not alter sampling parameters.
- Prefix-cache metadata is bounded, session/model/template isolated and has
  explicit invalidation. It does not imply runtime cache support.

## Real experiment

No Phase 10 real benchmark is recorded. No model, runtime or paid resource was
acquired on this branch. The CPU-first frozen protocol is in
`docs/DECODING_SPEC.md`; it requires an approved GGUF, identical sampling,
randomized paired blocks and independent confirmation before any claim.

## Retained gate

Phase 10 may report GO only after real end-to-end acceleration, unchanged
sampling and quality, and verified adaptive fallback. Phase 8 and 9 gates stay
unchanged under ADR-0024.
