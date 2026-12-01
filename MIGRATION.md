# Migrating from AdaptiveAI to Adaptive

## Names

| Before | Phase 0 |
|---|---|
| distribution `adaptiveai` | distribution `adaptive-local` |
| command `adaptiveai` | command `adaptive` |
| import `adaptiveai` | import `adaptive_local` |
| `[adaptiveai]` TOML | `[adaptive]` TOML |

## Removed active features

Cloud/BYOK providers, provider pricing, automatic model routing, semantic/TF-IDF/neural routers,
the public HTTP server, OpenAI-compatible public API, and Python client are not migration aliases.
They are intentionally absent from the local Phase 0 core.

## Configuration migration

Adaptive reads a legacy `[adaptiveai]` file only to retain `registry_path`, `backend_path`,
`request_timeout_seconds`, and `log_level`. The latter two names map to `runtime_path` and
`timeout_seconds`. Other old fields are ignored with explicit warnings. Copy
`adaptive.example.toml` to adopt the new schema.

## CLI migration

```text
adaptiveai hardware inspect  → adaptive hardware inspect
adaptiveai models list       → adaptive models list
adaptiveai local-infer ...   → adaptive run MODEL --prompt TEXT
```

No remote command is retained as a non-working stub.

## Restoring the old project

The baseline is recoverable from local branch `legacy/adaptiveai-router`, commit
`72fc27b53430430b14322bcd63469d752691a488`. Do not use destructive checkout commands in a dirty
tree. Create a separate worktree or clone and check out that branch. The active repository also
keeps historical material under `research/legacy_adaptiveai/`, excluded from package builds.
