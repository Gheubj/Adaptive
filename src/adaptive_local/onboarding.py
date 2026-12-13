"""Safe, local-only helpers for the Quick Setup milestone.

The module deliberately orchestrates existing collectors and registries.  It does not
install a second runtime, create a second model registry, or start a daemon.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import socket
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from adaptive_local.api import load_or_create_token
from adaptive_local.resources.schemas import ResourcePolicy
from adaptive_local.resources.session import ManagedRuntimeSession, RequestState, SessionRequest
from adaptive_local.runtimes.schemas import RuntimeConfig

TERMINAL_STATES = {
    RequestState.COMPLETED,
    RequestState.FAILED,
    RequestState.CANCELLED,
    RequestState.REJECTED,
    RequestState.TIMED_OUT,
}

RESERVE_BYTES = 512 * 1024**2


def adaptive_home(home: Path | None = None) -> Path:
    """Return the stable owner-owned storage root for a local installation."""
    return (home or Path.home()) / ".adaptive"


def user_paths(home: Path | None = None) -> dict[str, Path]:
    root = adaptive_home(home)
    return {
        "root": root,
        "config": root / "adaptive.toml",
        "registry": root / "data" / "local_model_registry.json",
        "models": root / "data" / "models",
        "runtime_cache": root / "cache" / "runtimes" / "llamacpp",
        "token": root / "api.token",
    }


@dataclass(frozen=True)
class Preflight:
    supported: bool
    architecture: str
    operating_system: str
    total_ram_bytes: int
    available_ram_bytes: int
    free_disk_bytes: int
    port_available: bool
    runtime_present: bool
    warnings: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        return {
            "supported": self.supported,
            "platform": {"os": self.operating_system, "architecture": self.architecture},
            "memory": {
                "total_bytes": self.total_ram_bytes,
                "available_bytes": self.available_ram_bytes,
                "reserve_bytes": RESERVE_BYTES,
            },
            "disk": {"free_bytes": self.free_disk_bytes},
            "port_8080_available": self.port_available,
            "runtime_present": self.runtime_present,
            "warnings": self.warnings,
        }


def preflight(root: Path, *, runtime: Path, port: int = 8080) -> Preflight:
    """Collect conservative setup facts and fail closed on unsupported targets."""
    import psutil

    memory = psutil.virtual_memory()
    supported_platform = platform.system() == "Linux" and platform.machine() == "x86_64"
    warnings: list[str] = []
    if not supported_platform:
        warnings.append("Quick Setup currently supports Linux x86_64 CPU only")
    if memory.available <= RESERVE_BYTES:
        warnings.append("available RAM is at or below the 512 MiB safety reserve")
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
            port_available = True
    except OSError:
        port_available = False
        warnings.append(f"127.0.0.1:{port} is already occupied")
    return Preflight(
        supported=supported_platform,
        architecture=platform.machine(),
        operating_system=platform.system(),
        total_ram_bytes=memory.total,
        available_ram_bytes=memory.available,
        free_disk_bytes=shutil.disk_usage(root).free,
        port_available=port_available,
        runtime_present=runtime.is_file() and os.access(runtime, os.X_OK),
        warnings=tuple(warnings),
    )


def write_config(path: Path, *, registry: Path, runtime: Path, context_length: int = 2048) -> None:
    """Atomically update generated keys while preserving owner configuration."""
    path.parent.mkdir(parents=True, exist_ok=True)
    content = path.read_text() if path.exists() else "[adaptive]\n"
    if "[adaptive]" not in content:
        content = "[adaptive]\n" + content
    section_start = content.index("[adaptive]")
    next_section = re.search(r"^\[.+\]\s*$", content[section_start + 10 :], re.MULTILINE)
    section_end = section_start + 10 + next_section.start() if next_section else len(content)
    section = content[section_start:section_end]
    updates = {
        "registry_path": json.dumps(str(registry)),
        "context_length": str(context_length),
    }
    if not re.search(r"^runtime_path\s*=", section, re.MULTILINE):
        updates["runtime_path"] = json.dumps(str(runtime))
    if not re.search(r"^registry_path\s*=", section, re.MULTILINE):
        updates["registry_path"] = json.dumps(str(registry))
    for key, value in updates.items():
        pattern = rf"^{re.escape(key)}\s*=.*$"
        replacement = f"{key} = {value}"
        if re.search(pattern, section, re.MULTILINE):
            section = re.sub(pattern, replacement, section, count=1, flags=re.MULTILINE)
        else:
            section = section.rstrip() + f"\n{replacement}\n"
    content = content[:section_start] + section + content[section_end:]
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as stream:
        temporary = Path(stream.name)
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    path.chmod(0o600)


def ensure_token(path: Path) -> str:
    """Create/read the owner-only API token without returning it in diagnostics."""
    return load_or_create_token(path)


class SetupTransaction:
    """Stage setup state and publish it only after verification succeeds."""

    def __init__(self, paths: dict[str, Path]):
        self.paths = paths
        self.directory = paths["root"] / f".setup-staging-{uuid.uuid4().hex}"
        self.directory.mkdir(parents=True, exist_ok=False)
        self.config = self.directory / "adaptive.toml"
        self.registry = self.directory / "local_model_registry.json"
        self.token = self.directory / "api.token"
        self._snapshots: dict[Path, bytes | None] = {}
        for key in ("config", "registry", "token"):
            target = paths[key]
            self._snapshots[target] = target.read_bytes() if target.is_file() else None
        cache_metadata = paths["runtime_cache"] / "metadata"
        for name in ("active.json", "previous.json"):
            target = cache_metadata / name
            self._snapshots[target] = target.read_bytes() if target.is_file() else None
        for source, target in ((paths["config"], self.config), (paths["registry"], self.registry)):
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_file():
                shutil.copy2(source, target)
        if not self.registry.is_file():
            self.registry.write_text('{"models": []}\n')
        if paths["token"].is_file():
            shutil.copy2(paths["token"], self.token)

    def rollback(self) -> None:
        for target, content in self._snapshots.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            if content is None:
                target.unlink(missing_ok=True)
            else:
                temporary = target.with_suffix(target.suffix + ".rollback")
                temporary.write_bytes(content)
                os.replace(temporary, target)
        shutil.rmtree(self.directory, ignore_errors=True)

    def commit(self) -> None:
        targets = ((self.config, self.paths["config"]), (self.registry, self.paths["registry"]))
        if self.token.is_file():
            targets += ((self.token, self.paths["token"]),)
        for source, target in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, target)
            if target.name == "api.token":
                target.chmod(0o600)
        shutil.rmtree(self.directory, ignore_errors=True)


def verify_local_installation(
    *,
    registry_path: Path,
    runtime: Path,
    token_path: Path,
    context_length: int = 2048,
    model_id: str | None = None,
    threads: int = 6,
    resource_policy: ResourcePolicy | None = None,
) -> dict[str, object]:
    """Run one real CPU inference and an authenticated, loopback API smoke test."""
    import httpx
    import psutil

    from adaptive_local.api import BoundedHTTPServer, LocalApiService, make_handler
    from adaptive_local.models import ModelRegistry
    from adaptive_local.runtimes.base import GenerationRequest
    from adaptive_local.runtimes.llamacpp import LlamaCppAdapter

    registry = ModelRegistry.load(registry_path)
    if model_id is not None:
        model = registry.resolve(model_id)
        if not model.path.is_file():
            raise ValueError(f"selected model is unavailable: {model_id}")
    else:
        models = tuple(item for item in registry.models() if item.path.is_file())
        if len(models) != 1:
            raise ValueError("setup verification requires a selected model ID")
        model = models[0]
    available = psutil.virtual_memory().available
    if model.path.stat().st_size + RESERVE_BYTES > available:
        raise RuntimeError("setup verification would cross the 512 MiB memory reserve")

    def factory(item):
        return LlamaCppAdapter(
            runtime, threads=threads, context_length=context_length, load_timeout_seconds=60.0
        )

    adapter = factory(model)
    policy = resource_policy or ResourcePolicy(enabled=True, safety_reserve_bytes=RESERVE_BYTES)
    if policy.safety_reserve_bytes < RESERVE_BYTES:
        raise RuntimeError("setup verification requires the 512 MiB safety reserve")
    runtime_config = RuntimeConfig(
        model_id=model.model_id,
        model_path=model.path,
        cpu_threads=threads,
        context_size=context_length,
        startup_timeout=60.0,
        request_timeout=60.0,
    )
    try:
        estimate = adapter.estimate_memory(runtime_config)
        if estimate.maximum_bytes is None:
            raise RuntimeError("runtime memory estimate is unknown; setup verification is deferred")
        session = ManagedRuntimeSession(
            adapter,
            model,
            policy,
            available_bytes=available,
            runtime_config=runtime_config,
            recover_after_request_failure=True,
        )
        session.start(lazy=True)
        request = SessionRequest(
            "setup-first-inference",
            GenerationRequest(
                prompt="Reply with exactly: adaptive-ready",
                max_tokens=8,
                temperature=0.0,
                seed=3407,
                timeout_seconds=60.0,
            ),
            estimate.maximum_bytes,
        )
        submitted = session.submit(request)
        if submitted not in {RequestState.ADMITTED, RequestState.DEFERRED}:
            raise RuntimeError(request.error or f"setup admission failed: {submitted.value}")
        deadline = time.monotonic() + 90.0
        while time.monotonic() < deadline:
            current = session.status(request.request_id)
            if current and current.state in TERMINAL_STATES:
                break
            time.sleep(0.01)
        current = session.status(request.request_id)
        if current is None or current.state != RequestState.COMPLETED or not current.result:
            raise RuntimeError(current.error if current else "managed first inference timed out")
        result = current.result
        if (
            not result.text.strip()
            or result.generated_tokens is not None
            and result.generated_tokens < 1
        ):
            raise RuntimeError("managed first inference returned no generated output")
    finally:
        if "session" in locals():
            session.shutdown()
        else:
            adapter.shutdown()

    token = ensure_token(token_path)
    service = LocalApiService(
        registry, factory, token=token, available_bytes=available, context_length=context_length
    )
    server = BoundedHTTPServer(("127.0.0.1", 8080), make_handler(service))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with httpx.Client(
            base_url="http://127.0.0.1:8080/v1", trust_env=False, timeout=90.0
        ) as client:
            models_response = client.get("/models", headers={"Authorization": f"Bearer {token}"})
            models_response.raise_for_status()
            completion = client.post(
                "/chat/completions",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "model": model.model_id,
                    "messages": [{"role": "user", "content": "Reply with exactly: api-ready"}],
                    "max_tokens": 8,
                    "temperature": 0.0,
                },
            )
            completion.raise_for_status()
    finally:
        server.shutdown()
        server.server_close()
        service.close()
        thread.join(timeout=5)
    return {
        "model_id": model.model_id,
        "first_inference": bool(result.text.strip()),
        "first_inference_text": result.text.strip()[:120],
        "api_authenticated": models_response.status_code == 200,
        "api_generation": completion.status_code == 200,
        "loopback": "127.0.0.1",
        "reserve_bytes": RESERVE_BYTES,
    }


def integration_report(
    client: str, *, root: Path, endpoint: str = "http://127.0.0.1:8080/v1"
) -> dict[str, object]:
    if client not in {"continue", "open-webui"}:
        raise ValueError("unsupported integration")
    root = root if root.name == ".adaptive" else adaptive_home(root)
    payload: dict[str, object] = {
        "client": client,
        "endpoint": endpoint,
        "token_file": str(root / "api.token"),
        "proxy_exclusions": ["127.0.0.1", "localhost"],
        "capabilities": {"text_chat": True, "streaming": True, "tools": False},
        "instructions": (
            "Use the endpoint and bearer token from the protected token file. "
            "Disable Agent Mode, autocomplete, web search, RAG and tools; preserve other clients."
        ),
    }
    if client == "open-webui":
        payload["instructions"] = (
            "Add a private OpenAI-compatible connection, disable tools/function calling and "
            "agent features, and keep existing accounts, conversations and databases unchanged."
        )
    return payload


def render_preflight(preflight_result: Preflight) -> str:
    memory = preflight_result
    lines = [
        "Adaptive Quick Setup preflight",
        f"OS/architecture: {memory.operating_system} {memory.architecture}",
        f"RAM: {memory.available_ram_bytes / 2**30:.2f} GiB available / "
        f"{memory.total_ram_bytes / 2**30:.2f} GiB total",
        f"Disk: {memory.free_disk_bytes / 2**30:.2f} GiB free",
        f"Runtime: {'present' if memory.runtime_present else 'not installed'}",
        f"API port: {'available' if memory.port_available else 'occupied'}",
        f"Support: {'verified target' if memory.supported else 'unsupported target'}",
    ]
    if memory.warnings:
        lines.extend(["Warnings:", *[f"- {warning}" for warning in memory.warnings]])
    return "\n".join(lines)
