# E1 Local API compatibility matrix

Current status (2026-12-13): final pre-merge HEAD is
`c2595e5d926dab0d6061e4f71d491e066672ce5f`; hosted CI passed, including
follow-up real CPU run `49103564551`. The existing Open WebUI installation
passed real post-rotation checks. The owner-confirmed Continue smoke passed
discovery, text chat, streaming, cancellation/recovery, terminal handling and
independent conversations. Prompt-cache reuse is disabled
in the validated configuration; concurrent cache-reuse isolation is not
claimed.

The E1 service is intentionally a small OpenAI-compatible subset. Configure
clients with `http://127.0.0.1:8080/v1` and the bearer token stored in the token
file printed by `adaptive serve`.

| Client | Intended configuration | Validated in this checkpoint |
|---|---|---|
| OpenAI Python SDK | `base_url=http://127.0.0.1:8080/v1`, `api_key=<token>` | Real SDK CPU smoke passed in runs 48073267699 and 48076542199 |
| Open WebUI | OpenAI-compatible connection, loopback URL and token | Real existing-installation discovery, generation, streaming, cancellation/recovery and independent-chat checks PASS; populated tools rejected |
| Continue | OpenAI-compatible provider, loopback URL and token | Owner-confirmed post-rotation discovery, text chat, streaming, cancellation/recovery and independent conversations PASS; Agent Mode/autocomplete/tools not validated |

Supported routes are `GET /v1/models`, `POST /v1/chat/completions` and
`POST /v1/requests/{id}/cancel`. Streaming uses OpenAI SSE chunks followed by
`data: [DONE]`. Unsupported fields fail explicitly. The service never downloads
models or exposes a non-loopback listener.

For Open WebUI text-only use, disable tools/function calling, web search,
RAG/knowledge, and other optional agent features on the model and in the user
session. Adaptive accepts a neutral `tools: []` or `tools: null` field because
some Open WebUI paths serialize it even when no tools are selected. A populated
function definition remains unsupported and receives a structured 400 error.

## Safe startup

```bash
adaptive serve --port 8080
```

The token is generated once at `.adaptive/api.token` with owner-only
permissions. Keep it local; it is not included in diagnostics or logs.

See [the real-client acceptance procedure](E1_CLIENT_VALIDATION.md). Third-party
client compatibility remains limited to the matrix above.
