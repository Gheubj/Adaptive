# E1 onboarding milestone proposal

Status: proposal only; does not change the master roadmap or authorize a new
distribution architecture.

## Goal

Reduce ordinary local setup to one guided command while keeping the existing
verified runtime, model registry, resource admission, security defaults and
evidence boundaries.

## Proposed user flow

1. `adaptive setup` detects hardware and available RAM, runs `adaptive doctor`,
   and explains missing or stale runtime/model evidence.
2. The task selector maps a task to a verified model recommendation, showing
   size, context, license, resource needs and evidence before download.
3. `adaptive pull` downloads only pinned, checksum-verified artifacts after
   consent, with resumable storage and disk-space checks.
4. `adaptive serve` starts the loopback API with an owner-only token, strict
   Host/Origin checks and process-local proxy diagnostics.
5. `adaptive integrate continue` writes a local configuration template without
   embedding the token in the repository or logs.
6. `adaptive integrate open-webui` prints exact connection values and text-only
   capability settings, including unsupported tools/function calling.

## Safety and diagnostics

- Reuse evidence-backed hardware collectors; never infer acceleration from names.
- Reject insufficient RAM/disk before download and explain the reason.
- Use pinned hashes, clear size/license prompts, atomic activation and rollback.
- Distinguish missing, stale, failed and unavailable telemetry, including RAM,
  swap pressure, proxy routing and local port conflicts.
- Do not upload telemetry, expose LAN listeners, log credentials or silently
  alter third-party application settings.

## Existing command surface to reuse

The current CLI already exposes `doctor`, `hardware`, `models`, `recommend`,
`pull`, `setup`, `serve`, `runtime` and `run`. Extend these commands and add
only the two explicit integration subcommands after real client checks; do not
introduce a parallel installer or runtime manager.

## Acceptance evidence

Measure clean-install completion, time to first local response, artifact hashes,
proxy diagnostics, RAM/disk rejection, API startup and real Continue/Open WebUI
setup on an isolated profile. Record unsupported features and negative results;
owner review is required before implementation.

## Proposed implementation plan

1. **Setup orchestration** — extend the existing `setup`, `doctor`, `serve`
   and `run` paths with a guided, resumable flow. Reuse current configuration,
   registry and admission services; do not create a second installer stack.
2. **Hardware and task recommendation** — collect only evidence-backed CPU,
   memory, disk and platform facts, then select from a pinned task/model
   catalog. Recommendations must show assumptions and refuse when evidence is
   insufficient.
3. **Artifact activation** — add consent, checksum/signature verification,
   resumable download, disk checks, atomic activation and rollback around the
   existing runtime/model artifacts.
4. **Integrations and diagnostics** — add `adaptive integrate continue` and
   `adaptive integrate open-webui` as configuration/reporting commands. They
   must preserve tokens, disable unsupported tool capabilities explicitly and
   explain proxy, port and resource failures.

## Platform scope, complexity and dependencies

The first milestone should target Linux x86_64, matching the verified E1
runtime and CPU evidence. macOS, Windows and non-x86 Linux should remain
follow-on targets until equivalent runtime, artifact and resource-admission
evidence exists. Overall complexity is medium-high: setup and integrations are
medium, while verified artifact distribution and cross-platform hardware
evidence are high.

Dependencies are the existing CLI/configuration layer, hardware collectors,
model registry, resource admission, a pinned artifact catalog, checksum/signing
metadata, the tested local API, and documented Continue/Open WebUI versions.
No mandatory cloud service or telemetry backend is required.

## Acceptance criteria for implementation

- A clean supported Linux machine completes setup without manual compilation.
- Hardware, RAM, disk, proxy and port diagnostics are actionable and do not
  claim unverified acceleration.
- The recommended model and runtime are pinned, verified and consented to;
  insufficient resources prevent download or startup with a clear reason.
- The loopback API starts with secure token handling and survives restart.
- Continue and Open WebUI receive reproducible configuration; Open WebUI is
  explicitly text-only unless a future approved function-calling implementation
  exists.
- Re-running setup is idempotent, interrupted downloads recover safely, and
  rollback leaves the prior working installation intact.
- Tests cover clean install, verification failures, resource rejection,
  proxy diagnostics, integrations, secret handling and recovery on the
  supported platform.
