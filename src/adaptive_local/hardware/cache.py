from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from adaptive_local.hardware.benchmarks import BENCHMARK_IMPLEMENTATION_VERSION
from adaptive_local.hardware.schemas import SCHEMA_VERSION, HardwareProfile

CACHE_FORMAT_VERSION = 1


def cache_key(profile: HardwareProfile) -> str:
    drivers = tuple((item.name, item.version, item.device_id) for item in profile.drivers)
    runtimes = (profile.system.llama_cpp_version,)
    value = {
        "schema_version": SCHEMA_VERSION,
        "fingerprint": profile.fingerprint.digest,
        "drivers": drivers,
        "runtimes": runtimes,
        "kernel_version": profile.system.kernel_version,
        "gpu_drivers": tuple(
            (gpu.device_id, gpu.driver_name, gpu.driver_version) for gpu in profile.gpus
        ),
        "benchmark_implementation_versions": (BENCHMARK_IMPLEMENTATION_VERSION,),
    }
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def write_cache(path: Path, profile: HardwareProfile) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "cache_format_version": CACHE_FORMAT_VERSION,
        "cache_key": cache_key(profile),
        "profile": profile.model_dump(mode="json"),
    }
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    wrapper = {
        "sha256": hashlib.sha256(body.encode()).hexdigest(),
        "payload": payload,
    }
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w") as handle:
            json.dump(wrapper, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_cache(path: Path, expected_key: str | None = None) -> HardwareProfile | None:
    try:
        wrapper = json.loads(path.read_text())
        payload = wrapper["payload"]
        body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        if hashlib.sha256(body.encode()).hexdigest() != wrapper["sha256"]:
            return None
        if payload.get("cache_format_version") != CACHE_FORMAT_VERSION:
            return None
        if expected_key is not None and payload.get("cache_key") != expected_key:
            return None
        return HardwareProfile.model_validate(payload["profile"])
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None
