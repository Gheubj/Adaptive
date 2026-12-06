# ADR-0025: Phase 10 experimental prefix-cache closure

## Status

Proposed for owner approval.

## Decision

Retain prefix caching as explicit experimental functionality. Do not make it an
automatic Adaptive default or claim validated Phase 10 acceleration.

## Evidence

The final GitHub-hosted confirmation run `47666272057` found deterministic
outputs and positive paired latency differences after separating cold standard,
warm standard and warm cache. However, the approved llama.cpp API did not expose
cached-token reuse telemetry. That prevents verifying the mechanism required by
the Phase 10 gate. N-gram speculation remains disabled because the approved
runtime builds do not support its required flags.

## Consequences

The Phase 10 result is `RESEARCH NO-GO — EXPERIMENTAL ONLY`. Future work may
reopen the gate only with a pinned runtime that exposes cache reuse telemetry,
the same quality controls, and independent confirmation. This decision does not
change Phase 8, Phase 9, or any roadmap acceptance criterion.
