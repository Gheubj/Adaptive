# Automatic Inference Tuning Engine

Adaptive AutoTune is a measurement-driven optimizer for the execution configuration of one local
model. It reuses Hardware Intelligence, the Benchmark Engine and Runtime Management rather than
creating a second measurement stack.

The typed engine provides dynamic search-space generation, compatibility and memory constraints,
Quick/Standard/Deep budgets, normalized multi-objective scoring, hardware heuristics, seeded random
search, optional Optuna TPE, successive halving, Pareto analysis, independent acceptance gates,
integrity-protected profile caching and deterministic explanations.

Profiles are `speed`, `balanced`, `desktop` and `energy`. Speed emphasizes decode throughput;
Balanced includes latency, TTFT, memory and desktop evidence; Desktop gives the sentinel the largest
weight. Energy returns unavailable when joule measurements do not exist instead of substituting a
proxy.

The optimizer does not tune model weights, select a model, lower requested context, silently change
quality-sensitive precision, or claim a universal optimum. Low-fidelity search results are treated
as hypotheses. Only independent validation can activate a profile.
