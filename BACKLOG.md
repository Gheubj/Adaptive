# Backlog

Items here are not authorized Phase 0 work:

- improve Markdown-native formatting of the mechanically preserved roadmap without changing text;
- decide whether the public repository should be renamed from AdaptiveAI to Adaptive;
- add platform-specific packaging only after real platform testing;
- investigate direct llama.cpp bindings only if loopback transport becomes a measured limitation;
- validate Windows and macOS collectors on real hardware before support claims;
- add optional real compute-context probes for CUDA, ROCm, Vulkan, Metal, SYCL and OpenVINO when
  suitable backend bindings are already installed;
- add GPU memory/transfer microbenchmarks only after those probes pass;
- investigate a tiny compiled memory benchmark helper if libc diagnostics prove insufficient;
- validate benchmark behavior on Windows, macOS and verified GPU backends;
- calibrate prompt generators against actual tokenizer counts;
- add exact token-level ITL only when a runtime provides unambiguous per-token events;
- validate official upstream runtime binary artifacts and additional platforms before adding URLs;
- improve stale install-lock recovery without risking concurrent installation corruption;
- parse GGUF architecture/tokenizer/template metadata in a future authorized phase;
- add additional inference engines only in their roadmap phase;
- revisit the Python import namespace only if ownership or coexistence conditions change.
- validate AutoTune on real Windows, macOS, GPU and multi-NUMA systems before expanding support;
- add a verified physical-core sibling topology probe before enabling affinity search;
- add real energy telemetry and measurement before enabling Energy profile selection;
- investigate workload-conditional profiles: Phase 4 observed opposite effects on long and short
  workloads, but did not establish a safe classifier or activation policy;
- strengthen hard wall-clock interruption inside an already-started benchmark unit without risking
  corrupt evidence or orphan runtime processes;
- expand strict quality workloads for sub-billion-parameter models without changing the frozen
  Phase 4 results.
- reassess AutoTune scientifically when Phase 7 adds verified multi-runtime choices;
- reassess its search space when Phase 8 adds heterogeneous compute backends;
- reassess topology and placement when Phase 9 adds multi-GPU optimization;
- reassess decoding parameters when Phase 10 adds advanced decoding;
- reassess memory parameters when Phase 11 adds the advanced memory engine;
- reassess quantization-aware tuning when Phase 12 adds the quantization toolkit;
- reassess kernel-sensitive parameters when Phase 13 adds adaptive kernels;
- reassess workload-conditional tuning when Phase 15 adds workload-aware acceleration.

These reassessments do not modify the roadmap or authorize any future phase.
