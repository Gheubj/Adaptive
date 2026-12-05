"""Build an offline portable tester from explicitly reviewed local artifacts.

The builder never downloads anything.  It validates the supplied files against a
reviewed manifest and refuses to create a distribution archive until every item
has a SHA-256, size, license and approval status.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_manifest(manifest: dict[str, object], supplied: dict[str, Path]) -> None:
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list):
        raise ValueError("manifest artifacts must be a list")
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            raise ValueError("manifest artifact must be an object")
        name = artifact.get("id")
        if not isinstance(name, str) or name not in supplied:
            raise ValueError(f"missing supplied artifact: {name!r}")
        required = ("url", "license", "size_bytes", "sha256")
        if artifact.get("approval_status") != "approved" or any(
            not artifact.get(key) for key in required
        ):
            raise ValueError(f"artifact {name} has not received complete owner approval")
        source = supplied[name]
        if not source.is_file() or source.stat().st_size != artifact["size_bytes"]:
            raise ValueError(f"artifact {name} has an unexpected size")
        if sha256(source) != artifact["sha256"]:
            raise ValueError(f"artifact {name} SHA-256 does not match the reviewed manifest")


def build(manifest_path: Path, supplied: dict[str, Path], output: Path) -> Path:
    manifest = json.loads(manifest_path.read_text())
    validate_manifest(manifest, supplied)
    root = manifest_path.parent
    with tempfile.TemporaryDirectory(prefix="adaptive-gpu-tester-") as temporary:
        stage = Path(temporary) / "Adaptive-GPU-Tester-Windows"
        shutil.copytree(root / "windows", stage / "windows")
        shutil.copy2(manifest_path, stage / "artifacts.manifest.json")
        for name, source in supplied.items():
            destination = stage / "payload" / name / source.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for source in sorted(stage.rglob("*")):
                if source.is_file():
                    archive.write(source, source.relative_to(stage.parent))
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Build reviewed Adaptive portable GPU tester")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--artifact", action="append", default=[], metavar="ID=PATH")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    supplied: dict[str, Path] = {}
    for item in args.artifact:
        name, separator, raw_path = item.partition("=")
        if not separator or not name or not raw_path:
            raise SystemExit("--artifact must use ID=PATH")
        supplied[name] = Path(raw_path)
    build(args.manifest, supplied, args.output)
    print(f"Created reviewed portable tester: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
