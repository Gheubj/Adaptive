# Quick Setup runtime distribution

Quick Setup must install a runtime without compiling on the user's machine. The
checked-in E1 catalog is deliberately a local-build record: it has no download URL
and therefore cannot be presented as a distributable runtime.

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

The current checked-in catalog remains `local_only` and has no download URL.
Automatic runtime installation is implemented for an authenticated network catalog
entry, but the ordinary-user path remains blocked until the owner authorizes a
stable public artifact URL and adds its immutable trust-anchor record. The hosted
candidate is validation evidence, not a public release.
