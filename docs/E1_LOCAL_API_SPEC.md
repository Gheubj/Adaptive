# Ecosystem E1 — Optional Local API specification

## Status

Owner-authorized implementation milestone after Phase 11 research closure. The
API remains optional and does not change the default CLI or any experimental
optimization status.

## Scope

`adaptive serve` is an opt-in, loopback-only service over the existing
Adaptive Core. It must reuse `RuntimeAdapter`, model registry, owned-process
lifecycle, cancellation, AdmissionController, Resource Manager, and standard
decoding fallback. It must not create another inference engine, cloud router,
or automatic downloader.

## Initial contract

| Endpoint | Behaviour |
|---|---|
| `GET /v1/models` | Enumerate only locally registered, compatible models and truthful runtime status. |
| `POST /v1/chat/completions` | OpenAI-compatible supported subset; reject unsupported fields explicitly. |
| `POST /v1/chat/completions` with `stream=true` | SSE chunks, finish reason, disconnect cancellation, bounded queue. |
| `POST /v1/requests/{id}/cancel` | Cancel only an Adaptive-owned request; never affect a later request. |

Default bind is `127.0.0.1`; LAN binding needs separate explicit consent and
security review. The service starts disabled and uses a securely generated
per-installation token. It validates Host and Origin, uses restricted CORS,
bounded request bodies/queues/timeouts, and excludes credentials/prompts from
diagnostic exports.

## Lifecycle and safety

Every API request receives a lifecycle ID and passes the same reserve-aware
admission path as managed CLI inference. Unknown memory or unsafe pressure
rejects before runtime load. Cancellation, disconnect, timeout, fallback,
runtime restart, and shutdown must leave no owned process or reservation.
Cache ownership is per session/client identity; experimental decoding remains
off unless exact evidence permits it.

## Acceptance evidence

From a clean install and an existing reviewed GGUF: validate real Open WebUI
and Continue model discovery, streaming, cancellation, errors, token auth,
loopback isolation, concurrent-session cache isolation, resource rejection,
and clean shutdown. Compare equivalent CLI/API workloads and report API
overhead, quality, and limitations. HTTP mocks alone are insufficient.
