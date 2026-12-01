# Publication Audit

## Scope and decision

This audit covers all local heads and tags reachable from the repository. It does not inspect
unreachable Git objects, local environment variables, or external services. No secret values are
printed by the audit.

**Decision: use a clean public history.** The active Phase 4 branch inherits
`legacy/adaptiveai-router` and a historical AdaptiveAI chain. That chain includes `planning/`,
old cloud/routing materials, historical reports, and research artifacts that are outside the public
Adaptive scope. Current raw experiment artifacts also include absolute local paths and large resource
samples. The local repository and legacy branch must remain intact; they must not be force-pushed or
published as a mirror.

## Findings

- `legacy/adaptiveai-router` resolves to `72fc27b53430430b14322bcd63469d752691a488` and is
  preserved locally.
- `MASTER_ROADMAP.md` has no working-tree diff.
- Pattern scans across reachable refs found no API-key-shaped OpenAI, GitHub, Hugging Face, Google,
  or private-key block match. This is a best-effort scan, not proof that a credential is safe.
- No committed model weights, runtime binaries, virtual environments, or `.env` files were found in
  reachable tracked paths. Historical `planning/` paths were found and are a publication exclusion.
- `git fsck` reported dangling local objects. They are not reachable from a proposed published ref;
  do not publish loose-object backups or use `--mirror`.
- The configured remote is `https://github.com/Gheubj/AdaptiveAI.git`. It contains the old public
  history and is not a safe target for a clean snapshot without destructive rewriting.

## Public snapshot contents

The proposed snapshot contains active source, tests, public documentation, CI, configuration
examples, protocols, and sanitized Phase reports. It excludes `planning/`, `research/`, raw report
artifacts, local paths, model weights, runtime binaries, caches, build products, and legacy refs.
The negative Phase 4 result remains available through the sanitized validation and closure reports.

## Proposed publication plan

1. The owner creates or authorizes a new empty repository, preferably `Gheubj/Adaptive` if the name
   is available. Do not rename or overwrite `Gheubj/AdaptiveAI` without separate authorization.
2. Publish only the clean snapshot branch and its root commit; do not publish `main`, any legacy
   branch, or historical tags from this local repository.
3. Set the destination default branch only after inspecting the new remote. Use ordinary push only.
4. Keep Apache-2.0 for original Adaptive code and retain `THIRD_PARTY_NOTICES.md`.
5. Do not create a release, tag, or PyPI package as part of this checkpoint.

## Owner decisions required

- Approve the final target repository name and visibility.
- Approve publication of the clean snapshot branch after reviewing its exact commit and manifest.
- Confirm that Apache-2.0 remains the intended license for original Adaptive code.
