# Adaptive Benchmark Protocol 1.1

Version 1.1 requires numeric evaluators to accept exactly one complete numeric response instead of
extracting the first number from arbitrary text. Historical Phase 2–4 records remain immutable;
reports identify which protocol produced each result.
Multiple-choice evaluators likewise require exactly one complete choice token rather than accepting
arbitrary text beginning with the expected letter.

## Scope

Phase 2 compares explicitly supplied local GGUF configurations. It does not rank unrelated models,
recommend a model, tune the runtime, execute generated code, or use a cloud judge. Development
workloads and holdout workloads are distinct; holdout results are not used to select parameters.

## Reproducibility

Every experiment records the workload checksum, prompt hashes, model SHA-256, runtime identity,
configuration, platform, randomization seed and protocol notes. The main comparison uses two
warmups followed by ten measured repetitions per workload/configuration in randomized blocks.
Process-cold measurements reload the model five times per configuration. Failures and invalid
responses remain in JSONL and are never silently removed.

## Metrics

- TTFT is client time to the first non-empty streamed content chunk.
- TPOT/client decode rate is derived after TTFT when at least two generated tokens exist.
- Runtime prefill/decode metrics come from llama.cpp and remain separate.
- Chunk intervals are observable HTTP content intervals, not exact token ITL.
- Memory is periodically observed process-tree RSS/PSS and system availability.
- Quality uses frozen deterministic evaluators; open text is marked unevaluated.
- Desktop impact uses an independent spawned CPU sentinel and bounded temporary-directory probes.

Median, mean, standard deviation, coefficient of variation, bootstrap 95% confidence intervals and
exploratory percentiles are reported. P95/P99 from small samples are explicitly limited or omitted.

## Storage and comparison

Manifests are atomic JSON. Runs, samples and quality records are append-only schema-versioned JSONL
with fsync after every record. Reports can be regenerated from saved data. A direct speedup is
refused when configuration workload sets differ. Cross-machine, cross-model and cross-runtime
results require manual provenance review.
