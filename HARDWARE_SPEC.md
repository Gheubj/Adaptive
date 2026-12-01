# Hardware Intelligence Specification v1

## Scope and trust model

Phase 1 describes the current host; it does not tune it. Collectors are read-only, require no
administrator access, use bounded subprocess timeouts, and degrade independently. Every unknown
value remains `null`; zero is used only when a source actually reports zero.

Linux/CPU is the only hardware path validated on a real host in Phase 1. Windows, macOS, NVIDIA,
ROCm compute, Vulkan compute, Metal, SYCL, OpenVINO, NPU and multi-GPU execution are not claimed as
validated. Synthetic fixtures test parsing and graceful degradation only.

## Sources

- CPU: `/proc/cpuinfo`, sysfs cache/NUMA/online-CPU files, affinity APIs, `lscpu` when available,
  and psutil.
- Memory: psutil, NUMA sysfs and cgroup v1/v2 limits.
- GPU: Linux DRM/sysfs, PCI sysfs and `lspci` when available.
- Storage: psutil mount data, `shutil.disk_usage`, sysfs rotation flag and device naming.
- System/runtime: Python `platform`, bounded utility lookup, virtualization query and llama.cpp
  `--version`.
- Dynamic state: psutil and readable device files. No monitoring daemon exists.

The Linux `/proc/cpuinfo` flags are stored as `process_flags`: they describe features exposed by
the kernel. Raw silicon-only feature support is not independently queried, so `hardware_flags`
remains empty rather than duplicating the same evidence.

## Stable fingerprint

`sha256-canonical-json-v1` hashes canonical UTF-8 JSON with sorted keys and compact separators. It
contains schema version, stable CPU identity/topology/process-visible SIMD, installed RAM and
cgroup limit, stable GPU/PCI identity, driver/runtime identity and topology. It excludes time,
load, available RAM, utilization, temperature, battery state and current frequency.

No hostname, username, MAC address, disk serial, machine ID or other personal identifier is used.

## Dynamic snapshot

`ResourceSnapshot` is regenerated on every inspection, including cache hits. It contains current
RAM/swap use, CPU utilization/frequency, battery/AC state and any readable dynamic GPU metrics.
It never changes the stable fingerprint.

## Cache

The default cache is `.adaptive/cache/hardware_profile.json`. Writes use a temporary file,
`fsync`, and atomic replacement. A SHA-256 integrity wrapper rejects partial or edited content.
The key includes schema, fingerprint, kernel, driver/runtime identity and microbenchmark
implementation version. Dynamic snapshots are never reused as current measurements.

## Privacy and units

All data stays local. Internal sizes are bytes, frequencies are hertz, durations are seconds,
bandwidth is bytes/second, temperature is Celsius and power is watts. CLI presentation may use
GiB and GiB/s.
