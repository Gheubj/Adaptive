# Quick Setup runtime distribution

Quick Setup must install a runtime without compiling on the user's machine. The
checked-in E1 catalog is deliberately a local-build record: it has no download URL
and therefore cannot be presented as a distributable runtime.

The producer workflow is `scripts/build_runtime_artifact.py`. A controlled Linux
x86_64 builder must:

1. check out the exact pinned llama.cpp commit;
2. build and execute the existing runtime contract against the resulting binary;
3. create the normalized archive and SHA-256 metadata;
4. publish the archive only through an approved artifact store; and
5. add an authenticated provenance reference before the catalog may contain a
   `download_url`.

The script emits `authentication_status=pending_external_signature`. This is
intentional: a checksum proves integrity after download, but does not prove who
published the file. The installer rejects network artifacts whose manifest does
not have `provenance_status=authenticated`.

The end-user path uses the existing `RuntimeInstaller`: temporary storage,
resumable range requests only when the server returns a matching `206` range,
size and digest verification, executable probe, atomic activation and rollback.
Interrupted or failed downloads remain as inactive `.partial` files for a safe
retry; they are never activated. A failed checksum removes the partial file.

The first supported artifact remains Linux x86_64 CPU. The producer must record
glibc/libstdc++/libgomp/OpenSSL requirements and run the real runtime contract on
the exact binary. No runtime is considered publicly distributable until licensing,
redistribution terms, signing-key ownership, retention and rollback policy are
approved by the owner.
