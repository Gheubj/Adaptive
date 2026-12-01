from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from adaptive_local.optimization.autotune.schemas import ProfileKey, TunedProfile


def profile_key_digest(key: ProfileKey) -> str:
    body = json.dumps(key.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


class ProfileCache:
    def __init__(self, root: Path):
        self.root = root

    def save(self, profile: TunedProfile) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / f"{profile_key_digest(profile.key)}.json"
        payload = profile.model_dump(mode="json")
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        wrapper = {"sha256": hashlib.sha256(canonical.encode()).hexdigest(), "profile": payload}
        temporary = path.with_suffix(".json.tmp")
        with temporary.open("x") as stream:
            json.dump(wrapper, stream, indent=2, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        return path

    def load(self, key: ProfileKey, *, available_ram_bytes: int) -> TunedProfile | None:
        path = self.root / f"{profile_key_digest(key)}.json"
        if not path.is_file():
            return None
        try:
            wrapper = json.loads(path.read_text())
            canonical = json.dumps(wrapper["profile"], sort_keys=True, separators=(",", ":"))
            if hashlib.sha256(canonical.encode()).hexdigest() != wrapper["sha256"]:
                return None
            profile = TunedProfile.model_validate(wrapper["profile"])
        except (KeyError, ValueError, json.JSONDecodeError):
            return None
        if profile.key != key or not profile.validation.accepted:
            return None
        if available_ram_bytes < profile.applicability_minimum_available_ram_bytes:
            return None
        return profile

    def compatible_profiles(
        self,
        *,
        hardware_fingerprint: str,
        model_sha256: str,
        runtime_sha256: str,
        required_context: int,
        available_ram_bytes: int,
    ) -> tuple[TunedProfile, ...]:
        profiles = []
        for path in sorted(self.root.glob("*.json")) if self.root.exists() else ():
            try:
                wrapper = json.loads(path.read_text())
                canonical = json.dumps(wrapper["profile"], sort_keys=True, separators=(",", ":"))
                if hashlib.sha256(canonical.encode()).hexdigest() != wrapper["sha256"]:
                    continue
                profile = TunedProfile.model_validate(wrapper["profile"])
            except (KeyError, ValueError, json.JSONDecodeError):
                continue
            key = profile.key
            if (
                profile.validation.accepted
                and key.hardware_fingerprint == hardware_fingerprint
                and key.model_sha256 == model_sha256
                and key.runtime_sha256 == runtime_sha256
                and key.required_context == required_context
                and available_ram_bytes >= profile.applicability_minimum_available_ram_bytes
            ):
                profiles.append(profile)
        return tuple(sorted(profiles, key=lambda item: item.created_at, reverse=True))
