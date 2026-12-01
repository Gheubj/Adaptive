# Initial GitHub Publication Report

## 1. Executive Summary

**Status: READY TO MAKE PUBLIC.** Adaptive is published to a new **private** clean-history
repository. No visibility change, GitHub Release, tag, or PyPI publication was performed.

## 2. Source Snapshot Commit

The clean export source was `db16568e45dd907be2807546d382bfc40637046c` from the preserved
AdaptiveAI repository. The public root commit is
`cf9e59479f56e8f9a677c6671d6676f3a78049b4`.

## 3. Clean History Strategy

The repository was exported without its source `.git` directory. The public history starts with
the new root commit on `main`; AdaptiveAI commits, legacy refs, tags, old remotes, `planning/`,
and the local `research/` tree are not reachable from the published branch.

## 4. Public File Manifest and Exclusions

`PUBLIC_FILE_MANIFEST.md` records every source-tracked inclusion and exclusion. Raw experiment
artifacts in `docs/reports/artifacts/` and legacy `research/` material are excluded to avoid
publishing local-environment details or unapproved raw evidence. Models, GGUF weights, runtime
binaries, virtual environments, caches, `.env` files, and credentials are absent.

## 5. Security and Licensing

Secret and restricted-artifact scans passed. The snapshot contains Apache-2.0 and
`THIRD_PARTY_NOTICES.md`; no separate mandatory `NOTICE` was identified in the reviewed scope.
The Git history uses the authenticated account's GitHub noreply address rather than the source
repository's local email.

## 6. Local Validation

- 74 tests passed with 78% coverage.
- Ruff lint, Ruff formatting, `git diff --check`, and Markdown link validation passed.
- Wheel and sdist built successfully; a clean wheel installation passed CLI hardware, runtime, and
  benchmark smoke tests.
- A real local GGUF regression returned `ok` through the clean-installed wheel. Its model and
  runtime remained outside the repository.

## 7. GitHub Repository and CI

- Canonical repository: <https://github.com/Gheubj/Adaptive>
- The initial private validation repository was `Gheubj/adaptive-local`; it is superseded by the
  canonical repository after clean-history migration.
- Default branch: `main`; Issues are enabled; approved description and topics are configured.
- Validated code commit: `584bdc1b47204b43598727f242ff489a02974d66`.
- Initial GitHub Actions CI: <https://github.com/Gheubj/adaptive-local/actions/runs/46756704702>
- Python 3.11 and Python 3.12 both passed Ruff, formatting, tests with coverage, non-isolated
  wheel/sdist build, clean wheel installation, and CLI help smoke test.

## 8. Research Policy and Integrity

Phase 4's negative result remains public: AutoTune is research-only and did not demonstrate a
confirmed speedup. `MASTER_ROADMAP.md` has the approved source hash and was not changed. Phase 5
was not started. The source AdaptiveAI repository and its `planning/` directory were not changed.

## 9. Publication Gate and Owner Approval

All required security, packaging, documentation, and CI gates passed before the owner-approved
public migration. The canonical repository must repeat CI after its default branch is replaced.

## 10. Next Step

Review the canonical repository's post-migration CI. Do not create a release, tag, or PyPI package
unless separately authorized.
