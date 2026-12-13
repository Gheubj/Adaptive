# Adaptive

**Your models. Your hardware. Optimized.**

[![PyPI](https://img.shields.io/pypi/v/adaptive-local.svg)](https://pypi.org/project/adaptive-local/)
[![Python](https://img.shields.io/pypi/pyversions/adaptive-local.svg)](https://pypi.org/project/adaptive-local/)

Adaptive is an open-source toolkit designed to simplify, benchmark, manage, and optimize local AI
inference on consumer hardware. It is currently an **Alpha** project in active development.

Adaptive is local-first: it runs user-supplied GGUF models through a local llama.cpp runtime. It
does not require a cloud account, API key, public server, or bundled model weights.

## Why Adaptive?

Running a local model reliably can require manual work: choosing compatible models and inference
engines, setting thread and context parameters, working within RAM or VRAM limits, and measuring
whether a change actually helps without making the rest of the computer unresponsive. Results can
also vary substantially between machines and workloads.

Today, Adaptive provides hardware inspection, local GGUF execution, reproducible benchmarking,
runtime management, experimental configuration search, and a safe Model Hub workflow.
The Model Hub discovers Hugging Face metadata and can explicitly acquire compatible GGUF artifacts;
it does not execute repository code, download anything automatically, or claim model performance.
Phase 7 adds an evidence-only runtime registry and selection interface. `llama.cpp` and
`ik_llama.cpp` passed a paired real validation on one recorded GitHub-hosted Linux x86_64 CPU
runner; that result is tied to its exact model, binary, hardware and workload fingerprints. A new
machine still needs its own compatible executable and validated evidence before `--engine auto` can
select it. GPU acceleration and multi-GPU execution remain roadmap work.

## Current capabilities

- Hardware discovery, capability evidence, stable fingerprints, resource snapshots, and bounded
  CPU/memory microbenchmarks.
- Local GGUF inference through llama.cpp, including streaming, cancellation, timeout handling, and
  conservative RAM admission.
- Managed llama.cpp runtime installation, integrity verification, rollback, and offline reuse.
- Bounded Hugging Face model metadata search, GGUF-only compatibility checks for the current runtime,
  explicit reviewed downloads, and local GGUF registry import.
- Reproducible benchmark workloads, resource measurements, desktop-impact sentinels, deterministic
  quality evaluation, uncertainty summaries, and configuration comparison.
- Experimental AutoTune search with heuristic, random, Optuna TPE, successive-halving, Pareto, and
  independent-validation infrastructure.
- Experimental local resource observation, PSI provenance, admission/reservation accounting, and
  owned-process safety boundaries. It is not a validated performance optimizer.

## Install from PyPI

Python 3.11 or 3.12 is supported on the verified scope below. The public distribution name is
`adaptive-local`.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install adaptive-local==0.5.0a1
adaptive --version
adaptive doctor
adaptive hardware inspect
```

`adaptive doctor` reports whether a compatible local llama.cpp runtime and registered model are
available. A fresh Python installation does not include llama.cpp or model weights; follow the
runtime setup notes below before running inference.

## Install from source

```bash
git clone https://github.com/Gheubj/Adaptive.git
cd Adaptive
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
adaptive --version
```

For the optional Optuna TPE search strategy, install `python -m pip install -e '.[autotune,dev]'`.

## Quick start

Adaptive expects a user-provided llama.cpp runtime and a user-provided GGUF model. It never
downloads a model automatically. The optional Model Hub flow is explicit:

For the owner-approved Linux x86_64 Quick Setup milestone, the guided path uses stable
owner-owned storage and does not require editing TOML by hand:

```bash
adaptive setup --preflight-only
adaptive setup                 # review the pinned recommendation and consent before download
adaptive integrate continue
adaptive integrate open-webui
```

The current Quick Setup prerelease can generate the configuration and token without a model using
`adaptive setup --skip-download --non-interactive`. Runtime distribution remains gated on an
authenticated provenance record and uses the owner-authorized Linux x86_64 CPU prerelease recorded
in `docs/QUICK_SETUP_RUNTIME_DISTRIBUTION.md`. Quick Setup currently supports Linux x86_64 CPU
only; it does not claim Windows, macOS, GPU, Agent Mode or function-calling support.

```bash
adaptive doctor
adaptive hardware inspect
adaptive monitor --once --json
adaptive runtime list
adaptive runtime inspect
adaptive runtime select /path/to/model.gguf --engine auto --json
adaptive runtime install --artifact llamacpp-a300a9c-linux-x86_64-cpu-local
adaptive run /path/to/model.gguf --prompt "Reply with exactly: ok" --max-tokens 8
adaptive run /path/to/model.gguf --prompt "Explain recursion briefly." --stream
adaptive serve --port 8080  # optional loopback OpenAI-compatible API
adaptive search "GGUF" --limit 10
adaptive recommend "GGUF" --task "general chat"
# Review repository, license, revision, filename, and size first; then:
adaptive pull OWNER/REPOSITORY FILE.gguf --id local-model --revision FULL_COMMIT_SHA --yes
adaptive models import /path/to/model.gguf
```

Resource management is explicitly opt-in. The normal opt-in path adds admission and lifecycle
protection without changing unrelated processes:

```bash
adaptive run /path/to/model.gguf --prompt "Reply with exactly: ok" --resource-management
```

`adaptive serve` is also explicitly opt-in. It binds to `127.0.0.1`, creates an owner-only bearer
token at `.adaptive/api.token`, and exposes only the documented `/v1/models` and
`/v1/chat/completions` subset. Configure OpenAI-compatible clients with the printed token; the
service does not download models or expose LAN access.

An additional experimental affinity path requires both explicit flags and a verified Adaptive-owned
llama.cpp child; it is not enabled by default and has no validated performance claim:

```bash
adaptive run /path/to/model.gguf --prompt "Reply with exactly: ok" \
  --resource-management --managed-affinity-cpus 0 1
```

Unverified cgroup controls are unavailable for production execution. Resource management does not
alter global settings or another application's process. Its hardware performance validation is
deferred to Phase 5R; read the exact limits in [RESOURCE_MANAGER_SPEC.md](docs/RESOURCE_MANAGER_SPEC.md).

`runtime install` prints a plan and requires explicit approval. The checked-in local-build runtime
record has no downloadable URL, so users must supply a reviewed archive or an existing
`llama-server`; see [RUNTIME_INSTALLATION.md](RUNTIME_INSTALLATION.md).

Benchmark explicit configurations rather than assuming one is faster:

```bash
adaptive benchmark list --suite quick
adaptive benchmark run --model /path/to/model.gguf --suite quick --threads 2 4
adaptive benchmark report benchmark-results/EXPERIMENT
```

AutoTune is **research-only**. It is implemented, but confirmed speedup over the tested defaults
was not established. It never changes ordinary `adaptive run` behavior automatically:

```bash
adaptive tune /path/to/model.gguf --mode quick --profile balanced
adaptive explain /path/to/model.gguf
adaptive run /path/to/model.gguf --prompt "Hello" --profile balanced
```

The final command is an explicit opt-in. Explicit `--threads`, `--context-length`, or configuration
settings take priority; rejected, corrupt, or incompatible profiles are ignored.

## Platform scope

| Platform or backend | Status |
|---|---|
| Linux x86_64 CPU + llama.cpp + GGUF | Verified on real hardware |
| NVIDIA CUDA | Not hardware-validated |
| AMD ROCm | Not hardware-validated |
| Vulkan | Not hardware-validated |
| Windows | Not hardware-validated |
| macOS / Apple Silicon | Not hardware-validated |
| Multi-GPU | Planned |

Detection code, schemas, and test fixtures do not constitute hardware support.

## Performance and research status

Phase 4 provides real measurement and validation infrastructure, not a claim of guaranteed
acceleration. Its pre-registered confirmatory experiment accepted 0 of 4 hypotheses on the tested
Linux/CPU configurations. The optimizer therefore remains experimental, unverified profiles are
never applied automatically, and safe defaults remain available.

Read the full results in [Phase 4 final validation](docs/reports/PHASE_04_FINAL_VALIDATION.md) and
[Phase 4 research closure](docs/reports/PHASE_04_CLOSURE.md).

## Current architecture

```mermaid
flowchart LR
    CLI[Adaptive CLI] --> HW[Hardware inspection]
    CLI --> Registry[Local model registry]
    CLI --> Runtime[Runtime manager]
    CLI --> Bench[Benchmark engine]
    Bench --> Tune[Experimental AutoTune]
    Runtime --> Selector[Evidence-only runtime selector]
    Selector --> Adapter[Verified llama.cpp adapter]
    Adapter --> Loopback[Private 127.0.0.1 llama-server]
    Loopback --> Model[User-provided GGUF]
    Bench --> Evidence[Local JSONL evidence]
    Tune --> Cache[Validated local profile cache]
```

The planned architecture expands this evidence-first core with resource management, model hub,
multiple runtimes, heterogeneous compute, multi-GPU, decoding, memory, quantization, kernels, and
distributed inference. Those components are not implemented yet.

## Roadmap

| Milestone | Status |
|---|---|
| Foundation, Hardware Intelligence, Benchmark Engine, Runtime Management | Completed |
| AutoTune | Experimental — research no-go for confirmed speedup |
| Adaptive Resource Management | Software accepted; experimental validation deferred to Phase 5R; no performance claim |
| Model Hub & Hugging Face | Completed — Developer Alpha 0.5.0a1 |
| Multi-Runtime Intelligence | Completed — runner-scoped real validation; no cross-hardware performance claim |
| Heterogeneous Computing, Multi-GPU | Planned |
| Advanced Decoding, Memory Optimization, Quantization | Planned |
| Custom GPU Kernels, Native Runtime, Distributed Inference | Planned |

The authoritative sequence and gates are in [MASTER_ROADMAP.md](MASTER_ROADMAP.md).

## Contributing

Contributions are especially useful for Linux, Windows, and macOS systems work; GPU and ML systems
engineering; CUDA, ROCm, and Triton research; reproducible benchmarking; hardware validation; and
technical documentation. Hardware reports from different machines are valuable when they include
sanitized, reproducible evidence.

Read [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and
[AGENTS.md](AGENTS.md) before opening an issue or pull request. Contributions must not alter the
approved roadmap, expose secrets, or present mock tests as real hardware validation.

## License

Original Adaptive source code is licensed under [Apache-2.0](LICENSE). Dependencies, llama.cpp,
model weights, and historical materials have their own terms; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
