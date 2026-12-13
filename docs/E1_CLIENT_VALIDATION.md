# E1 real-client acceptance procedure (owner-run)

**Current status (2026-12-13):** Open WebUI has been executed against the
owner's existing installation and passed discovery, text generation, observed
incremental browser output, cancellation/recovery and independent chats.
The owner completed and confirmed the post-rotation Continue smoke: discovery,
ordinary text chat, incremental streaming, cancellation/recovery, terminal
response handling and independent conversations all PASS. Agent Mode,
autocomplete and tool calling were not enabled. Historical owner-run evidence
and earlier NOT_TESTED observations are preserved below.

Historical procedure:

Open WebUI and Continue have not been executed in the development
container or the hosted CPU research workflow. A real installed client is
required; SDK calls are not a substitute. Start with text chat only. Do not
change unsupported feature declarations or broaden the loopback bind to make a
client work. Use an isolated test configuration and synthetic prompts only.

## 1. Adaptive setup

Use the reviewed E1 checkpoint from a separate worktree, preserving existing
local changes. Install the wheel built from that checkpoint in an isolated
Python 3.11/3.12 environment. You need an existing reviewed llama.cpp binary and
GGUF file. The hosted protocol uses llama.cpp revision
`a300a9c33462f23d9d61e951650d249486f2b0f6` and Qwen2.5-0.5B-Instruct Q4_K_M,
model revision `9217f5db79a29953eb74d5343926648285ec7e67` (491400032 bytes,
SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`).
Do not reuse unreviewed downloads. If different artifacts are used, record the
identity and treat the result as a separate experiment.

In the isolated worktree create a private config with absolute paths:

```toml
[adaptive]
registry_path = "/absolute/private/directory/registry.json"
runtime_path = "/absolute/reviewed/path/llama-server"
threads = 1
context_length = 2048
```

Register the verified model and start the API (substitute local absolute paths):

```bash
adaptive --config /absolute/private/directory/adaptive.toml models import /absolute/model.gguf --id approved
adaptive --config /absolute/private/directory/adaptive.toml serve --host 127.0.0.1 --port 8080 --token-file /absolute/private/directory/api.token
```

Leave the token private. The client must use the local API token, not an OpenAI
key. Never include a token in a repo, screenshot, log, or evidence report.
Run the SDK preflight from the worktree using the same installed environment:

```bash
ADAPTIVE_E1_TOKEN="$(cat /absolute/private/directory/api.token)" python scripts/validate_e1_openai.py --model approved
```

The preflight needs the optional `requirements/e1-validation.txt`. Keep
loopback addresses out of system proxy routing. Do not expose ports or disable
security checks.

## 2. Open WebUI

On the same Linux machine use a dedicated Python 3.12 venv (avoid Docker
networking changes because Adaptive is deliberately loopback-only). Follow the
[official Python setup](https://docs.openwebui.com/getting-started/quick-start/),
including its system dependencies and optional CPU-only PyTorch installation.
Record the exact installed version; do not install into Adaptive's environment.
With a separate private data directory, launch `open-webui serve --host 127.0.0.1 --port 3000`.
Open http://127.0.0.1:3000 and use the local account setup. In Settings >
Connections (admin), add an OpenAI-compatible Chat Completions connection:

- Base URL: `http://127.0.0.1:8080/v1`
- API key: contents of the private Adaptive token file
- Model: `approved` (must appear from model discovery; record any manual override)

Disable unrelated provider connections, tools, RAG, web search, background title
and tag generation, and other optional tasks for this controlled chat test.
See the [official connection instructions](https://docs.openwebui.com/getting-started/quick-start/connect-a-provider/starting-with-openai-compatible/).
A client sending an unsupported field may fail: preserve the field name and
HTTP error category (no secrets or prompts) rather than relaxing the API gate.

## 3. Continue (VS Code)

Use the actual Continue extension in an empty local test workspace; record the
extension version and keep the existing configuration backed up. Create a
separate local config with the following model. Replace the placeholder only
in a private local config or local secret store, never in the repository.

```yaml
name: Adaptive E1 local test
version: 0.0.1
schema: v1
models:
  - name: Adaptive Local
    provider: openai
    model: approved
    apiBase: http://127.0.0.1:8080/v1
    apiKey: YOUR_PRIVATE_LOCAL_ADAPTIVE_TOKEN
    roles:
      - chat
    useLegacyCompletionsEndpoint: false
    useResponsesApi: false
    defaultCompletionOptions:
      contextLength: 2048
      maxTokens: 256
      temperature: 0
    requestOptions:
      noProxy:
        - 127.0.0.1
        - localhost
```

Select Adaptive Local in ordinary Chat mode, not Agent or autocomplete.
Do not send source code, files, repository context or tool calls. The current
E1 API supports only a limited Chat Completions subset. If the client sends
extra parameters (for example `stop` or `tools`), record that as a
compatibility finding. Do not silently drop unsupported semantics.
`stream_options.include_usage` is supported for streaming: the API forwards
runtime-reported token counts in a final usage-only SSE chunk before `[DONE]`.
Missing runtime counts fail explicitly; counts are never estimated from chunks.
The actual Continue client retry and real-runtime usage check remain pending.
References: [OpenAI-compatible provider](https://docs.continue.dev/customize/model-providers/top-level/openai),
[config reference](https://docs.continue.dev/reference).

## 4. Test each real client separately

For each installed client, use a fresh chat and complete the following matrix.
For Continue record static model selection separately from model discovery.
Where a client cannot perform a check, mark NOT_SUPPORTED or NOT_TESTED rather
than PASS. HTTP lifecycle/strict admission have a separate automated hosted
protocol; link those results as independent evidence, not client-side proof.

| Check | Expected observation | Result |
|---|---|---|
| Model selection/discovery | Intended registered ID; no other provider used | Continue owner-confirmed: PASS; Open WebUI: PASS (`approved`) |
| Basic text chat | "Reply with exactly: ok" yields a visible response | Continue owner-confirmed: PASS; Open WebUI: PASS |
| Streaming | Long harmless list appears incrementally, no missing text/error | Continue owner-confirmed: PASS; Open WebUI: PASS (intermediate partial response observed) |
| Cancellation | Stop active long generation, then send another short prompt | Continue owner-confirmed: PASS; Open WebUI: PASS with partial-response limitation |
| Error handling | Wrong token rejected; restore correct token and recover | API/token rotation: PASS; Continue owner-confirmed recovery: PASS |
| Session isolation | Two new chats use different synthetic markers; no mixed responses | Continue owner-confirmed: PASS; Open WebUI: PASS for independent conversations; cache reuse NOT_APPLICABLE because disabled |
| Shutdown | Stop the client, stop Adaptive with Ctrl+C, no owned runtime remains | Backend/runtime evidence: PASS |

Use only benign synthetic prompts. Record client version, E1 commit, model and
runtime hashes, platform, elapsed time, HTTP status/error category, each result,
and whether the test used actual client UI. Never share credentials, private
config, full logs, source-code context or personal chats. Stop services normally
when done. No release or general compatibility claim is authorized until the
owner reviews all required evidence and remaining limitations.
