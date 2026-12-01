import hashlib
import json

import pytest

from adaptive_local.errors import ModelNotFoundError
from adaptive_local.models import ModelRegistry


def registry(tmp_path):
    model = tmp_path / "tiny.gguf"
    model.write_bytes(b"gguf-test")
    digest = hashlib.sha256(model.read_bytes()).hexdigest()
    path = tmp_path / "registry.json"
    path.write_text(
        json.dumps(
            {
                "models": [
                    {
                        "model_id": "tiny",
                        "path": str(model),
                        "quantization": "Q4",
                        "file_sha256": digest,
                    }
                ]
            }
        )
    )
    return ModelRegistry.load(path), model


def test_registry_resolves_ids_paths_and_hashes(tmp_path):
    loaded, model = registry(tmp_path)
    assert loaded.resolve("tiny").path == model
    assert loaded.resolve(str(model)).model_id == "tiny"
    status = loaded.inspect(verify_hash=True)[0]
    assert status.available and status.hash_valid


def test_registry_rejects_unknown_identifier(tmp_path):
    loaded, _ = registry(tmp_path)
    with pytest.raises(ModelNotFoundError):
        loaded.resolve("missing")
