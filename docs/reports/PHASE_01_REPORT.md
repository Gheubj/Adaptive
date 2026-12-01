# Phase 01 — Hardware Intelligence Report

Date: 1 December 2026
Branch: `codex/adaptive-phase1`
Phase 0 checkpoint: `7792649`
Roadmap: Adaptive Master Roadmap 2.0
Final status: **GO**

## 1. Executive Summary

Phase 1 implemented a versioned evidence-first hardware schema, read-only Linux collectors,
Capability Registry v1, a verified CPU probe, privacy-preserving stable fingerprint, fresh dynamic
snapshot, integrity-checked atomic cache, explicit bounded native microbenchmarks, human/JSON CLI
output and expanded doctor explanations. The implementation was validated on the current
Linux/CPU host. GPU identity is detected, but no GPU compute backend is claimed as verified.

## 2. Phase 0 Preflight

- Legacy branch resolved to `72fc27b53430430b14322bcd63469d752691a488`.
- Phase 0 tests: 11 passed; coverage 85%; Ruff passed.
- CLI and doctor passed.
- Real Qwen2.5 0.5B Q4_K_M smoke inference returned exactly `ok`.
- `MASTER_ROADMAP.md` SHA-256 remained
  `44d4ecb4fbba94d26415ba9b5f02ea7fc5557ffc2bcfdd40b4896de5c4dccf03`.
- Phase 0 was saved locally as commit `7792649` and branch `codex/adaptive-phase1` was created.
- `planning/`, weights, caches and private local files were excluded.

## 3. Baseline

Baseline was Phase 0 commit `7792649`: basic psutil/sysfs inspection, 11 tests, 85% coverage and no
capability registry, typed hardware schema, stable fingerprint, dynamic snapshot, profile cache or
hardware benchmark command.

## 4. Architecture Changes

Hardware now flows through independent collectors into strict Pydantic schema v1. Stable fields
produce canonical fingerprint `sha256-canonical-json-v1`; dynamic fields produce a new
`ResourceSnapshot`. Capability probes and explicit microbenchmarks attach evidence. Stable results
are cached locally with integrity and compatibility checks. A collector failure is recorded and
does not abort the profile.

## 5. Hardware Discovery Implementation

Implemented Linux sources include procfs, sysfs, affinity API, psutil, bounded `lscpu`, `lspci`,
virtualization query and llama.cpp version query. Discovery covers CPU identity/cores/affinity/SMT,
NUMA, caches, process-visible SIMD, RAM/swap/cgroup limits, DRM GPU/VRAM/PCI/driver/dynamic thermal
data, PCIe link, storage, OS/kernel/Python/runtime, utilities, battery/AC and readable temperatures.
Unknown values remain `null`. NPU is representable but none was detected from reliable evidence.

Independent `lscpu`, `free -b`, `lspci -nnk`, `lsblk` and `uname` checks agreed with the profile.

## 6. Hardware Schema

Schema version `1.0` includes all roadmap entities or equivalents and uses bytes, hertz, seconds,
bytes/second, Celsius and watts internally. JSON round-trip, validation, unknown values and example
files passed. See `docs/HARDWARE_SCHEMA.md`.

## 7. Capability Registry

The seven registry backends are CPU, CUDA, ROCm/HIP, Vulkan, Metal, SYCL and OpenVINO. Hardware,
software, probe and availability states are separate. Presence never implies verified compute.

## 8. Backend Probe Results

| Backend | Hardware | Software | Probe | Availability | Reason |
|---|---:|---:|---|---|---|
| CPU | yes | yes | passed | verified | isolated SHA-256 known-answer computation passed |
| CUDA | no | no | not attempted | unavailable | no NVIDIA hardware detected |
| ROCm/HIP | AMD GPU detected | no | not attempted | unavailable | `rocminfo` absent |
| Vulkan | GPU detected | no | not attempted | unavailable | `vulkaninfo` absent |
| Metal | no | no | not applicable | not applicable | non-Apple host |
| SYCL | GPU detected | no | not attempted | unavailable | `sycl-ls` absent |
| OpenVINO | CPU present | no | not attempted | unavailable | Python binding absent |

No optional heavy GPU libraries were installed.

## 9. Hardware Microbenchmarks

Protocol: 64 MiB buffers, one warmup, five recorded repetitions, three independent series,
monotonic nanosecond timer, native libc operations and single-thread SHA-256. Full raw values are
in `docs/reports/artifacts/phase01_hardware_benchmarks.json`.

| Operation | Series medians (GiB/s) | Median spread |
|---|---|---:|
| native equal-buffer `memcmp` total read bytes | 18.52, 18.09, 18.88 | 4.3% |
| native `memset` write | 9.56, 9.45, 9.57 | 1.3% |
| native `memmove` copy | 12.11, 11.58, 10.98 | 9.8% |
| single-thread SHA-256 input throughput | 1.70, 1.69, 1.58 | 7.5% |

GPU memory, host-device and device-device tests were skipped because no GPU backend passed a real
compute probe. The host has one detected GPU, so P2P is `not_applicable`.

## 10. Repeatability Analysis

The predefined diagnostic criterion was less than 10% spread across series medians. All four
operations met it; every result was retained. Within-series coefficients of variation ranged from
1.5% to 6.5%. These values are short-run observations affected by battery state, frequency scaling,
OS caches and background load, not general hardware performance guarantees.

## 11. Hardware Fingerprint

Final fingerprint:
`041374e0771b286530010de2b3b395f83367429738adb099c350abc53e0821e2`.

Repeated refreshes produced the same digest. It contains no hostname, username, MAC, machine ID or
serial number. Kernel, driver/runtime and benchmark implementation changes invalidate relevant
cache data.

## 12. Resource Snapshot

Snapshots refresh on every inspection and cache hit. Actual observed fields included RAM/swap,
CPU utilization/frequency/temperature, battery/AC, GPU VRAM use and GPU temperature when readable.
Dynamic changes did not change the fingerprint. Thermal throttling remains unknown because no
reliable read-only indicator was exposed.

## 13. Profile Cache

The `.adaptive/cache/hardware_profile.json` cache uses schema/key versioning, canonical SHA-256
integrity, temporary-file write, `fsync` and atomic replace. Tests cover hit, incompatible key,
runtime environment change, corruption and leftover-temp absence. `--refresh` bypasses reuse.

## 14. CLI

Validated commands:

```bash
adaptive doctor
adaptive hardware inspect
adaptive hardware inspect --json --refresh
adaptive hardware benchmark
adaptive hardware benchmark --json --refresh --repetitions 5
```

Human output distinguishes unknown, unavailable, unverified and not-applicable states. JSON output
validates against schema v1.

## 15. Real Hardware Validation

- CPU: AMD Ryzen 5 PRO 6650U, 6 physical cores, 12 threads, x86_64, AVX/AVX2/FMA/F16C exposed.
- RAM: 15,458,492,416 bytes; one NUMA node; type/channels/frequency unknown.
- GPU: AMD Rembrandt/Radeon 680M PCI `0000:33:00.0`, `amdgpu`; 1 GiB reported VRAM; device type and
  unified-memory semantics retained as unknown rather than inferred.
- PCIe: reported Gen4 x16; theoretical directional value derived as 31.504 GB/s and kept separate
  from measured results.
- Storage: NVMe ext4 volume hosting the model directory.
- OS: Linux kernel `7.0.0-31-generic`, Python 3.12.3.
- Power/thermal: battery state and CPU/GPU temperatures readable; no settings changed.

## 16. Cross-platform Fixtures

Explicitly synthetic fixtures cover macOS display format, Windows CIM GPU shape, NVIDIA multi-GPU
shape and x86 lscpu JSON. They validate contracts/parsing/degradation only and are not evidence of
real Windows, macOS, NVIDIA, CUDA or Metal support.

## 17. Regression Tests

Final commands:

```bash
.venv/bin/ruff format --check src tests
.venv/bin/ruff check src tests
PYTHONPATH=src .venv/bin/pytest --cov=adaptive_local --cov-report=term -ra
```

Result: 25 passed, 0 failed, 0 skipped; 1,011/1,149 statements covered, 88%. Python 3.12.3 was
tested locally. Python 3.11 remains in CI configuration but was not locally available and no push
was authorized.

Final clean-wheel GGUF regression:

- prompt `Reply with exactly: ok`, max 8, temperature 0, seed 3407;
- returned `ok`;
- 34 prompt tokens, 2 generated tokens;
- 0.234 seconds, 53.68 generated tokens/s.

This is a smoke observation, not an LLM benchmark.

## 18. Packaging

```bash
.venv/bin/python -m build --no-isolation
```

| Artifact | Size | SHA-256 |
|---|---:|---|
| `adaptive_local-0.1.0a1-py3-none-any.whl` | 35,336 bytes | `e5450faa50ba4f5a71e153e81e9504bc38dd5395ea87501370b7f2f830c1d91d` |
| `adaptive_local-0.1.0a1.tar.gz` | 64,008 bytes | `e711d7dd9875b5f3736b22255bc929906d2abb979f79604db226e8191328a318` |

The wheel was installed in a new virtual environment with dependencies. Installed CLI inspect,
benchmark and real GGUF inference passed. No weights, `planning/`, caches or private files were in
the wheel.

## 19. Dependency Changes

None. Required dependencies remain HTTPX, Pydantic and psutil. Native libc operations avoid adding
NumPy or a compiled benchmark package.

## 20. Security and Privacy

No sudo, system changes, driver installation, clock/power changes, stress tests, telemetry or
external hardware-profile upload occurred. Commands use argument arrays, controlled environment,
timeouts and no `shell=True`. Buffers are capped at 64 MiB and 1/16 of available RAM.

## 21. Gate Checklist

| Criterion | Status |
|---|---|
| 1. Phase 0 local checkpoint | PASS |
| 2. Correct current Linux/CPU profile | PASS |
| 3. Structured CPU/RAM/GPU/system data | PASS |
| 4. Explicit unknown values | PASS |
| 5. Capability Registry v1 | PASS |
| 6. Actual CPU backend probe | PASS |
| 7. Missing GPU backends degrade safely | PASS |
| 8. Fingerprint/snapshot separation | PASS |
| 9. Reproducible fingerprint | PASS |
| 10. Profile cache | PASS |
| 11. Cache invalidation tests | PASS |
| 12. Real hardware microbenchmarks | PASS |
| 13. Measured repeatability | PASS |
| 14. Environment and provenance | PASS |
| 15. Other-platform fixtures | PASS |
| 16. No false support claims | PASS |
| 17. Doctor | PASS |
| 18. Hardware inspect | PASS |
| 19. Hardware benchmark | PASS |
| 20. Valid JSON output | PASS |
| 21. Existing real GGUF inference | PASS |
| 22. Unit/integration tests | PASS |
| 23. Lint/format | PASS |
| 24. Wheel/sdist | PASS |
| 25. Documentation | PASS |
| 26. Master Roadmap unchanged | PASS |
| 27. Future-phase scope excluded | PASS |

## 22. Known Limitations

- Only Linux/CPU was validated on real hardware.
- AMD GPU compute is unverified; ROCm/Vulkan bindings were not installed.
- GPU type and unified-memory semantics remain unknown where reliable evidence was absent.
- GPU transfer/bandwidth, multi-GPU, NPU and thermal-throttling probes remain unvalidated.
- Memory type/channel/frequency and CPU microarchitecture remain unknown without a reliable
  unprivileged source.
- libc/OpenSSL diagnostics depend on their implementation and are not theoretical hardware limits.
- Python 3.11 and remote CI were not run because no push was authorized.

## 23. Changed Files

Hardware implementation added/changed `src/adaptive_local/hardware/{schemas,collectors,
capabilities,benchmarks,cache,inspect}.py`, package exports, CLI and doctor. Tests added schema,
collectors, capabilities, cache, benchmarks, CLI and real-host contracts plus synthetic fixtures.
Documentation added hardware spec, registry, protocol, schema, examples, raw results and this
report; architecture, progress, decisions, backlog, README and `.gitignore` were updated.

## 24. Roadmap Compliance

Only Phase 1 was implemented. No LLM Benchmark Engine, Runtime Manager, AutoTune, scheduler,
resource controller, model hub, automatic offload, routing, kernels, distributed inference or
desktop application was added. `MASTER_ROADMAP.md` was not modified.

## 25. Final Status

**GO** for the Phase 1 Linux/CPU gate. This is not a claim of GPU or cross-platform validation and
does not authorize publication.

## 26. Next Step

Phase 2 — Benchmark Engine, only after a separate owner instruction. It was not started.
