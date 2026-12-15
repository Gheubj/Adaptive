# Architecture Decisions

## ADR-0001: preserve the old product by branch and research archive

Decision: `legacy/adaptiveai-router` points to the exact pre-reboot main commit. Historical files
are grouped under `research/legacy_adaptiveai/` and excluded from builds. This avoids destructive
history changes while keeping the active product understandable.

## ADR-0002: use `adaptive-local` and `adaptive_local`

Decision: keep brand/CLI `Adaptive`/`adaptive`, use distribution `adaptive-local`, and import
`adaptive_local`. The `adaptive` Python namespace is occupied by another active project. Namespace
safety is more important than matching the brand exactly.

## ADR-0003: retain HTTPX only for private runtime transport

Decision: Phase 0 reuses llama-server's proven API on `127.0.0.1`. Replacing it with a new direct
binding would be an unnecessary runtime rewrite. Adaptive itself exposes no HTTP server.

## ADR-0004: explicit model execution only

Decision: `adaptive run` requires a model ID or GGUF path. It does not select, recommend, tune, or
download. This keeps Phase 0 separate from Phases 4, 6, 7, and 15.

## ADR-0005: conservative resource guard

Decision: reject a load when currently available RAM is less than weight-file size plus 512 MiB.
This is a simple safety guard, not a memory estimator or OOM-prevention claim. Calibration belongs
to later phases.

## ADR-0006: evidence-first hardware schema

Decision: use strict Pydantic schema v1 with byte/hertz/second base units and explicit evidence.
Unknown, unavailable, failed and not-applicable values stay distinct. No device-name inference is
allowed to prove a compute backend.

## ADR-0007: stable fingerprint and fresh snapshot

Decision: hash canonical stable configuration only. Dynamic memory, utilization, frequency,
temperature and power readings live in a fresh `ResourceSnapshot`, including on cache hits.

## ADR-0008: native short microbenchmarks without NumPy

Decision: use bounded libc memory operations plus CPython/OpenSSL SHA-256. This avoids a mandatory
heavy dependency while measuring native operations instead of a Python byte loop. Results are
operation-specific diagnostics, not general CPU or DRAM scores.

## ADR-0009: manifest-pinned runtime management

Decision: managed runtimes use strict manifests, isolated cache directories, explicit approval,
safe extraction, executable hash/probe and atomic activation. Binaries are never placed in the
wheel, global PATH or system directories.

## ADR-0010: honest provenance for the Phase 3 artifact

Decision: label the tested llama.cpp archive as locally built from pinned official source. Its hash
is integrity evidence, not upstream authenticity. Because no reviewed upstream binary URL backs
these exact bytes, the catalog leaves `download_url` empty instead of inventing one.

## ADR-0011: cancellation by owned-process termination

Decision: Phase 3 cancellation terminates only Adaptive's llama-server process group and requires
reload. This has a higher restart cost but provides observable backend termination without claiming
unsupported per-request cancellation semantics.

## ADR-0012: independent evidence before profile activation

Decision: search measurements may propose a candidate but may never activate it. Activation requires
a separate randomized validation satisfying frozen practical-effect, uncertainty, quality, memory,
TTFT and error-rate gates. Failure retains the Adaptive default.

## ADR-0013: user intent outranks cached optimization

Decision: explicit CLI execution parameters and explicit configuration files take priority over an
explicitly requested cached profile. Ordinary `adaptive run` never applies an AutoTune profile.
`--no-profile` is an unconditional opt-out. Profiles are invalidated by
hardware/model/runtime/context/objective/RAM mismatches or cache corruption.

## ADR-0014: optional TPE, dependency-free safe core

Decision: heuristic, random and successive-halving strategies remain available in the core package.
Optuna TPE is an `autotune` optional extra and fails clearly when absent; missing optimization
dependencies never trigger hidden installation or a different algorithm.

## ADR-0015: Phase 4 final gate is NO-GO pending owner research-status decision

Decision: the preliminary bounded GO is superseded by final validation. The 5-thread search winner
failed aggregate independent validation, and fresh confirmatory measurements accepted none of four
long-workload hypotheses after multiple-comparison control. Keep the 6-thread default and do not
start Phase 5. Only the owner may classify the completed infrastructure as GO / RESEARCH NO-GO.

## ADR-0016: close Phase 4 as GO / RESEARCH NO-GO and keep AutoTune research-only

Decision: accept the measurement, search, validation, Pareto and profile-cache infrastructure, but
reject the tested acceleration hypothesis. Confirmatory experiments accepted 0/4 hypotheses. The
quality audit found a first-number extraction defect in numeric evaluator v1.0; evaluator v1.1 uses
full-response numeric matching and historical evidence remains immutable. A frozen real-model
sanity suite demonstrated a working end-to-end pipeline and a strong model/suite floor effect.
Profiles require explicit `adaptive run --profile ...`; manual settings win and rejected profiles
remain unusable. This decision closes Phase 4 and does not authorize Phase 5.

## ADR-0017: Phase 5 remains opt-in and fail-closed

Decision: Resource management may observe and make in-process admission decisions only after
explicit `--resource-management` opt-in. OS-level actions require a verified Adaptive-owned child,
permission, a reversible bounded scope, and effective-state verification. In the current host,
cgroup v2 is detected but no writable delegated scope exists; hardware cgroup validation remains
blocked and Phase 5 is not complete.

## ADR-0018: session-owned lifecycle with one bounded rollback

Decision: `ManagedRuntimeSession` is the authoritative owner for idle unload, reload and restart of the
runtime it owns. Adapter evidence classifies configuration changes conservatively; unknown or unsupported
changes do not proceed, and model/context/quality-sensitive changes cannot be autonomous. A restart waits
for a request boundary, makes one rollback attempt on failure, and enters an explicit failed state if both
replacement and rollback fail. This avoids silent request replay, stale monitor PIDs, and unlimited restart
loops while keeping Phase 5 scoped to in-process owned-runtime controls.

## ADR-0019: accept Phase 5 software and defer the experimental gate as Phase 5R

Decision: the owner explicitly accepts the completed Phase 5 software work and authorizes Phase 6
to begin before the original Phase 5 experimental gate is satisfied. This is an execution-order
exception only: it does not modify `MASTER_ROADMAP.md`, weaken its gate, or establish a performance
claim. Phase 5A–5D behavioural acceptance, Phase 5E control hardening, the bounded real llama.cpp
lifecycle smoke, and the 146 passed / 1 skipped baseline are preserved.

Rationale: the available host lacks a dedicated exclusive writable delegated cgroup-v2 scope with
the required controllers, has insufficient safe RAM/swap headroom for a bounded competing-workload
experiment, and the project does not yet expose a runnable production A/B/C cgroup benchmark harness.
The original requirements are moved to the explicit research milestone **Phase 5R — Resource
Management Experimental Validation**. Resource management remains explicit opt-in; unverified
cgroup controls remain unavailable for production execution; unmanaged inference is unchanged; and
AutoTune remains research-only. Phase 5R must be completed before claiming validated Resource
Manager performance or promoting unverified OS controls to production defaults.

## ADR-0020: runtime selection is evidence-only and fails closed

Decision: Phase 7 lists roadmap runtimes separately from verified implementations. Automatic
selection requires a locally executable, compatible runtime with a recorded build identity; unknown,
unsupported, incompatible, or merely described engines are excluded. Explicit selection cannot
override this requirement. The only implemented adapter on the current host is llama.cpp for
Linux x86_64 CPU + GGUF. A last-known-good selection is reused only when the model hash, hardware
fingerprint, runtime identifier and build identity match. Optimization packs require exact
provenance and validated status.

Rationale: a larger model file, a runtime name, or a mocked test is not evidence that an engine is
compatible, higher quality, or faster. This prevents implicit installation or backend substitution.
A second real runtime and paired measured evidence remain mandatory for the Phase 7 gate.

## ADR-0021: comparative runtime evidence must be quality-gated and conclusive

Decision: automatic runtime selection may consume comparative measurements only when each record
matches the exact model hash, hardware fingerprint, workload and runtime build, has validated
provenance, at least eight samples, passed quality and reliability checks, and has a bounded latency
confidence interval. It may switch from the verified default only when the candidate's upper
end-to-end latency bound is strictly below every alternative's lower bound. Overlap, stale identity,
unknown quality, missing evidence or failed persistence is inconclusive and leaves the safe default
in place.

Rationale: availability, a binary hash, an individual fast run or a mean without uncertainty cannot
justify a performance selection. This preserves the original Phase 7 evidence requirement while
allowing the selector to consume actual validated evidence once it exists.

## ADR-0022: runtime verification is contract evidence, not executable discovery

Decision: discovering an executable and calculating its SHA-256 marks a runtime as `DETECTED`, not
`VERIFIED`. Verification requires independently recorded successful real-adapter contract evidence.
This protects automatic selection from treating a corrupt, incompatible or merely present binary as
validated. Historical llama.cpp verification is explicitly identified as such; a future ik_llama.cpp
build must complete its own real contract run before becoming eligible.

## ADR-0024: Phase 10 is fail-closed while Phase 8 and 9 hardware gates remain pending

Decision: the owner authorized independent Phase 10 software development from
stable main. Decoding and caching techniques need exact verified runtime/model
evidence and quality-preserving measured benefit; otherwise Adaptive uses
standard decoding. This preserves Phase 8, Phase 9 and Phase 10 original gates.
See `docs/decisions/ADR-0024-phase10-software-with-pending-hardware-gates.md`.

## ADR-0027: close Phase 11 memory research as experimental-only

Decision: accept the conservative estimator, admission bridge and isolated
runner calibration, but reject automatic memory optimization. On the recorded
CPU runner, mmap moved memory to file-backed pages while increasing RSS/PSS;
the estimator correctly rejects unknown KV dimensions rather than guessing.
No automatic memory profile or unsupported cache/offload mechanism is enabled.
See `docs/decisions/ADR-0027-phase11-memory-research-closure.md`.

## ADR-0028: close E1 with a bounded client-compatibility scope

Decision: E1 is accepted only for Linux x86_64 CPU inference through the
text-only OpenAI-compatible local API, Open WebUI and Continue. The owner
confirmed Continue discovery, text generation, incremental streaming,
cancellation/recovery, terminal handling and independent conversations after
token rotation. Open WebUI and API evidence is recorded separately, and
historical evidence is retained rather than rewritten.

Prompt-cache reuse remains disabled in the validated E1 path
(`cache_prompt=False`); no concurrent cache-reuse isolation claim is made.
Function calling, Agent Mode, autocomplete, GPU/accelerator optimization,
other platforms and package/release publication are not part of E1. Phase 8,
Phase 9, Quick Setup and Phase 12 require separate authorization.

## ADR-0029: Quick Setup uses one stable owner-owned state root and authenticated runtime provenance

Decision: the Linux x86_64 Quick Setup path reuses the existing registry, runtime
installer, hardware collectors and API. Generated state is stored below
`~/.adaptive` with atomic configuration writes and owner-only token permissions;
existing explicit `--config` workflows remain supported. Continue and Open WebUI
commands emit private guidance only and do not rewrite third-party configuration.

Network runtime manifests must carry authenticated provenance in addition to a
SHA-256 digest. The installer resumes only a matching HTTP range, verifies the
complete archive and executable before activation, and preserves rollback state.
The portable producer workflow passed on `3afa41e` in Actions run
`49148027895` with an attested candidate artifact. The checked-in local runtime
catalog still has no download URL and cannot be advertised as a public artifact;
publication, immutable trust-anchor registration for the published URL, and the
empty-environment clean-download experiment remain owner-authorized follow-up
work.

## ADR-0030: Quick Setup commits only after verified first inference

Decision: Quick Setup stages the generated configuration, model registry and newly created token;
it publishes them only after real managed CPU inference and authenticated loopback API generation
return non-empty content. Existing configuration, registry, token and runtime activation metadata
are restored on verification failure. Existing thread count and resource policy are reused, with
the 512 MiB safety reserve enforced. This is a bounded transactional safety fix, not a new
configuration framework.

## ADR-0031: Phase 12 starts with a conservative CPU GGUF pilot

Decision: implement the quantization toolkit as an evidence-gated control-plane
feature. Capability discovery is fail-closed; an executable is DETECTED until a
real artifact is loaded and measured. The first conversion path is immutable
Qwen2.5-0.5B FP16/BF16 source to GGUF through the pinned llama.cpp tools. The
existing Q4 artifact is comparison-only and cannot be requantized.

Quality gates are frozen before measurement: perplexity degradation ≤10%, held-
out task score degradation ≤5 percentage points, valid artifact/load/integrity
checks, and the 512 MiB safety reserve. Failed candidates remain research-only;
registry changes are transactional and rollback-safe. No GPU, mixed-precision,
AWQ, GPTQ, EXL3 or function-calling support is claimed by this pilot.

## ADR-0032: Phase 12 pilot remains research-only after a failed quality gate

Decision: retain the quantization pipeline and real conversion evidence, but do
not verify or register the generated Q4_K_M profile. The pinned Qwen pilot
loaded successfully and reduced storage/RSS, while perplexity degraded 5.38%
within the proposed research limit. Its separate deterministic task score was
0/4 versus 1/4 for the converted F16 baseline, exceeding the proposed
five-percentage-point degradation limit. The roadmap completion gate therefore
fails. No automatic precision change, published model weight, or Phase 13 work
is authorized by this result.
## ADR-0033: Phase 12 execution corrections remain fail-closed

Decision: require an explicit current plan and approval before conversion. The
plan binds the inspected GGUF source, declared source precision, trusted
quantizer digest, pinned source commit and available resources while preserving
the 512 MiB reserve. Existing model artifacts and manifests are never replaced;
generated output and provenance are staged and published atomically. Invalid
benchmark metrics cannot pass quality gates.

The extended Q8/Q6/Q5 pilot remains unmeasured because its external F16 input
artifact was absent. This is a reproducibility blocker, not a positive or
negative quality result. The original Q4 candidate remains research-only.

## ADR-0034: recovered Phase 12 matrix remains research-only

Decision: retain the recovered immutable source and generated candidate matrix
in the owner-local persistent research cache, never in Git. The regenerated F16
digest differs from the historical digest by 544 bytes despite matching source,
converter and tested dependency identities; both identities are recorded and
the difference is not treated as equivalent provenance.

The 100-example task evaluator produced only 3/100 for F16 and 2/100 for every
quantized candidate. This fails the evaluator suitability check before any
promotion decision. The development PPL pilot and resource measurements are
useful engineering evidence only; no quality-preserving quantization or
automatic precision recommendation is authorized.

## ADR-0035: final Phase 12 validation remains experimental-only

Decision: retain the toolkit and bounded comparison evidence, but close Phase
12 as **RESEARCH NO-GO**. The historical 100-task result remains intact; the
new development protocol improves diagnosis but does not establish the frozen
held-out acceptance gate. The 544-byte F16 reproducibility discrepancy remains
documented. No candidate is verified, registered by default, published as
model weights or used to start Phase 13.

The execution path must require an external current plan, inspect GGUF
precision metadata, check real output-filesystem space, reject zero memory
estimates and negative decode rates, and clean all partial artifacts. The
512 MiB reserve and fail-closed research boundary remain unchanged.

## ADR-0036: Phase 13 starts with reference-only kernels

Phase 13 begins from merged Phase 12 main at
`1542896b0ab45e09d42997836ad48ae09b50aea4`. The first candidates are RMSNorm
and RoPE, with fused residual+RMSNorm retained as a related reference path.
The repository includes correctness coverage for contiguous and strided inputs,
invalid values and shapes, deterministic outputs, paired benchmark uncertainty
and a fail-closed registry. These implementations are research infrastructure,
not production dispatch.

The current host has no CUDA, ROCm, Triton, TileLang, PyTorch or NumPy, and
hardware-counter access is restricted. A real loopback profile of the pinned
CPU runtime completed 9 requests (median 0.8338 s; p95 4.4352 s), but it does
not identify custom-kernel speedups. GPU correctness, strong-baseline
comparison, autotuning and end-to-end GPU improvement therefore remain
blocked pending a separately approved compatible runner. No Phase 4 profile or
ordinary inference behavior is changed.

## ADR-0037: preserve negative GPU pilot and bound optimization

The first real Tesla T4 pilot passed correctness but did not accelerate the
strong PyTorch baseline: RMSNorm measured 0.631–0.678x and fused residual
RMSNorm 0.844–0.872x. These results remain permanent negative evidence.
Optimization is limited to wrapper-versus-prevalidated-kernel attribution,
equivalent residual-add semantics, profiler traces, bounded tuning and
randomized paired validation. No candidate is promoted to dispatch, and
model-level E2E is attempted only after a reproducible baseline improvement.
