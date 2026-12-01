# Publication Readiness Report

## 1. Executive Summary

**Status: READY FOR OWNER APPROVAL.** Adaptive Phase 4 is closed as GO / RESEARCH NO-GO. The
repository is prepared for a clean public snapshot, not for publication of its inherited history.
No push, release, tag, repository visibility change, or PyPI publication was performed.

## 2. Current Project State

Version `0.3.0a1` is an unreleased Alpha. Phases 0–3 are GO; Phase 4 is GO / RESEARCH NO-GO;
Phase 5 is not started. The verified runtime scope is Linux x86_64 CPU, llama.cpp, and
user-provided GGUF models.

## 3. Phase 4 Verification

AutoTune infrastructure exists but confirmed acceleration does not: the confirmatory experiment
accepted 0/4 hypotheses. The research-only policy is tested: normal `adaptive run` does not apply
profiles, explicit `--profile` is required, and explicit user configuration wins.

## 4–7. Repository, History, Secret, and Restricted-Artifact Audit

No key-shaped credential or private-key block was found in reachable refs. No committed `.env`,
model weights, runtime binaries, virtual environment, or cache was found. Historical `planning/`,
legacy research, old cloud/routing material, raw benchmark output, and absolute local paths make the
existing ancestry unsuitable for a new public history. These local materials are preserved and
excluded from the proposed snapshot.

## 8. Licensing and Attribution

Original Adaptive code is Apache-2.0. Required dependencies are HTTPX (BSD-3-Clause), Pydantic
(MIT), and psutil (BSD-3-Clause); optional Optuna is MIT; llama.cpp is external MIT software.
Weights and external artifacts are excluded and retain independent terms. See
`THIRD_PARTY_NOTICES.md`. No additional NOTICE file is required by the reviewed copied-source scope.

## 9. Public History Strategy

Use a new clean root-history snapshot. Do not push `legacy/adaptiveai-router`, historical tags, or
the current inherited branch. The existing `Gheubj/AdaptiveAI` remote is not a target for this plan
because replacing its history would require a forbidden force push.

## 10–15. Documentation, Contributors, Templates, Agents, and CI

README documents verified capability, source installation, exact CLI syntax, platform limits,
research limitations, current architecture, and roadmap status. CONTRIBUTING, SECURITY, CHANGELOG,
CODE_OF_CONDUCT, AGENTS, issue templates, and PR template are present. CI tests Python 3.11/3.12,
Ruff, formatting, tests with coverage, build, wheel installation, and CLI help without credentials,
models, or GPU access.

## 16–18. Testing, Inference, and Packaging

- Unit and integration suite: 74 passed, 0 failed; 78% coverage.
- Ruff lint and formatting checks: passed.
- Real local GGUF regression: passed; Qwen returned `ok` from a clean-installed wheel.
- Wheel and sdist: built and inspected; no forbidden package content.
- Secret scan, Markdown link validation, `git diff --check`, and orphan process check: passed.

## 19. Local Git Checkpoints

Phase 4 and public-preparation changes are stored in separate local commits. Their exact hashes are
recorded after the checkpoint commands complete.

## 20. Proposed GitHub Publication Plan

Target: a new empty repository, preferably `Gheubj/Adaptive` subject to owner approval and name
availability. Target branch: `main`. Publish only the clean snapshot root commit. Keep all local
historical and legacy refs private. Use an ordinary `git push <new-remote> main`; never use
`--all`, `--mirror`, or force push.

## 21. Publication Gate Checklist

| Criterion | Status |
|---|---|
| Phase 4 closure and research-only policy | PASS |
| README, install instructions, CLI examples, platform limits | PASS |
| Negative research result retained | PASS |
| License and attribution | PASS |
| Existing inherited history safe for new publication | FAIL — use clean history |
| Proposed clean snapshot exclusions | PASS |
| `planning/` unchanged | PASS |
| Legacy snapshot preserved locally | PASS |
| Contributor, security, issue/PR, agent infrastructure | PASS |
| CI definition prepared | PASS — remote execution pending push |
| Tests, real inference, packaging | PASS |
| Master roadmap unchanged; Phase 5 not started | PASS |

## 22. Known Limitations

No GPU, Windows, macOS, multi-runtime, multi-GPU, automatic model download, or confirmed AutoTune
speedup claim is supported. CI cannot replace hardware validation. The new repository name and
public visibility require owner action.

## 23. Owner Decisions Required

Approve a target repository name/visibility, approve pushing the exact clean snapshot root commit,
and confirm Apache-2.0 for original code. Do not authorize publication of existing inherited refs.

## 24. Final Status

**READY FOR OWNER APPROVAL** for the clean-history publication plan. The existing-history option is
not approved.

## 25. Next Step

Review the local checkpoints and the future clean snapshot manifest, then give explicit approval to
create/use the chosen GitHub repository and push exactly one clean `main` ref.
