# Phase 12 Quantization Toolkit protocol

Status: implementation in progress; research evidence is not a release claim.

## Frozen scope

The pilot is Linux x86_64 CPU with the pinned llama.cpp source/runtime
`a300a9c33462f23d9d61e951650d249486f2b0f6` and the Qwen2.5-0.5B-Instruct
source revision `7ae557604adf67be50417f59c2c2f167def9a775`. The source must be
FP16/BF16 or FP32; the existing Q4 artifact is a comparison baseline only and
must never be used as a conversion source.

The first path is HF safetensors → F16 GGUF → Q4_K_M GGUF, followed by loading
and inference through the existing llama.cpp adapter. Q8_0 and IQ4_XS remain
explicit candidates, not verified capabilities, until they have equivalent
artifact and runtime evidence.

## Frozen quality and resource gates

Before collecting results, the candidate must meet all of the following:

* perplexity increase no greater than 10% against the same-model F16 GGUF;
* held-out task score no lower than five percentage points;
* valid GGUF metadata, checksum and loadability through the existing runtime;
* no crossing of the 512 MiB safety reserve;
* raw size, cold/warm latency, decode rate and peak memory recorded for every
  candidate; lower bitness is not assumed to be faster.

The held-out corpus and prompts are separate from conversion inputs and are
recorded with source, license, revision and SHA-256. Results include raw JSON,
tool identity, source identity, environment and command arguments. A candidate
that fails a quality gate remains research-only and is not registered as a
default model.

## Reproducibility and rollback

Conversion is staged to a temporary output, verified, and atomically activated.
Registry updates occur in a transaction and restore the prior bytes on failed
quality, load or integrity checks. Interrupted or corrupt outputs are removed;
the existing model and runtime activation remain unchanged. No model weights,
runtime binaries or downloaded datasets are committed to this repository.
