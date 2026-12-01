from __future__ import annotations

import platform

from adaptive_local.runtimes.schemas import RuntimeArtifactManifest


def artifact_compatibility(manifest: RuntimeArtifactManifest) -> tuple[bool, tuple[str, ...]]:
    reasons = []
    current_platform = platform.system().lower()
    current_architecture = platform.machine().lower()
    if manifest.platform != current_platform:
        reasons.append(f"platform requires {manifest.platform}, host is {current_platform}")
    aliases = {"amd64": "x86_64", "x64": "x86_64"}
    expected = aliases.get(manifest.architecture.lower(), manifest.architecture.lower())
    actual = aliases.get(current_architecture, current_architecture)
    if expected != actual:
        reasons.append(f"architecture requires {expected}, host is {actual}")
    if manifest.compute_backend != "cpu":
        reasons.append("only the verified CPU artifact is supported in Phase 3")
    return not reasons, tuple(reasons or ["platform, architecture and CPU backend match"])
