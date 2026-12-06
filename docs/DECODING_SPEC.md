# Evidence-based decoding and cache policy

The registry binds a capability to runtime identity, binary, model,
architecture and tokenizer evidence. Only `verified` entries are eligible;
`detected`, `advertised`, `unknown` and `unsupported` entries use standard
decoding.

The controller records acceptance rate, elapsed time, baseline time, draft
overhead, cost per accepted token and quality status. It disables speculation
when quality is unknown or failed, acceptance is below threshold, or measured
end-to-end speedup is absent.

Experiment authorization is not automatic-enable authorization. A runtime may
be verified compatible enough for an explicitly invoked bounded experiment;
automatic selection additionally requires a profitable, quality-preserving
evidence record whose runtime binary, model, workload and configuration
fingerprints exactly match the pending request.

Prefix-cache entries are opaque handles, never response text. Keys include the
session, model and template fingerprint plus a prefix digest. Session or model
invalidation removes entries; unrelated sessions cannot read them. The module
does not claim that an underlying runtime has a compatible prefix-cache API.

## Frozen real experiment protocol

`phase10-decoding-v1` compares standard decode with only exact verified
optimizations through randomized paired blocks and independent confirmation,
including cold and warm cache conditions. Workloads cover repetitive generation,
code generation, document questions, repeated prefixes, long prompts and
general text. Each observation records TTFT, TPOT, latency, prefill/decode
throughput, peak memory, tokens, acceptance, cache-hit rate and quality.
