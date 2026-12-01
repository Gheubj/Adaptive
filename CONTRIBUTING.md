# Contributing to Adaptive

Thank you for helping improve local AI tooling. Read [MASTER_ROADMAP.md](MASTER_ROADMAP.md),
[PROGRESS.md](PROGRESS.md), and [ARCHITECTURE.md](ARCHITECTURE.md) first. Work must remain within
the currently owner-approved phase. New ideas belong in [BACKLOG.md](BACKLOG.md); contributors do
not change phase order, gates, or the roadmap on their own.

## Development setup

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
pytest
ruff check src tests scripts
ruff format --check src tests scripts
python -m build --no-isolation
```

Use `python -m pip install -e '.[autotune,dev]'` only when working on the optional Optuna strategy.
Do not commit `.venv`, local models, runtime binaries, caches, benchmark output, `.env` files, or
private configuration.

## Evidence and hardware work

- Label mocks and fixtures as unit or integration tests; never present them as real hardware
  validation.
- Real hardware reports must state platform, runtime and model identity, configuration, workload,
  repetitions, raw/summary evidence, failures, and limitations.
- Sanitize machine identifiers, paths, user data, prompts, credentials, and model files before
  sharing logs or reports.
- Keep frozen workloads, acceptance thresholds, and negative results intact. Do not tune until a
  preferred result appears.
- Runtime adapter changes must preserve loopback-only transport, timeouts, process ownership,
  cancellation cleanup, and error boundaries.

## Pull requests

Keep changes focused. Add or update tests and documentation, run the checks above, and describe
the scope, observed behavior, limitations, and follow-up work. Do not claim unverified speedups,
hardware support, or compatibility. AutoTune profiles are research-only and may not become an
automatic behavior without owner authorization and fresh evidence.

Please follow [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and report security issues according to
[SECURITY.md](SECURITY.md).
