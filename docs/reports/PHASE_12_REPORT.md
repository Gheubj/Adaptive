# Phase 12 Quantization Toolkit report

Status: **RESEARCH NO-GO** for promotion of the pilot profile. The conversion
pipeline and artifact checks are functional, but the proposed task-quality gate
did not pass. The generated model remains an opt-in research artifact outside
the repository; no model weights are published.

## Scope and provenance

The experiment ran on Linux x86_64 CPU with the existing llama.cpp checkout at
`a300a9c33462f23d9d61e951650d249486f2b0f6`. The runtime binary SHA-256 is
`f8f9e4cb6ff38ccfd9e488bd5b4cf5ec5362a7ee97b6f473660d129eef6b1b2f`, the
quantizer SHA-256 is
`0e3c9bb9f609842d12fe9d14ae80ec96643dc3592af7420e376d6fbf38877699`, and the
perplexity binary SHA-256 is
`1feb2b2542bdcfb15f7301b78f90e9d8f5dc3df7c20e0cdb5d0ee48250ecdda6`.

The source was `Qwen/Qwen2.5-0.5B-Instruct` at immutable revision
`7ae557604adf67be50417f59c2c2f167def9a775`, license Apache-2.0. The downloaded
`model.safetensors` was 988,097,824 bytes with SHA-256
`fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe`. The source
weights were BF16 and were converted to F16 GGUF before quantization. The
conversion script SHA-256 was
`297502d115010e97b996e20dc9cdcfc90ee293df9b616259e5a646b64f410630`; the
isolated conversion environment used torch `2.15.0+cpu`, transformers `4.57.6`,
safetensors `0.8.0`, numpy `2.5.5` and PyYAML `6.0.4`.

## Real conversion and load evidence

The actual path was HF safetensors → F16 GGUF → Q4_K_M GGUF. The F16 artifact
was 994,157,056 bytes, SHA-256
`496202ff612406aa4d5df0e6676c48d1ccef166eef8c6f4c8df8d9581baaaecc`. The
generated Q4_K_M artifact was 397,808,128 bytes, SHA-256
`084976f55918bcf618d521f62e6f46ec50648f783ad7b1f0e25af4b8a6f7c2e6`; an
independent repeat produced the identical digest in 5.45 seconds. The existing
Q4 comparison artifact was 491,400,032 bytes, SHA-256
`74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`.

The generated GGUF passed magic/integrity checks, loaded in the pinned runtime,
reported loopback readiness, and returned a real chat response. The execution
manifest was written beside the external artifact and records the exact source,
tool, arguments and output digest. Conversion memory peaked at 984,540 KiB.

## Frozen quality protocol and results

The protocol was fixed before confirmatory measurement: perplexity increase no
greater than 10% and held-out deterministic task score degradation no greater
than five percentage points. These are proposed research thresholds, not
roadmap thresholds. The separate held-out text corpus SHA-256 was
`c57eedcc4d396eea1ecd97389f9fa654514b8cd44fc15a753f53aa1b4d6d0dfb`.

| Candidate | PPL (one 512-token chunk) | Peak RSS | Wall time | Size |
|---|---:|---:|---:|---:|
| Converted F16 baseline | 35.9870 ± 6.93486 | 1,366,416 KiB | 5.29 s | 994,157,056 B |
| Generated Q4_K_M | 37.9244 ± 7.36168 | 817,668 KiB | 3.91 s | 397,808,128 B |
| Existing Q4 comparison | 35.5839 ± 6.89762 | 908,844 KiB | 3.88 s | 491,400,032 B |

Generated Q4 perplexity increased 5.38% and therefore passed the proposed
perplexity limit. However, the four deterministic task prompts scored 1/4 for
the F16 baseline and 0/4 for generated Q4 (−25 percentage points), so the
quality gate failed. The generated Q4 is not eligible for recommendation or
registration as a default model. Lower storage and lower observed RSS are not
treated as a quality or speed victory.

## Implementation and safety

The branch adds fail-closed capability descriptors, a dry-run planner, pinned
tool identity, staged atomic execution, explicit weight/activation/KV precision
fields, quality/Pareto analysis and transactional registry rollback. The 512 MiB
reserve is preserved. AWQ, GPTQ, EXL3, FP8, NVFP4, MXFP4 and importance-aware
quantization remain UNKNOWN/unsupported for this pilot; no unsupported backend
is simulated. The existing runtime, model registry and benchmark components are
reused. No runtime binary, model weight or private data is committed.

The completion gate is therefore **not met**: a real end-to-end path is valid,
but the resulting profile does not pass the frozen task-quality gate. Phase 12
should remain research-only pending a separately authorized quality study.

## Engineering corrections checkpoint

The execution path now requires explicit approval after a current compatible
plan; the plan binds the GGUF source, explicit source precision, trusted tool
SHA-256, pinned source commit and resource checks while preserving the 512 MiB
reserve. Execution rejects malformed input, source/output aliasing, existing
artifact replacement and mismatched plans. Artifact and manifest publication is
staged and rolled back on failure. Quality gates reject non-finite,
out-of-range and negative measurements.

The focused regression set is 14 tests; the full local suite is **263 passed,
1 skipped**. Ruff, formatting, wheel/sdist build and consumer installation
with declared dependencies pass. A deliberately dependency-free `--no-deps`
import failed with the expected missing `pydantic` error and is not counted as
a valid installation.

## Extended-study execution status

An authorized development pilot for Q8_0, Q6_K and Q5_K_M was attempted using
the pinned quantizer digest and source commit. It was not executed because the
previously used external F16 source artifact at
`/tmp/adaptive-phase12-source/qwen2.5-0.5b-f16.gguf` was no longer present;
the repository contains no model weights and no replacement download was
performed. No new candidate quality, memory or performance result is claimed.
The original Q4 result remains the only real candidate evidence and the
recommendation remains **RESEARCH NO-GO**.

## Extended-study checkpoint

The approved source was recovered into the persistent cache
`~/.adaptive/research/phase12` rather than `/tmp`. The immutable safetensors
file is 988,097,824 bytes with SHA-256
`fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe`.
Reconversion with converter SHA-256
`297502d115010e97b996e20dc9cdcfc90ee293df9b616259e5a646b64f410630`,
torch `2.15.0+cpu`, transformers `4.57.6`, safetensors `0.8.0`, numpy
`2.5.5`, PyYAML `6.0.4` and sentencepiece `0.2.0/0.2.1` produced the same
F16 digest `4e55be62ce498816f8cdb739ace3dd4cb61383b6c675616201a508f909425dcc`
and size 994,156,512 bytes. It differs from the historical F16 digest by 544
bytes; changing sentencepiece did not change the result, so the historical
conversion environment is not fully reproducible and the difference remains
documented rather than hidden.

The real CPU development matrix was generated from this recovered F16 source:

| Candidate | Size (bytes) | SHA-256 | PPL pilot (8 chunks) | Peak RSS (KiB) | Task score (100 held-out) |
|---|---:|---|---:|---:|---:|
| F16 baseline | 994,156,512 | `4e55be62...425dcc` | 3.0494 ± 0.14157 | 1,976,044 | 3/100 |
| Q8_0 | 531,067,872 | `8a419949...954d86` | 3.0422 ± 0.14058 | 1,524,188 | 2/100 |
| Q6_K | 505,736,160 | `e174ec5e...19af98` | 3.0625 ± 0.14240 | 1,501,792 | 2/100 |
| Q5_K_M | 420,085,728 | `121032c2...d28495` | 3.0297 ± 0.13969 | 1,417,740 | 2/100 |
| Q4_K_M regenerated | 397,807,584 | `9b9f460b...f21563` | 3.0806 ± 0.14218 | 1,425,096 | 2/100 |

The task scorer had zero HTTP errors and raw per-example JSON is retained in
the persistent cache. The development PPL pilot is not the final confirmatory
PPL gate. More importantly, the F16 baseline achieved only 3/100 on the locked
task evaluator, so the evaluator/model combination fails the preregistered
baseline-competence suitability check. No candidate is eligible for promotion;
the result is **RESEARCH NO-GO**, not a quantization benefit claim.

`scripts/run_phase12_confirmatory.py` provides a portable runner for repeating
the same PPL and task measurements with caller-supplied paths. It publishes no
artifacts and does not alter model registration.

## Final bounded quality validation

The final diagnostic preserved the historical 100-task result. Representative
F16 responses showed verbose reasoning, intermediate-number extraction and
missing terminal markers; the old runner also omitted `finish_reason`. A frozen
development protocol now covers arithmetic, classification, short reading
comprehension, instruction following, structured JSON and factual questions,
with deterministic category scoring, context 2048 and a 256-token budget.

| Candidate | Development score | Decode tok/s |
|---|---:|---:|
| F16 (`4e55be62…425dcc`) | 9/12 (75.0%) | 33.13 |
| Q8_0 (`8a419949…954d86`) | 11/12 (91.7%) | 57.54 |
| Q6_K (`e174ec5e…19af98`) | 10/12 (83.3%) | 57.14 |
| Q5_K_M (`121032c2…d28495`) | 10/12 (83.3%) | 60.88 |
| regenerated Q4_K_M (`9b9f460b…f21563`) | 10/12 (83.3%) | 62.38 |
| official ready-made Q4 (`74a4da8c…d7a9db`) | 10/12 (83.3%) | 64.65 |

The original local Hugging Face model, regenerated F16 and official Q4 answered
the same small sanity prompts consistently; GGUF metadata reports
`general.file_type=1`, tokenizer `gpt2` and the Qwen chat template. This is
compatibility evidence, not a held-out acceptance claim. Two randomized paired
CPU rounds (36 measurements, seed 12) recorded 95% intervals. Mean decode was
F16 31.90±0.90, Q8 55.34±1.79, Q6 54.40±3.36, Q5 57.50±2.47, regenerated Q4
60.54±1.15 and official Q4 59.24±2.35 tok/s. Mean end-to-end latency was
1506.9±824.2, 841.3±451.8, 987.4±515.7, 897.7±454.9, 819.8±418.8 and
637.6±328.7 ms in the same order. No candidate is promoted: the 544-byte F16
history discrepancy remains unresolved and the original held-out gate is not
replaced by development evidence. Final recommendation: **RESEARCH NO-GO /
experimental-only**.

The final engineering correction requires an external current plan, checks
actual output-filesystem space, validates source precision from GGUF
`general.file_type`, rejects zero memory estimates and negative decode rates,
and closes and cleans temporary files on all failure paths. The final local
regression suite is **270 passed, 1 skipped**, with 80% coverage; Ruff,
formatting, wheel/sdist and clean-wheel installation also pass.
