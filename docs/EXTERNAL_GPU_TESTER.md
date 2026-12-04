# External Adaptive GPU Tester

## Status

The source for the external Phase 8 tester is prepared on this PR. It is **not yet a
downloadable portable archive**: its Python environment, CUDA runtime and model must be
approved as exact artifacts before they can be downloaded or included. This is intentional:
the builder refuses an incomplete or unapproved manifest.

The tester does not claim that either target GPU is supported. A support claim needs a
successful result archive from that actual machine.

## What the approved package will do

`Start-Test.bat` will operate inside its unpacked directory; it will not need an installed
Python, Git, CUDA Toolkit, administrator rights, or a GitHub account. Before real work it
shows the selected artifact manifest, available RAM and VRAM, required disk, test scope and
consent prompt. It never installs drivers, changes global settings, uploads telemetry, or
touches unrelated processes.

After consent it performs a CUDA probe using real inference and runtime-emitted layer-placement
diagnostics, then runs CPU and CUDA configurations in eight randomized AB/BA paired blocks plus
confirmation measurements. Every configuration is rechecked for resources before its owned
process is started. It records TTFT, TPOT (seconds/token), prefill/decode throughput, end-to-end
latency, cold load, generated tokens, observed GPU layers, RAM/VRAM snapshots and a non-empty
quality check. It leaves a local `Adaptive-Results.zip` that excludes model bytes, binaries,
paths, usernames, hostnames, prompts and credentials.

The current runner refuses to fabricate GPU-only/hybrid results when the runtime cannot report
effective offload or the placement plan rejects the required resources. That is a validation
failure, not a fallback to an unmeasured claim.

## Artifact approval required

The proposed Qwen artifact is pinned in
[`tester/artifacts.manifest.json`](../tester/artifacts.manifest.json): Qwen2.5-0.5B-Instruct
Q4_K_M, Apache-2.0, revision `9217f5db79a29953eb74d5343926648285ec7e67`, 491,400,032 bytes,
SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`.

The exact CPython embedded release and official CUDA-enabled llama.cpp Windows/Linux release are
left as `pending_owner_approval`, not guessed. Their immutable URLs, release revisions, sizes and
published SHA-256 values must be supplied or independently verified before the manifest can be
marked `approved`. The builder checks both size and SHA-256 locally before it creates a zip.

## Linux alternative

Linux remains a source/wheel-based alternative until its separately reviewed runtime payload is
approved. With a reviewed local GGUF and CUDA-capable `llama-server`, run:

```bash
python scripts/run_phase8_placement_validation.py \
  --model /reviewed/model.gguf --runtime /reviewed/llama-server \
  --device CUDA0 --gpu-layers 999 --execute
```

Use the actual maximum safe layer count from the generated placement plan, rather than copying
`999`. The program requests consent unless `--yes` is explicitly used for a non-interactive,
already-approved test.

## Three steps for the eventual Windows tester

1. Unpack `Adaptive-GPU-Tester-Windows.zip` into a new directory with at least 12 GiB free space.
2. Run `Start-Test.bat`, review the displayed model/runtime and resource plan, then give consent.
3. Send only `Adaptive-Results.zip` to the owner. Stop with `Ctrl+C` if necessary; the tester
   records a cancellation diagnostic and cleans up its owned runtime.

## Duration

No duration estimate is published yet. Eight paired blocks plus confirmation need real measured
data on each target device; inventing a time estimate before those measurements would be misleading.
