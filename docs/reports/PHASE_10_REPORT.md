# Phase 10 — Advanced Decoding & Caching

## Decision

**PHASE 10 RESEARCH NO-GO — EXPERIMENTAL ONLY.**

The GitHub-hosted CPU experiment observed a substantial warm server-side prefix-cache latency reduction. A final controlled confirmation restored deterministic output equivalence, but the approved runtime does not expose cached-token reuse telemetry. Adaptive therefore does not enable this optimization generally or claim a Phase 10 acceleration GO.

## Reproducible experiment

GitHub Actions [run 47663586976](https://github.com/Gheubj/Adaptive/actions/runs/47663586976) executed `phase10-decoding-cpu-v2` at commit `6e340790d232c3b21073583598221b3cd3deeb5a`. The GitHub-hosted Linux x86_64 runner had 4 CPUs, 14.66 GiB available RAM, 5 GiB temporary runner-only swap and 82.7 GiB free disk.

It built pinned llama.cpp `a300a9c33462f23d9d61e951650d249486f2b0f6` at one job; server SHA-256: `007b149ec0234801bfcf831ba31bbf9df5d1bf569b03e627ba530e7a010816e5`. The reviewed Qwen GGUF was hash-verified. Every workload used context 2048, one thread, temperature 0, seed 3407 and max 32 tokens.

The protocol ran eight randomized AB/BA pairs and two confirmation pairs. It compared a fresh standard request with a same-prefix warm request using llama.cpp's request-level `cache_prompt`. Peak process-tree RSS was 600.5 MiB. This is a warm prefix-cache measurement, not speculative decoding.

The earlier run 47648351069 built both approved runtimes and found neither `--lookup-ngram-min` nor `--lookup-ngram-max`; n-gram and a distinct prompt-lookup interface remain unverified and disabled.

## Results

Values are standard end-to-end seconds minus warm-cache seconds; positive favours the cache. Intervals are paired normal 95% CIs.

| Workload | Pairs | Difference, seconds (95% CI) | Exact output hashes | Confirmation |
|---|---:|---:|---|---:|
| Repetitive | 8 | 0.323 (0.303, 0.343) | **No** | 0.345 (0.331, 0.360), no |
| Shared document prefix | 8 | 0.333 (0.316, 0.351) | Yes | 0.349 (0.300, 0.398), yes |
| Long prompt | 8 | 1.141 (1.120, 1.162) | Yes | 1.161 (1.052, 1.271), yes |
| General | 8 | 0.324 (0.307, 0.342) | Yes | 0.322 (0.294, 0.351), yes |

## Final cache-isolation confirmation

Actions [run 47666272057](https://github.com/Gheubj/Adaptive/actions/runs/47666272057)
used protocol `phase10-decoding-cache-confirmation-v3`. It compared separate
fresh processes for cold standard, repeated standard with `cache_prompt=false`,
and repeated prefix-cache with `cache_prompt=true`, with identical model,
sampling, context and thread budget. It used eight randomized paired blocks for
the repetitive and shared-document workloads plus two confirmation blocks.

Mean end-to-end times were 1.895 s cold standard, 1.898 s warm standard and
1.578 s warm cache. The cache-minus-warm-standard paired benefit was 0.278 s
(95% CI 0.253–0.304) for repetitive and 0.361 s (0.331–0.391) for the shared
document. Both confirmation intervals excluded zero. All paired cache/standard
outputs and all repeated-standard outputs were exactly equal; no first
divergence was observed. Exact text equivalence is a reproducibility result,
not a general task-quality proof. Separately, the predefined repetitive task
criterion (eight requested repetitions) was satisfied in every final sample.

The server API did not return a cached-token count, slot reuse counter, token
IDs, or equivalent cache telemetry. The test therefore verifies exact generated
text, not an internal token-by-token trace. Timing alone cannot verify the
internal mechanism, so this is evidence of a cache-associated result, not
sufficient evidence for automatic deployment.

Generated token counts were recorded for every request: 32 repetitive/shared, 26 long-prompt and 24 general. Decode throughput remained about 37–41 tokens/s; the observed benefit came from prefill/TTFT. Speculative acceptance telemetry is unavailable from this runtime API.

## Boundaries and gate

- `cache_prompt` is sent only after explicit runtime configuration; its default remains `false`.
- The controller stores evidence per exact workload/configuration fingerprint. It activated only the verified shared-prefix fingerprint and fell back to standard decoding for deliberately unprofitable telemetry.
- No evidence is generalized to a different prompt, model, binary, hardware or configuration.
- Sanitized raw JSONL, build identity, environment manifest, controller trace
  and statistical analysis are retained in
  `docs/reports/artifacts/phase10-confirmation-v3/` and GitHub research
  artifacts; no model, source tree, cache, swap file, secret, username or
  local path was retained.

| Requirement | Status |
|---|---|
| Real runtime-level prefix-cache activation | PASS |
| Eight paired blocks and independent confirmation | PASS |
| Frozen sampling, tokens, RSS and uncertainty | PASS |
| Exact production evidence selection and fallback | PASS |
| Unchanged quality in final controlled confirmation | PASS |
| Verified cached-token reuse telemetry | **FAIL** — runtime API does not expose it |
| Safe automatic general enablement | BLOCKED by missing mechanism telemetry |
| Original Phase 10 acceleration gate | **NO-GO** |

This runner-specific result must not be extrapolated to other hardware or models. Phase 8 and Phase 9 gates remain unchanged.
