# E1 Local API compatibility matrix

The E1 service is intentionally a small OpenAI-compatible subset. Configure
clients with `http://127.0.0.1:8080/v1` and the bearer token stored in the token
file printed by `adaptive serve`.

| Client | Intended configuration | Validated in this checkpoint |
|---|---|---|
| OpenAI Python SDK | `base_url=http://127.0.0.1:8080/v1`, `api_key=<token>` | Real SDK CPU smoke passed in runs 48073267699 and 48076542199 |
| Open WebUI | OpenAI-compatible connection, loopback URL and token | Pending real clean-install run |
| Continue | OpenAI-compatible provider, loopback URL and token | Pending real clean-install run |

Supported routes are `GET /v1/models`, `POST /v1/chat/completions` and
`POST /v1/requests/{id}/cancel`. Streaming uses OpenAI SSE chunks followed by
`data: [DONE]`. Unsupported fields fail explicitly. The service never downloads
models or exposes a non-loopback listener.

## Safe startup

```bash
adaptive serve --port 8080
```

The token is generated once at `.adaptive/api.token` with owner-only
permissions. Keep it local; it is not included in diagnostics or logs.

See [the real-client acceptance procedure](E1_CLIENT_VALIDATION.md). Third-party
client compatibility remains unverified.
