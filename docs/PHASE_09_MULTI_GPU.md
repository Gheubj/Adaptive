# Phase 9 multi-GPU software interface

Phase 9 supplies topology-aware planning, not a promise of acceleration.

The planner distinguishes detected, estimated and measured communication data.
It retains a per-device reserve and uses unequal available VRAM when proposing
layer or tensor weights. It lists only modes explicitly advertised by a caller;
all other modes are rejected with an explanation. Pipeline parallelism, expert
parallelism, replicas, CPU-plus-multiple-GPU and a draft model on a second GPU
are represented in the topology vocabulary, but no current adapter declares
them executable.

The current llama.cpp-compatible adapter accepts multi-device loading only when
the exact CUDA runtime has recorded verified multi-GPU evidence. It passes an
explicit device list and split mode to the runtime and records diagnostic
readback. A failed or unsupported configuration is rejected before model load.

The frozen `phase9-multi-gpu-v1` protocol requires eight randomized paired
AB/BA blocks plus confirmation measurements. It covers batch size 1,
concurrent requests, long context and external GPU load. Every real run must
record separate prefill/decode metrics, TTFT, TPOT, end-to-end latency,
per-device peak memory, communication timing, output quality, reliability and
effective placement readback.

Synthetic test results only establish software behaviour. They are not
multi-GPU benchmark evidence.
