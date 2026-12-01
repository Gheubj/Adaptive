# Runtime Management Specification v1

## Scope

Phase 3 manages one inference engine: a pinned Linux x86_64 CPU build of llama.cpp. It does not
select the fastest engine, tune parameters, install drivers, or manage model downloads.

## RuntimeAdapter v1

The contract exposes capability detection, requested/effective configuration validation, a
bounded memory estimate, load/unload, generation, streaming events, cancellation, health checks,
metadata and shutdown. Unsupported operations fail explicitly. Runtime metadata includes the
executable SHA-256, detected build, lifecycle state and effective configuration.

Lifecycle states are `unavailable`, `stopped`, `starting`, `ready`, `generating`, `cancelling`,
`stopping` and `failed`. Transitions are checked by a finite-state machine. Adaptive owns the
process group it creates, binds llama-server only to `127.0.0.1`, drains diagnostics through a
temporary file, and escalates TERM to KILL only for that owned group.

Cancellation currently stops the owned server. A subsequent request therefore requires a model
reload. This behavior was verified with real streaming inference and orphan-process checks.

## RuntimeConfig v1

`RuntimeConfig` is strict: unknown fields are rejected. It records model/runtime identity,
backend, devices, CPU threads, GPU layers, context/batch settings, optional runtime flags, seed and
timeouts. The llama.cpp CPU adapter rejects unsupported GPU and advanced parameters rather than
silently ignoring them. `ValidatedRuntimeConfig` separates requested values, effective values,
runtime defaults, unsupported fields and warnings.

The memory estimate is deliberately low-confidence: model file size plus a bounded context/process
allowance. It is not a calibrated OOM predictor.

## Model compatibility

Phase 3 accepts local `.gguf` files. A bounded 24-byte parser verifies GGUF magic, version and
header counts without loading weights. Architecture, tokenizer identity and chat template remain
unknown because full GGUF metadata parsing is outside this phase. llama.cpp remains the final
compatibility authority at model load.

## Capability evidence

`detected` means an executable exists; `verified` requires a real experiment. On the tested host,
GGUF load, loopback health, streaming, cancellation by owned-process termination, recovery and
shutdown are verified. GPU backends, Windows and macOS are unverified.
