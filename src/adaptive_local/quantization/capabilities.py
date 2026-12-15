from __future__ import annotations

from adaptive_local.quantization.schemas import (
    ArtifactFormat,
    CapabilityDescriptor,
    Precision,
    SupportStatus,
)


def capability_registry() -> tuple[CapabilityDescriptor, ...]:
    """Return advertised formats without implying conversion or inference support."""
    entries = (
        ("f32", Precision.F32, ArtifactFormat.GGUF, SupportStatus.ADVERTISED),
        ("f16", Precision.F16, ArtifactFormat.GGUF, SupportStatus.ADVERTISED),
        ("bf16", Precision.BF16, ArtifactFormat.GGUF, SupportStatus.ADVERTISED),
        ("gguf-q8_0", Precision.Q8_0, ArtifactFormat.GGUF, SupportStatus.ADVERTISED),
        ("gguf-k-quants", Precision.K_QUANT, ArtifactFormat.GGUF, SupportStatus.UNKNOWN),
        ("gguf-i-quants", Precision.I_QUANT, ArtifactFormat.GGUF, SupportStatus.UNKNOWN),
        ("awq", Precision.AWQ, ArtifactFormat.AWQ, SupportStatus.UNKNOWN),
        ("gptq", Precision.GPTQ, ArtifactFormat.GPTQ, SupportStatus.UNKNOWN),
        ("exl3", Precision.EXL3, ArtifactFormat.EXL3, SupportStatus.UNKNOWN),
        ("fp8", Precision.FP8, ArtifactFormat.GGUF, SupportStatus.UNKNOWN),
        ("nvfp4", Precision.NVFP4, ArtifactFormat.GGUF, SupportStatus.UNKNOWN),
        ("mxfp4", Precision.MXFP4, ArtifactFormat.GGUF, SupportStatus.UNKNOWN),
    )
    return tuple(
        CapabilityDescriptor(
            name=name,
            weight_precision=precision,
            activation_precision=Precision.F16,
            kv_precision=Precision.F16,
            algorithm="metadata-only; requires independent evidence",
            artifact_format=artifact,
            runtime_support=("llama.cpp",) if artifact is ArtifactFormat.GGUF else (),
            status=status,
            limitations=("No conversion or inference claim until executable evidence exists.",),
        )
        for name, precision, artifact, status in entries
    )
