# AutoTune Search Space v1

The search space is generated from verified hardware/runtime evidence, model limits, requested
context and available memory. Context is a correctness constraint, not a free performance knob.

## Linux/CPU scope

- Threads: 1, 2, physical cores, logical threads, physical cores minus one, and approximately two
  thirds of physical cores, de-duplicated and limited to the process-visible CPU set.
- Batch threads: equal to inference threads in the validated space.
- Batch/microbatch: `2048/512` and the conservative `512/128` pair.
- Context: exactly the user-required context, provided it does not exceed the model limit.
- Model mapping: `mmap` enabled for the tested local GGUF files.

Candidate schemas also represent affinity, NUMA policy, GPU layers, flash attention and KV-cache
type. These parameters are included only after the corresponding capability is verified. For the
Phase 4 host, GPU tuning was excluded because AMD hardware detection did not prove a compute
backend; affinity was excluded because physical-core sibling mapping was not independently verified;
NUMA policy was excluded on a one-node host; and KV precision was excluded as quality-sensitive.

Invalid combinations (for example microbatch larger than batch, insufficient context, affinity
outside the visible CPU set, or GPU parameters on an unverified backend) are rejected before
inference. Unknown capability never means available.
