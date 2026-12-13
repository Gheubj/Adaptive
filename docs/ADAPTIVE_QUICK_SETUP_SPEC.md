# Adaptive Quick Setup — Linux x86_64 specification

Status: proposal for the next owner-approved milestone. This document does not
authorize implementation, roadmap changes or Phase 12 work.

## Objective

Provide a guided first-run path that installs verified runtime and model
artifacts without manual compilation or configuration-file editing, detects
the local machine conservatively, starts the loopback API securely, and gives
reproducible Continue/Open WebUI setup instructions.

## Scope

The first release targets Linux x86_64 with CPU inference and the already
validated local API. It reuses the existing `adaptive setup`, `doctor`,
`hardware`, `recommend`, `models`, `pull`, `serve`, `runtime` and `run` command
surfaces, registry, resource admission and hardware collectors. It does not
claim GPU acceleration, support other platforms, implement function calling,
or change the E1 API contract.

## User flow

1. `adaptive setup` runs hardware, RAM, disk, proxy and loopback-port checks.
2. The task selector presents a pinned model/runtime recommendation with size,
   license, required resources and evidence before download.
3. The user approves a resumable download; hashes/signatures are verified
   before atomic activation and the previous working installation is retained.
4. Setup writes the local config and owner-only token, then starts `adaptive
   serve` on loopback with the 512 MiB reserve intact.
5. `adaptive integrate continue` and `adaptive integrate open-webui` emit
   private, copyable configuration guidance. Open WebUI is text-only unless a
   separately approved function-calling implementation exists.

## Measurable acceptance criteria

- On a clean supported Linux x86_64 account with network access, setup reaches a
  ready local API without compiling a runtime or requiring manual config edits.
- The selected runtime and model are pinned and verified; the recorded hashes
  match the catalog, and a mismatch prevents activation.
- Hardware, available RAM, disk, proxy and occupied-port diagnostics return
  actionable outcomes. Unknown telemetry does not become an acceleration claim.
- A recommended model is shown with its resource budget and task rationale;
  insufficient RAM or disk prevents download/startup with a clear error.
- The API answers authenticated `/v1/models` and one text completion on
  `127.0.0.1`, preserves the 512 MiB reserve and creates a mode-600 token.
- A second setup run is idempotent; an interrupted download resumes safely; a
  failed activation leaves the prior working installation usable.
- Continue and Open WebUI instructions identify the supported endpoint, token
  location, proxy exclusions and text-only capability limits without exposing
  secrets or changing unrelated client settings.
- Automated tests cover clean setup, verification failure, resource rejection,
  proxy/port diagnostics, secret handling, idempotency, recovery and both
  integration reports on Linux x86_64.

## Complexity and dependencies

Overall complexity is medium-high: orchestration and diagnostics are medium;
artifact catalog/signature distribution and recovery are high. Dependencies are
the current CLI/configuration layer, evidence-backed collectors, registry,
resource admission, a signed artifact catalog, storage with atomic replacement,
the tested local API and documented client configuration formats. No telemetry
backend is required.

## Explicit non-goals

No implementation is included in E1. Do not add a parallel installer, download
unverified artifacts, edit the master roadmap, expose a LAN listener, silently
enable tools, or start cross-platform distribution work before separate owner
approval.
