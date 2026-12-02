import json

from adaptive_local.cli.main import main


def write_config(tmp_path, runtime, registry):
    path = tmp_path / "adaptive.toml"
    path.write_text(
        "[adaptive]\n"
        f"runtime_path={json.dumps(str(runtime))}\n"
        f"registry_path={json.dumps(str(registry))}\n"
    )
    return path


def test_cli_hardware_models_and_doctor(tmp_path, capsys):
    runtime = tmp_path / "llama-server"
    runtime.write_text("x")
    runtime.chmod(0o755)
    model = tmp_path / "model.gguf"
    model.write_text("x")
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"models": [{"model_id": "m", "path": str(model)}]}))
    config = write_config(tmp_path, runtime, registry)
    assert main(["--config", str(config), "doctor"]) == 0
    assert "PASS runtime" in capsys.readouterr().out
    assert main(["--config", str(config), "hardware", "inspect", "--json"]) == 0
    assert '"schema_version": "1.0"' in capsys.readouterr().out
    assert (
        main(
            [
                "--config",
                str(config),
                "hardware",
                "benchmark",
                "--json",
                "--refresh",
                "--repetitions",
                "1",
            ]
        )
        == 0
    )
    assert '"benchmark_results"' in capsys.readouterr().out
    assert main(["--config", str(config), "models", "list"]) == 0
    assert '"model_id": "m"' in capsys.readouterr().out


def test_cli_monitor_once_json(capsys):
    assert main(["monitor", "--once", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["resource_management"]["status"] == "monitoring_only"
    assert payload["resource_management"]["capabilities"]
    assert "memory_psi" in payload
