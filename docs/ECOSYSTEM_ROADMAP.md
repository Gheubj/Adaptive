# Adaptive Ecosystem — roadmap extension

Date: 2026-12-06
Status: Owner-approved product direction; implementation milestones require separate authorization.
Baseline: MASTER_ROADMAP.md v2.0 (21 phases), unchanged.

## Product direction

Adaptive is an open-source optimization layer for local AI. Users should be able to benefit from the same engine through their preferred application without moving their workflows into Adaptive Desktop. Performance, memory savings and reliability claims require reproducible evidence for the relevant hardware, model, runtime and workload.

One core, multiple optional interfaces:
- Adaptive Engine: hardware intelligence, runtime/model management, placement, admission, benchmarking and evidence-based optimization.
- Adaptive CLI: existing command-line interface.
- Adaptive Local API: optional local service exposing the same managed inference lifecycle.
- Adaptive SDK: optional developer-facing Python interface, later additional language bindings if justified.
- Adaptive Desktop: first-party graphical client, not a separate inference engine.

No required cloud account, hosted inference, cloud routing, BYOK or public HTTP service is introduced. CLI-only users must not need desktop or HTTP dependencies.

## Milestones

| ID | Priority | Deliverable | Placement / dependencies |
|---|---|---|---|
| E0 | P0 | Architecture/contracts, integration compatibility matrix, design baseline | Planning now; no Phase 11 scope expansion |
| E1 | P0 | Opt-in OpenAI-compatible loopback API, real Open WebUI and Continue quickstarts | Proposed first product-facing milestone after Phase 11 review and separate owner authorization; use only accepted core capabilities |
| E2 | P1 | Stable Python SDK, GGUF import/reuse, Cline/AnythingLLM/Jan/Cherry Studio and LangChain client recipes | After E1 contract and real client validation |
| E3 | P1 | Optional Ollama-compatible API subset and read-only library import | After E1; verify schemas and licenses; explicit endpoint selection |
| E4 | P1 | Desktop integrations settings and guided setup | Phase 20; approved Desktop v2 baseline, E1 contracts; early prototype only with separate authorization |
| E5 | P2 | Upstream provider integrations, container distribution, developer documentation | After corresponding real compatibility validation; coordinate with Phase 17.5 and Phase 20 |
| E6 | P3 | TypeScript/Rust/C++ SDKs or embeddable engine | After stable contracts and demonstrated demand; avoid duplicating native runtime work in Phase 14 |

Release numbers and implementation order within this optional track are provisional. No new numbered core phase, release, gate waiver or automatic implementation authorization is created. Phase 11 stays focused on memory calibration. Phase 5R, 8, 9 and experimental Phase 10 constraints remain intact. Resolve overlapping implementation branches before integration. Phase 17.5 and Phase 20 remain the relevant baseline integration and production milestones; Phase 18 remains the authority for cross-device networking.

## E1: local service MVP

Proposed optional command: `adaptive serve` (not a claim that current published packages implement it).
- OpenAI-compatible subset: GET /v1/models, POST /v1/chat/completions, streaming SSE, finish reasons and usage when observable; consistent structured errors. Document unsupported parameters. Add embeddings, Responses API, tool calling, structured outputs or multimodal support only when capability-verified and client demand warrants it.
- Reuse the production RuntimeAdapter, model registry, request lifecycle, admission/reservation, cancellation and safe fallback. Do not start a parallel unmanaged inference system or imply all runtime features are interchangeable.
- Default off; explicit start, bind to 127.0.0.1 by default, per-installation/session local authentication with a securely generated token, constrained CORS and Host validation, resource limits, bounded queues, request timeouts and cancellation. Protect against browser/DNS rebinding and unauthorized local callers. No automatic LAN exposure, telemetry upload, remote code execution, or unapproved downloads.
- Expose only accepted capabilities, accurate runtime/model IDs and evidence status. Standard decoding remains the safe fallback; experimental optimization is never promoted by using an API.
- API contract version, client compatibility matrix, integration fixtures, CLI/SDK regression and privacy-safe diagnostic export. Use independent sessions/cache ownership; no cross-client leakage.

Acceptance: from clean install, run an existing reviewed GGUF through the same managed engine in real Open WebUI and Continue clients. Verify model discovery, streaming, cancellation/disconnect, errors, resource limits, auth, local-only binding, concurrent sessions and clean shutdown. Compare equivalent CLI/API workloads; report service overhead and actual quality. Do not claim compatibility solely from an HTTP mock.

## E2–E3: developer access and compatibility

Use a thin Python SDK over stable core contracts (or the optional service where appropriate); keep configuration and ownership semantics identical to CLI. Document exact supported API versions, error mapping and cancellation. Provide client recipes for Cline, AnythingLLM, Jan, Cherry Studio, LangChain and LiteLLM only after real testing. LM Studio integration is exploratory: verify whether it can consume an external engine; do not promise replacement of its internal runtime.

Ollama compatibility is a separately versioned optional adapter, not an impersonation or replacement of a user's installed service. Investigate /api/tags, /api/chat, /api/generate, streaming NDJSON and lifecycle semantics; support only verified subsets. For importing models, read existing manifests/blobs with consent, verify compatible GGUF, revision, template, tokenizer and license; do not modify Ollama stores or duplicate weights unnecessarily. Use configurable non-conflicting ports and explicit client setup. Unsupported routes must fail clearly.

## E4: approved Desktop design

Use the owner-approved Adaptive_Desktop_Prototype_v2.html and Adaptive_Desktop_Design_Baseline.md as the visual reference; retrieve the saved owner copy before implementation. Preserve black/graphite/white monochrome ChatGPT Desktop-inspired design, left chat/history/model navigation, centered conversation/composer, model selection, unobtrusive resource indicators and Advanced Mode for technical controls.

Exactly three user-facing modes: Auto (includes Balanced), Performance, Quality. Map these to verified engine policies without claiming research-only profiles are production-ready; explain limits and never silently switch model, context or sampling.

Add Settings > Integrations, not a busy main-screen panel: local service toggle, endpoint and token copy, status, supported-client setup guides and explicit permissions. Any config changes require preview, consent and rollback. Never embed credentials in logs or exported diagnostics. Keep UI functional without external integrations. Tauri/React and packaging choices remain subject to Phase 20 feasibility and security review. No UI implementation is authorized by this planning document.

## E5–E6: adoption and distribution

Prioritize useful documentation and reproducible quickstarts before upstream PRs; follow maintainers' contribution policies and only claim native provider status after acceptance. Consider Docker images (optional, local-first), package-manager distribution, IDE marketplace tools only where needed, and stable bindings based on actual developer demand. Do not publish into third-party marketplaces or send upstream PRs without owner authorization.

GPU tester distribution improvement: investigate a small signed or checksum-verifiable bootstrapper, selecting only the appropriate approved runtime and dependencies, resumable downloads, pinned hashes, clear disk/size/consent prompts and local result archive. Keep the existing Phase 8 tester immutable for ongoing experiments. Phase 19 governs opt-in community benchmark data: no prompts, credentials, personal paths or hardware serials in public results.

## Success measures

Track clean onboarding completion, time to first local response, real client compatibility by version, API/CLI overhead, failure recovery, reproducible performance and memory outcomes, and voluntary adoption signals (downloads, integration issues, contributors). No mandatory telemetry; optional metrics must be consented and privacy-preserving. Report negative benchmarks, unsupported combinations and unavailable features. Third-party compatibility is not an affiliation or endorsement.

## Execution

Record this extension in docs/ROADMAP_ADDENDUM.md. Preserve MASTER_ROADMAP.md and all existing phase gates. Keep active Phase 11 and stacked GPU PRs unchanged. Select the first implementation milestone by explicit owner decision after the current phase review.
