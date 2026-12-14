from pathlib import Path

from adaptive_local.models.registry import LocalModel
from adaptive_local.quantization import RegistryTransaction


def test_registry_transaction_restores_existing_state_after_failure(tmp_path: Path) -> None:
    registry_path = tmp_path / "registry.json"
    registry_path.write_text('{"models": []}\n')
    before = registry_path.read_bytes()
    try:
        with RegistryTransaction(registry_path) as transaction:
            transaction.register(LocalModel("new", tmp_path / "new.gguf"))
            raise RuntimeError("quality gate failed")
    except RuntimeError:
        pass
    assert registry_path.read_bytes() == before
