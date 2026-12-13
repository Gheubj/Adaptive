from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import tarfile
import zipfile
from importlib.resources import files
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from adaptive_local.runtimes.errors import ArtifactIntegrityError, InstallationError
from adaptive_local.runtimes.schemas import RuntimeArtifactManifest

_MAX_REDIRECTS = 3
_APPROVED_REDIRECT_HOSTS = frozenset(
    {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
)


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_file(path: Path, expected_sha256: str, expected_size: int | None = None) -> None:
    if not path.is_file():
        raise ArtifactIntegrityError(f"artifact file is missing: {path}")
    if expected_size is not None and path.stat().st_size != expected_size:
        raise ArtifactIntegrityError("artifact size does not match the pinned manifest")
    actual = sha256_file(path)
    if actual != expected_sha256:
        raise ArtifactIntegrityError(
            "artifact SHA-256 does not match the pinned manifest",
            context={"expected": expected_sha256, "actual": actual},
        )


def load_catalog(path: Path) -> tuple[RuntimeArtifactManifest, ...]:
    body = json.loads(path.read_text())
    return tuple(RuntimeArtifactManifest.model_validate(item) for item in body["artifacts"])


def verify_trusted_provenance(manifest: RuntimeArtifactManifest) -> None:
    """Require an exact match to the packaged, independently reviewed trust anchor."""
    if manifest.provenance_status != "authenticated":
        raise InstallationError("network runtime artifact provenance is not authenticated")
    trust_path = Path(str(files("adaptive_local.runtimes").joinpath("trust.json")))
    records = json.loads(trust_path.read_text()).get("artifacts", [])
    for record in records:
        expected_reference = (
            f"github://Gheubj/Adaptive/actions/runs/{record.get('attestation_run')}"
        )
        if (
            record.get("artifact_id") == manifest.artifact_id
            and record.get("archive_sha256") == manifest.sha256
            and record.get("executable_sha256") == manifest.executable_sha256
            and record.get("source_commit") == manifest.upstream_commit
            and record.get("repository") == "Gheubj/Adaptive"
            and record.get("workflow") == ".github/workflows/quick-setup-runtime.yml"
            and manifest.provenance_reference == expected_reference
        ):
            return
    raise InstallationError("runtime provenance is not present in the packaged trusted catalog")


def _target(root: Path, name: str) -> Path:
    candidate = (root / name).resolve()
    if candidate != root.resolve() and root.resolve() not in candidate.parents:
        raise InstallationError(f"archive member escapes installation directory: {name}")
    return candidate


def safe_extract(archive: Path, destination: Path, maximum_bytes: int) -> None:
    destination.mkdir(parents=True, exist_ok=False)
    if archive.name.endswith(".tar.gz"):
        with tarfile.open(archive, "r:gz") as bundle:
            members = bundle.getmembers()
            if sum(member.size for member in members) > maximum_bytes:
                raise InstallationError("expanded archive exceeds the safety limit")
            for member in members:
                _target(destination, member.name)
                if member.issym() or member.islnk():
                    link = Path(member.linkname)
                    if link.is_absolute() or ".." in link.parts:
                        raise InstallationError("archive contains an unsafe link")
            bundle.extractall(destination, filter="data")
    elif archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as bundle:
            if sum(item.file_size for item in bundle.infolist()) > maximum_bytes:
                raise InstallationError("expanded archive exceeds the safety limit")
            for item in bundle.infolist():
                _target(destination, item.filename)
                mode = item.external_attr >> 16
                if mode and stat.S_ISLNK(mode):
                    raise InstallationError("zip symbolic links are not allowed")
            bundle.extractall(destination)
    else:
        raise InstallationError("unsupported archive format")


def copy_verified_artifact(source: Path, target: Path, manifest: RuntimeArtifactManifest) -> Path:
    verify_file(source, manifest.sha256, manifest.archive_size)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".partial")
    with source.open("rb") as reader, temporary.open("xb") as writer:
        shutil.copyfileobj(reader, writer, length=1024 * 1024)
        writer.flush()
        os.fsync(writer.fileno())
    verify_file(temporary, manifest.sha256, manifest.archive_size)
    os.replace(temporary, target)
    return target


def download_verified_artifact(
    manifest: RuntimeArtifactManifest,
    target: Path,
    *,
    approved: bool,
    client: httpx.Client | None = None,
) -> Path:
    """Download a pinned artifact without redirects, then verify size and digest."""
    if not approved:
        raise InstallationError("artifact download requires explicit user approval")
    if manifest.download_url is None:
        raise InstallationError("this artifact has no verified network download URL")
    if manifest.provenance_status != "authenticated":
        raise InstallationError("network runtime artifact provenance is not authenticated")
    url = str(manifest.download_url)
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise InstallationError("runtime artifacts may only be downloaded over HTTPS")
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < manifest.archive_size * 2:
        raise InstallationError("insufficient free disk space for verified download")
    partial = target.with_suffix(target.suffix + ".partial")
    offset = partial.stat().st_size if partial.is_file() else 0
    if offset > manifest.archive_size:
        partial.unlink()
        offset = 0
    owns_client = client is None
    session = client or httpx.Client(
        timeout=httpx.Timeout(connect=10, read=120, write=30, pool=10),
        follow_redirects=False,
    )
    try:
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        for redirect_count in range(_MAX_REDIRECTS + 1):
            with session.stream("GET", url, headers=headers) as response:
                if 300 <= response.status_code < 400:
                    location = response.headers.get("location")
                    if not location or redirect_count == _MAX_REDIRECTS:
                        raise InstallationError("artifact download redirect was rejected")
                    redirected = urljoin(url, location)
                    parsed_redirect = urlparse(redirected)
                    if (
                        parsed_redirect.scheme != "https"
                        or parsed_redirect.hostname not in _APPROVED_REDIRECT_HOSTS
                    ):
                        raise InstallationError("artifact download redirect was rejected")
                    url = redirected
                    continue
                if offset:
                    content_range = response.headers.get("content-range", "")
                    if response.status_code != 206 or not content_range.startswith(
                        f"bytes {offset}-"
                    ):
                        raise InstallationError("partial download cannot be resumed safely")
                elif response.status_code != 200:
                    raise InstallationError("artifact server returned an unexpected status")
                response.raise_for_status()
                received = offset
                mode = "ab" if offset else "xb"
                with partial.open(mode) as stream:
                    for chunk in response.iter_bytes(1024 * 1024):
                        received += len(chunk)
                        if received > manifest.archive_size:
                            raise ArtifactIntegrityError("download exceeds pinned artifact size")
                        stream.write(chunk)
                    stream.flush()
                    os.fsync(stream.fileno())
                break
        else:
            raise InstallationError("artifact download redirect limit was exceeded")
        verify_file(partial, manifest.sha256, manifest.archive_size)
        os.replace(partial, target)
        return target
    except ArtifactIntegrityError:
        partial.unlink(missing_ok=True)
        raise
    except (httpx.HTTPError, OSError) as error:
        raise InstallationError(f"artifact download failed: {error}") from error
    finally:
        if owns_client:
            session.close()
