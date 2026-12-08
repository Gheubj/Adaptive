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

## Benchmark recovery checkpoint

GitHub run 47920165959 provisioned the approved runtime and model and advanced past
HTTP/SDK validation, then failed in `cold_pair_benchmark`. The original log only
reported `RuntimeError`; the exact subprocess error was not preserved. Source review
and a synthetic regression reproduce a deterministic blocker: the fresh runner's
CLI runtime selector requires matching real contract evidence, but provisioning
previously generated only artifact identity evidence.

The recovery workflow runs the existing Phase 7 real adapter contract (including
cancellation, timeout and cleanup) before the cold pairs, and records the successful
contract for the exact binary and host in the private runner cache. It passes that
cache explicitly to the CLI. No selector checks are bypassed. Failed contracts do
not authorize the benchmark. The harness now retains partial pair observations and
exports controlled diagnostic codes, exit status, and active block/arm, not raw
stderr, prompts or tokens. The recorded contract is runner-local evidence, not a
portable verification of other builds or platforms.

Local regression evidence (Python 3.13, isolated container): 23 targeted tests
passed; full suite 204 passed, 8 failed. The unchanged 67fe88a baseline had 201
passed and the exact same eight failing test IDs (six missing power-supply related
failures and two managed CLI admission failures). Three new synthetic regression
tests passed. Ruff, wheel/sdist and live inference have not been independently run
for this checkpoint. The next hosted run must establish actual contract success
and benchmark outcomes; warm overhead, API cancellation/recovery and actual
Open WebUI/Continue compatibility remain pending. E1 is not accepted.
