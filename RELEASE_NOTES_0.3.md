# Adaptive 0.3 AutoTune — Phase 4 candidate notes

This experimental development candidate adds a CPU-first Automatic Inference Tuning Engine:

- `adaptive tune MODEL --mode quick|standard|deep --profile ...`;
- `adaptive explain MODEL` and user-facing benchmark comparison;
- dynamic capability-filtered search spaces and bounded strategies;
- independent statistical, quality, memory and TTFT gates;
- integrity-checked profiles with safe fallback;
- research-only profile use by explicit `adaptive run --profile ...` opt-in;
- explicit CLI/config values take priority over cached profiles, with no hidden tuning;
- optional Optuna dependency through `adaptive-local[autotune]`.

The Phase 4 host did not produce an accepted general-purpose profile. The low-fidelity winner failed
independent validation, so Adaptive correctly retained its default. Workload sensitivity showed
apparent speedups on some long decode/prefill cases, but a fresh confirmatory experiment accepted
0/4 model-workload hypotheses. These exploratory effects are not confirmed acceleration.

Validated scope remains Linux x86_64 CPU, llama.cpp and local GGUF text generation. No GPU,
cross-platform, energy, universal acceleration or intelligent model-selection claim is made.
Phase 4 is closed as **GO / RESEARCH NO-GO**: its infrastructure and safety behavior are accepted,
while the acceleration hypothesis is not confirmed. Evaluator protocol 1.1 fixes first-number
extraction without rewriting historical results. This candidate must not be marketed as a proven
accelerator, and AutoTune remains research-only.
