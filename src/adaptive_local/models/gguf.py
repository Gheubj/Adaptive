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
    tokenizer: str | None = None
    chat_template: str | None = None
    block_count: int | None = None
    embedding_length: int | None = None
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
    values = _read_useful_metadata(path, metadata_count)
    architecture = _as_text(values.get("general.architecture"))
    prefix = f"{architecture}." if architecture else ""
    return GGUFMetadata(
        version=version,
        tensor_count=tensor_count,
        metadata_count=metadata_count,
        architecture=architecture,
        quantization=_as_text(values.get("general.quantization")),
        tokenizer=_as_text(values.get("tokenizer.ggml.model")),
        chat_template=_as_text(values.get("tokenizer.chat_template")),
        block_count=_as_int(values.get(f"{prefix}block_count")),
        embedding_length=_as_int(values.get(f"{prefix}embedding_length")),
    )


_VALUE_SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
_MAX_METADATA_BYTES = 8 << 20
_MAX_STRING_BYTES = 1 << 20


def _read_exact(stream: object, count: int) -> bytes:
    data = stream.read(count)  # type: ignore[attr-defined]
    if len(data) != count:
        raise ModelIncompatibleError("truncated GGUF metadata")
    return data


def _read_string(stream: object) -> str:
    length = struct.unpack("<Q", _read_exact(stream, 8))[0]
    if length > _MAX_STRING_BYTES:
        raise ModelIncompatibleError("GGUF metadata string is too large")
    return _read_exact(stream, length).decode("utf-8", errors="replace")


def _read_value(stream: object, value_type: int) -> object:
    if value_type == 8:
        return _read_string(stream)
    if value_type == 9:
        element_type, count = struct.unpack("<IQ", _read_exact(stream, 12))
        if count > 1_000_000:
            raise ModelIncompatibleError("GGUF metadata array is too large")
        # The planner never relies on array values.  Safely skip them instead.
        for _ in range(count):
            _read_value(stream, element_type)
        return None
    size = _VALUE_SIZES.get(value_type)
    if size is None:
        raise ModelIncompatibleError(f"unsupported GGUF metadata value type: {value_type}")
    raw = _read_exact(stream, size)
    formats = {
        0: "<B",
        1: "<b",
        2: "<H",
        3: "<h",
        4: "<I",
        5: "<i",
        6: "<f",
        7: "<?",
        10: "<Q",
        11: "<q",
        12: "<d",
    }
    return struct.unpack(formats[value_type], raw)[0]


def _read_useful_metadata(path: Path, metadata_count: int) -> dict[str, object]:
    """Read scalar GGUF metadata with strict bounds; malformed optional data is ignored.

    Header validation remains authoritative.  Metadata is an optimisation hint, never a
    reason to pretend an allocation is known.
    """
    values: dict[str, object] = {}
    try:
        with path.open("rb") as stream:
            stream.seek(24)
            for _ in range(metadata_count):
                if stream.tell() > _MAX_METADATA_BYTES:
                    break
                key = _read_string(stream)
                value_type = struct.unpack("<I", _read_exact(stream, 4))[0]
                value = _read_value(stream, value_type)
                if key in {
                    "general.architecture",
                    "general.quantization",
                    "tokenizer.ggml.model",
                    "tokenizer.chat_template",
                    "llama.block_count",
                    "llama.embedding_length",
                    "qwen2.block_count",
                    "qwen2.embedding_length",
                    "mistral.block_count",
                    "mistral.embedding_length",
                }:
                    values[key] = value
    except (OSError, UnicodeError, struct.error, ModelIncompatibleError):
        return {}
    return values


def _as_text(value: object | None) -> str | None:
    return value if isinstance(value, str) else None


def _as_int(value: object | None) -> int | None:
    return value if isinstance(value, int) and value >= 0 else None
