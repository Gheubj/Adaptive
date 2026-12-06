# Phase 10 — Advanced Decoding & Caching

## Status

**PHASE 10 BLOCKED — RESEARCH WORKFLOW IS NOT DISPATCHABLE FROM THE UNMERGED PR**

## Implemented boundaries

- Compatibility records cover draft-model, n-gram, prompt lookup, EAGLE, MTP,
  DFlash, prefix/radix caching, chunked prefill, continuous batching, optimized
  attention and CUDA graphs.
- The baseline registry verifies only standard decoding. Every other technique
  remains unknown until exact runtime/model/tokenizer evidence exists.
- Compatibility and profitability are separate permissions. A verified
  capability may permit a bounded experiment, but automatic enablement also
  requires a matching reviewed evidence record for the exact runtime binary,
  model, workload and configuration fingerprints.
- The controller falls back for low acceptance, missing speedup, a mismatched
  record or any quality uncertainty. It does not alter sampling parameters.
- Prefix-cache metadata is bounded, session/model/template isolated and has
  explicit invalidation. It does not imply runtime cache support.

## Prepared real experiment

`phase10-decoding-research.yml` is a manually triggered, isolated GitHub-hosted
Linux workflow. It reuses the previously approved Qwen GGUF and pinned
llama.cpp / ik_llama.cpp revisions, creates temporary runner-only swap, builds
with one job, verifies the model hash, probes runtime flags, and uploads only
sanitized evidence.

The experiment performs eight AB/BA pairs of standard and n-gram lookup
decoding when the pinned executable accepts both lookup flags. It records token
counts, TTFT, TPOT, prefill/decode rates, end-to-end latency, output hashes and
non-empty quality checks. Prompt lookup and runtime prefix caching remain
disabled unless a reviewed runtime-level interface is both detected and
activated successfully.

No real measurement is recorded yet. GitHub returned HTTP 404 when dispatching
the new workflow from this PR branch: GitHub Actions exposes `workflow_dispatch`
only for workflow definitions already present on the default branch. Merging is
not authorized, so placing this workflow on `main` solely to run it would violate
the release restrictions. This is an infrastructure limitation, not evidence
that an optimization works or fails.

## Retained gate

Phase 10 may report GO only after real end-to-end acceleration, unchanged
sampling and quality, and verified adaptive fallback. Phase 8 and 9 gates stay
unchanged under ADR-0024.
