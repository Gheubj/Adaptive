from __future__ import annotations
# ruff: noqa

import argparse
import json
import shutil
from pathlib import Path

from run_phase7_runtime_research import (
    LLAMA_REVISION, MODEL_FILE, MODEL_REPO, MODEL_REVISION, MODEL_SHA256, MODEL_SIZE,
    clone_and_build, sha256,
)

def main() -> int:
    p = argparse.ArgumentParser(); p.add_argument("--work-dir", type=Path, required=True)
    args = p.parse_args(); work = args.work_dir; work.mkdir(parents=True, exist_ok=True)
    runtime = clone_and_build("https://github.com/ggml-org/llama.cpp.git", LLAMA_REVISION, work, "llama")
    from huggingface_hub import hf_hub_download
    model = Path(hf_hub_download(MODEL_REPO, MODEL_FILE, revision=MODEL_REVISION, local_dir=work / "model"))
    if model.stat().st_size != MODEL_SIZE or sha256(model) != MODEL_SHA256:
        raise RuntimeError("Qwen artifact provenance mismatch")
    print(json.dumps({"runtime": str(runtime), "revision": LLAMA_REVISION, "runtime_sha256": sha256(runtime), "model": str(model), "model_size": MODEL_SIZE, "model_sha256": MODEL_SHA256}))
    return 0
if __name__ == "__main__": raise SystemExit(main())
