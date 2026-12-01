# AutoTune Protocol v1

## Purpose

AutoTune measures execution configurations for one already-selected local model. It does not choose
or download a model. It is research-only. A candidate may be cached only after an independent
validation run, but is used by `adaptive run` only when the user explicitly requests `--profile`;
otherwise Adaptive keeps its default configuration.

## Pipeline

1. Capture the stable hardware fingerprint and a fresh resource snapshot.
2. Hash the model and runtime and record runtime/driver evidence.
3. Generate only configurations supported by verified capabilities and the requested context.
4. Reject incompatible or conservatively memory-inadmissible candidates before execution.
5. Measure the Adaptive default, then run a bounded search on development workloads.
6. Select a candidate without consulting holdout results.
7. Re-measure baseline and candidate on independent workloads with randomized blocks.
8. Apply quality, error-rate, memory, TTFT, practical-effect and uncertainty gates.
9. Cache an integrity-protected profile only if every gate passes.

The Phase 4 frozen criterion requires at least 5% median decode improvement and a bootstrap 95%
speedup interval whose lower bound exceeds 1.05. Quality may not decrease, observed peak RAM may
not rise by more than 10%, TTFT may not regress by more than 20%, and validation errors reject the
candidate. Criteria are frozen before results are inspected.

## Budgets and safety

Quick, Standard and Deep modes bound search trials, validation repetitions and intended wall time.
Trials are sequential; the engine never keeps multiple model copies resident. Runtime workload
timeouts, conservative memory admission, process ownership and loopback-only transport are reused
from Phases 2 and 3. A missing metric is not treated as proof: in particular, absent quality evidence
fails profile activation.

The time budget is checked between bounded benchmark units. It is not a hard real-time process
deadline, so one already-started workload can finish at its own timeout. Cancellation terminates the
owned llama-server using the Phase 3 lifecycle contract.

## Reproducibility

Every experiment stores immutable workload/configuration manifests, hashes, seeds, environment,
append-only runs, raw responses, quality records and resource samples. Search and independent
validation are separate experiment directories. Interrupted directories remain evidence and are
never silently resumed as if complete.

## Limits

Phase 4 was validated only on Linux x86_64 CPU with llama.cpp and two local GGUF models. GPU,
Windows, macOS, affinity, NUMA policies, reduced KV precision and energy optimization remain
unverified. Statistical acceptance applies only to the recorded model/runtime/hardware/workload key.
The tested Phase 4 candidates did not establish acceleration: the confirmatory gate accepted 0/4
hypotheses. No automatic application or production acceleration claim is permitted from this phase.
