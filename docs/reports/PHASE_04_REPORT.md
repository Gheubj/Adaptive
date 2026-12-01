# Phase 4 — Automatic Inference Tuning

## Decision

**Preliminary result, superseded by `PHASE_04_FINAL_VALIDATION.md`: infrastructure worked, but the
final roadmap status is NO-GO.**

The engine implemented the required safe fallback: the search winner failed independent validation,
was not cached, and Adaptive retained its default. This is not a claim that Adaptive accelerates all
workloads or that the selected candidate is generally optimal.

## Scope and preflight

Phase 3 was checkpointed as `f710be6` before Phase 4 work and branch
`codex/adaptive-phase4` was created. Its gate was repeated: clean wheel installation, real GGUF
inference, cancellation, corrupt-binary rejection, rollback, offline cache reuse, orphan cleanup and
Benchmark Engine regression passed. The approved `MASTER_ROADMAP.md` was unchanged. The user-owned
`planning/` directory was not modified or staged.

Validated host: AMD Ryzen 5 PRO 6650U (6 physical/12 logical cores), Linux x86_64, CPU llama.cpp
commit `a300a9c`, Qwen2.5-0.5B Q4_K_M and an additional SmolLM2-1.7B Q4_K_M. AMD GPU presence was
detected, but compute remained unverified, so no GPU candidate or GPU experiment was run.

## Implementation

The `adaptive_local.optimization.autotune` package adds:

- strict schemas for candidates, budgets, trials, decisions and cached profiles;
- capability- and context-aware CPU search-space generation;
- compatibility, memory, trial, wall-time and cancellation admission primitives;
- Speed, Balanced, Desktop and Energy objectives with explicit missing-data behavior;
- hardware heuristic, seeded random, optional Optuna TPE and successive-halving strategies;
- a Benchmark Engine evaluator, Pareto frontier, independent validator and explanation layer;
- atomic integrity-protected cache with hash/fingerprint/context/RAM invalidation;
- `adaptive tune`, `adaptive compare`, and `adaptive explain`;
- validated-profile application in `adaptive run`, with CLI/config priority and `--no-profile`.

llama.cpp configuration support was extended for batch threads, batch/microbatch, mmap/load mode,
NUMA and representable affinity. Only the parameters admitted by verified Phase 4 capabilities were
searched.

## Frozen protocol

The protocol was frozen before experiments in
`docs/reports/artifacts/phase04/frozen_experiment_manifest.json`. Search used only
`standard.programming`; `quick.decode64` plus `holdout.numeric` were reserved for independent
validation. Acceptance required at least 5% median improvement, bootstrap 95% CI lower bound above
1.05, no quality loss, no errors, at most 10% observed RAM increase and at most 20% TTFT regression.
Holdout data was not used for candidate choice or hyperparameter changes.

Search covered threads `{1,2,4,5,6,12}` and batch/ubatch pairs `{2048/512,512/128}`. Runtime default,
Adaptive default (6 threads) and a manual 4-thread baseline were recorded. All real runs used one
resident model at a time; no deliberate OOM was attempted.

## Search and strategy comparison

The one-repetition development search selected 5 threads with batch/ubatch 2048/512. Its Balanced
objective was 1.238 relative to the Adaptive baseline. This large low-fidelity result was explicitly
treated as a hypothesis.

Four strategies were compared on the same real measured candidate table with seeds 3407, 1729 and
8675309. Hardware heuristic is deterministic; random search, TPE and successive halving retained
their seeded selection order. TPE selected the low-fidelity winner in two of three seeds; one seed's
8-trial budget missed it. Strategy replay avoids pretending repeated lookup values are new inference
measurements. Optuna is optional; the core package reports a clear dependency error when absent.

## Independent validation

Ten randomized repetitions were run for each of four configurations on two independent workloads.

| Configuration | Median decode tok/s | Speedup vs Adaptive | 95% bootstrap CI | Decision |
|---|---:|---:|---:|---|
| Adaptive default, 6 threads | 60.17 | 1.000x | reference | retained |
| Search winner, 5 threads | 59.60 | 0.990x | 0.975–1.058 | reject |
| Manual, 4 threads | 54.95 | 0.913x | 0.867–1.005 | reject |
| llama.cpp runtime default | 15.48 | 0.257x | 0.136–0.334 | reject |

The apparent search gain did not generalize. The 5-thread candidate was 0.96% slower in the primary
validation aggregate; its confidence interval crossed both parity and the acceptance threshold.
No optimized profile was saved.

## Workload sensitivity and quality

Three-repetition sensitivity measurements showed that the same 5-thread configuration was not
uniformly better:

| Workload | Adaptive 6 threads | Candidate 5 threads | Observed ratio |
|---|---:|---:|---:|
| extended.decode256 | 56.97 | 60.76 | 1.067x |
| extended.prefill1024 | 35.56 | 40.30 | 1.133x |
| quick.decode64 | 33.43 | 25.12 | 0.751x |
| standard.prefill512 | 44.60 | 34.38 | 0.771x |

These are real repeated observations but only three repetitions, not profile-acceptance evidence.
They satisfy the roadmap's requirement to demonstrate measurable improvement in some scenarios and,
simultaneously, show why workload-specific profiles need stronger validation.

The five-task quality suite produced an aggregate score of 0.0 for both configurations: this tiny
model failed every strict expected-output check. Thus there was no measured quality drop, but there
is also no claim of adequate task quality. Raw outputs and per-run quality records are preserved.
Missing quality evidence now fails activation rather than passing silently.

For `extended.decode256`, median latency fell from 4.741 s to 4.486 s. Using the full 603.1 s
experiment cost gives a scenario-only break-even estimate of about 2,371 comparable requests. Since
the aggregate independent gate failed, this estimate is descriptive and does not justify activation.

## Additional model and resource evidence

On SmolLM2-1.7B, 5 threads measured 20.47 tok/s versus 19.93 tok/s for 6 threads (1.027x), with a
wide 95% interval of 0.696–1.183. This is not a confirmed improvement and was not activated.

Observed memory remained close between the Qwen baseline and candidate (approximately 528 MB in
the quality run). Desktop sentinel measurements were captured in sensitivity runs. Host energy
telemetry was unavailable, so Energy profile selection was disabled rather than estimated. Safe
synthetic admission tests cover trial, time, cancellation and memory rejection; runtime workload
timeouts and owned-process cleanup are inherited from the real Phase 3 gate.

## Budgets, cache and fallback

Quick, Standard and Deep define progressively larger trial and validation budgets. The discrete
frozen experiment used a bounded exhaustive low-fidelity table and replayed 4/8/12-trial views for
representative budget analysis. Search runs are never reused as independent validation.

Cache round-trip, corruption rejection, insufficient-RAM rejection and key invalidation are tested.
Explicit CLI values and explicit config files override automatic profile application; an explicitly
requested profile may be selected deliberately, and `--no-profile` always wins. The real quick
controller independently rejected a different candidate by 12.3% and printed `fallback to default`,
providing a second real no-improvement path.

## Interruptions and evidence handling

The first frozen validation was interrupted after search. Its partial directory was retained and was
not treated as complete. The completed search directory was reused read-only; a fresh independent
validation directory was created. This distinction is recorded by the `frozen-resumed` paths and the
experiment script's explicit `--resume-search-dir` option.

## Tests and limitations

Unit coverage includes dynamic search, invalid combinations, budgets, missing metrics, all search
strategies, Pareto selection, validation/fallback, cache corruption/invalidation and configuration
priority. Final build, clean-install, packaging-content and real wheel smoke results are recorded in
the final verification section below.

Final verification on Python 3.12: 50 tests passed; total statement coverage was 76%; Ruff and
format checks passed; `git diff --check` passed. The clean wheel environment reported
`adaptive 0.3.0a1`, imported AutoTune, displayed the tuning CLI, and completed real Qwen inference
with the exact response `ok` (2 generated tokens, 62.91 tok/s in that smoke run). The clean core
installation also produced the intended clear error when optional Optuna was absent.

| Build artifact | Bytes | SHA-256 |
|---|---:|---|
| `adaptive_local-0.3.0a1-py3-none-any.whl` | 88,586 | `456e1f246bdd6c4b484cb046671068544137fed2ff28afd70fe93982c3d57e99` |
| `adaptive_local-0.3.0a1.tar.gz` | 124,284 | `d85088f9fe856d2c0001c7f0a09df0b70b970b4d51be1e3738309cc7dfe8276a` |

Both archives contain 17 AutoTune package files and no model weights, runtime binary, `planning/`,
profile cache, `.env`, or Python cache entry. The first isolated build attempt failed only because
network access was unavailable for fetching Hatchling; the authorized retry used Hatchling 1.33.0
and succeeded. No package was published.

Remaining limitations:

- one Linux x86_64 CPU host and one llama.cpp build;
- no verified GPU, Windows, macOS, multi-NUMA or energy experiment;
- no affinity search without verified sibling topology;
- periodic RSS is an observed peak, not an exact maximum;
- the wall budget is enforced between bounded benchmark units, not as a hard real-time deadline;
- strict quality failures reveal weak model capability, not a tuning-induced difference;
- no universal, cross-model or cross-workload optimum was established.

## Artifacts

- Frozen manifest: `docs/reports/artifacts/phase04/frozen_experiment_manifest.json`
- Complete summary: `docs/reports/artifacts/phase04/frozen-resumed/phase4_experiment_summary.json`
- Derived Pareto/fallback, budget-replay and break-even decisions:
  `docs/reports/artifacts/phase04/derived_decisions.json`
- Raw search, validation, sensitivity, quality and second-model JSONL directories are adjacent.
- Preliminary real quick-controller evidence remains under `phase04/quick_controller/`.

## Preliminary gate conclusion (superseded)

This report initially treated the three-repeat scenario effects as sufficient for a bounded GO.
Final pre-registered validation did not reproduce them: 0/4 hypotheses were accepted. The final
status is therefore NO-GO. Original data and this historical interpretation remain visible; Phase 5
is not started.

## Required 40-part completion index

1. **Executive Summary — PASS:** bounded engine GO; candidate activation NO-GO.
2. **Phase 3 Preflight — PASS:** all mandatory real gates repeated.
3. **Git Checkpoint — PASS:** `f710be6`, then `codex/adaptive-phase4`.
4. **Baseline — PASS:** runtime, Adaptive and manual baselines measured.
5. **Optimizer Architecture — PASS:** typed pipeline reusing Phases 1–3.
6. **Dynamic Search Space — PASS:** hardware/context conditional CPU candidates.
7. **Compatibility Filtering — PASS:** invalid contexts/backends/combinations rejected.
8. **Memory and Resource Constraints — PASS:** conservative/synthetic admission; no OOM.
9. **Objective Functions — PASS:** normalized profiles and hard gates.
10. **Heuristic Search — PASS:** dependency-free physical-core-aware order.
11. **Random Search — PASS:** three fixed seeds without duplicate order entries.
12. **TPE — PASS:** Optuna 5.1.0 exercised; optional-absence path verified.
13. **Successive Halving — PASS:** two fidelities and elimination behavior exercised.
14. **Search Strategy Comparison — PASS:** shared real table, equal trial views.
15. **Independent Validation — PASS:** fresh 10-repetition randomized comparison.
16. **Default vs Tuned vs Manual — PASS:** all four configurations reported.
17. **Quality Preservation — PASS with limitation:** no drop; absolute strict score 0.
18. **Workload Sensitivity — PASS:** long improvements and short regressions retained.
19. **Pareto Profiles — PASS:** Speed/Balanced/Desktop fall back; Energy unavailable.
20. **Quick/Standard/Deep Comparison — PASS (representative):** 4/8/12-trial replay.
21. **Tuning Cost and Break-even — PASS:** 603.1 s; scenario-only estimate 2,371.
22. **Profile Cache — PASS in tests; real save NOT APPLICABLE:** no candidate accepted.
23. **Fallback Validation — PASS:** two real candidates rejected without activation.
24. **Cancellation and Resource Limits — PASS:** bounded synthetic gates plus Phase 3 cleanup.
25. **CLI — PASS:** tune/compare/explain packaged; progress is final-stage, not live-rich.
26. **adaptive run Integration — PASS in tests/fallback:** rejected profile never applied.
27. **Real Hardware Results — PASS:** Linux AMD CPU, real llama.cpp/GGUF.
28. **Additional Model Validation — PASS:** SmolLM2 result inconclusive and retained.
29. **Regression Tests — PASS:** 50 tests.
30. **Coverage — PASS with limitation:** 76%; critical algorithmic gates directly tested.
31. **Packaging — PASS:** wheel/sdist and clean-wheel real inference.
32. **Dependencies — PASS:** core unchanged; Optuna optional.
33. **Security — PASS:** loopback/local-only; no secrets/system changes/external data.
34. **Release Candidate Readiness — PASS technically, BLOCKED organizationally:** no publish.
35. **Gate Checklist — PASS in bounded scope:** scenario gains plus default fallback.
36. **Known Limitations — PASS:** explicitly listed above.
37. **Changed Files — PASS:** optimizer, runtime/benchmark integration, tests, docs, artifacts.
38. **Roadmap Compliance — PASS:** roadmap/planning unchanged; Phase 5 absent.
39. **Final Status — SUPERSEDED:** see final validation; current status is NO-GO.
40. **Next Step — BLOCKED pending owner decision:** Phase 5 requires separate authorization.

Exact completed experiment command:

```bash
PYTHONPATH=src .venv/bin/python scripts/run_phase4_experiments.py \
  --runtime vendor/llama.cpp/build/bin/llama-server \
  --output docs/reports/artifacts/phase04/frozen-resumed \
  --resume-search-dir docs/reports/artifacts/phase04/frozen/frozen-search/frozen-search-20261201T140905Z-993375f4
```
