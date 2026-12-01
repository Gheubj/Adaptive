from __future__ import annotations

import argparse
import json
import socket
from pathlib import Path

from adaptive_local.models import LocalModel
from adaptive_local.runtimes.base import GenerationRequest
from adaptive_local.runtimes.cache import RuntimeCache
from adaptive_local.runtimes.installer import RuntimeInstaller
from adaptive_local.runtimes.llamacpp import LlamaCppAdapter


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    metadata = RuntimeInstaller(RuntimeCache(args.cache)).verify_installed(args.artifact)
    executable = metadata.installation_path / metadata.artifact.executable_path
    original_connect = socket.socket.connect
    attempts: list[str] = []

    def local_only_connect(instance, address):
        host = address[0]
        attempts.append(str(host))
        if host not in {"127.0.0.1", "::1"}:
            raise RuntimeError(f"external network attempt rejected: {host}")
        return original_connect(instance, address)

    socket.socket.connect = local_only_connect
    runtime = LlamaCppAdapter(executable, threads=4, context_length=2048)
    try:
        runtime.load(LocalModel("qwen2.5-0.5b-instruct-q4km", args.model))
        result = runtime.generate(GenerationRequest("Reply with exactly: ok", 8))
    finally:
        runtime.shutdown()
        socket.socket.connect = original_connect
    evidence = {
        "artifact_id": args.artifact,
        "metadata_reused": True,
        "executable_verified_before_use": metadata.verified,
        "network_policy": "socket connects restricted to loopback in validation process",
        "connection_hosts": sorted(set(attempts)),
        "external_connection_attempts": [
            host for host in sorted(set(attempts)) if host not in {"127.0.0.1", "::1"}
        ],
        "response": result.text,
        "prompt_tokens": result.prompt_tokens,
        "generated_tokens": result.generated_tokens,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2, sort_keys=True))
    print(json.dumps(evidence, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
