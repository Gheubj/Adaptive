# Phase 5E Hardware Validation Prerequisites

- A locally installed verified llama.cpp runtime and already available local GGUF model; no download is implied.
- An explicitly supplied dedicated writable delegated cgroup-v2 child scope, never root, a user-session scope, Chromium, or a service scope.
- Writable `cgroup.procs` and intended supported controls only: `cpu.weight`, `cpu.max`, `memory.high`, and/or `io.weight`.
- Permission to restrict and restore affinity only for a freshly launched Adaptive-owned runtime child.
- Captured original affinity/cgroup values, PID plus creation-time identity, bounded workload, stop conditions, and verified cleanup/restoration.
- Record real cgroup execution separately from fixture tests. Do not describe fixture results as hardware evidence.
