# Adaptive Architecture through Phase 4

## Scope

Adaptive remains a small local inference application. The user explicitly supplies a registered
model ID or GGUF path. Phase 4 can optimize execution parameters for that model; it does not select
the model itself.

```text
adaptive CLI
  ├─ config ── strict TOML/Pydantic + legacy local-key migration
  ├─ diagnostics ── doctor
  ├─ hardware
  │    ├─ typed schema and provenance
  │    ├─ read-only Linux collectors
  │    ├─ capability registry and bounded probes
  │    ├─ stable fingerprint + dynamic snapshot
  │    ├─ atomic local profile cache
  │    └─ explicit short microbenchmarks
  ├─ models ── local JSON registry and optional SHA-256 verification
  ├─ runtimes
       ├─ RuntimeAdapter v1 + checked lifecycle
       ├─ artifact catalog, compatibility, isolated cache and installer
       └─ llamacpp ── owned process group + 127.0.0.1 transport
  └─ benchmark
       ├─ versioned workload manifests and prompt hashes
       ├─ randomized execution and deterministic quality checks
       ├─ client timing plus distinct runtime timing
       ├─ bounded resource sampler and desktop sentinels
  │    └─ append-only JSONL, comparisons and report regeneration
  └─ optimization/autotune
       ├─ capability-filtered typed search space and bounded strategies
       ├─ multi-objective scoring and Pareto analysis
       ├─ independent statistical/quality/resource gates
       └─ integrity-checked profiles, explanations and safe fallback
```

There is no routing layer, cloud provider, pricing layer, public server, Python API client or model
download service. AutoTune chooses only execution parameters for one explicitly selected model.

## Benchmark evidence flow

```text
frozen workload + model/runtime/config provenance
  → randomized real RuntimeAdapter requests
  → runs.jsonl + resource_samples.jsonl + quality_results.jsonl
  → compatibility guard + bootstrap summaries
  → summary.json + reproducible report.md
```

TTFT is the client-observed first non-empty streamed content. llama.cpp prefill/decode rates remain
separate from client-derived TPOT. Stream chunks can contain several tokens, so chunk intervals are
not exact token ITL. Periodic RSS is an observed peak, not an exact maximum.

## Runtime contract

`RuntimeAdapter` provides the operations needed by the managed llama.cpp integration:

- `available()` checks runtime presence;
- `validate(model)` reports compatibility problems;
- `load(model)` starts and health-checks the model;
- `generate(request)` performs bounded non-streaming inference;
- `stream(request)` yields supported output chunks;
- `stop()` interrupts execution by stopping the owned runtime;
- `unload()` releases the model and child process;
- `metadata()` reports runtime identity, version, capabilities, executable, and loaded model.

Runtime installation is a separate consent-gated path: strict manifest → host compatibility →
verified archive → safe staging extraction → executable hash/probe → atomic activation. Runtime
binaries remain outside the Python package. Network download mechanics exist but the tested local
build has no catalog download URL.

The runtime contract deliberately omits performance-based engine and model selection. AutoTune is
a separate controller built over that contract. Phase 1 hardware microbenchmarks remain separate from runtime/model
benchmarks and run only on explicit request.

## Boundaries and dependencies

- Pydantic validates configuration and the versioned hardware schema.
- psutil, procfs, sysfs and bounded optional system commands supply hardware/resource evidence.
- HTTPX communicates only with the child llama-server at `127.0.0.1`.
- llama.cpp and GGUF weights are external and never shipped in the Python artifacts.
- Process termination escalates from terminate to kill only for the owned child after a timeout.

## Package naming

The distribution is `adaptive-local`; Python imports use `adaptive_local` to avoid collision with
the unrelated public `adaptive` package. The end-user executable remains `adaptive`.

## Hardware data flow

```text
platform collectors → typed stable profile → canonical fingerprint
                   ↘ capability probes
dynamic collectors  → resource snapshot
explicit request     → safe microbenchmarks
all stable results   → integrity-checked atomic local cache
```

Collector failures are isolated. Unknown remains unknown, and a detected GPU never implies a
verified compute backend.
