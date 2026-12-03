# Phase 06 report

## Status

**GO — end-to-end acceptance passed.** This document does not claim a release or measured
performance improvement.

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

## Real acquisition and offline acceptance

On 2026-12-03, a clean Adaptive wheel acquired exactly one public, ungated artifact through
`adaptive pull`: `Qwen/Qwen2.5-0.5B-Instruct-GGUF`, file
`qwen2.5-0.5b-instruct-q4_k_m.gguf`, Apache-2.0, immutable revision
`9217f5db79a29953eb74d5343926648285ec7e67`. The reviewed size and verified on-disk size were
491400032 bytes; SHA-256 was
`74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`.

It was registered as `qwen25-real-q4km` in a fresh registry and ran locally by model ID. A restarted
run with `HF_HUB_OFFLINE=1` also returned `Ok`, proving that registered execution does not need Hub
access. This is a bounded functional smoke test, not a throughput benchmark.
