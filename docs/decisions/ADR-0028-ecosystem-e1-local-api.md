# ADR-0028: E1 uses a thin, opt-in loopback HTTP adapter

Status: accepted for E1 implementation; real client and runtime validation pending.

The local API is implemented as an optional standard-library HTTP transport over
the existing `RuntimeAdapter` contract. It keeps the CLI dependency-free with
respect to web frameworks, binds only to loopback, requires a per-install bearer
token, validates Host/Origin, bounds request bodies, and routes requests through
the existing admission accounting and owned runtime lifecycle. It does not add
an inference engine, remote routing, automatic downloads, or experimental
optimization activation.

The initial implementation supports the documented OpenAI chat subset and SSE.
Open WebUI, Continue, API/CLI overhead, disconnect cancellation and real GGUF
acceptance remain evidence tasks and must be recorded before E1 is declared
complete.
