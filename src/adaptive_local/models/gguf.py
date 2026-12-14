from __future__ import annotations

import struct
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from adaptive_local.runtimes.errors import ModelIncompatibleError


class GGUFMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int
    tensor_count: int
    metadata_count: int
    architecture: str | None = None
    quantization: str | None = None
    file_type: int | None = None
    tokenizer: str | None = None
    chat_template: str | None = None
    limited_scan: bool = True


def inspect_gguf(path: Path) -> GGUFMetadata:
    if not path.is_file():
        raise FileNotFoundError(f"model file not found: {path}")
    with path.open("rb") as stream:
        header = stream.read(24)
    if len(header) != 24 or header[:4] != b"GGUF":
        raise ModelIncompatibleError("model is not a valid GGUF file")
    version, tensor_count, metadata_count = struct.unpack("<IQQ", header[4:])
    if version not in {2, 3}:
        raise ModelIncompatibleError(f"unsupported GGUF version: {version}")
    if tensor_count > 10_000_000 or metadata_count > 1_000_000:
        raise ModelIncompatibleError("GGUF header contains unsafe object counts")
    return GGUFMetadata(
        version=version,
        tensor_count=tensor_count,
        metadata_count=metadata_count,
    )
