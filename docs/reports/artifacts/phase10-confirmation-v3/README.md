# Phase 10 cache confirmation, protocol v3

These are the sanitized, durable outputs from GitHub Actions run
[`47666272057`](https://github.com/Gheubj/Adaptive/actions/runs/47666272057).
They contain only frozen experiment settings, generated responses to public
synthetic prompts, aggregate environment information, runtime capability
evidence, and statistical results.

They deliberately exclude the GGUF model, runtime source trees and binaries,
cache files, temporary swap, credentials, local paths, usernames, and host
identifiers. The run used the approved Qwen model, pinned llama.cpp build, a
fixed seed, temperature zero, one CPU thread, and a 2048-token context.

`raw-measurements.jsonl` contains the cold-standard, warm-standard, and warm
prefix-cache observations. `confirmation-measurements.jsonl` contains the
independent follow-up pairs. `repetitive-divergence.json` records the repeated
standard-request output comparison. The runtime did not expose token IDs or a
cached-token/slot reuse counter; see the Phase 10 report and ADR-0025 for the
resulting experimental boundary.
