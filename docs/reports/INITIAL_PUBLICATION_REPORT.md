# Initial GitHub Publication Report

## Executive summary

**Status: PUBLICATION BLOCKED.** This clean local snapshot was prepared from source commit
`db16568e45dd907be2807546d382bfc40637046c`. The owner-authorized preferred GitHub name,
`Gheubj/adaptive`, already belongs to an existing public repository. It was not changed,
reused, or overwritten. No repository was created and no code was pushed.

## Source snapshot and clean history

The snapshot was exported from the approved source commit without copying its `.git` directory.
It has a new root history on `main`; inherited AdaptiveAI commits, refs, tags, and remotes are
absent. `PUBLIC_FILE_MANIFEST.md` records every included file and every source-tracked exclusion.

## Exclusions

The snapshot excludes `research/` and `docs/reports/artifacts/`. They contain legacy material,
raw benchmark evidence, and local-environment details. No model weights, runtime binaries,
virtual environments, caches, `.env` files, or credentials were included.

## Security, licence, and research policy

The snapshot retains Apache-2.0, `THIRD_PARTY_NOTICES.md`, and the Phase 4 negative result:
AutoTune is research-only and did not demonstrate a confirmed speedup. The public Git history
uses a GitHub noreply address instead of the source repository's local email.

## Validation

The clean snapshot passed 74 tests with 78% coverage, Ruff lint and formatting checks, `git diff
--check`, wheel/sdist build, and a clean wheel installation with CLI hardware, runtime, and
benchmark smoke tests. A real local GGUF regression also returned `ok` through the clean-installed
wheel using a runtime and model kept outside this snapshot. Remote GitHub Actions validation is not
available until an owner-approved unused repository name is provided and a private repository is
created.

## Required owner decision

Choose an unused repository name (for example, `adaptive-local` or another name you prefer).
After that explicit choice, create it as **PRIVATE**, push only the clean `main` root commit, and
check GitHub Actions before requesting approval to make it public.
