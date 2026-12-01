# Phase 4 Final Validation

## 1. Executive Summary

**Final status: NO-GO.** The AutoTune infrastructure works, but the mandatory roadmap criterion of
a reproducible, independently confirmed speedup in at least one admissible scenario was not met.
No candidate profile is activated. Phase 5 has not started.

The original aggregate independent validation rejected the 5-thread candidate at 0.990x (95% CI
0.975–1.058). The apparent 1.067–1.133x long-workload gains came from a three-repeat sensitivity
analysis and were identified after inspecting several workloads. A fresh, pre-registered
confirmatory experiment tested exactly those two workloads on both available models, with 10 paired
repetitions and Holm correction. Zero of four hypotheses passed.

The owner may separately decide whether to label the completed infrastructure **GO / RESEARCH
NO-GO**, as allowed by the roadmap. This report does not make that owner-level decision.

## 2. Original Results

Qwen2.5-0.5B Q4_K_M search selected 5 threads from a one-repetition development workload. Against
the 6-thread Adaptive Default, independent validation measured 59.60 versus 60.17 decode tok/s.
Runtime Default (`threads=-1`) measured 15.48 tok/s and the fixed Manual Baseline (4 threads) 54.95
tok/s. All runs were retained.

The later sensitivity run observed 1.067x on `extended.decode256` and 1.133x on
`extended.prefill1024`, but used only three repetitions. These were exploratory, post-hoc positive
subsets among four inspected sensitivity workloads, not independent confirmations.

## 3. Methodology Audit

| Item | Audit result |
|---|---|
| Runtime Default | Actual llama.cpp default: threads `-1`, batch 2048, ubatch 512 |
| Adaptive Default | 6 inference/batch threads, batch 2048, ubatch 512, context 2048, mmap |
| Manual Baseline | Pre-fixed 4 inference/batch threads, otherwise same parameters |
| Selected candidate | 5 inference/batch threads, otherwise same parameters |
| Qwen model | SHA-256 `6eb923e7...c8653`, Q4_K_M, model context limit 32768 |
| SmolLM2 model | SHA-256 `77665ea4...834d7`, Q4_K_M, model context limit 8192 |
| Runtime | llama.cpp commit `a300a9c`, binary SHA-256 `3a7ed163...3b7f` |
| Workloads | Version 1.0; immutable prompt hashes stored in experiment manifests |
| Sampling | Temperature 0, seed 3407; output budgets unchanged by configuration |
| Original validation | 10 repetitions, randomized blocks, fresh from search |
| Holdout | Used only after candidate selection; never used to retune or replace candidate |
| Statistics | Paired ratios and bootstrap median intervals; failed runs retained |
| Practical threshold | Median speedup at least 1.05 and 95% CI lower bound above 1.05 |
| Quality threshold | Frozen maximum drop 0.0; absolute minimum was 0.0 |
| Resources | One resident model, workload timeouts, conservative RAM checks, no deliberate OOM |

The original frozen manifest predates the experiments and retains SHA-256
`dadf05d181eee277489e75e30f5b4f935ec8dccfb485d2c23d660fc145056383`. The approved roadmap
retains SHA-256 `44d4ecb4fbba94d26415ba9b5f02ea7fc5557ffc2bcfdd40b4896de5c4dccf03`.

One limitation is that tokenizer and chat-template identities are not explicit registry fields;
actual prompt-token counts and raw model responses are preserved by the runtime instead. This does
not alter the fixed model bytes but limits metadata completeness.

## 4. Long-workload Validation

The confirmatory manifest was written before execution. It fixed two models, two workloads,
6-vs-5-thread configurations, 10 repetitions, seed 424242, primary decode throughput, unchanged
5% threshold, memory/TTFT/error gates and Holm family-wise correction over four hypotheses.

| Model / workload | Prompt / generated tokens | Baseline tok/s | Candidate tok/s | Speedup | 95% CI | Decision |
|---|---:|---:|---:|---:|---:|---|
| Qwen / `extended.decode256` | 44 / 256 | 59.08 | 57.77 | 0.978x | 0.867–1.125 | reject |
| Qwen / `extended.prefill1024` | 1907 / 22 | 36.55 | 38.48 | 1.053x | 0.896–1.290 | reject |
| SmolLM2 / `extended.decode256` | 46 / 256 | 24.52 | 23.99 | 0.978x | 0.970–0.985 | reject |
| SmolLM2 / `extended.prefill1024` | 1992 / 46 | 11.37 | 10.42 | 0.917x | 0.884–0.952 | reject |

All Holm-adjusted p-values were 1.0 under the pre-registered test of speedup above 1.05. All 80
warm measurements succeeded.

Detailed secondary metrics:

| Model/workload | Baseline→candidate TTFT s | Prefill tok/s | E2E latency s | Peak RSS baseline→candidate |
|---|---:|---:|---:|---:|
| Qwen decode256 | 0.229→0.248 | 215.94→196.39 | 4.561→4.703 | 527.7→527.4 MB |
| Qwen prefill1024 | 9.609→9.974 | 198.99→191.67 | 10.164→10.526 | 566.8→566.3 MB |
| SmolLM2 decode256 | 0.571→0.590 | 83.50→80.48 | 10.984→11.214 | 2272.1→2271.6 MB |
| SmolLM2 prefill1024 | 26.576→27.613 | 75.05→72.23 | 30.692→32.098 | 2336.3→2335.9 MB |

These performance workloads have no expected-answer evaluator, so their quality status is
**unverified**, not PASS. Memory stayed within the 10% limit; Qwen prefill candidate TTFT remained
within 20%, while all candidates still failed the primary performance rule.

## 5. Confirmatory Experiments

The sensitivity observations were post-hoc and exposed to multiple comparisons. The new data are
fresh and separate, use no new search, and do not reuse the previous holdout. The Qwen prefill point
estimate barely clears 1.05 but its interval is wide and adjusted evidence is insufficient. The
other three point estimates are regressions. The positive exploratory effect therefore did not
replicate.

Exact command:

```bash
PYTHONPATH=src .venv/bin/python scripts/run_phase4_final_validation.py \
  --runtime vendor/llama.cpp/build/bin/llama-server \
  --output docs/reports/artifacts/phase04/final-validation
```

## 6. Quality Gate

The final quality audit used five deterministic tasks, three repetitions and unchanged sampling.

| Model | Configuration | Evaluations | Accuracy | Invalid | Drop vs Adaptive |
|---|---|---:|---:|---:|---:|
| Qwen | Runtime Default | 15 | 0% | 0 | 0 pp |
| Qwen | Adaptive Default | 15 | 0% | 0 | reference |
| Qwen | Manual Baseline | 15 | 0% | 0 | 0 pp |
| Qwen | Candidate | 15 | 0% | 0 | 0 pp |
| SmolLM2 | Adaptive Default | 15 | 0% | 0 | reference |
| SmolLM2 | Candidate | 15 | 0% | 0 | 0 pp |

Every configuration failed arithmetic, JSON, reasoning, extraction and holdout numeric checks on
all repetitions. Therefore the frozen no-drop criterion has no observed violation, but absolute
quality is inadequate and the small suite cannot establish general equivalence. Quality status is
**INCONCLUSIVE**, not proof of no degradation.

Exact command:

```bash
PYTHONPATH=src .venv/bin/python scripts/run_phase4_final_quality.py \
  --runtime vendor/llama.cpp/build/bin/llama-server \
  --output docs/reports/artifacts/phase04/final-validation
```

## 7. Search Strategy Comparison

All strategies used the same real low-fidelity candidate table. That makes ordering reproducible but
does not make table replay a fresh independent tuning run.

| Strategy | Budget | Actual search time | Trials | Failed | Best search result | Independent result | Accepted | Regret | Break-even |
|---|---:|---:|---:|---:|---|---|---|---:|---|
| Heuristic | 8 | shared 174.4 s table | 8 | 0 | t5, objective 1.238 | 0.990x | no | 0 | none |
| Random | 8 × 3 seeds | shared table; selection time not recorded | 8/seed | 0 | varied; best 1.092/1.092/0.950 | selected candidates not all independently validated | no | 0.146–0.288 | none |
| Optuna TPE | ≤8 × 3 | shared table; selection time not recorded | 6/6/4 unique | 0 | 1.238/1.092/1.238 | t5 result 0.990x where applicable | no | 0–0.146 | none |
| Successive Halving | 12 × 3 replay | shared table; selection time not recorded | 12 | 0 | t5, objective 1.238 | 0.990x | no | 0 | none |

The complete final experiment cost was 603.1 s, but it combines search, independent validation,
sensitivity, quality and second-model work and cannot honestly be assigned to each strategy.
No strategy produced an accepted profile. In this small CPU space, complex TPE showed no practical
advantage over the deterministic heuristic; the comparison of per-strategy wall time remains
INCONCLUSIVE because it was not instrumented separately.

## 8. Resource Safety

Memory admission, unavailable estimates, trial/time limits and cancellation are directly tested.
All real trials were sequential with one resident model. No real OOM, system setting change, GPU
framework install, external inference or third-party process termination occurred. Confirmatory
peak RSS stayed within the frozen 10% rule and failure rate was zero.

## 9. Profile Activation and Fallback

The rejected t5 profile was never placed in the validated profile cache. Cache integrity,
fingerprint/model/runtime/context matching, RAM applicability, rejected-profile handling and
corruption rejection are tested. Explicit CLI/config values take priority and `--no-profile`
disables automatic use. The CLI reports fallback reasons. No workload classifier or conditional
long-workload activation was introduced.

## 10. Critical Code Coverage

The overall decline to 76% came mainly from adding real orchestration paths in the controller,
evaluator, Benchmark Runner and CLI; unit coverage was previously concentrated in smaller schema and
utility modules. New final-validation tests cover elapsed time budgets, missing memory estimates,
compatible profile lookup, rejected profiles, explanation output and seeded live Optuna behavior.

The AutoTune package now reports 80% statement coverage. Critical utility coverage includes cache
91%, constraints 92%, validation 88%, search space 93% and schemas 99%. Controller (33%) and
evaluator (44%) remain lower because their principal paths require real llama.cpp orchestration;
those paths were exercised by real experiments but are not counted by the unit coverage process.
Process cleanup retains the Phase 3 real lifecycle evidence. Additional mocks solely to inflate the
percentage were not added.

## 11. Release Readiness

Tests, Ruff, formatting, wheel/sdist build, clean installation and real wheel inference pass. The
README and release notes describe an experimental AutoTune toolkit with independent validation,
resource constraints, Pareto/fallback behavior and Linux/CPU limits. They do not promise universal,
GPU, multi-GPU or llama.cpp-wide superiority.

Adaptive 0.3 is technically packageable, but it is **not ready to be presented as a proven automatic
accelerator**. Publication remains unauthorized.

Final local artifacts were rebuilt after the documentation correction. The wheel is 88,586 bytes,
SHA-256 `456e1f246bdd6c4b484cb046671068544137fed2ff28afd70fe93982c3d57e99`; the
sdist is 124,284 bytes, SHA-256
`d85088f9fe856d2c0001c7f0a09df0b70b970b4d51be1e3738309cc7dfe8276a`. Content inspection found no
model, runtime binary, `planning/`, `.env`, GGUF, profile cache or Python cache entry.

## 12. Gate Checklist

| # | Criterion | Status | Reason |
|---:|---|---|---|
| 1 | AutoTune Engine implemented | PASS | Real typed pipeline and CLI exist |
| 2 | Four strategies implemented/tested | PASS | Heuristic, random, TPE, halving exercised |
| 3 | Strategy comparison reproducible | INCONCLUSIVE | Orders reproducible; separate wall times/validation absent |
| 4 | Independent validation works | PASS | Original and confirmatory fresh runs |
| 5 | Confirmed speedup in an admissible scenario | FAIL | 0/4 confirmatory hypotheses accepted |
| 6 | Speedup meets frozen criteria | FAIL | No CI lower bound exceeded 1.05 |
| 7 | Quality gate | INCONCLUSIVE | No observed drop, but all strict accuracy was 0% |
| 8 | Resource constraints | PASS | Bounded sequential trials and direct tests |
| 9 | OOM tests safely bounded | PASS | Synthetic rejection only; no deliberate OOM |
| 10 | Safe fallback | PASS | Rejected candidate never activated |
| 11 | Profile cache | PASS | Integrity, compatibility and invalidation tested |
| 12 | CLI | PASS | tune/compare/explain/run integration works |
| 13 | Real inference | PASS | Source and clean-wheel llama.cpp inference |
| 14 | Tests | PASS | 52 tests after final additions |
| 15 | Packaging | PASS | Wheel/sdist and content audit passed |
| 16 | Documentation | PASS | Corrected to experimental NO-GO position |
| 17 | MASTER_ROADMAP unchanged | PASS | Hash preserved |
| 18 | Phase 5 not started | PASS | No Phase 5 module or work performed |

## 13. Final Status

**NO-GO.** Mandatory performance criteria 5 and 6 failed. This supersedes the preliminary bounded
GO wording in `PHASE_04_REPORT.md` while preserving all original measurements.

## 14. Owner Decision Required

The owner may explicitly approve **GO / RESEARCH NO-GO** to recognize the completed infrastructure
while freezing the unsuccessful research claim. Without that approval, the project remains Phase 4
NO-GO and must not proceed to Phase 5.

## 15. Next Step

Stop here. Do not start Phase 5, publish, commit or push. If the owner chooses research status, a
later authorized cycle should first improve quality evaluation and pre-register workload-specific
hypotheses rather than repeatedly searching the existing holdout.

Raw evidence:

- `docs/reports/artifacts/phase04/final-validation/confirmatory_manifest.json`
- `docs/reports/artifacts/phase04/final-validation/confirmatory_summary.json`
- `docs/reports/artifacts/phase04/final-validation/quality_manifest.json`
- `docs/reports/artifacts/phase04/final-validation/quality_summary.json`
- model-specific adjacent experiment directories contain raw runs, responses and resource samples.
