from __future__ import annotations

import hashlib
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from adaptive_local.models import LocalModel, ModelRegistry
from adaptive_local.models.gguf import inspect_gguf

GiB = 1024**3
RESERVE_BYTES = 512 * 1024**2


class HubError(RuntimeError):
    """A safe, user-facing Hub failure; never include credentials in it."""


class HubClient(Protocol):
    def list_models(self, **kwargs: Any) -> Any: ...

    def model_info(self, repo_id: str, **kwargs: Any) -> Any: ...

    def download(self, repo_id: str, filename: str, revision: str, local_dir: Path) -> Path: ...


@dataclass(frozen=True)
class HubFile:
    name: str
    size_bytes: int | None = None
    sha256: str | None = None

    @property
    def is_gguf(self) -> bool:
        return self.name.lower().endswith(".gguf")

    @property
    def is_safetensors(self) -> bool:
        return self.name.lower().endswith(".safetensors")


@dataclass(frozen=True)
class HubModel:
    repo_id: str
    revision: str | None
    files: tuple[HubFile, ...]
    tasks: tuple[str, ...] = ()
    architecture: str | None = None
    license: str | None = None
    gated: bool | None = None
    card: str | None = None
    languages: tuple[str, ...] = ()

    @property
    def gguf_files(self) -> tuple[HubFile, ...]:
        return tuple(item for item in self.files if item.is_gguf)


@dataclass(frozen=True)
class Compatibility:
    status: str
    reason: str
    required_ram_bytes: int | None
    required_disk_bytes: int | None
    uncertainty: tuple[str, ...] = ()


@dataclass(frozen=True)
class ModelPreferences:
    task: str = "general chat"
    language: str | None = None
    context_length: int = 2048
    quality_vs_speed: str = "balanced"
    memory_budget_bytes: int | None = None
    disk_budget_bytes: int | None = None

    def __post_init__(self) -> None:
        if self.task not in {"general chat", "coding", "mathematics", "reasoning", "summarization"}:
            raise ValueError("unsupported task preference")
        if self.quality_vs_speed not in {"quality", "balanced", "speed"}:
            raise ValueError("quality/speed must be quality, balanced, or speed")
        if not 128 <= self.context_length <= 131072:
            raise ValueError("context length must be between 128 and 131072")
        if self.memory_budget_bytes is not None and self.memory_budget_bytes <= 0:
            raise ValueError("memory budget must be positive")
        if self.disk_budget_bytes is not None and self.disk_budget_bytes <= 0:
            raise ValueError("disk budget must be positive")


@dataclass(frozen=True)
class Recommendation:
    category: str
    model: HubModel
    artifact: HubFile
    compatibility: Compatibility
    explanation: str


class HuggingFaceClient:
    """Small adapter around the official library, kept injectable for tests."""

    def __init__(self) -> None:
        try:
            from huggingface_hub import HfApi, hf_hub_download
        except ImportError as error:  # pragma: no cover - package dependency covers normal installs
            raise HubError("huggingface_hub is not installed") from error
        self._api = HfApi()
        self._download = hf_hub_download

    def list_models(self, **kwargs: Any) -> Any:
        return self._api.list_models(**kwargs)

    def model_info(self, repo_id: str, **kwargs: Any) -> Any:
        return self._api.model_info(repo_id, **kwargs)

    def download(self, repo_id: str, filename: str, revision: str, local_dir: Path) -> Path:
        return Path(
            self._download(
                repo_id=repo_id,
                filename=filename,
                revision=revision,
                local_dir=local_dir,
                local_dir_use_symlinks=False,
            )
        )


class ModelHubService:
    """Discovery and acquisition without remote-code execution or hidden pulls."""

    def __init__(
        self,
        client: HubClient | None = None,
        *,
        available_ram: Callable[[], int | None] | None = None,
        disk_free: Callable[[], int | None] | None = None,
    ) -> None:
        self.client = client or HuggingFaceClient()
        self._available_ram = available_ram
        self._disk_free = disk_free

    @staticmethod
    def _value(source: Any, name: str, default: Any = None) -> Any:
        return (
            source.get(name, default)
            if isinstance(source, dict)
            else getattr(source, name, default)
        )

    def search(self, query: str | None = None, *, limit: int = 20) -> tuple[HubModel, ...]:
        if not 1 <= limit <= 50:
            raise ValueError("search limit must be between 1 and 50")
        try:
            summaries = self.client.list_models(search=query, limit=limit, full=False)
            return tuple(
                self.metadata(str(self._value(row, "id", self._value(row, "modelId"))))
                for row in summaries
            )
        except HubError:
            raise
        except Exception as error:
            raise HubError(f"model search failed: {type(error).__name__}") from error

    def metadata(self, repo_id: str) -> HubModel:
        try:
            info = self.client.model_info(repo_id, files_metadata=True)
        except Exception as error:
            raise HubError(
                f"metadata lookup failed for {repo_id}: {type(error).__name__}"
            ) from error
        siblings = self._value(info, "siblings", ()) or ()
        files = []
        for item in siblings:
            lfs = self._value(item, "lfs", {}) or {}
            files.append(
                HubFile(
                    name=str(self._value(item, "rfilename", self._value(item, "name", ""))),
                    size_bytes=self._value(item, "size", self._value(lfs, "size")),
                    sha256=self._value(lfs, "sha256"),
                )
            )
        card_data = self._value(info, "cardData", {}) or {}
        tags = tuple(str(item).lower() for item in (self._value(info, "tags", ()) or ()))
        task_markers = (
            "text-generation",
            "text2text-generation",
            "summarization",
            "translation",
            "code",
            "coding",
            "math",
            "mathematics",
            "reasoning",
        )
        tasks = tuple(item for item in tags if any(marker in item for marker in task_markers))
        architecture = self._value(card_data, "model_type") or self._value(info, "pipeline_tag")
        return HubModel(
            repo_id=str(self._value(info, "id", repo_id)),
            revision=self._value(info, "sha"),
            files=tuple(files),
            tasks=tasks,
            architecture=architecture,
            license=self._value(card_data, "license"),
            gated=bool(self._value(info, "gated"))
            if self._value(info, "gated") is not None
            else None,
            card=self._value(info, "cardData") and str(self._value(info, "cardData")),
            languages=tuple(
                str(item).lower() for item in (self._value(card_data, "language", ()) or ())
            ),
        )

    def compatibility(
        self, model: HubModel, artifact: HubFile, preferences: ModelPreferences
    ) -> Compatibility:
        if not artifact.is_gguf:
            return Compatibility(
                "incompatible",
                "llama.cpp execution requires a GGUF artifact",
                None,
                artifact.size_bytes,
            )
        if artifact.size_bytes is None or self._available_ram is None or self._disk_free is None:
            return Compatibility(
                "uncertain",
                "artifact size or live resources are unknown",
                None,
                None,
                ("unverified compatibility",),
            )
        if model.architecture and model.architecture not in {
            "text-generation",
            "text2text-generation",
            "unknown",
        }:
            return Compatibility(
                "incompatible", "unsupported architecture for llama.cpp", None, None
            )
        kv = max(64 * 1024**2, preferences.context_length * 32 * 1024)
        required_ram = artifact.size_bytes + kv + RESERVE_BYTES
        required_disk = artifact.size_bytes + RESERVE_BYTES
        available = self._available_ram()
        disk = self._disk_free()
        ram_limit = min(
            value for value in (available, preferences.memory_budget_bytes) if value is not None
        )
        disk_limit = min(
            value for value in (disk, preferences.disk_budget_bytes) if value is not None
        )
        if ram_limit is not None and required_ram > ram_limit:
            return Compatibility(
                "incompatible", "insufficient available RAM", required_ram, required_disk
            )
        if disk_limit is not None and required_disk > disk_limit:
            return Compatibility(
                "incompatible", "insufficient available disk space", required_ram, required_disk
            )
        uncertainty = ("KV-cache estimate is conservative, not measured",)
        return Compatibility(
            "compatible",
            "GGUF artifact fits current checked CPU/RAM and disk budgets",
            required_ram,
            required_disk,
            uncertainty,
        )

    def recommend(
        self, models: tuple[HubModel, ...], preferences: ModelPreferences
    ) -> tuple[Recommendation, ...]:
        candidates = []
        for model in models:
            for artifact in model.gguf_files:
                compatibility = self.compatibility(model, artifact, preferences)
                if compatibility.status == "compatible":
                    task_tags = {
                        "general chat": "text-generation",
                        "coding": "code",
                        "mathematics": "math",
                        "reasoning": "reasoning",
                        "summarization": "summarization",
                    }
                    task_match = task_tags[preferences.task] in model.tasks
                    language_match = (
                        not preferences.language or preferences.language.lower() in model.languages
                    )
                    candidates.append(
                        (
                            not task_match,
                            not language_match,
                            artifact.size_bytes or 0,
                            model,
                            artifact,
                            compatibility,
                        )
                    )
        candidates.sort(key=lambda row: (row[0], row[1], row[2], row[3].repo_id))
        if not candidates:
            return ()
        speed_order = sorted(candidates, key=lambda row: row[2])
        quality_order = sorted(candidates, key=lambda row: (row[0], row[1], row[3].repo_id))
        primary = quality_order[0] if preferences.quality_vs_speed == "quality" else speed_order[0]
        ordered = {
            "recommended": primary,
            "balanced": candidates[len(candidates) // 2],
            "fast": speed_order[0],
            "lightweight": speed_order[0],
        }
        used: set[tuple[str, str]] = set()
        result = []
        for category, row in ordered.items():
            _, _, _, model, artifact, compatibility = row
            key = (model.repo_id, artifact.name)
            if key in used:
                continue
            used.add(key)
            result.append(
                Recommendation(
                    category,
                    model,
                    artifact,
                    compatibility,
                    (
                        f"{category.replace('_', ' ')}: {compatibility.reason}; "
                        "heuristic recommendation; benchmark speed and quality are unknown"
                    ),
                )
            )
        return tuple(result)

    def pull(
        self,
        model: HubModel,
        artifact: HubFile,
        *,
        destination: Path,
        registry: ModelRegistry,
        model_id: str,
        approved: bool = False,
        accept_gated: bool = False,
    ) -> LocalModel:
        if not approved:
            raise HubError("download requires explicit confirmation")
        if model.gated and not accept_gated:
            raise HubError("gated model requires explicit access consent")
        if not model.revision or len(model.revision) < 8:
            raise HubError("model has no immutable resolved revision")
        if not re.fullmatch(r"[0-9a-f]{40,64}", model.revision):
            raise HubError("model revision is not an immutable commit hash")
        if not artifact.is_gguf:
            raise HubError("only GGUF artifacts can be acquired for llama.cpp")
        if artifact.size_bytes is None:
            raise HubError("artifact size is unknown; refusing download")
        destination = destination.resolve()
        if Path(artifact.name).is_absolute() or ".." in Path(artifact.name).parts:
            raise HubError("artifact filename is unsafe")
        repo_key = hashlib.sha256(f"{model.repo_id}@{model.revision}".encode()).hexdigest()[:16]
        destination = destination / repo_key
        destination.parent.mkdir(parents=True, exist_ok=True)
        actual_free = shutil.disk_usage(destination.parent).free
        injected_free = self._disk_free() if self._disk_free else actual_free
        free = min(actual_free, injected_free)
        required = (artifact.size_bytes or 0) + RESERVE_BYTES
        if artifact.size_bytes is not None and free < required:
            raise HubError("insufficient disk space before download")
        destination.mkdir(parents=True, exist_ok=True)
        local = (destination / artifact.name).resolve()
        if destination not in local.parents:
            raise HubError("artifact path escapes its destination")
        if not (
            local.is_file() and artifact.sha256 and self._digest_matches(local, artifact.sha256)
        ):
            try:
                # The official client owns the cache and resumes supported transfers.
                local = self.client.download(
                    model.repo_id, artifact.name, model.revision, destination
                )
            except Exception as error:
                raise HubError(
                    f"download interrupted or unavailable: {type(error).__name__}"
                ) from error
        if artifact.sha256:
            if not self._digest_matches(local, artifact.sha256):
                raise HubError("download checksum verification failed")
        if local.stat().st_size != artifact.size_bytes:
            raise HubError("downloaded file size differs from reviewed metadata")
        inspect_gguf(local)
        local_model = LocalModel(
            model_id=model_id,
            path=local,
            quantization=artifact.name.rsplit(".", 1)[0].split("-")[-1],
            license=model.license or "unknown",
            file_sha256=artifact.sha256,
            source_repo=model.repo_id,
            revision=model.revision,
            source_filename=artifact.name,
            file_size_bytes=local.stat().st_size,
        )
        registry.register(local_model)
        return local_model

    @staticmethod
    def _digest_matches(path: Path, expected: str) -> bool:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == expected

    def import_gguf(
        self, path: Path, registry: ModelRegistry, model_id: str | None = None
    ) -> LocalModel:
        inspect_gguf(path)
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        model = LocalModel(
            model_id or path.stem, path, file_sha256=digest, file_size_bytes=path.stat().st_size
        )
        registry.register(model)
        return model
