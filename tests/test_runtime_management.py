from __future__ import annotations

import hashlib
import io
import json
import tarfile
from pathlib import Path

import httpx
import pytest

from adaptive_local.models.gguf import inspect_gguf
from adaptive_local.runtimes.artifacts import (
    download_verified_artifact,
    load_catalog,
    safe_extract,
    verify_file,
    verify_trusted_provenance,
)
from adaptive_local.runtimes.cache import RuntimeCache
from adaptive_local.runtimes.compatibility import artifact_compatibility
from adaptive_local.runtimes.errors import (
    ArtifactIntegrityError,
    InstallationError,
    ModelIncompatibleError,
    RollbackFailedError,
    UnsupportedOperationError,
)
from adaptive_local.runtimes.installer import RuntimeInstaller
from adaptive_local.runtimes.lifecycle import Lifecycle
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter
from adaptive_local.runtimes.registry import discover_runtimes
from adaptive_local.runtimes.schemas import (
    LifecycleState,
    RuntimeArtifactManifest,
    RuntimeConfig,
    RuntimeConfigurationChange,
)


def _archive(tmp_path: Path, artifact_id: str = "test-a"):
    source = tmp_path / f"source-{artifact_id}"
    executable = source / "bin" / "llama-server"
    executable.parent.mkdir(parents=True)
    executable.write_text("#!/bin/sh\necho 'version: test (commit abcdef1)'\n")
    executable.chmod(0o755)
    archive = tmp_path / f"{artifact_id}.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        bundle.add(source / "bin", arcname="bin")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    executable_digest = hashlib.sha256(executable.read_bytes()).hexdigest()
    manifest = RuntimeArtifactManifest(
        artifact_id=artifact_id,
        runtime_name="llama.cpp",
        runtime_version="test",
        upstream_commit="abcdef1" + "0" * 33,
        source_url="https://example.invalid/pinned",
        artifact_origin="locally_built_from_pinned_source",
        platform="linux",
        architecture="x86_64",
        compute_backend="cpu",
        archive_format="tar.gz",
        archive_size=archive.stat().st_size,
        sha256=digest,
        checksum_source="test fixture",
        executable_path="bin/llama-server",
        executable_sha256=executable_digest,
        license="MIT",
        validation_status="verified",
        release_channel="pinned",
    )
    return archive, manifest


def test_catalog_and_compatibility() -> None:
    catalog = load_catalog(Path("src/adaptive_local/runtimes/catalog.json"))
    assert len(catalog) == 2
    local = next(item for item in catalog if item.provenance_status == "local_only")
    hosted = next(item for item in catalog if item.provenance_status == "authenticated")
    assert local.validation_status == "verified"
    assert hosted.validation_status == "verified"
    compatible, reasons = artifact_compatibility(local)
    assert compatible
    assert reasons


def test_trusted_runtime_provenance_binds_digest_identity_and_workflow() -> None:
    catalog = load_catalog(Path("src/adaptive_local/runtimes/catalog.json"))[0]
    trusted = catalog.model_copy(
        update={
            "artifact_id": (
                "llamacpp-a300a9c33462f23d9d61e951650d249486f2b0f6-linux-x86_64-cpu-ci-49118823064"
            ),
            "sha256": "5626fe2fd9a628863182ee314d45a99c4496120d51d3834309aa80849da82db3",
            "executable_sha256": "3cc23f39223dd86aba81d74b02a6caa385fb1e457f266afd3f6cb9f249496cca",
            "download_url": "https://example.invalid/runtime.tar.gz",
            "provenance_status": "authenticated",
            "provenance_reference": "github://Gheubj/Adaptive/actions/runs/49118823064",
        }
    )
    verify_trusted_provenance(trusted)
    with pytest.raises(InstallationError, match="trusted catalog"):
        verify_trusted_provenance(trusted.model_copy(update={"sha256": "0" * 64}))
    with pytest.raises(InstallationError, match="trusted catalog"):
        verify_trusted_provenance(
            trusted.model_copy(update={"provenance_reference": "github://attacker/actions/runs/1"})
        )


def test_lifecycle_rejects_invalid_transition() -> None:
    lifecycle = Lifecycle(LifecycleState.STOPPED)
    lifecycle.transition(LifecycleState.STARTING)
    lifecycle.transition(LifecycleState.READY)
    with pytest.raises(RuntimeError, match="invalid runtime lifecycle"):
        lifecycle.transition(LifecycleState.UNAVAILABLE)


def test_runtime_configuration_and_unsupported_update(tmp_path: Path) -> None:
    executable = tmp_path / "llama-server"
    executable.write_text("x")
    executable.chmod(0o755)
    model = tmp_path / "model.gguf"
    model.write_bytes(b"GGUF" + (3).to_bytes(4, "little") + b"\0" * 16)
    adapter = LlamaCppAdapter(executable)
    config = RuntimeConfig(
        model_id="model",
        model_path=model,
        cpu_threads=4,
        context_size=2048,
    )
    validated = adapter.validate_configuration(config)
    assert validated.valid
    assert validated.effective["cpu_threads"] == 4
    assert adapter.estimate_memory(config).confidence == "low"
    with pytest.raises(UnsupportedOperationError):
        adapter.update_resources(cpu_threads=2)


def test_llama_configuration_change_classification_is_capability_based(tmp_path: Path) -> None:
    executable = tmp_path / "llama-server"
    executable.write_text("x")
    executable.chmod(0o755)
    model = tmp_path / "model.gguf"
    model.write_bytes(b"GGUF")
    adapter = LlamaCppAdapter(executable)
    current = RuntimeConfig(
        model_id="model",
        model_path=model,
        cpu_threads=4,
        context_size=2048,
    )

    assert adapter.classify_configuration_change(current, current).change == (
        RuntimeConfigurationChange.LIVE_SUPPORTED
    )
    assert (
        adapter.classify_configuration_change(
            current, current.model_copy(update={"request_timeout": 30})
        ).change
        == RuntimeConfigurationChange.LIVE_SUPPORTED
    )

    threads = adapter.classify_configuration_change(
        current, current.model_copy(update={"cpu_threads": 2})
    )
    assert threads.change == RuntimeConfigurationChange.RESTART_REQUIRED
    assert not threads.requires_explicit_authorization

    context = adapter.classify_configuration_change(
        current, current.model_copy(update={"context_size": 4096})
    )
    assert context.change == RuntimeConfigurationChange.RESTART_REQUIRED
    assert context.requires_explicit_authorization


def test_llama_configuration_change_rejects_unsupported_candidate(tmp_path: Path) -> None:
    executable = tmp_path / "llama-server"
    executable.write_text("x")
    executable.chmod(0o755)
    model = tmp_path / "model.gguf"
    model.write_bytes(b"GGUF")
    adapter = LlamaCppAdapter(executable)
    current = RuntimeConfig(model_id="model", model_path=model, cpu_threads=4)

    result = adapter.classify_configuration_change(
        current, current.model_copy(update={"flash_attention": True})
    )

    assert result.change == RuntimeConfigurationChange.UNSUPPORTED
    assert result.changed_fields == ("flash_attention",)


def test_bounded_gguf_header_validation(tmp_path: Path) -> None:
    model = tmp_path / "model.gguf"
    model.write_bytes(
        b"GGUF" + (3).to_bytes(4, "little") + (2).to_bytes(8, "little") + (5).to_bytes(8, "little")
    )
    metadata = inspect_gguf(model)
    assert (metadata.version, metadata.tensor_count, metadata.metadata_count) == (3, 2, 5)
    model.write_bytes(b"NOPE" + b"\0" * 20)
    with pytest.raises(ModelIncompatibleError):
        inspect_gguf(model)


def test_safe_extract_rejects_traversal_and_unsafe_link(tmp_path: Path) -> None:
    traversal = tmp_path / "traversal.tar.gz"
    with tarfile.open(traversal, "w:gz") as bundle:
        info = tarfile.TarInfo("../escape")
        info.size = 1
        bundle.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(InstallationError, match="escapes"):
        safe_extract(traversal, tmp_path / "out-a", 1024)
    unsafe_link = tmp_path / "link.tar.gz"
    with tarfile.open(unsafe_link, "w:gz") as bundle:
        info = tarfile.TarInfo("bin/link")
        info.type = tarfile.SYMTYPE
        info.linkname = "../../outside"
        bundle.addfile(info)
    with pytest.raises(InstallationError, match="unsafe link"):
        safe_extract(unsafe_link, tmp_path / "out-b", 1024)


def test_install_verify_reuse_corruption_and_rollback(tmp_path: Path) -> None:
    archive_a, artifact_a = _archive(tmp_path, "test-a")
    archive_b, artifact_b = _archive(tmp_path, "test-b")
    cache = RuntimeCache(tmp_path / "cache")
    installer = RuntimeInstaller(cache)
    plan_a = installer.plan(artifact_a)
    with pytest.raises(InstallationError, match="approval"):
        installer.install_local_archive(plan_a, archive_a, approved=False)
    installed_a = installer.install_local_archive(plan_a, archive_a, approved=True)
    assert installed_a.verified
    assert installer.install_local_archive(plan_a, archive_a, approved=True) == installed_a
    installed_b = installer.install_local_archive(
        installer.plan(artifact_b), archive_b, approved=True
    )
    assert installed_b.artifact.artifact_id == "test-b"
    active = json.loads((cache.metadata / "active.json").read_text())
    assert active["artifact_id"] == "test-b"
    rolled_back = installer.rollback()
    assert rolled_back.artifact.artifact_id == "test-a"
    executable = installed_b.installation_path / artifact_b.executable_path
    executable.write_text("corrupt")
    with pytest.raises(ArtifactIntegrityError):
        installer.verify_installed("test-b")
    assert installer.verify_installed("test-a").verified


def test_integrity_lock_discovery_and_missing_rollback(tmp_path: Path) -> None:
    archive, artifact = _archive(tmp_path)
    changed = tmp_path / "changed.tar.gz"
    changed.write_bytes(archive.read_bytes() + b"changed")
    with pytest.raises(ArtifactIntegrityError):
        verify_file(changed, artifact.sha256, artifact.archive_size)
    cache = RuntimeCache(tmp_path / "cache")
    descriptor = cache.lock()
    with pytest.raises(FileExistsError):
        cache.lock()
    cache.unlock(descriptor)
    explicit = tmp_path / "llama-server"
    explicit.write_text("runtime")
    assert discover_runtimes(cache, explicit)[0].source == "explicit"
    with pytest.raises(RollbackFailedError):
        RuntimeInstaller(cache).rollback()


def test_secure_download_requires_approval_and_rejects_partial(tmp_path: Path) -> None:
    _archive_path, artifact = _archive(tmp_path)
    artifact = artifact.model_copy(
        update={
            "download_url": "https://downloads.example.invalid/runtime.tar.gz",
            "provenance_status": "authenticated",
            "provenance_reference": "test-signature",
        }
    )
    target = tmp_path / "download" / "runtime.tar.gz"
    with pytest.raises(InstallationError, match="approval"):
        download_verified_artifact(artifact, target, approved=False)

    transport = httpx.MockTransport(lambda _request: httpx.Response(200, content=b"partial"))
    with httpx.Client(transport=transport, follow_redirects=False) as client:
        with pytest.raises(ArtifactIntegrityError):
            download_verified_artifact(artifact, target, approved=True, client=client)
    assert not target.exists()
    assert not target.with_suffix(".gz.partial").exists()


def test_secure_download_rejects_redirect(tmp_path: Path) -> None:
    _archive_path, artifact = _archive(tmp_path)
    artifact = artifact.model_copy(
        update={
            "download_url": "https://downloads.example.invalid/runtime.tar.gz",
            "provenance_status": "authenticated",
            "provenance_reference": "test-signature",
        }
    )
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(302, headers={"location": "https://other.invalid/x"})
    )
    with httpx.Client(transport=transport, follow_redirects=False) as client:
        with pytest.raises(InstallationError, match="redirect"):
            download_verified_artifact(
                artifact, tmp_path / "downloads" / "runtime.tar.gz", approved=True, client=client
            )


def test_secure_download_allows_only_approved_release_redirect(tmp_path: Path) -> None:
    archive, artifact = _archive(tmp_path)
    artifact = artifact.model_copy(
        update={
            "download_url": "https://github.com/Gheubj/Adaptive/releases/download/x/runtime.tar.gz",
            "provenance_status": "authenticated",
            "provenance_reference": "test-signature",
        }
    )
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(
                302,
                headers={"location": "https://release-assets.githubusercontent.com/x"},
            )
        return httpx.Response(200, content=archive.read_bytes())

    transport = httpx.MockTransport(handler)
    target = tmp_path / "downloads" / "runtime.tar.gz"
    with httpx.Client(transport=transport, follow_redirects=False) as client:
        assert download_verified_artifact(artifact, target, approved=True, client=client) == target
    assert calls == [
        "https://github.com/Gheubj/Adaptive/releases/download/x/runtime.tar.gz",
        "https://release-assets.githubusercontent.com/x",
    ]


def test_network_runtime_requires_authenticated_provenance(tmp_path: Path) -> None:
    _archive_path, artifact = _archive(tmp_path)
    with pytest.raises(ValueError, match="authenticated provenance"):
        RuntimeArtifactManifest.model_validate(
            {
                **artifact.model_dump(mode="json"),
                "download_url": "https://downloads.example.invalid/runtime.tar.gz",
            }
        )


def test_secure_download_resumes_only_with_matching_range(tmp_path: Path) -> None:
    archive, artifact = _archive(tmp_path)
    target = tmp_path / "downloads" / "runtime.tar.gz"
    target.parent.mkdir()
    original = archive.read_bytes()
    offset = len(original) // 2
    partial = target.with_suffix(target.suffix + ".partial")
    partial.write_bytes(original[:offset])
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["range"] = request.headers.get("range")
        return httpx.Response(
            206,
            headers={"content-range": f"bytes {offset}-{len(original) - 1}/{len(original)}"},
            content=original[offset:],
        )

    transport = httpx.MockTransport(handler)
    artifact = artifact.model_copy(
        update={
            "download_url": "https://downloads.example.invalid/x",
            "provenance_status": "authenticated",
            "provenance_reference": "test-signature",
        }
    )
    with httpx.Client(transport=transport, follow_redirects=False) as client:
        assert download_verified_artifact(artifact, target, approved=True, client=client) == target
    assert seen["range"] == f"bytes={offset}-"
    assert target.read_bytes() == original
