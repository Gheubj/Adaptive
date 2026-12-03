# Adaptive 0.5.0a1 public publication

## Status

**Adaptive 0.5 Alpha — publicly released.** The `v0.5.0-alpha.1` GitHub prerelease assets were
published unchanged to PyPI as `adaptive-local==0.5.0a1` through PyPI Trusted Publishing.

## Public locations

- GitHub Release: <https://github.com/Gheubj/Adaptive/releases/tag/v0.5.0-alpha.1>
- PyPI: <https://pypi.org/project/adaptive-local/0.5.0a1/>
- Publishing workflow: <https://github.com/Gheubj/Adaptive/actions/runs/47089927812>

## Artifact integrity

| Distribution | SHA-256 |
| --- | --- |
| `adaptive_local-0.5.0a1-py3-none-any.whl` | `c24b2baa6f14a5a58741de03e8c981fef206a068579a287ac33098e748b9cb82` |
| `adaptive_local-0.5.0a1.tar.gz` | `da8fcda9fd31c59dd6b933af40aff3d4a5e4a13f5f12dae8d796c96617806bc4` |

The PyPI file hashes match the existing GitHub Release assets exactly. The publishing workflow
downloaded those release assets, verified both hashes, and ran `twine check` before upload; it did
not rebuild or replace a distribution.

## Public installation evidence

In a fresh Python 3.12 virtual environment, the following public command installed
`adaptive-local==0.5.0a1` successfully:

```bash
python -m pip install adaptive-local==0.5.0a1
```

`adaptive --version` returned `adaptive 0.5.0a1`, and `adaptive hardware inspect` completed.
`adaptive doctor` correctly reported that this fresh environment had no separately supplied
llama.cpp runtime or registered model. That is expected: the package does not bundle a runtime or
model weights.

## Continuing limits

- A compatible local llama.cpp runtime and a user-supplied GGUF model remain required for local
  inference.
- AutoTune remains research-only; no guaranteed acceleration claim is made.
- Resource Manager remains explicit opt-in. Its hardware performance validation remains deferred
  to Phase 5R.
