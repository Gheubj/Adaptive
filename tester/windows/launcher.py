"""Local-only Windows entry point for the reviewed portable GPU tester."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _configure_console() -> None:
    """Keep Russian diagnostics printable on legacy Windows code pages."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except AttributeError:
            pass


def _archive(payload: dict[str, object]) -> None:
    results = ROOT / "Adaptive-Results"
    results.mkdir(exist_ok=True)
    (results / "diagnostic.json").write_text(json.dumps(payload, indent=2) + "\n")
    with zipfile.ZipFile(ROOT / "Adaptive-Results.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(results / "diagnostic.json", "diagnostic.json")


def _nvidia() -> tuple[str, int] | None:
    try:
        output = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,driver_version,memory.free", "--format=csv,noheader"],
            text=True,
            timeout=15,
        ).splitlines()[0]
    except (FileNotFoundError, subprocess.SubprocessError, IndexError):
        return None
    name, driver, *_ = [value.strip() for value in output.split(",")]
    major = int(re.match(r"(\d+)", driver).group(1)) if re.match(r"(\d+)", driver) else 0
    return name, major


def main() -> int:
    _configure_console()
    gpu = _nvidia()
    if gpu is None:
        _archive({"status": "blocked", "reason": "NVIDIA GPU or driver is unavailable"})
        print("NVIDIA GPU/driver не найден. Создан диагностический Adaptive-Results.zip.")
        return 2
    name, driver = gpu
    blackwell = "5060" in name.lower() or "blackwell" in name.lower()
    if blackwell and driver < 580:
        _archive({"status": "blocked", "reason": "Blackwell requires NVIDIA driver 580 or newer"})
        print("Для RTX 5060 Ti нужен драйвер NVIDIA 580 или новее. Драйвер не изменялся.")
        return 2
    runtime = "cuda13" if driver >= 580 else "cuda12"
    executable = next((ROOT / "runtime" / runtime).rglob("llama-server.exe"), None)
    model = next((ROOT / "model").glob("*.gguf"), None)
    if executable is None or model is None:
        _archive({"status": "blocked", "reason": "reviewed runtime or model payload is missing"})
        print("Не найден проверенный runtime или model payload.")
        return 2
    answer = input("Запустить ограниченный тест CPU/CUDA? Введите ДА: ").strip().upper()
    if answer != "ДА":
        _archive({"status": "cancelled", "reason": "tester did not consent"})
        return 0
    command = [
        sys.executable,
        str(ROOT / "app" / "run_phase8_placement_validation.py"),
        "--model",
        str(model),
        "--runtime",
        str(executable),
        "--device",
        "CUDA0",
        "--gpu-layers",
        "999",
        "--execute",
        "--yes",
        "--output",
        str(ROOT / "Adaptive-Results"),
    ]
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
