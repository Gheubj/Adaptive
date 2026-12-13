#!/usr/bin/env python3
"""Produce a deterministic, unsigned candidate runtime artifact.

This is a producer-side tool.  It never changes the checked-in catalog and it never
marks an artifact as authenticated.  A release pipeline must sign the generated
provenance with the approved external signing service before adding a download URL.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True, help="pinned llama.cpp checkout")
    parser.add_argument("--commit", required=True, help="expected full source commit")
    parser.add_argument("--binary", type=Path, required=True, help="built llama-server")
    parser.add_argument("--artifact-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--provenance-status",
        choices=("pending_external_signature", "authenticated"),
        default="pending_external_signature",
    )
    parser.add_argument("--provenance-reference")
    args = parser.parse_args()

    actual_commit = subprocess.check_output(
        ["git", "-C", str(args.source), "rev-parse", "HEAD"], text=True
    ).strip()
    if actual_commit != args.commit:
        raise SystemExit("source checkout does not match the requested pinned commit")
    if not args.binary.is_file() or not os.access(args.binary, os.X_OK):
        raise SystemExit("runtime binary is missing or not executable")
    version = subprocess.run(
        [str(args.binary), "--version"], capture_output=True, text=True, timeout=10, check=False
    )
    if version.returncode != 0 or args.commit[:7] not in (version.stdout + version.stderr):
        raise SystemExit("runtime probe did not identify the pinned source commit")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="adaptive-runtime-") as temporary:
        root = Path(temporary) / "bin"
        root.mkdir()
        target = root / "llama-server"
        shutil.copyfile(args.binary, target)
        target.chmod(0o755)
        for library in sorted(args.binary.parent.glob("lib*.so*")):
            if library.is_file():
                shutil.copyfile(library, root / library.name)
                (root / library.name).chmod(0o755)
        license_source = args.source / "LICENSE"
        if license_source.is_file():
            licenses = Path(temporary) / "licenses"
            licenses.mkdir()
            shutil.copyfile(license_source, licenses / "llama.cpp-LICENSE")
        with tarfile.open(args.output, "w:gz") as archive:
            for directory in (Path(temporary) / "bin", Path(temporary) / "licenses"):
                if not directory.exists():
                    continue
                for item in sorted(directory.rglob("*")):
                    name = item.relative_to(Path(temporary)).as_posix()
                    info = tarfile.TarInfo(name)
                    info.mtime = 0
                    if item.is_dir():
                        info.type = tarfile.DIRTYPE
                        info.mode = 0o755
                        archive.addfile(info)
                    else:
                        info.size = item.stat().st_size
                        info.mode = 0o755 if item.parent.name == "bin" else 0o644
                        with item.open("rb") as stream:
                            archive.addfile(info, stream)

    provenance = {
        "schema_version": "1",
        "artifact_id": args.artifact_id,
        "source_commit": args.commit,
        "binary_sha256": sha256(args.binary),
        "archive_sha256": sha256(args.output),
        "authentication_status": args.provenance_status,
        "provenance_reference": args.provenance_reference,
        "signature": None,
        "note": (
            "Authenticated by the immutable CI run and its build attestation."
            if args.provenance_status == "authenticated"
            else "An unsigned checksum is integrity evidence, not authenticity evidence."
        ),
    }
    if args.provenance_status == "authenticated" and not args.provenance_reference:
        raise SystemExit("authenticated provenance requires --provenance-reference")
    args.output.with_suffix(args.output.suffix + ".provenance.json").write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n"
    )
    print(json.dumps(provenance, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
