from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from adaptive_local.errors import ModelNotFoundError
from adaptive_local.hub.service import HubError, ModelHubService, ModelPreferences
from adaptive_local.models import ModelRegistry


def _gguf() -> bytes:
    return b"GGUF" + (3).to_bytes(4, "little") + b"\0" * 16


class FakeHub:
    def __init__(self, *, gated: bool = False, size: int = 24):
        self.content = _gguf()
        self.digest = hashlib.sha256(self.content).hexdigest()
        self.gated = gated
        self.size = size
        self.downloads: list[tuple[str, str, str]] = []

    def list_models(self, **_kwargs):
        return [{"id": "org/tiny"}, {"id": "org/safe"}]

    def model_info(self, repo_id, **_kwargs):
        files = [
            {"rfilename": "tiny-Q4_K_M.gguf", "size": self.size, "lfs": {"sha256": self.digest}}
        ]
        if repo_id == "org/safe":
            files = [{"rfilename": "model.safetensors", "size": self.size}]
        return {
            "id": repo_id,
            "sha": "a" * 40,
            "siblings": files,
            "tags": ["text-generation"],
            "gated": self.gated,
            "cardData": {"license": "apache-2.0"},
        }

    def download(self, repo_id, filename, revision, local_dir):
        self.downloads.append((repo_id, filename, revision))
        target = Path(local_dir) / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.content)
        return target


def _registry(tmp_path: Path) -> ModelRegistry:
    path = tmp_path / "registry.json"
    path.write_text(json.dumps({"models": []}))
    return ModelRegistry.load(path)


def test_hardware_aware_recommendations_and_safetensors_exclusion():
    hub = FakeHub()
    service = ModelHubService(hub, available_ram=lambda: 4 * 1024**3, disk_free=lambda: 4 * 1024**3)
    models = service.search("tiny", limit=2)
    recommendations = service.recommend(models, ModelPreferences())
    assert recommendations
    assert all(item.artifact.is_gguf for item in recommendations)
    assert all(item.compatibility.status == "compatible" for item in recommendations)
    assert "unknown" in recommendations[0].explanation


def test_unknown_and_insufficient_resources_are_explicit():
    hub = FakeHub(size=10 * 1024**3)
    service = ModelHubService(hub, available_ram=lambda: 1, disk_free=lambda: 1)
    model = service.metadata("org/tiny")
    compatibility = service.compatibility(model, model.files[0], ModelPreferences())
    assert compatibility.status == "incompatible"
    unknown = service.compatibility(model, model.files[0].__class__("x.gguf"), ModelPreferences())
    assert unknown.status == "uncertain"


def test_pull_preflight_revision_checksum_and_atomic_registry(tmp_path):
    hub = FakeHub()
    service = ModelHubService(hub, disk_free=lambda: 4 * 1024**3)
    model = service.metadata("org/tiny")
    registry = _registry(tmp_path)
    result = service.pull(
        model,
        model.files[0],
        destination=tmp_path / "models",
        registry=registry,
        model_id="tiny",
        approved=True,
    )
    assert result.revision == "a" * 40
    assert hub.downloads == [("org/tiny", "tiny-Q4_K_M.gguf", "a" * 40)]
    assert registry.resolve("tiny").path.is_file()


def test_cached_content_is_not_downloaded_twice(tmp_path):
    hub = FakeHub()
    service = ModelHubService(hub, disk_free=lambda: 4 * 1024**3)
    model = service.metadata("org/tiny")
    registry = _registry(tmp_path)
    kwargs = {
        "destination": tmp_path / "models",
        "registry": registry,
        "model_id": "tiny",
        "approved": True,
    }
    service.pull(model, model.files[0], **kwargs)
    service.pull(model, model.files[0], **kwargs)
    assert len(hub.downloads) == 1


def test_interrupted_download_does_not_register_and_can_be_retried(tmp_path):
    hub = FakeHub()
    original = hub.download
    calls = 0

    def interrupted(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("connection dropped")
        return original(*args, **kwargs)

    hub.download = interrupted
    service = ModelHubService(hub, disk_free=lambda: 4 * 1024**3)
    model = service.metadata("org/tiny")
    registry = _registry(tmp_path)
    with pytest.raises(HubError, match="interrupted"):
        service.pull(
            model,
            model.files[0],
            destination=tmp_path,
            registry=registry,
            model_id="tiny",
            approved=True,
        )
    with pytest.raises(ModelNotFoundError):
        registry.resolve("tiny")
    service.pull(
        model,
        model.files[0],
        destination=tmp_path,
        registry=registry,
        model_id="tiny",
        approved=True,
    )
    assert registry.resolve("tiny").path.is_file()


def test_pull_requires_consent_disk_and_gated_auth_boundary(tmp_path):
    hub = FakeHub(gated=True)
    service = ModelHubService(hub, disk_free=lambda: 1)
    model = service.metadata("org/tiny")
    registry = _registry(tmp_path)
    with pytest.raises(HubError, match="explicit confirmation"):
        service.pull(model, model.files[0], destination=tmp_path, registry=registry, model_id="x")
    with pytest.raises(HubError, match="gated"):
        service.pull(
            model,
            model.files[0],
            destination=tmp_path,
            registry=registry,
            model_id="x",
            approved=True,
        )
    with pytest.raises(HubError, match="disk"):
        service.pull(
            model,
            model.files[0],
            destination=tmp_path,
            registry=registry,
            model_id="x",
            approved=True,
            accept_gated=True,
        )
    assert not hub.downloads


def test_import_gguf_validates_and_registers(tmp_path):
    registry = _registry(tmp_path)
    model_path = tmp_path / "local.gguf"
    model_path.write_bytes(_gguf())
    item = ModelHubService(FakeHub()).import_gguf(model_path, registry)
    assert registry.resolve(item.model_id).file_sha256


def test_checksum_mismatch_does_not_register(tmp_path):
    hub = FakeHub()
    hub.digest = "0" * 64
    registry = _registry(tmp_path)
    model = ModelHubService(hub, disk_free=lambda: 4 * 1024**3).metadata("org/tiny")
    with pytest.raises(HubError, match="checksum"):
        ModelHubService(hub, disk_free=lambda: 4 * 1024**3).pull(
            model,
            model.files[0],
            destination=tmp_path,
            registry=registry,
            model_id="bad",
            approved=True,
        )
    with pytest.raises(ModelNotFoundError):
        registry.resolve("bad")


@pytest.mark.parametrize("revision", ["main", "abc123", "z" * 40])
def test_pull_rejects_nonimmutable_revisions(tmp_path, revision):
    hub = FakeHub()
    registry = _registry(tmp_path)
    model = ModelHubService(hub, disk_free=lambda: 4 * 1024**3).metadata("org/tiny")
    model = model.__class__(**{**model.__dict__, "revision": revision})
    with pytest.raises(HubError, match="immutable"):
        ModelHubService(hub, disk_free=lambda: 4 * 1024**3).pull(
            model,
            model.files[0],
            destination=tmp_path,
            registry=registry,
            model_id="x",
            approved=True,
        )


def test_pull_rejects_unknown_size_and_unsafe_filename(tmp_path):
    hub = FakeHub()
    registry = _registry(tmp_path)
    model = ModelHubService(hub, disk_free=lambda: 4 * 1024**3).metadata("org/tiny")
    unknown = model.files[0].__class__("x.gguf")
    with pytest.raises(HubError, match="size"):
        ModelHubService(hub, disk_free=lambda: 4 * 1024**3).pull(
            model, unknown, destination=tmp_path, registry=registry, model_id="x", approved=True
        )
    unsafe = model.files[0].__class__("../x.gguf", 24, hub.digest)
    with pytest.raises(HubError, match="unsafe"):
        ModelHubService(hub, disk_free=lambda: 4 * 1024**3).pull(
            model, unsafe, destination=tmp_path, registry=registry, model_id="x", approved=True
        )


def test_first_run_registry_and_duplicate_id_are_safe(tmp_path):
    registry = ModelRegistry.load(tmp_path / "new" / "registry.json")
    hub = FakeHub()
    service = ModelHubService(hub, disk_free=lambda: 4 * 1024**3)
    model = service.metadata("org/tiny")
    service.pull(
        model,
        model.files[0],
        destination=tmp_path,
        registry=registry,
        model_id="tiny",
        approved=True,
    )
    changed = model.__class__(**{**model.__dict__, "repo_id": "other/repo"})
    with pytest.raises(ValueError, match="already belongs"):
        service.pull(
            changed,
            changed.files[0],
            destination=tmp_path,
            registry=registry,
            model_id="tiny",
            approved=True,
        )
