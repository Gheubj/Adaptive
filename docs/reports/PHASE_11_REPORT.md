# Phase 11 — Advanced Memory Engine

## Status

**IN PROGRESS — software foundation under test; no memory-efficiency claim.**

## Safety boundaries

- Unknown KV dimensions or runtime buffers fail closed.
- The estimate includes weights, KV cache, concurrency, compute/runtime
  buffers, allocator overhead, and a system reserve.
- RAM and VRAM are accounted separately; offload requires both to be known and
  feasible.
- Only a safe RAM estimate may become an existing Resource Manager reservation.
- Large Model Mode requires an explicit minimum throughput and does not mutate
  model weights, context, sampling, or quantization.

## Evidence pending

Independent real measurements against the pinned approved runtime and model are
required before calibration, memory-saving, or execution-success claims. Phase
8 and Phase 9 hardware gates remain unchanged.
