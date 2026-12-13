# E1 API Token Rotation Runbook

## Completed cutover status — 2026-12-13

The authorized local rotation completed successfully. The replacement token is
stored in the protected configured token path, the previous token is rejected,
and the 512 MiB reserve is unchanged. The existing Open WebUI configuration was
updated and verified; the local Continue configuration was prepared without
embedding a credential in the repository. The owner-confirmed post-rotation
Continue smoke passed discovery, text chat, streaming, cancellation/recovery,
terminal handling and independent conversations. Final pre-merge E1 HEAD is
`c2595e5d926dab0d6061e4f71d491e066672ce5f`; hosted CI passed for that
HEAD. Keep all instructions below portable: use `/path/to/adaptive.toml`,
`/path/to/api.token`, `/path/to/llama-server` and `/path/to/model.gguf` rather
than private machine paths.

## Local reconciliation and approval scope (2026-12-13)

Two distinct candidate token files may exist, both expected to be mode 600:
`/path/to/active/api.token` and `/path/to/repository/.adaptive/api.token`.
Do not assume the former is active merely because it appears in the handoff.
Before cutover, identify the service owning the intended listener and its
explicit token-file path. Do not dump process environments or credential values.

Continue configuration files may exist at `/path/to/continue/config.yaml` and
`/path/to/continue/config.json`; determine which is active before changing
either. Use the owner's existing WebUI data directory; do not publish its path.
Back up SQLite consistently (online backup or graceful application stop), not
by copying a live database while ignoring WAL files. Protect backups with a
0700 directory and 0600 files. A 0600 mode alone is not proof of file ownership.

Requested approval scope: a scheduled brief interruption of the identified
Adaptive service, replacement of its active token, updates to the confirmed
WebUI and Continue client settings, and new-token/old-token authentication tests.
Approval has **not** been granted. No token is generated or replaced by this
preparation, and no production service is stopped.

Stage a replacement using exclusive creation at mode 0600 in the same private
directory, write and fsync it, then atomically replace the active file only
during the approved stopped-service cutover. Keep values out of shell arguments,
screenshots and logs. Smoke-test helpers must read protected files internally
and emit status codes only. Do not log full HTTP requests or configurations.

Because the old token was exposed, rollback restores that exposure. Prefer
keeping the service stopped and repairing client configuration; restoring the
old token requires explicit owner acceptance of that risk. Do not retain
plaintext backup copies indefinitely after successful verification.

This runbook prepares a production cutover. It does not rotate or invalidate
the current token without explicit owner authorization.

## Authentication architecture

Adaptive uses one bearer token loaded at service startup by
`load_or_create_token()`. The token file must have owner-only permissions; the
API compares the supplied `Authorization: Bearer ...` value using constant-time
comparison. There is no token list, overlap window or revocation endpoint.
Changing the file therefore requires a service restart.

## Dependent clients and locations

- Adaptive API service: private token file passed through `--token-file`;
  normally `.adaptive/api.token` for a local installation.
- Open WebUI: the existing local OpenAI-compatible connection at
  `http://127.0.0.1:8080/v1`; update its protected connection credential only.
- Continue: its local OpenAI-compatible provider configuration, if enabled;
  update the credential without committing the configuration.
- SDK/scripts: read the token from protected local storage or an environment
  variable supplied interactively; never hard-code it.

The acceptance copy must use an explicit `DATA_DIR`. The original Open WebUI
database must not be used for migration experiments.

## Required downtime and authorization

Because tokens do not overlap, there is a short cutover window. Obtain explicit
owner approval immediately before invalidating the current token. Do not put
either token in command arguments, shell history, logs, screenshots or Git.

## Backup

1. Record the service command, token-file path and client list without values.
2. Back up the token file to a protected owner-only location outside the
   repository.
3. Back up the original Open WebUI data directory before changing its
   connection settings. Do not edit the production database during the test.
4. Verify backup permissions and confirm that no backup path is tracked by Git.

## Cutover procedure

1. Stop the Adaptive service gracefully.
2. Generate a new token with a cryptographically secure local generator, or let
   Adaptive create a new owner-only token file at a new protected path.
3. Set the new file to mode 600 and verify its owner and permissions without
   printing its contents.
4. Start Adaptive with the new token-file path and the approved production
   configuration. Keep the 512 MiB reserve unchanged.
5. Update Open WebUI and Continue using their local settings UI/configuration,
   never command-line arguments containing the token.
6. Run authenticated model discovery and one short text completion from each
   client. Keep request output free of credentials.
7. Verify an unauthenticated or old-token request is rejected, without logging
   the rejected credential.

## Smoke tests

- `/v1/models` succeeds with the new credential.
- A short `/v1/chat/completions` request succeeds.
- Open WebUI discovers `approved` and completes text-only generation with
  `function_calling=legacy`.
- Continue, if in scope, completes its configured smoke test.
- Empty/null `tools` remain accepted and non-empty definitions remain rejected.
- No token appears in process listings, service logs, browser screenshots or
  repository status.

## Rollback

If any client fails, stop the service, restore the previous protected token
file, restart Adaptive, and restore only the affected client credential. Do not
delete the previous backup until all owner-approved verification is complete.
Rollback is possible only while the previous token file remains protected and
available; there is no server-side overlap or revocation mechanism.

## Post-rotation verification

Record only statuses, timestamps, configuration identifiers and test results.
Confirm the new token file is mode 600, the old token is no longer accepted,
all approved clients work, the production reserve remains 512 MiB, and no
secret-bearing temporary files remain. The owner should then perform the final
independent E1 acceptance review.
