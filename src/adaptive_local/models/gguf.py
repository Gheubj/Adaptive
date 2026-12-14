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


def _read_string(data: bytes, offset: int) -> tuple[str, int]:
    if offset + 8 > len(data):
        raise ModelIncompatibleError("truncated GGUF metadata string length")
    length = struct.unpack_from("<Q", data, offset)[0]
    offset += 8
    if length > len(data) - offset:
        raise ModelIncompatibleError("truncated GGUF metadata string")
    try:
        value = data[offset : offset + length].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ModelIncompatibleError("GGUF metadata contains invalid UTF-8") from exc
    return value, offset + length


def _read_value(data: bytes, offset: int, value_type: int) -> tuple[object, int]:
    widths = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
    if value_type == 8:
        return _read_string(data, offset)
    if value_type == 9:
        if offset + 12 > len(data):
            raise ModelIncompatibleError("truncated GGUF metadata array")
        element_type, count = struct.unpack_from("<IQ", data, offset)
        offset += 12
        if count > 1_000_000:
            raise ModelIncompatibleError("GGUF metadata array is too large")
        values: list[object] = []
        for _ in range(count):
            value, offset = _read_value(data, offset, element_type)
            values.append(value)
        return values, offset
    width = widths.get(value_type)
    if width is None or offset + width > len(data):
        raise ModelIncompatibleError("unsupported or truncated GGUF metadata value")
    if value_type == 7:
        return bool(data[offset]), offset + 1
    formats = {
        0: "<B",
        1: "<b",
        2: "<H",
        3: "<h",
        4: "<I",
        5: "<i",
        6: "<f",
        10: "<Q",
        11: "<q",
        12: "<d",
    }
    return struct.unpack_from(formats[value_type], data, offset)[0], offset + width


def inspect_gguf(path: Path, *, scan_metadata: bool = False) -> GGUFMetadata:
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
    result = GGUFMetadata(
        version=version,
        tensor_count=tensor_count,
        metadata_count=metadata_count,
    )
    if not scan_metadata or metadata_count == 0:
        return result
    with path.open("rb") as stream:
        stream.seek(24)
        metadata = stream.read(64 * 1024 * 1024)
    values: dict[str, object] = {}
    offset = 0
    for _ in range(metadata_count):
        key, offset = _read_string(metadata, offset)
        if offset + 4 > len(metadata):
            raise ModelIncompatibleError("truncated GGUF metadata type")
        value_type = struct.unpack_from("<I", metadata, offset)[0]
        value, offset = _read_value(metadata, offset + 4, value_type)
        if key in {
            "general.architecture",
            "general.file_type",
            "tokenizer.ggml.model",
            "tokenizer.chat_template",
        }:
            values[key] = value
    return result.model_copy(
        update={
            "architecture": values.get("general.architecture"),
            "file_type": values.get("general.file_type"),
            "tokenizer": values.get("tokenizer.ggml.model"),
            "chat_template": values.get("tokenizer.chat_template"),
            "limited_scan": False,
        }
    )
