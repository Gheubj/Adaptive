# E1 Independent Acceptance Review

## Evidence correction, 2026-12-13

Current delivery status: published HEAD is
`1ec11cba4b25778136759b438fe96363999f8b75`; PR #14 is open as a draft and all
required hosted workflows passed for that HEAD. Token rotation succeeded: the
replacement token authenticated, the previous token was rejected, and the
existing Open WebUI installation recovered. The local Continue endpoint is
configured privately, but the post-rotation real client smoke is NOT_TESTED
because no Continue executable or VS Code extension is installed. Historical
owner-run Continue evidence remains valid for its original token/configuration.
Prompt-cache reuse is disabled (`cache_prompt=False`) in the validated E1 path;
this review does not claim concurrent cache-reuse isolation.

This document is a separate review pass in the same assistant task, not proof
of review by an independent person. The earlier conclusion is conditional;
final owner/independent reviewer acceptance is still required.

A fresh real-runtime HTTP SSE trace and cancellation/recovery/accounting check
is recorded in `E1_ACCEPTANCE_REPORT.md`. It confirms backend incremental
delivery, real usage, zero residual request reservations and owned-runtime
shutdown. It does not reproduce browser streaming or concurrent cache isolation.
The E1 specification explicitly includes concurrent-session cache isolation;
this is an outstanding gate, not an optional second-user enhancement.

The previous network-namespace diagnosis was not established: an API startup
failed with address-in-use, so browser process provenance was ambiguous.
The December 13 test instead owns its server on an OS-assigned port and verifies
its exact real adapter. The fresh suite again passed 233 tests, with one skip.

Formal final E1 recommendation is **CONDITIONAL ACCEPT** pending owner review,
the focused follow-up CI, and resolution or explicit acceptance of the
post-rotation Continue smoke limitation.

Date: 2026-12-10
Reviewed HEAD: `a394ede6ffc53e3989ecdb2a0c33cce35de84eb`
Branch: `codex/adaptive-ecosystem-e1`

## Methodology

This review was performed as a separate read-only audit of the implementation,
tests, acceptance report, configuration handling and the available browser
execution evidence. No application code, production configuration, token or
database was changed.

## Inspected components

- `src/adaptive_local/api.py`: bearer authentication, request validation,
  streaming transport and cleanup.
- `src/adaptive_local/resources/admission.py` and `resources/session.py`:
  reservation, rejection and release behavior.
- `src/adaptive_local/resources/schemas.py`: 512 MiB default reserve.
- `tests/test_api.py`, resource/session tests and memory tests.
- `docs/E1_ACCEPTANCE_REPORT.md`, `E1_CLIENT_VALIDATION.md` and
  `E1_COMPATIBILITY.md`.
- Preserved Open WebUI 0.14.0 copy and its browser evidence.

## Independent findings

### Confirmed

- `tools: null` and `tools: []` are accepted; non-empty tool definitions are
  rejected with HTTP 400. No function-calling support is claimed.
- The API loads one token from a file, requires owner-only permissions, and uses
  constant-time bearer comparison.
- The default resource reserve is `512 * 1024**2` bytes.
- Admission reservations include the estimated request budget plus the safety
  reserve and are released through request/session cleanup paths.
- The current local test result recorded for this HEAD is `233 passed, 1
  skipped`; the working tree currently contains only the acceptance-report
  documentation change.
- Browser generation, recovery and two-conversation testing were executed in a
  coordinated temporary WebUI copy using model `approved` and context 128.

### Supported by prior execution evidence, not independently reproduced here

- Exact inference-runtime provenance of the browser response.
- Network-level proof that multiple SSE chunks arrived incrementally. The UI
  showed an in-progress state and later completion, but no packet or captured
  chunk trace is retained in the evidence.
- Absence of an orphan runtime process after browser cancellation.
- Two-user isolation and concurrent multi-user isolation. The recorded test
  covered two conversations belonging to one user.
- Context-2048 rejection and context-128 acceptance were observed in prior
  local execution, but are not re-run during this read-only review.

## Potential regressions and security findings

No application defect was found in the inspected code. The principal evidence
limitation is overstatement risk: UI state transitions alone should not be used
as definitive proof of token-level streaming or multi-user isolation. The
single-token design also means rotation is a cutover, not an overlapping
rotation.

No credentials, token values, model weights or runtime binaries were found in
the repository changes reviewed.

## Required corrective actions

1. Capture a network/application-level stream trace during the final owner-led
   acceptance run, without recording credentials or prompt-sensitive data.
2. Perform authorized token cutover and verify every dependent client.
3. If multi-user isolation is required for the gate, add a second temporary
   user only in the copied WebUI database and repeat the isolation test.

## Independent recommendation

**CONDITIONAL ACCEPT** for the implementation and current E1 evidence, with
final E1 closure blocked on authorized token rotation, independent owner review,
and the evidence limitations above.
