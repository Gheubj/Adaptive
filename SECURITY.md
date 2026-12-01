# Security Policy

## Supported versions

Security fixes are considered for the current development line, `0.3.0a1`. Earlier AdaptiveAI
releases and the archived legacy project are not supported as active services.

## Reporting a vulnerability

Please report suspected vulnerabilities privately to the repository owner before public disclosure.
Include affected version, platform, safe reproduction steps, impact, and sanitized logs. Never send
credentials, private prompts, model weights, personal data, or machine identifiers in a public
issue or report.

## Security model

Adaptive is local-first. It exposes no public HTTP server. llama.cpp is contacted only through an
internal transport bound to `127.0.0.1` while an owned runtime is loaded. Cloud credentials are not
part of the active product.

Managed runtime installation requires explicit user approval. Downloads must be HTTPS catalog
entries; redirects are rejected, file size and SHA-256 are checked, archive extraction rejects
path traversal, absolute paths, unsafe links, and excessive expansion, and archive scripts are not
executed. Integrity verification proves bytes match the reviewed record; it does not prove upstream
provenance or make an artifact safe by itself.

Adaptive owns the runtime process it starts and terminates it on unload or cancellation. It uses
temporary files and an isolated local cache rather than system locations, does not require `sudo`,
and does not edit global PATH or driver settings.

## Safe operation

- Obtain runtimes and model weights from sources you trust and verify their licenses and hashes.
- Keep API keys, `.env` files, private configurations, prompts, and local paths out of Git, issues,
  logs, and benchmark artifacts.
- Do not run Adaptive or llama.cpp as root.
- Review errors before sharing them; paths and command details can be sensitive.
- Treat AutoTune as experimental. Its profiles are never applied by ordinary `adaptive run` and do
  not establish a security or performance guarantee.

Network access is limited to explicitly approved runtime artifacts. The checked-in local-build
llama.cpp record intentionally has no network URL. Model download, cloud inference, and automatic
publication are not active features.
