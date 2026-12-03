# Model Hub specification

Phase 6 adds an explicit, local-first path for discovering and acquiring GGUF models.

## Boundaries

- Metadata and file lists are obtained through the official `huggingface_hub` client.
- A resolved immutable Hub revision is required before acquisition.
- Current execution support is **llama.cpp + GGUF**. SafeTensors artifacts are discovered but are
  incompatible with this runtime and are never recommended as runnable.
- Model cards, repositories, and downloaded files are treated as data. Adaptive never executes
  remote repository code.
- `adaptive pull` requires `--yes`. Gated repositories additionally require `--accept-gated` and
  normal Hugging Face authentication; no access token is accepted by CLI flags or stored by Adaptive.
- A model is registered only after GGUF validation and any available SHA-256 verification.

## Compatibility

The current conservative CPU estimate is weight-file bytes plus a context-sensitive provisional
KV-cache allowance and a 512 MiB runtime/system reserve. RAM and disk are checked before a pull;
unknown metadata remains unknown. This is a safety estimate, not a performance or throughput claim.
Unverified GPU memory is not counted as available execution memory.

## Commands

`adaptive search QUERY` reads bounded metadata. `adaptive recommend QUERY` produces only compatible
GGUF choices. `adaptive pull REPOSITORY FILE --id NAME --yes` downloads a reviewed artifact, pins the
resolved revision, verifies available checksums, and records it in the existing local registry.
`adaptive models import PATH` validates a user-supplied GGUF and adds its SHA-256. `adaptive setup`
provides a no-download recommendation path; downloading remains a separate explicit command.

For reviewable acquisition, `adaptive pull` requires the exact reviewed `--revision` commit SHA.
Each repository/revision receives an isolated destination subtree; filenames that attempt to escape it
are rejected. The destination filesystem is checked immediately before transfer and the final file's
size and checksum are verified before registry persistence.

Recommendations explain their assumptions and do not invent benchmarks, quality scores, or tokens per
second. AutoTune and resource management remain separate explicit experimental opt-ins.
