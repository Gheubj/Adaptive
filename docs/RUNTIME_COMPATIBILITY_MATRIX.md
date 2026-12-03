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

The verified llama.cpp path does not imply that it is globally best, fastest, or best quality.
Those judgments require the frozen paired protocol with identical model, prompt, context, decoding
parameters and resource budget.
