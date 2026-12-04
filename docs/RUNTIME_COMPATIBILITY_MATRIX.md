# Runtime compatibility matrix

This matrix reports observed verification status, not intentions or marketing support. An engine
is eligible for automatic selection only after a local executable, its adapter and compatible model
format have been verified.

| Runtime | Current host status | Eligible for `--engine auto` | Verified format/backend | Limitation |
|---|---|---:|---|---|
| llama.cpp | Locally verified | Yes | GGUF / Linux x86_64 CPU | Single-runtime evidence only; no cross-engine claim |
| ik_llama.cpp | Source reviewed; not installed | No | None | Pinned upstream `24152da2357bbf849558d698f567f5c8616008e8`; needs safe build, adapter and real contract test |
| ExLlamaV3 | Unknown; no CUDA evidence | No | None | No verified CUDA runtime on this host |
| MLX-LM | Unsupported on this host | No | None | Linux x86_64 cannot validate Apple Silicon runtime |
| vLLM | Unknown; not installed | No | None | No compatible installation or accelerator evidence |
| SGLang | Unknown; not installed | No | None | No compatible installation or accelerator evidence |
| KTransformers | Unknown; not installed | No | None | No compatible installation or accelerator evidence |

`adaptive runtime list` exposes the same status. `adaptive runtime select MODEL --engine auto`
explains the chosen verified runtime and exclusions without downloading, installing or benchmarking
anything. `--engine ik_llama.cpp` intentionally fails until the required evidence exists.

The local-host rows remain correct: the GitHub-hosted experiment did not install ik_llama.cpp on this
machine and cannot make it eligible locally. On the separate recorded GitHub-hosted Linux x86_64 CPU
runner, both runtimes passed the real contract and the frozen paired protocol; its exact evidence is
in [the Phase 7 report](reports/PHASE_07_REPORT.md). There, `ik_llama.cpp` had a lower measured
end-to-end latency, but this does not imply that either engine is globally best, fastest or best
quality.
