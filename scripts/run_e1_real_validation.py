"""Run the opt-in real CPU E1 protocol against owner-supplied artifacts."""
# ruff: noqa
from __future__ import annotations
import argparse, json, os, subprocess, time
from pathlib import Path
import httpx

def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    work = Path(os.environ.get("ADAPTIVE_E1_WORK", ""))
    p.add_argument("--model", default=str(next(work.glob("model/*.gguf"), "")))
    p.add_argument("--runtime", default=str(work / "llama"))
    args = p.parse_args(); args.output.mkdir(parents=True, exist_ok=True)
    if not args.model or not args.runtime:
        p.error("approved model and runtime paths are required")
    model, runtime = Path(args.model), Path(args.runtime)
    if not model.is_file() or not runtime.is_file():
        p.error("model/runtime artifact is unavailable")
    private = args.output.parent / "e1-private"; private.mkdir(parents=True, exist_ok=True)
    registry = private / "registry.json"
    registry.write_text(json.dumps({"models": [{"model_id": "approved", "path": str(model)}]}))
    config = private / "adaptive.toml"
    config.write_text(f'[adaptive]\nregistry_path="{registry}"\nruntime_path="{runtime}"\n')
    token_file = private / "token"
    proc = subprocess.Popen(["adaptive", "--config", str(config), "serve", "--token-file", str(token_file)])
    try:
        deadline = time.time() + 30
        while time.time() < deadline and not token_file.exists(): time.sleep(.1)
        token = token_file.read_text().strip()
        headers = {"Authorization": f"Bearer {token}"}
        with httpx.Client(base_url="http://127.0.0.1:8080", headers=headers, timeout=120) as client:
            start = time.perf_counter(); models = client.get("/v1/models").json()
            response = client.post("/v1/chat/completions", json={"model":"approved","messages":[{"role":"user","content":"Reply with exactly: ok"}],"max_tokens":8})
            elapsed = time.perf_counter() - start
        if response.status_code != 200 or len(models.get("data", [])) != 1:
            return 1
        (args.output / "measurements.json").write_text(json.dumps({"model_count":1,"status":200,"latency_seconds":elapsed,"output_equivalent":response.json().get("choices", [{}])[0].get("message", {}).get("content") == "ok"}, indent=2))
    finally:
        proc.terminate(); proc.wait(timeout=10)
    return 0
if __name__ == "__main__": raise SystemExit(main())
