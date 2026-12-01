# Third-Party Notices

Adaptive source code remains under the repository's Apache License 2.0. Dependencies and external
artifacts retain their own licenses.

## Required dependencies

| Component | Purpose | Recorded upstream license |
|---|---|---|
| HTTPX | loopback llama.cpp transport and streaming | BSD-3-Clause |
| Pydantic | configuration validation | MIT |
| psutil | basic hardware and resource inspection | BSD-3-Clause |

These packages are dependencies, not copied source. Their distributions contain the controlling
license text. Hatchling is an MIT-licensed build dependency.

## Optional dependencies

| Component | Purpose | Recorded upstream license |
|---|---|---|
| Optuna | optional TPE AutoTune strategy | MIT |

Optuna is not installed by the core wheel; it is available through the `autotune` extra. Phase 4
tested Optuna 5.1.0 in the isolated project environment without copying its source into Adaptive.

## External runtime and weights

llama.cpp is an external MIT-licensed project. `vendor/`, compiled binaries, and model weights are
excluded from Adaptive wheel and sdist artifacts. Qwen, SmolLM, GGUF conversions, and any other
weights are separately obtained; users must verify the exact repository, revision, quantizer, and
license before redistribution.

## Legacy research

Historical AdaptiveAI research used optional scientific packages and datasets with separate terms.
The legacy tree is excluded from the active package. Some prior datasets have research-only,
non-commercial, or unresolved redistribution restrictions and must not be republished without a
fresh source audit. This notice is technical due diligence, not legal advice.
