from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path

from adaptive_local.runtimes.artifacts import (
    download_verified_artifact,
    safe_extract,
    sha256_file,
    verify_file,
    verify_trusted_provenance,
)
from adaptive_local.runtimes.cache import RuntimeCache
from adaptive_local.runtimes.compatibility import artifact_compatibility
from adaptive_local.runtimes.errors import (
    ArtifactCompatibilityError,
    ArtifactIntegrityError,
    InstallationError,
    RollbackFailedError,
)
from adaptive_local.runtimes.schemas import (
    InstallationPlan,
    InstalledRuntimeMetadata,
    RuntimeArtifactManifest,
)


def _atomic_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("x") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


class RuntimeInstaller:
    def __init__(self, cache: RuntimeCache):
        self.cache = cache

    def plan(self, artifact: RuntimeArtifactManifest) -> InstallationPlan:
        compatible, reasons = artifact_compatibility(artifact)
        if not compatible:
            raise ArtifactCompatibilityError(
                "artifact is incompatible", context={"reasons": reasons}
            )
        return InstallationPlan(
            artifact=artifact,
            cache_root=self.cache.root,
            compatibility_reasons=reasons,
        )

    def install_local_archive(
        self,
        plan: InstallationPlan,
        archive: Path,
        *,
        approved: bool,
    ) -> InstalledRuntimeMetadata:
        if not approved:
            raise InstallationError("installation requires explicit user approval")
        artifact = plan.artifact
        verify_file(archive, artifact.sha256, artifact.archive_size)
        descriptor = self.cache.lock()
        staging = self.cache.staging / f"{artifact.artifact_id}-{uuid.uuid4().hex}"
        destination = self.cache.installed / artifact.artifact_id
        try:
            if destination.exists():
                metadata = self.verify_installed(artifact.artifact_id)
                return metadata
            safe_extract(archive, staging, maximum_bytes=max(artifact.archive_size * 8, 64 << 20))
            executable = staging / artifact.executable_path
            verify_file(executable, artifact.executable_sha256)
            executable.chmod(executable.stat().st_mode | 0o100)
            completed = subprocess.run(
                [str(executable), "--version"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            output = (completed.stdout or completed.stderr).strip()
            if completed.returncode != 0 or artifact.upstream_commit[:7] not in output:
                raise InstallationError("runtime probe did not confirm the pinned build")
            os.replace(staging, destination)
            metadata = InstalledRuntimeMetadata(
                artifact=artifact,
                installed_at=datetime.now(UTC),
                installation_path=destination,
                executable_sha256=sha256_file(destination / artifact.executable_path),
                probe_output=output,
                verified=True,
            )
            self.cache.metadata.mkdir(parents=True, exist_ok=True)
            _atomic_json(
                self.cache.metadata / f"{artifact.artifact_id}.json",
                metadata.model_dump(mode="json"),
            )
            active = self.cache.metadata / "active.json"
            if active.exists():
                _atomic_json(
                    self.cache.metadata / "previous.json",
                    json.loads(active.read_text()),
                )
            _atomic_json(active, {"artifact_id": artifact.artifact_id})
            return metadata
        except Exception:
            if staging.exists():
                shutil.rmtree(staging)
            raise
        finally:
            self.cache.unlock(descriptor)

    def download(self, plan: InstallationPlan, *, approved: bool) -> Path:
        verify_trusted_provenance(plan.artifact)
        suffix = ".tar.gz" if plan.artifact.archive_format == "tar.gz" else ".zip"
        destination = self.cache.artifacts / f"{plan.artifact.artifact_id}{suffix}"
        self.cache.prepare()
        if destination.is_file():
            verify_file(destination, plan.artifact.sha256, plan.artifact.archive_size)
            return destination
        return download_verified_artifact(plan.artifact, destination, approved=approved)

    def verify_installed(self, artifact_id: str) -> InstalledRuntimeMetadata:
        path = self.cache.metadata / f"{artifact_id}.json"
        if not path.is_file():
            raise ArtifactIntegrityError("installed runtime metadata is missing")
        metadata = InstalledRuntimeMetadata.model_validate_json(path.read_text())
        executable = metadata.installation_path / metadata.artifact.executable_path
        verify_file(executable, metadata.executable_sha256)
        completed = subprocess.run(
            [str(executable), "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        output = (completed.stdout or completed.stderr).strip()
        if completed.returncode != 0 or metadata.artifact.upstream_commit[:7] not in output:
            raise ArtifactIntegrityError("installed runtime probe no longer matches metadata")
        return metadata

    def rollback(self) -> InstalledRuntimeMetadata:
        previous = self.cache.metadata / "previous.json"
        if not previous.is_file():
            raise RollbackFailedError("no previous verified runtime is available")
        artifact_id = json.loads(previous.read_text())["artifact_id"]
        metadata = self.verify_installed(artifact_id)
        _atomic_json(self.cache.metadata / "active.json", {"artifact_id": artifact_id})
        return metadata
