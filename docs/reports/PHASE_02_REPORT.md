# Phase 2 — Benchmark Engine Report

Date: 2026-12-01

Host scope: validated Linux x86_64 CPU host

Model: Qwen2.5-0.5B-Instruct Q4_K_M, SHA-256
`6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653`

## Outcome

**GO for Phase 2 on the tested local Linux/CPU scope.** The engine executes real workloads through
the existing `RuntimeAdapter`, records provenance and invalid runs, separates client and runtime
timing, samples resources, runs bounded desktop sentinels, applies deterministic quality checks,
computes uncertainty, compares compatible configurations and regenerates reports from JSONL. No
Phase 3 work was started.

## Main randomized baseline

Experiment: `quick-20261201T085420Z-ede7eb67`. Protocol: two warmups/configuration, ten measured
repetitions for each of three quick workloads/configuration, and five process-cold runs/configuration.
All 74 runs completed; 60 are comparable warm runs and ten are cold runs.

| Metric (median) | 2 threads | 4 threads | Change |
|---|---:|---:|---:|
| llama.cpp decode, tok/s | 36.36 | 55.45 | 1.525x |
| request latency, s | 0.624 | 0.400 | -35.9% |
| client TTFT, s | 0.0515 | 0.0423 | -17.9% |
| observed peak process-tree RSS | 530.5 MB | 530.9 MB | +0.07% |

The bootstrap 95% mean CI for runtime decode was 35.95–36.71 tok/s at two threads and
54.68–55.99 tok/s at four. A paired bootstrap over matching workload/repetition runs gives a
median decode speedup CI of 1.486–1.567x. The 60 measured warm runs processed 3,100 prompt tokens
and generated 2,620 tokens: 1,550 prompt and 1,310 generated tokens per configuration. This
describes this model/runtime/host only.

## Cold, context, quality, desktop and overhead

- Median process-cold model load across ten runs was 0.656 s.
- Four-thread prefill medians were 49.64 tok/s (128-target workload), 48.69 (512), 38.31 (1024)
  and 25.41 for the actual 3777-token long prompt at `n_ctx=4096`.
- Five attempts of that long prompt at `n_ctx=2048` remain recorded as HTTP 400
  `exceed_context_size_error`; the corrected experiment did not replace them.
- Five sentinel decode runs had median scheduling delay 0.097 ms, maximum 0.164 ms and zero missed
  intervals. Median inference latency was 1.829 s versus 1.761 s in the no-sampler control and
  1.785 s in the main sampled baseline. These small samples are descriptive only.
- Five no-sampler controls produced 55.36 tok/s median versus 54.35 tok/s in the ten-run sampled
  baseline. Different run windows prevent precise causal attribution of overhead.
- The tiny model often ignored exact-output instructions. Strict arithmetic and JSON evaluators
  failed those outputs; the evidence was not repaired with permissive judging.

## Engineering validation

- 31 tests passed; Ruff passed.
- Total line coverage was 80% (1,545/1,927 statements). The percentage fell from Phase 1's 88%
  because Phase 2 added 778 production statements, especially real runner/reporting paths, while
  the absolute covered count increased from 1,011 to 1,545. Real experiments exercised additional
  paths but are intentionally not substituted for unit coverage. Wheel (53 KB) and sdist (81 KB)
  built offline with the declared
  Hatch backend. A fresh temporary environment installed the wheel and its declared dependencies;
  `adaptive benchmark list --suite quick` succeeded.
- A post-install real GGUF regression returned `ok` through llama.cpp: 34 prompt tokens, two output
  tokens, 0.260 s elapsed and 50.64 runtime tok/s.
- Corrupt JSONL, overwrite prevention, randomized blocks, bootstrap summaries, compatibility
  guards, sampler shutdown, sentinel cleanup and evaluator failure paths are tested.
- Incomplete development experiment directories remain as audit evidence; completed runs are
  identified by their manifests.

## Limitations

- Only one model, one llama.cpp build and one Linux CPU host were tested.
- Target input-token labels are approximate; runtime token counts are authoritative.
- Stream chunks may contain several tokens, so exact token ITL is unavailable.
- Periodic sampling can miss instantaneous peaks; energy was unavailable.
- Concurrency above one, GPU, repeated-prefix cache and cross-runtime comparisons are unvalidated.
- Small-sample tail percentiles are exploratory or omitted; quality checks are deliberately narrow.

Raw evidence is under `docs/reports/artifacts/phase02/`. The roadmap PDF was not modified.
