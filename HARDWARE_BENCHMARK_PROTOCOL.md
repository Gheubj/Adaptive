# Hardware Microbenchmark Protocol v1

These short tests characterize specific host operations. They are not the Phase 2 LLM Benchmark
Engine and are not a universal performance score.

## Default protocol

- explicit invocation only: `adaptive hardware benchmark`;
- 64 MiB maximum buffer, reduced to at most 1/16 of currently available RAM;
- skip below a safe 8 MiB buffer threshold;
- one warmup and five recorded repetitions;
- `time.perf_counter_ns()` monotonic timer;
- raw values, median, min/max and population coefficient of variation retained;
- current frequency, power state, available RAM, process CPU count and UTC time recorded;
- implementation version `ram-native-v1` participates in cache invalidation.

## Operations

| ID | Exact implementation | Reported bytes |
|---|---|---|
| `ram_sequential_read` | libc `memcmp` over two equal buffers | sum of bytes read from both buffers |
| `ram_sequential_write` | libc `memset` | bytes written |
| `ram_copy` | libc `memmove` | destination bytes written |
| `cpu_sha256` | CPython/OpenSSL SHA-256 of one buffer, one thread | input bytes processed |

The buffer is four times the detected 16 MiB L3 cache on the validated host, reducing the risk of
reporting an entirely cache-resident result. OS caches, frequency scaling, background load and the
specific libc/OpenSSL implementation still affect results. No result is advertised as the
theoretical DRAM limit.

GPU memory and transfer tests require a backend that passed a real compute probe. Otherwise they
are explicitly skipped. GPU-to-GPU is also not applicable with fewer than two usable devices.

## Repeatability criterion

Phase 1 runs three independent series. Within-series coefficient of variation and the spread of
series medians are reported. All results are retained; no best-run selection is allowed. A median
spread below 10% is considered acceptable for this short diagnostic, not a general stability
guarantee.
