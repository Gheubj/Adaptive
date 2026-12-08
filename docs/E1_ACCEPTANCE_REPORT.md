# E1 acceptance report

**Status: CPU SMOKE AND COLD PAIRS PASSED — E1 NOT ACCEPTED.**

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


## Hosted CPU research result (2026-12-08)

GitHub-hosted run [48073267699](https://github.com/Gheubj/Adaptive/actions/runs/48073267699)
completed successfully at commit `a5c802a928deb17104bff9cf577ca8631a381776`.
The independently inspected [measurement artifact](https://github.com/Gheubj/Adaptive/actions/runs/48073267699/artifacts/16174805984)
reports `CPU_SMOKE_AND_COLD_PAIRS_PASSED`. The host was Linux x86_64,
with the approved Qwen GGUF and llama.cpp revision a300a9c; the contract was
verified for the exact runner-local binary and hardware fingerprint.

- HTTP authentication, Origin rejection and registered-only model checks passed.
- Official OpenAI SDK model discovery and exact nonstreaming/streaming answer
  checks passed. Nonstream latency: 0.891 s; stream TTFT: 0.325 s;
  stream total: 0.426 s; terminal finish reason: stop (one observation each).
- Runtime adapter cancellation, timeout, exact answer and cleanup checks passed.
  This is adapter evidence, not proof of API disconnect or request cancellation.
- All four balanced cold CLI/API pairs produced identical output hashes with
  24 completion tokens per observation.

| Metric (median, 4 pairs) | CLI | API |
|---|---:|---:|
| Cold wall time (s) | 2.524 | 2.445 |
| Recorded request time (s) | 1.487 | 2.125 |
| Sampled peak process-tree RSS (MiB) | 820.1 | 810.0 |

API cold wall median was approximately 3.1% lower, but the sample is small and
not evidence of an acceleration. The request times have different measurement
boundaries (CLI adapter elapsed vs HTTP request wall time); their difference is
not a pure transport overhead estimate. RSS is sampled tree RSS, not unique memory.

E1 API workflow [48073267497](https://github.com/Gheubj/Adaptive/actions/runs/48073267497)
passed. CI [48073267498](https://github.com/Gheubj/Adaptive/actions/runs/48073267498)
failed at Ruff formatting on both Python versions, identifying one line in
`tests/test_e1_real_validation.py`. This follow-up applies the exact formatting
shown in the log; a fresh CI run must confirm it.

Open WebUI and Continue were explicitly NOT_TESTED. Warm matched-boundary
measurements, API-level cancellation/disconnect/recovery, concurrent client
isolation, clean-install/packaging verification of the final checkpoint and
full CI remain outstanding. No general compatibility, performance or release
claim is authorized. E1 remains pending final acceptance.

## Independent hosted replication and extended validation checkpoint

Run [48076542199](https://github.com/Gheubj/Adaptive/actions/runs/48076542199)
at commit `8e2f8c1a23aec0d1c110dbcc8ce44a552115ee79` independently repeated the
CPU smoke and four cold pairs. Artifact 16176041582 was inspected. All four
pairs matched, with 24 completion tokens per observation. SDK model discovery,
exact nonstreaming and streaming answers, authentication, Origin rejection and
registered-only model checks passed. SDK TTFT was 0.323 s, streaming wall time
0.424 s, nonstreaming wall time 0.907 s. The median cold wall times were CLI
2.421 s and API 2.454 s; sampled tree RSS medians were 809.6 and 806.6 MiB.
Across both runs all eight pairs had matching output hashes. The median cold
wall-time difference changed sign, so these small experiments do not establish
an acceleration. Main CI 48076542198 and E1 API CI 48076542296 also passed.

The extended CPU protocol (`e1-real-cpu-v2`) adds four balanced warm resident
core/API pairs (not persistent CLI), fixed sampling and disabled experimental
cache reuse, nonstreaming wall time/token rate, stream TTFT/wall time, output
hashes and resident runtime RSS snapshots. It also checks two independently
connected clients with synchronized submission and distinct control answers,
request-specific HTTP cancellation, disconnect cleanup, post-cancellation
recovery and stale cancellation rejection. A separate service with a deliberately
prohibitive configured safety reserve must reject streaming before HTTP 200
without starting a runtime. That is a configured admission test, not a physical
memory pressure experiment. Only controlled diagnostic codes, hashes and
sanitized measurements are exported. No new optimization or gate is enabled.

Six additional synthetic regression/harness tests pass; the 29 targeted tests
pass. The complete isolated-container suite reports 210 passed and eight
known failures (six power-supply telemetry and two managed CLI admission cases).
Compilation and Git diff checks pass. Ruff and packaging tools could not be
installed in this container; hosted CI must confirm formatting and packaging.
The extended live protocol has not yet been executed. Open WebUI and Continue
remain NOT_TESTED; see `E1_CLIENT_VALIDATION.md` for owner-run real-client checks.
Concurrent output isolation is not proof of cache isolation or parallel inference.
No merge, publication, or E1 acceptance is authorized by this checkpoint.
