# Phase 00 — Project Reboot Report

Date: 1 December 2026
Branch: `codex/adaptive-phase0`
Baseline: `72fc27b53430430b14322bcd63469d752691a488`
Roadmap: Adaptive Master Roadmap 2.0
Final status: **GO — Phase 1 requires a separate owner decision**

## 1. Executive Summary

AdaptiveAI was reduced from an LLM-routing developer preview into a compact local-only foundation
named Adaptive. The active package now contains basic hardware inspection, a local model registry,
diagnostics, a minimal runtime contract, and one llama.cpp/GGUF adapter. Cloud/BYOK, automatic
routing, pricing, the public HTTP API/server, Python client, and routing research are absent from the
active distribution. Historical work remains recoverable from a local legacy branch.

The new CLI is `adaptive`; the distribution is `adaptive-local`; the Python import is
`adaptive_local` because `adaptive` conflicts with an existing public package. Real local inference
and clean-wheel inference both succeeded on the available Linux/CPU host.

## 2. Baseline

- Commit: `72fc27b53430430b14322bcd63469d752691a488`.
- Product: AdaptiveAI `0.2.0a1`, distribution/import/CLI `adaptiveai`.
- Repository: 262 tracked files, approximately 1.5 MiB tracked content, plus ignored local datasets,
  weights, caches, runtime build, and virtual environment.
- Tests: 126 passed, 3 skipped on Python 3.12.3 after allowing required loopback sockets.
- Baseline coverage: 3,815/5,659 statements, 67.41%.
- Ruff: 92 files formatted; lint passed.
- CLI and hardware inspection worked. The CLI exposed local product, cloud, public server, routing,
  benchmark, and research commands.
- Stale build artifacts: old `adaptiveai-0.1.0` wheel 114 KiB and sdist 201 KiB; archived and not
  reused.
- Hardware: AMD Ryzen 5 PRO 6650U, 6 physical/12 logical cores, 14.40 GiB RAM, Linux x86_64, AMD
  device `0x1002:0x1681`; GPU memory and energy measurement unknown.

## 3. Architecture Changes

Old active flow:

```text
CLI / Python client / public HTTP API
  → local or cloud gateway
  → deterministic/neural/semantic routing
  → providers or llama.cpp lifecycle
```

New active flow:

```text
adaptive CLI
  → strict local config
  → diagnostics / hardware / local model registry
  → RuntimeAdapter
  → llama.cpp child process on 127.0.0.1
  → local GGUF generation
```

The runtime contract supports availability, validation, load, generation, streaming, stop, unload,
and metadata. It intentionally excludes installation, runtime selection, tuning, downloading,
scheduling, and multi-runtime management.

## 4. Retained Components

- Real basic hardware inspection, including explicit unknown GPU memory.
- llama.cpp process startup, loopback health check, generation, streaming, timeout, and cleanup.
- Local model identity, file availability, and optional SHA-256 verification.
- TOML/Pydantic validation and safe migration of local legacy keys.
- Hatch packaging, Ruff, pytest, and Python 3.11/3.12 CI definition.
- Apache-2.0 license and verified required-dependency notices.

## 5. Removed Components

The active package no longer contains cloud providers, BYOK, provider pricing/budget logic, public
HTTP server, public OpenAI-compatible API, Python API client, Auto V0, semantic/TF-IDF/neural
routing, model-quality routing profiles, external benchmark ingestion, or historical experiment
runners. Old remote commands do not appear as CLI stubs.

## 6. Archived Components

Local branch `legacy/adaptiveai-router` resolves to the exact baseline commit and contains the old
source, tests, reports, documentation, examples, datasets metadata, roadmap, and scientific
history. Recovery was checked with `git ls-tree`; 117 representative source/test/phase-report paths
were present. No branch or published tag was rewritten.

## 7. Dependencies

Active required dependencies:

| Package | Validated installed version | License | Purpose |
|---|---:|---|---|
| HTTPX | 0.28.1 | BSD-3-Clause | private loopback llama.cpp transport |
| Pydantic | 2.14.3 | MIT | strict configuration validation |
| psutil | 7.2.2 | BSD-3-Clause | basic hardware/resource inspection |

Hatchling 1.33.0 (MIT) is a build dependency. PyTorch, sentence-transformers, NumPy, pandas,
SciPy, scikit-learn, Matplotlib, and PyArrow are no longer active package dependencies. CUDA,
Triton, model weights, and llama.cpp are not installed automatically.

## 8. Repository Structure

```text
src/adaptive_local/
  cli/
  config/
  core/
  diagnostics/
  hardware/
  models/
  runtimes/base.py
  runtimes/llamacpp/
tests/
docs/reports/
research/README.md
adaptive.example.toml
MASTER_ROADMAP.md
```

The structure uses `adaptive_local` rather than the preferred `adaptive` import because the latter
is occupied by an unrelated active PyPI project. The official PyPI endpoint for `adaptive-local`
returned 404 during the check; this is not a reservation or publication guarantee.

## 9. Tests and Validation

Commands:

```bash
PYTHONPATH=src .venv/bin/pytest --cov=adaptive_local --cov-report=term -ra
.venv/bin/ruff format --check src tests
.venv/bin/ruff check src tests
.venv/bin/adaptive --help
.venv/bin/adaptive --version
.venv/bin/adaptive doctor
.venv/bin/adaptive hardware inspect
.venv/bin/adaptive models list
```

Results: 11 passed, 0 failed, 0 skipped in 0.63 seconds; 378/445 statements covered, 85%. Ruff
format and lint passed across 23 active Python files. Tests cover new/legacy config, model registry,
hash checks, hardware inspection, CLI, runtime load/generate/stream/unload, crash, and timeout.

Python 3.12.3 was locally available. Python 3.11 was not installed on the host; the CI matrix keeps
3.11 and 3.12, but no remote CI was triggered because push/publication was not authorized.

## 10. Real Inference Validation

Model: Qwen2.5-0.5B-Instruct Q4_K_M
Model file size: 397,808,192 bytes
Registry model ID: `qwen2.5-0.5b-instruct-q4km`
Runtime: llama.cpp `1.0.0-dev`, build 1, commit `a300a9c`
Hardware: AMD Ryzen 5 PRO 6650U, 6 physical/12 logical CPU cores, 14.40 GiB RAM
Parameters: prompt `Reply with exactly: ok`, maximum 8 tokens, temperature 0, seed 3407,
6 threads, context 2048, CPU runtime.

Repository-environment result: successful `ok`; 34 prompt tokens, 2 generated tokens, 0.263 s
generation latency, 52.79 generated tokens/s.

Clean-wheel environment result: successful `ok`; 34 prompt tokens, 2 generated tokens, 0.210 s
generation latency, 62.71 generated tokens/s. These are smoke observations, not controlled
benchmarks or performance claims. SmolLM2-1.7B was not run because current free memory made the
larger load unnecessarily risky.

## 11. Packaging

Build command:

```bash
.venv/bin/python -m build --no-isolation
```

Artifacts:

| Artifact | Size | SHA-256 |
|---|---:|---|
| `adaptive_local-0.1.0a1-py3-none-any.whl` | 19,684 bytes | `840552e60024904e231fa4c6b8a3196ee7941bc3d15bf3eb9e3b8bfa9afd9d96` |
| `adaptive_local-0.1.0a1.tar.gz` | 44,471 bytes | `a7ec5f80430aa8e900e3e238eeeb351112663a95e661d632072b720c4a991767` |

The wheel contains 23 files. The sdist contains 46 entries. Inspection found no AdaptiveAI package,
cloud/provider/routing modules, research data, GGUF weights, vendor runtime, planning directory,
`.env`, credentials, private keys, or caches. Installation of the wheel and dependencies in a new
temporary environment succeeded; CLI, import, doctor, and real inference succeeded.

## 12. Security and Licensing

- Active and legacy-ref scans found no API-key-shaped token or private-key block.
- Environment secret values were never printed.
- No public server exists in active code; the runtime child binds to `127.0.0.1` only.
- Runtime and model downloads are not automatic.
- LICENSE remains Apache-2.0; no relicensing was performed.
- External llama.cpp is MIT; weights and quantizations remain separate artifacts requiring exact
  upstream license/revision verification before redistribution.
- Historical datasets with unclear or restricted terms are absent from artifacts and remain legacy
  material only.

## 13. Gate Checklist

| Criterion | Result |
|---|---|
| Full audit and baseline | PASS |
| Legacy snapshot recoverable | PASS |
| Old scientific work preserved in Git history/snapshot | PASS |
| Project renamed to Adaptive | PASS |
| Cloud routing removed from active core | PASS |
| Public API/server removed | PASS |
| Local llama.cpp inference retained | PASS |
| Hardware inspection and doctor work | PASS |
| `adaptive run` works on a real GGUF | PASS |
| Configuration and migration validated | PASS |
| Mandatory dependencies minimized | PASS |
| Active tests and Ruff pass | PASS |
| Wheel/sdist and clean installation pass | PASS |
| Artifact secret/weight/vendor scan | PASS |
| License and attribution reviewed | PASS, with normal pre-publication owner review retained |
| Master Roadmap unchanged in meaning | PASS; full mechanical PDF text extraction preserved |
| Future-phase features avoided | PASS |

## 14. Remaining Issues

- Python 3.11 CI has not run on the new tree because no push was authorized.
- Windows, macOS, GPU acceleration, and non-CPU backends are unverified and not claimed.
- The `adaptive-local` distribution name appeared unused but is not reserved.
- The Python import must remain `adaptive_local` unless the external `adaptive` namespace conflict
  is deliberately resolved.
- The simple RAM guard is conservative and not a calibrated memory predictor.
- Publication, repository rename, and release version remain owner decisions.

## 15. Changed Files

Created: `MASTER_ROADMAP.md`, `AUDIT.md`, `ARCHITECTURE.md`, `MIGRATION.md`, `PROGRESS.md`,
`DECISIONS.md`, `BACKLOG.md`, `CONTRIBUTING.md`, `RELEASE_CHECKLIST.md`, `adaptive.example.toml`,
`research/README.md`, this report, all `src/adaptive_local/**`, and five active test modules.

Modified: `README.md`, `SECURITY.md`, `THIRD_PARTY_NOTICES.md`, `CITATION.cff`, `pyproject.toml`,
`.gitignore`, GitHub issue templates, CI workflow, and the active hardware test path.

Removed from the active tree: `src/adaptiveai/**`, old routing/cloud/research tests, historical
`docs/**`, old examples, experiments, reports, references, routing scripts/profiles, stale build
artifacts, and old `adaptiveai.example.toml`. Their exact versions remain on the legacy branch.
Owner `planning/` files and local model weights were not added or modified.

## 16. Roadmap Compliance

Only Phase 0 work was performed. No advanced hardware profiler, Benchmark Engine, Runtime Manager,
AutoTune, scheduler, OOM predictor, Hugging Face integration, multi-runtime selection, multi-GPU,
speculative decoding, advanced KV cache, quantization toolkit, kernels, native runtime, context
optimizer, agent framework, distributed inference, community database, or desktop application was
implemented.

## 17. Final Status

**GO** for completion of Phase 0 on the tested Linux/CPU scope. This is not publication approval and
does not authorize Phase 1.

## 18. Next Step

Phase 1 — Hardware Intelligence, only after an explicit owner decision. Do not start it
automatically.
