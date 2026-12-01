# Phase 4 Research Closure

## 1. Executive Summary

Phase 4 closes as **GO / RESEARCH NO-GO**. The bounded AutoTune engine, safety gates,
reproducible measurements, Pareto analysis and compatible profile cache are technically accepted.
The tested acceleration hypothesis is not: no confirmatory comparison met the frozen criterion.
AutoTune therefore remains experimental and research-only. Normal `adaptive run` uses safe defaults
unless the user explicitly supplies `--profile`, and explicit execution settings always win.

## 2. Confirmatory Research Results

The pre-registered Qwen/SmolLM2 experiment accepted 0/4 model-workload hypotheses after Holm
correction. Median speedups were 0.978x and 1.053x for Qwen decode/prefill, and 0.978x and 0.917x
for SmolLM2. Every Holm-adjusted p-value was 1.0. All 80 warm measurements completed without a
runtime failure, but none established the required improvement. Existing manifests, bootstrap
intervals, raw runs, rejected candidates and the earlier NO-GO report remain unchanged.

## 3. Quality Infrastructure Audit

The adapter sends a user message through llama.cpp `/v1/chat/completions`; llama.cpp applies the
template embedded in each GGUF. Metadata inspection confirmed GPT-2 tokenization with `qwen2` and
`smollm` pre-tokenizers. Qwen uses its embedded ChatML-style Qwen system/role template; SmolLM2 uses
its embedded ChatML-style SmolLM system/role template. No custom Adaptive system prompt, stop string
or post-generation text stripping was active. Streaming concatenates all non-empty `delta.content`
chunks. Raw responses show no assembly loss. Output limits were intentionally small and caused
visible truncation in several SmolLM2/extraction cases; this is a suite/model floor, not hidden EOS.

The five-task audit below shows representative deterministic responses; repeated configurations
produced the same response class. Full repetitions are preserved in
`artifacts/phase04/closure/quality_audit.json`.

| Frozen task | Expected | Qwen response | SmolLM2 response | Rejection reason |
|---|---|---|---|---|
| `holdout.numeric` | `42` only | `32` | `The result of 19 + 23 is 42.` | Qwen wrong; SmolLM2 violates complete-number format |
| `quick.arithmetic` | `107` only | `17 * 6 + 5 = 107` | truncated explanation ending in `1` | Extra text / wrong or truncated output |
| `quick.json` | raw `{"status":"ok","count":3}` | fenced JSON | truncated tool-style JSON | Not a raw valid JSON document |
| `standard.extraction` | `3` only | truncated explanation | refusal/explanation | No complete numeric-only answer |
| `standard.reasoning` | `Widget K is light.` | correct conclusion with preface | correct conclusion with preface | Normalized exact semantics reject extra words |

The 0% table was not evidence that the transport was broken. It combined genuinely wrong answers,
strict-format failures, truncation and model-floor effects. One evaluator defect was found: protocol
1.0 extracted the first number from arbitrary text. It did not create false passes in this dataset,
but its semantics were unsafe and its invalid-response summary undercounted structured failures.

## 4. Evaluator Controls

Protocol 1.1 has positive and negative controls for exact, normalized exact, numeric, multiple
choice, JSON validity, required fields/JSON structure, instruction compliance, fact extraction,
tool-call structure and explicitly unscored text. Controls cover whitespace/case/punctuation where
the evaluator permits them, extra text, empty input, malformed JSON, wrong top-level structure,
numeric tolerance and embedded-number rejection. All controls pass.

## 5. Real Model Sanity Suite

Six tasks, answers, limits, seed 3407, temperature 0, one t6 configuration and three repetitions
were frozen before execution. Manifest SHA-256:
`f5d2b8033be2eda6c03e6d9d13b1a01be9ab6607a587469d3fe2c638314111bb`.

| Model | Passed | Accuracy | Diagnostic result |
|---|---:|---:|---|
| Qwen2.5 0.5B Instruct Q4_K_M | 15/18 | 83.3% | Pipeline works; only fenced JSON failed strict raw-JSON semantics |
| SmolLM2 1.7B Instruct Q4_K_M | 3/18 | 16.7% | Multiple choice passed; instruction/format/truncation floor remained |

This verifies the complete workload → chat template → runtime → streaming → extraction → evaluator
path. It is diagnostic only, does not replace the holdout and cannot reverse the performance result.

## 6. Discovered Defects

1. Numeric evaluator v1.0 selected the first embedded number instead of requiring one complete
   numeric response.
2. The final-quality summary counted missing scores and run failures but omitted evaluator-marked
   invalid outputs.
3. Cleanup after a failure during runtime `STARTING` attempted an invalid direct transition to
   `STOPPED`, masking the original failure.
4. Documentation and CLI still allowed implicit compatible-profile application despite the
   research-only decision.

## 7. Corrective Actions

Numeric and multiple-choice evaluation now use full-response matching under protocol 1.1. Invalid
quality results are counted by the summary generator. Runtime cleanup follows
`STARTING → STOPPING → STOPPED` and has a
regression test. Profile application now requires explicit `--profile`; a config file, `--threads`
or `--context-length` prevents the profile from overriding user intent. Old profile files remain
parseable, while new profile keys record benchmark protocol 1.1. Historical records were not
rewritten; the corrected audit is a separate derived artifact.

## 8. Quality Evaluation Limitations

Five strict tasks × three repetitions are too small to establish general quality equivalence.
Exact-format checks intentionally penalize otherwise semantic answers, output budgets can expose a
small-model floor, and identical low accuracy cannot prove preservation. The sanity suite shows
that Qwen can pass elementary end-to-end checks while SmolLM2 has a severe floor under these limits.
Neither result validates broad model quality or a quality-neutral tuning profile.

## 9. AutoTune Research-Only Policy

`adaptive tune`, comparison and explanation remain available. Search strategies, constraints,
Pareto analysis and profile cache are retained. There is no hidden tuning and no automatic profile
application in ordinary runs. Only independently accepted, compatible profiles can be requested;
rejected/corrupt/mismatched profiles fall back safely. The current evidence contains no accepted
general-purpose acceleration profile.

## 10. Safe Fallback Validation

Tests cover missing quality evidence, rejected profiles, fingerprint/model/runtime/context/RAM
mismatches, corrupt cache entries, explicit opt-out and manual-setting priority. New policy controls
cover the sole allowed opt-in case and every ambiguity that must retain defaults.

## 11. Regression Tests

The complete suite passed: **74 passed**, **0 failed**, with **78%** total line coverage. This
includes evaluator controls, runtime lifecycle recovery, profile compatibility and safe fallback.
Ruff, formatting over `src`, `tests` and `scripts`, and `git diff --check` pass. A real Qwen GGUF
regression executed from the clean-installed wheel and returned exactly `ok` (34 prompt tokens,
2 generated tokens). No llama-server process remained afterward.

## 12. Packaging

Wheel and sdist were rebuilt from the closure worktree and checked for forbidden content. The wheel
is 88,798 bytes, SHA-256
`f4c8478e656b922dca967be9a00a8cca7a6da40c2117b1ea0ed705e63490b720`; the sdist is 126,520
bytes, SHA-256 `715974b37d0259dda44f147390afa5bdc91043a5f4c2d5ef52dec2b9e17fb75f`.
The exact wheel installed with declared dependencies into a fresh temporary environment; package
version, CLI help and real GGUF behavior passed. An audit caught and fixed an sdist wildcard that
had admitted a parallel `.coverage.*` file. Final archives contain no model weights, datasets,
caches, secrets, `planning/`, vendor runtime, reports or `.env` files.

## 13. Roadmap Compliance

`MASTER_ROADMAP.md` and `planning/` were not modified. No search series, new model download,
Phase 5 work, commit, push or publication occurred. The backlog only records future reassessment at
Phases 7–13 and 15; it does not authorize or change those phases.

## 14. Owner Decision

The owner accepts the negative Phase 4 research result and authorizes closure when infrastructure
and safety are sound. Those conditions are met after protocol 1.1 controls and bounded real-model
diagnostics. The acceleration hypothesis remains unconfirmed.

## 15. Final Status

**GO / RESEARCH NO-GO** — engineering infrastructure accepted; tested acceleration rejected;
AutoTune research-only; safe default retained.

## 16. Next Step

Stop here. Phase 5 requires separate owner authorization. Future AutoTune reassessment belongs to
the explicitly listed later roadmap capabilities and must use fresh pre-registered evidence.
