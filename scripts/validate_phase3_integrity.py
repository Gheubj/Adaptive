from __future__ import annotations

import argparse
import json
from pathlib import Path

from adaptive_local.runtimes.artifacts import load_catalog
from adaptive_local.runtimes.cache import RuntimeCache
from adaptive_local.runtimes.errors import ArtifactIntegrityError
from adaptive_local.runtimes.installer import RuntimeInstaller


def active_id(cache: RuntimeCache) -> str:
    return json.loads((cache.metadata / "active.json").read_text())["artifact_id"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    artifact = load_catalog(args.catalog)[0]
    cache = RuntimeCache(args.cache)
    installer = RuntimeInstaller(cache)
    original = active_id(cache)
    candidate = artifact.model_copy(
        update={"artifact_id": f"{artifact.artifact_id}-rollback-candidate"}
    )
    installed = installer.install_local_archive(
        installer.plan(candidate), args.archive, approved=True
    )
    candidate_active = active_id(cache)
    rolled_back = installer.rollback()
    after_rollback = active_id(cache)
    corrupted = args.cache.parent / "corrupted-runtime-artifact.tar.gz"
    corrupted.write_bytes(args.archive.read_bytes() + b"controlled-corruption")
    rejected = False
    rejection = None
    try:
        bad = artifact.model_copy(update={"artifact_id": f"{artifact.artifact_id}-corrupt"})
        installer.install_local_archive(installer.plan(bad), corrupted, approved=True)
    except ArtifactIntegrityError as error:
        rejected = True
        rejection = str(error)
    evidence = {
        "original_active": original,
        "candidate_installed": installed.artifact.artifact_id,
        "candidate_active": candidate_active,
        "rollback_artifact": rolled_back.artifact.artifact_id,
        "active_after_rollback": after_rollback,
        "corrupted_archive_rejected": rejected,
        "rejection": rejection,
        "active_after_rejection": active_id(cache),
        "original_verified_after_tests": installer.verify_installed(original).verified,
        "limitations": "rollback candidate is an alias of the same validated pinned build",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2, sort_keys=True))
    print(json.dumps(evidence, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
