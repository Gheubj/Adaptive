# Adaptive 0.5.0a1 release readiness

## Status

**READY FOR OWNER RELEASE APPROVAL.** No tag, GitHub Release, or PyPI publication was created.

## Distribution audit

- Distribution: `adaptive-local`, version `0.5.0a1`; Python `>=3.11`.
- Wheel: 128,373 bytes. sdist: 187,167 bytes.
- Clean wheel installation and CLI smoke tests passed.
- sdist exclusions cover model weights, caches, reports, research, planning, vendor artifacts, and
  virtual environments. No secrets or machine paths are packaged.
- License: Apache-2.0; dependency notices remain in `THIRD_PARTY_NOTICES.md`.

## Validation

- 159 passed, 1 skipped; 80% coverage locally.
- Ruff and formatting passed.
- Python 3.11 and 3.12 CI passed before this release-preparation commit; final CI is required on its SHA.
- Real bounded acceptance: Qwen2.5 0.5B Q4_K_M was acquired with reviewed SHA-256, registered, run by
  ID, then run again with Hub offline.

## Platform limits

Linux x86_64 CPU plus llama.cpp and GGUF is the verified scope. GPU backends, Windows, macOS,
multi-GPU, performance improvements, and Phase 5R resource-control performance remain unverified.
