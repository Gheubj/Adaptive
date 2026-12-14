# Quick Setup runtime distribution

Quick Setup must install a runtime without compiling on the user's machine. The
catalog preserves the local-build record and the owner-authorized authenticated prerelease;
the accepted public artifact is runtime-only and is not a PyPI package or Adaptive release.

The producer workflow is `.github/workflows/quick-setup-runtime.yml`, using
`scripts/build_runtime_artifact.py`. A controlled Linux x86_64 builder must:

1. check out the exact pinned llama.cpp commit;
2. build with `GGML_NATIVE=OFF` and `$ORIGIN` library lookup;
3. execute the existing runtime contract against the resulting binary;
4. package the runtime shared libraries and llama.cpp license notice;
5. create the normalized archive and SHA-256 metadata;
6. publish the archive only through an approved artifact store; and
7. add an authenticated provenance reference before the catalog may contain a
   `download_url`.

The script emits `authentication_status=pending_external_signature` by default.
The controlled CI workflow passed on commit `3afa41e` in Actions run
`49148027895`, emitting authenticated metadata and a GitHub build attestation.
The packaged `runtimes/trust.json` is the local trust anchor: the
installer requires an exact artifact digest, pinned source commit, repository,
workflow identity and GitHub Actions provenance reference. A user-supplied
manifest therefore cannot become trusted merely by setting an authentication field.

The end-user path uses the existing `RuntimeInstaller`: temporary storage,
resumable range requests only when the server returns a matching `206` range,
size and digest verification, executable probe, atomic activation and rollback.
Interrupted or failed downloads remain as inactive `.partial` files for a safe
retry; they are never activated. A failed checksum removes the partial file.

The first supported artifact remains Linux x86_64 CPU. The producer must record
glibc/libstdc++/libgomp/OpenSSL requirements and run the real runtime contract on
the exact extracted binary in a separate consumer environment. No runtime is considered publicly distributable until licensing,
redistribution terms, signing-key ownership, retention and rollback policy are
approved by the owner.

The catalog preserves the original `local_only` record and now also contains the
owner-authorized authenticated prerelease entry. Automatic runtime installation
uses the exact trusted network entry; the explicit local archive path remains
supported.

The owner-authorized runtime-only prerelease is now available at
`https://github.com/Gheubj/Adaptive/releases/tag/runtime-llama.cpp-a300a9c-linux-x86_64-cpu-20261213`.
Its verified archive SHA-256 is
`bbc5aaca2135c2bf30bb52099b8843c47cf34b0b04045d75b3cdf4c9aab394a3`; the exact attested
workflow run is `49158601171`. The catalog contains this immutable prerelease entry while
preserving the explicit local archive path.

Clean consumer evidence: an isolated wheel installation with network dependencies and empty
Adaptive state downloaded the public runtime and the pinned Qwen GGUF from
`Qwen/Qwen2.5-0.5B-Instruct-GGUF@9217f5db79a29953eb74d5343926648285ec7e67`, then passed managed
first inference, authenticated model discovery and API generation with the 512 MiB reserve.
The exact model measured `491400032` bytes and SHA-256
`74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`. Repeating setup completed
without changing runtime/model timestamps or sizes.

Final setup safety: configuration, registry, token and runtime activation are staged until the
selected runtime produces non-empty first-inference output and the authenticated loopback API
produces non-empty generated content. Failed verification restores the previous working state.
The final regression suite recorded `252 passed, 1 skipped`; clean consumer setup took 135 seconds
initially and 4 seconds on repeat with no redundant artifact downloads.
