# E1 acceptance report

## Current evidence reconciliation — 2026-12-13

Decision: **ACCEPTED / CLOSED by owner review**.
Historical entries below are preserved; this section qualifies their evidence
scope.

Final E1 HEAD before merge: `c2595e5d926dab0d6061e4f71d491e066672ce5f`.
PR #14 targets `main`; merge is authorized by the owner and no release has
occurred. The branch
was published with a normal push and preserves the safety branch and Phase 8/
Phase 9 branches.

Fresh Python 3.12 validation on the reconciled implementation:

- Full pytest: **237 passed, 1 skipped**; hosted coverage: **82%**.
- Ruff lint and formatting: PASS (214 files).
- Wheel and sdist: PASS, including wheel built from sdist.
- New clean environment installed the wheel with dependencies: PASS.
- Import resolved from clean site-packages; CLI help outside the repository: PASS.

Real Linux CPU HTTP validation used the approved GGUF (verified SHA-256),
existing llama.cpp, one thread, context 128, and a private ephemeral bearer
token held in memory. An OS-assigned loopback port avoided existing services.
Proxy variables were removed only from the test process. Production tokens,
services and settings were not changed.

Sanitized SSE observations: first content at 1050.78 ms, subsequent content at
1077.28, 1110.97, 1145.88 ms, continuing through 3140.59 ms; terminal `stop`
at 3240.98 ms, runtime usage at 3241.07 ms (35 prompt, 62 completion,
97 total tokens), `[DONE]` at 3241.08 ms. HTTP status was 200.
These are real network chunk arrival measurements, not token-level ITL or
an Open WebUI browser trace.

Request cancellation returned 200; after completion, cancellation and recovery,
session snapshots each showed no active request, zero pending requests and
zero reserved bytes. The next real request returned `recovered` (HTTP 200).
The owned runtime was confirmed stopped after service cleanup.

Reserve remained **536870912 bytes (512 MiB)**. Available RAM was
4119949312 bytes before the run and 3979812864 bytes after cleanup. Total host
RAM fluctuations are not reservation leaks. The earlier approximately 1.5 GiB
measurement is historical: context 2048 must not be expected to reject under
today's larger available budget. No reserve or admission threshold was changed.

Post-rotation client validation (2026-12-13):

- The canonical API token was rotated with a protected atomic replacement. The
  new token authenticated `GET /v1/models` and chat requests; the previous token
  returned 401. Token values and rollback copies were not retained.
- The existing Open WebUI installation and database were reused. Its approved
  model was discovered; text generation returned the expected synthetic answer;
  an intermediate partial response was visible while `Generating...` and the
  terminal response reached `Response complete`.
- Browser cancellation via Stop left a partial response; a subsequent request
  returned the expected recovery marker. A second synthetic chat had a distinct
  conversation ID and independent response. No original chats were inspected.
- Existing Continue configuration had no Adaptive endpoint. A second
  `Adaptive Local E1` OpenAI-compatible model was added without changing the
  existing Ollama or unrelated provider entries; its replacement token is
  referenced through an owner-only local secret file. The owner completed the
  post-rotation Continue smoke: discovery, ordinary text generation,
  incremental streaming, cancellation followed by recovery, terminal response
  handling and independent conversations all **PASS**. Agent Mode, autocomplete
  and tool calling were not enabled or validated. Earlier NOT_TESTED observations
  remain historical.
- The API accepted `tools=[]` and `tools=null` with HTTP 200 and rejected a
  populated function definition with HTTP 400. This is neutral-field
  compatibility, not function-calling support.

Corrections to earlier claims:

- Prior logs show `Address already in use` for attempted API starts. This does
  not prove terminal sessions had distinct network namespaces, nor that the
  browser used the newly attempted process. Earlier namespace diagnosis and
  exact browser-process provenance remain unverified.
- Browser streaming is now evidenced by an intermediate partial response while
  generation remained active, plus the retained HTTP SSE trace. No raw network
  payload or credentials are included here.
- E1 does not enable prompt-cache reuse: `LlamaCppAdapter` defaults to
  `cache_prompt=False`, the runtime regression asserts the default payload, and
  the API uses one serialized managed session. Therefore the concurrent
  cache-reuse isolation scenario is **NOT_APPLICABLE** to this configuration;
  ordinary conversation separation remains separately evidenced.
- The original WebUI installation remains available; no original chats were
  read or modified in this verification.

CI 48293647974 at remote E1 failed Ruff formatting on Python 3.11 and 3.12;
E1 API run 48293647863 succeeded. Current local lint/format checks pass, but
there is no hosted CI PASS for unpublished local changes.

Hosted CI for final pre-merge HEAD passed: Python/API checks
`49103564571`, contract checks `49103564553`, and real CPU validation
`49103564551`. The malformed-role fix passed independent review and the full
regression suite. Validated scope is Linux x86_64 CPU inference, the text-only
OpenAI-compatible API, Open WebUI and Continue. Function calling, Agent Mode,
autocomplete, GPU/accelerator claims, other platforms and concurrent
prompt-cache reuse are outside this acceptance.

**Status: E1 formally closed — ACCEPTED within the limited validated scope.**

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

## Owner-provided local client evidence (2026-12-10)

The owner supplied additional real Linux CPU evidence from the preserved E1
runtime, Qwen2.5-0.5B-Instruct Q4_K_M model, Adaptive configuration and local
Open WebUI/Continue installations. It confirms OpenAI SDK compatibility, cold
and warm inference, HTTP cancellation and recovery, resource admission and
client isolation, Continue 2.1.0 basic chat/streaming, cancellation followed by
subsequent generation, `stream_options.include_usage`, and identical outputs
and token counts in five multi-turn comparisons against native llama.cpp.

Open WebUI discovers the registered model, but its generation request currently
contains the unsupported `tools` field and receives HTTP 400. Adaptive does not
silently discard this field or claim function-calling support. Empty tools and
nonempty function definitions must remain distinguishable; populated tool
definitions are explicitly unsupported. Open WebUI must be configured for
text-only chat with tools, web search, RAG and other optional tool capabilities
disabled. Continue's `AbortError3` after a manual stop is recorded as a
client-side observation, not as evidence of a backend defect.

This evidence closes the previously pending Continue checks but does not close
Open WebUI generation, final CI/packaging, token rotation, or owner review.

## Local compatibility execution (2026-12-10)

Development dependencies were installed in `/tmp/adaptive-e1-dev`. With local
loopback access enabled, the complete regression suite passed: 225 passed, 1
skipped. Ruff lint and formatting passed. Wheel and sdist builds passed, and
the wheel installed successfully with its declared dependencies into the clean
`/tmp/adaptive-e1-clean` environment; import and CLI help smoke checks passed.

The approved configuration was not changed. Its current 512 MiB safety reserve
rejected a request on the host's observed 1.59 GiB available RAM, so the direct
tools compatibility check used a separate temporary zero-reserve test
configuration. Against the real local service, `tools: []` and `tools: null`
returned HTTP 200 with generated output; a populated function definition
returned HTTP 400 `unsupported_parameter`. This is a compatibility result, not
function-calling support.

The existing Open WebUI 0.14.0 installation was inspected and preserved. Its
existing database contains one user, no tools and no functions; global tool,
tool-search, programmatic-tool-calling and web-search settings are disabled.
A separate fresh private data directory was used only to verify startup and
reached local account setup.
and reached local account setup. Real UI generation/cancellation/session tests
remain owner-assisted because completing account creation and using the
existing account requires owner interaction; no WebUI credentials were
created by this run. The rotated API token must be entered by the owner in
the existing WebUI connection configuration. A subsequent attempt to start
the existing installation against its existing database failed during startup
with SQLite `no such column: user.settings`; the database was not rewritten,
reset or replaced. Consequently, browser generation, streaming, cancellation,
recovery and session-isolation checks remain blocked by the WebUI migration
issue rather than being marked PASS.

## Open WebUI migration audit and copy validation (2026-12-10)

The earlier migration error was reproduced only when Open WebUI was started
without an explicit `DATA_DIR`; that invocation selected a different or
incomplete SQLite database. The preserved installation data at
`/home/gheubj/Adaptive-E1-WebUI/data` is Open WebUI 0.14.0, has migration
revision `3b7e1c9a5f20`, contains the `user.settings` column, one existing user,
one chat, zero tools and zero functions. The original database was backed up
before testing and was never reset, dropped or manually altered.

A full copy of the data directory was migrated and started successfully with
the existing user and chat history. Repeated startup on that copy also
completed. The initial local connection contained a leading tab in its URL and
an API token belonging to the other local Adaptive configuration; correcting
those values on the copy exposed the actual client behavior.

Real browser testing on the migrated copy showed that Open WebUI's default
built-in tool path sends a nonempty `tools` definition even when user tools and
global search/tool features are empty or disabled. Adaptive correctly rejected
that request with HTTP 400. Setting Open WebUI's supported text-only
`function_calling=legacy` mode on the copy removed the unsupported-tools error.
The subsequent request reached Adaptive but was rejected by the approved
resource-admission policy because the host lacked sufficient available RAM.
No zero-reserve setting was applied to the preserved installation; a separate
temporary reduced-context test configuration was used only for diagnosis and
is not a production recommendation.

Migration, login, preserved-data access, model discovery and text-only
request shaping are verified on the copy. Browser generation and streaming
remain blocked by resource admission on this host; cancellation, recovery and
session isolation are not claimed as PASS.

## Extended hosted CPU result and CI repair

Run [48107098214](https://github.com/Gheubj/Adaptive/actions/runs/48107098214)
at commit `78618012d15e6777de6b8bba7f6e09c9f0affca4` passed the extended
CPU protocol. Artifact 16190326715 reports `CPU_EXTENDED_PROTOCOL_PASSED`.
Four warm pairs matched both streaming and nonstreaming output hashes. Median
nonstreaming wall time was 1.442 s for resident Core and 1.451 s for API;
median streaming TTFT was 0.369 s and 0.377 s respectively. The effective
nonstreaming token rates were 16.65 and 16.54 tokens/s. Four cold pairs also
matched. These small, single-host comparisons do not establish general speedup
or negligible overhead for other workloads.

HTTP cancellation and disconnect checks passed, with cleanup from request start
in 0.572 s and 1.535 s and recovery in 0.914 s and 1.053 s respectively.
Both rejected stale cancellation. Two independent HTTP clients produced the
expected distinct outputs through a serialized managed session; no parallel
inference or cache isolation claim is made. Configured reserve rejection passed
without starting a runtime. SDK streaming and nonstreaming exact answers passed.
Open WebUI and Continue are explicitly NOT_TESTED in the artifact.

CI 48107098232 failed two managed CLI startup cases. The parameterized resource
snapshots were instantiated at collection time and could exceed the five-second
freshness limit before admission; the test now constructs them at execution
time. A separate intentionally stale snapshot case asserts rejection and
cleanup. Production freshness safeguards are unchanged. Fresh hosted CI is
required. E1 remains pending actual client checks and final owner review.

A six-second delay after pytest collection reproduced both hosted startup failures
on the unchanged checkpoint (two failed, one passed). With the test repair, all
four startup/freshness cases pass under the same delay. The unchanged local
full suite reported 210 passed and eight failures; this checkpoint reports 213
passed and six failures (the remaining failing IDs match the unchanged baseline).
Ruff and packaging were not available locally. No production code was changed.
## Final integration acceptance attempt (2026-12-10)

The previous browser failure was caused by separate terminal execution
namespaces: services started in different sessions could not reliably share
loopback connectivity. A coordinated runner was used for the temporary WebUI
copy with explicit `DATA_DIR`; the original installation and database were not
modified.

The browser environment used Open WebUI 0.14.0, model `approved`, supported
`function_calling=legacy`, the protected local API token file, and isolated
context length 128. Production configuration remained unchanged with its
512 MiB safety reserve.

Browser results:

- Basic generation: PASS. The browser received `готово` from `approved`.
- Streaming: PASS. The UI showed `Generating...`, then displayed a completed
  multi-word response and `Response complete`.
- Cancellation: PASS with limitation. The Stop control interrupted a long
  generation, leaving a partial response; a subsequent request succeeded.
- Recovery: PASS. After cancellation, the browser generated `recovered`.
- Session isolation: PASS for two independent conversations in the preserved
  test account. The alpha and beta conversations remained separate. A second
  user was not created.

Resource admission evidence:

- Available RAM was approximately 1.59 GiB and swap was essentially exhausted.
- The model file is 491,400,032 bytes.
- Context 2048 was rejected by the reserve-aware admission budget.
- Context 128 was admitted and produced real inference through the browser.
- The 512 MiB safety reserve was not lowered or disabled.
- The successful post-cancellation request shows that request accounting was
  released sufficiently for recovery; no accounting defect was found.

Authentication uses one bearer token loaded from an owner-only file and compared
with constant-time equality. The implementation has no overlapping token set
or revocation endpoint; replacement requires a controlled file cutover and
service restart. Production token rotation was not performed without explicit
owner authorization. No token value is recorded here.

The current local regression result is 233 passed, 1 skipped. Ruff lint and
format checks, wheel/sdist build, clean wheel installation, package import and
CLI help smoke test passed. The current HEAD has not been published, so no
GitHub Actions result exists for it. E1 remains NO-GO pending authorized token
rotation and independent acceptance review.

## Independent review and rotation preparation (2026-12-10)

An independent read-only review was completed in
`docs/E1_INDEPENDENT_REVIEW.md`. It confirms the implementation-level
authentication, tools-field, admission and cleanup claims. It qualifies the
browser evidence: the retained UI evidence does not provide a network-level
SSE/chunk trace, and the session test covered two conversations for one user,
not two users or concurrent multi-user isolation.

The secure cutover procedure is documented in
`docs/E1_TOKEN_ROTATION_RUNBOOK.md`. Production token rotation was deliberately
not performed. The API has one active token with no overlap or revocation
endpoint, so replacement requires owner authorization, a protected backup,
service restart and client updates.

Independent recommendation: **CONDITIONAL ACCEPT** for the implementation and
current evidence; final E1 closure remains **NO-GO** until the owner authorizes
token rotation and completes the remaining independent review actions.
