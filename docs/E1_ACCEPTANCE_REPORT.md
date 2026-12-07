# E1 acceptance report

**Status: RESEARCH RUN PENDING — NOT ACCEPTED.**

The repair checkpoint preserves the nine preceding E1 commits. It adds synchronous
stream admission, registered-only model resolution, bounded connections, explicit SSE
errors, request record release, role preservation and real runtime lifecycle handling.
It does not change Phase 11's experimental memory boundary or other roadmap gates.

Local checks in the isolated audit environment: 203 passed, 6 failed. The six failures
are the previously observed missing `/sys/class/power_supply` telemetry failures.
The focused API, resource/session, runtime, CLI and Phase 5 concurrency/lifecycle suite
passed (56 tests). Compilation and Git diff checks passed. Ruff and packaging could
not be verified in this environment because the tools were unavailable.

The research workflow provisions the approved pinned llama.cpp revision and verified
Qwen artifact, checks authenticated readiness, runs the official SDK, and records four
balanced cold CLI/API comparison blocks with fixed sampling, output hashes, timings,
tokens and sampled process-tree memory. This comparison is not a pure transport
overhead measurement. Runtime binaries, token and registry stay in the private runner
workspace. Only measurements.json is uploaded. All actual measurements remain pending.

Real cancellation/recovery validation, warm paired transport measurements, actual
Open WebUI and Continue client checks, CI, packaging and final acceptance remain
outstanding. Do not publish, merge or claim compatibility based on this checkpoint.
