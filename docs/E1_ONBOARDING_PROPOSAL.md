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
