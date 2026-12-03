# Phase 06 report

## Status

**IN PROGRESS — software acceptance under development.** This document does not claim a release,
real download, or measured performance improvement.

## Implemented safety foundations

- Official `huggingface_hub` integration is declared as a package dependency.
- Bounded search, metadata extraction, immutable revision requirement, GGUF discovery, and SafeTensors
  recognition are implemented.
- The current llama.cpp execution path excludes non-GGUF artifacts.
- Pulling requires explicit confirmation, performs disk preflight, verifies available SHA-256 values,
  validates the GGUF header, and atomically updates the existing registry only after validation.
- Local GGUF import calculates and records SHA-256 provenance.

## Evidence still required before Phase 6 GO

- Complete mocked acceptance matrix, including resume/deduplication and gated-account failure paths.
- Bounded live Hugging Face metadata lookup (no model download).
- A real existing-local-model offline inference smoke test.
- Full regression, packaging, clean-installation, and Python 3.11/3.12 CI evidence.

## Bounded live metadata evidence

On 2026-12-03, one public metadata lookup through the official client completed for
`ggml-org/gemma-3-1b-it-GGUF`. It resolved immutable revision
`f9c28bcd85737ffc5aef028638d3341d49869c27`, reported three GGUF files, and reported the
repository as not gated. No artifact content, model weights, or repository code was downloaded or
executed. This verifies metadata transport only, not acquisition or model execution.

## Existing-local execution evidence

On 2026-12-03, an existing local Qwen2.5 0.5B Q4_K_M GGUF was run through an existing local
llama.cpp runtime with `Reply with exactly: ok` and a two-token limit. It returned `ok` in
0.243 seconds (34 prompt tokens, 2 generated tokens, 59.46 reported tokens/s). This is a bounded
single-host smoke test, not a benchmark or a claim about downloaded Hub artifacts.

Phase 5R remains deferred under ADR-0019 and is unaffected.
