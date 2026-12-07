"""Provision the owner-approved artifacts in an isolated hosted runner."""

from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

from huggingface_hub import hf_hub_download
from run_phase7_runtime_research import (
    LLAMA_REVISION,
    MODEL_FILE,
    MODEL_REPO,
    MODEL_REVISION,
    MODEL_SHA256,
    MODEL_SIZE,
    clone_and_build,
    preflight,
    sha256,
    write,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    work = args.work_dir.resolve()
    work.mkdir(parents=True, exist_ok=True)
    ready, environment = preflight(work)
    if not ready:
        raise RuntimeError("isolated hosted runner preflight failed")
    runtime = clone_and_build(
        "https://github.com/ggml-org/llama.cpp.git", LLAMA_REVISION, work, "llama"
    ).resolve()
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=work / "llama", text=True
    ).strip()
    if revision != LLAMA_REVISION or not runtime.is_file() or not os.access(runtime, os.X_OK):
        raise RuntimeError("runtime provenance or executable verification failed")
    model = Path(
        hf_hub_download(
            MODEL_REPO, MODEL_FILE, revision=MODEL_REVISION, local_dir=work / "model"
        )
    ).resolve()
    if model.stat().st_size != MODEL_SIZE or sha256(model) != MODEL_SHA256:
        raise RuntimeError("Qwen artifact provenance mismatch")
    write(
        work / "provisioned.json",
        {
            "runtime": str(runtime),
            "runtime_revision": revision,
            "runtime_sha256": sha256(runtime),
            "model": str(model),
            "model_revision": MODEL_REVISION,
            "model_sha256": MODEL_SHA256,
            "model_size": MODEL_SIZE,
            "environment": environment,
        },
    )
    print("Approved runtime and GGUF verified; private provisioning manifest created.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
