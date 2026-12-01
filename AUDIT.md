# Phase 0 Repository Audit

Status: IN PROGRESS
Baseline commit: `72fc27b53430430b14322bcd63469d752691a488`
Baseline date: 1 December 2026

## Baseline

- Working source: public `main` after documentation PR #2; 262 tracked files, about 1.5 MiB of
  tracked content. Untracked owner planning files were present and were not modified.
- Package: `adaptiveai 0.2.0a1`; Python 3.11+; mandatory HTTPX, Pydantic, and psutil; large ML
  dependencies were optional under `research`.
- Baseline tests: 126 passed, 3 skipped on Python 3.12.3. Six loopback tests initially failed under
  the filesystem/network sandbox and passed unchanged when local sockets were permitted.
- Coverage: 3,815/5,659 statements, 67.41%.
- Ruff: 92 files formatted; lint passed.
- CLI: `adaptiveai --help`, `--version`, and `hardware inspect` worked. The help exposed cloud,
  routing, public server, research, archive, and benchmark commands.
- Hardware inspect: AMD Ryzen 5 PRO 6650U, 6 physical/12 logical cores, 14.40 GiB RAM, Linux x86_64,
  AMD DRM device `0x1002:0x1681`, GPU memory unknown, llama.cpp detected.
- Local runtime: `llama-server` version `1.0.0-dev`, build 1, commit `a300a9c`, Linux x86_64.
- Local models found: Qwen2.5-0.5B-Instruct Q4_K_M (379.38 MiB) and SmolLM2-1.7B-Instruct Q4_K_M
  (1006.71 MiB). These weights are excluded from Git and packages.
- Existing stale artifacts: `adaptiveai-0.1.0` wheel 114 KiB and sdist 201 KiB; they do not
  represent the rebooted project and must not be reused.

## Security and private-data review

No `.env`, PEM, private-key, or credential file was found in the repository scan. The audit never
printed environment-variable values. Historical cloud code accepted credentials through environment
variables and implemented allowlists and budget controls, but all cloud execution is outside the new
mandatory core. Model weights, raw datasets, caches, `vendor/`, `.venv/`, and planning material are
excluded from release artifacts.

## Component decisions

| Component | Decision | Reason |
|---|---|---|
| llama.cpp loopback backend | REFACTOR | Keep real local inference; expose only a small runtime adapter and no public server. |
| Hardware Inspector | KEEP | It performs real host inspection and preserves unknown GPU memory. Advanced probes remain Phase 1. |
| Model registry | REFACTOR | Keep local identity/path/hash inspection; remove routing profiles and quality/cost fields. |
| Lifecycle/process cleanup | REFACTOR | Retain bounded start, timeout, terminate/kill cleanup and single loaded model. Remove router coupling. |
| TOML/Pydantic config | REFACTOR | New strict `[adaptive]` schema; migrate only safe local legacy keys. |
| CLI | REFACTOR | Replace `adaptiveai` with `adaptive`; retain only doctor, hardware inspect, models list, and run. |
| Public HTTP API/server | REMOVE | Explicitly outside mandatory core. Internal llama.cpp loopback transport remains private. |
| Python client/SDK | REMOVE | It existed to call the removed public HTTP API. |
| Cloud/BYOK providers | ARCHIVE | Valuable historical security work but outside local-first product scope. |
| Auto/semantic/TF-IDF/neural routing | ARCHIVE | Scientific results remain reproducible in legacy snapshot; not active product behavior. |
| Cloud pricing/budget code | ARCHIVE | No cloud operation exists in the new core. |
| Research datasets and experiments | ARCHIVE | Preserve provenance and negative results; exclude from distribution. |
| Benchmark research infrastructure | ARCHIVE | It was routing-specific. A new benchmark engine belongs to Phase 2. |
| Old tests and reports | ARCHIVE | Preserve historical verification while active CI tests only the new product. |
| CI and Hatch packaging | REFACTOR | Reuse Python 3.11/3.12 matrix with the smaller dependency/package surface. |
| Apache-2.0 LICENSE | KEEP | Existing owner-approved license; no relicensing performed. |
| Third-party notices | REFACTOR | Remove optional research dependencies from active runtime inventory and retain legacy warning. |

## Name audit

- Product and CLI: `Adaptive` / `adaptive`.
- Distribution: `adaptive-local`; the official PyPI JSON endpoint returned 404 on 1 December 2026,
  which indicates no current project at that normalized name but does not reserve future rights.
- Import: `adaptive_local`. The preferred `adaptive` import conflicts with the active PyPI project
  `adaptive`, so using it would create unsafe environment ambiguity.

## Dependency audit

The active mandatory dependencies are HTTPX (BSD-3-Clause), Pydantic (MIT), and psutil
(BSD-3-Clause). HTTPX is retained only for the internal llama.cpp loopback protocol. PyTorch,
sentence-transformers, NumPy, pandas, SciPy, scikit-learn, Matplotlib, and PyArrow are no longer
declared by the active package. Runtime binaries and model weights are external.

## Legacy recovery

Local branch `legacy/adaptiveai-router` points to the exact baseline commit. Historical source,
tests, reports, examples, and scientific documentation are also grouped under
`research/legacy_adaptiveai/` and excluded from builds. No branch was deleted or rewritten.

## Open checks

Final active tests, real GGUF inference, clean wheel installation, artifact-content scanning, and
license/release gates are recorded in the Phase 0 report when complete.
