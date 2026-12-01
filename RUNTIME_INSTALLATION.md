# Runtime Installation

Runtime binaries live in an isolated Adaptive cache, never in the wheel, global PATH or system
directories. Installation never uses sudo, changes drivers, edits shell configuration or replaces
system libraries.

Review the plan first:

```bash
adaptive runtime install \
  --artifact llamacpp-a300a9c-linux-x86_64-cpu-local \
  --archive /trusted/path/llamacpp-a300a9c-linux-x86_64-cpu.tar.gz
```

After checking version, source, backend, size, destination and compatibility, repeat with `--yes`.
The installer verifies the archive, extracts into a unique staging directory, checks the executable,
runs `llama-server --version`, atomically activates the directory and saves metadata. Existing
verified installs are reused.

```bash
adaptive runtime list
adaptive runtime inspect
adaptive runtime verify llamacpp-a300a9c-linux-x86_64-cpu-local
adaptive runtime rollback
```

Use `--cache PATH` on runtime commands or `--runtime-cache PATH` with `adaptive run` for an isolated
cache. `adaptive run` prefers an active managed runtime, then an explicit executable. If neither
exists it prints compatible catalog IDs and installation guidance; it never downloads or installs
without consent.

Rollback switches to the previous verified metadata entry and does not delete the working version.
A failed checksum, missing executable or failed probe never becomes active. If an install lock is
left by an interrupted installer, inspect the cache before manually removing `.install.lock`.

The validated Phase 3 cache was temporary (`/tmp/adaptive-phase3-clean-cache.dnDw4C`) and is not a
portable product artifact. See `docs/reports/PHASE_03_REPORT.md` for commands and evidence.
