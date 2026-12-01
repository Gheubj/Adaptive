# Capability Registry v1

The registry distinguishes hardware presence, software presence and a successful computation. A
driver, command or device name alone never proves a backend works.

| State | Meaning |
|---|---|
| `verified` | A bounded compute probe produced the expected result. |
| `unverified` | Relevant hardware/software may exist, but no adequate compute probe ran. |
| `unavailable` | Required hardware or optional probe software is absent, or a probe failed. |
| `not_applicable` | The backend does not apply to this platform/device configuration. |
| `unknown` | Evidence was insufficient or collection failed. |

Each `CapabilityRecord` includes capability/device IDs, hardware/software tri-state values, probe
and availability states, backend version if known, evidence, failure reason and UTC measurement
time.

## Phase 1 probes

- CPU: isolated Python subprocess, five-second timeout, SHA-256 known-answer computation. This is
  a real local computation and is validated on Linux/CPU.
- CUDA, ROCm/HIP, Vulkan, SYCL and OpenVINO: hardware and optional software detection is present.
  Without a safe installed backend binding capable of context creation, allocation and result
  checking, the capability is not marked verified.
- Metal: `not_applicable` off Apple platforms; unverified on an Apple-shaped fixture because no
  real Apple host was available.

A failed or timed-out probe is recorded and does not abort inspection or doctor. Phase 1 does not
install drivers or heavy backend libraries.
