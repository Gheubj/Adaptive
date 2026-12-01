# Tuned Profile Schema v1

A cached profile binds one validated configuration to:

- hardware fingerprint;
- SHA-256 of model and runtime bytes;
- runtime version and driver evidence;
- backend and workload identity;
- required context and optimization objective;
- search-space, optimizer and benchmark protocol versions.

It also stores the selected and baseline configurations, independent validation decision and
metrics, minimum available RAM applicability threshold, source manifest, energy-evidence flag and
limitations. Cache files use atomic replacement and an integrity envelope. Corrupt or mismatched
entries are ignored.

Execution priority is:

1. explicit CLI execution parameters;
2. explicit configuration file values;
3. explicitly requested compatible profile;
4. safe Adaptive default.

Ordinary `adaptive run` never selects a profile automatically. A user must pass `--profile`, and
the request is ignored in favor of any explicit execution configuration. `--no-profile` always
disables profile use. A profile is never reused when hashes, hardware, context, objective or
available-memory constraints do not match. Profile format v1 remains readable; new profiles bind
to benchmark protocol 1.1.
