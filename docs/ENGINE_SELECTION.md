# Engine selection

Adaptive separates selection safety from performance claims.

```text
Compatibility filtering → verified candidate → measured evidence (when available)
                         → last-known-good fallback → explicit execution
```

`adaptive runtime select MODEL --engine auto` evaluates the local model's format and quantization,
host platform and architecture, executable availability, verification status and runtime build
identity. It never installs an engine, downloads a model, converts an artifact or changes the
selected model. Unknown compatibility is excluded rather than treated as compatible.

For the current host, llama.cpp is the sole verified candidate. `auto` therefore selects it as a
verified default, not because it has been proven faster or higher quality than another engine.
`--engine llama.cpp` selects it explicitly. `--engine ik_llama.cpp` fails with an actionable error
until an adapter and verified local executable exist.

After a fully completed request, the selected runtime may be recorded as last-known-good. The entry
is considered only when the model SHA-256, hardware fingerprint, runtime ID and runtime build
identity match. It is a fallback only: valid comparative evidence has priority. Failed, partially
streamed or cancelled work is not recorded and is never silently replayed.

When a second runtime is verified, the benchmark engine must run the frozen paired protocol before
`auto` can use comparative performance evidence. That protocol uses the same GGUF bytes, prompt and
chat template, context length, thread budget, generation settings and resource conditions, with
randomized independent blocks and reported uncertainty. Quality and output correctness remain
separate gates from timing. The selector accepts evidence only when both runtime records are
validated, have at least eight samples, pass quality and reliability gates, match the exact model,
hardware, workload, artifact, configuration, resource-budget and runtime-build identities, belong
to the same paired experiment and protocol, contain fresh finite timestamps, and the candidate's
end-to-end latency CI is strictly below every alternative's lower bound. Overlap is deliberately
inconclusive. Prompt text is never persisted: its SHA-256 plus actual inference settings comprise
the workload fingerprint.

Runtime-specific optimization packs are optional local records. Adaptive accepts them only after
they are marked `validated` and include provenance for the exact model SHA-256 and runtime build.
They cannot activate implicitly in ordinary execution.
