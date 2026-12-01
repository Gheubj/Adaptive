# Hardware Schema v1

The source of truth is `adaptive_local.hardware.schemas`; Pydantic validates and serializes every
record. `schema_version` is `1.0`.

Main entities are `HardwareProfile`, `CPUInfo`, `MemoryInfo`, `GPUInfo`, `AcceleratorInfo`,
`StorageInfo`, `SystemInfo`, `DriverInfo`, `DeviceTopology`, `CapabilityRecord`,
`HardwareFingerprint`, `ResourceSnapshot`, `MicrobenchmarkResult` and `MeasurementEvidence`.

Unknown values are nullable. Absence, unsupported collection, probe failure and not-applicable
states are distinct. Models reject unexpected fields and negative byte counts. JSON examples are
in `docs/examples/`; `adaptive hardware inspect --json` is the authoritative full output.

Schema evolution rules:

1. additive nullable fields may retain the major schema number;
2. changed meaning, units or required fields require a schema version change;
3. incompatible versions invalidate cached profiles;
4. internal units never depend on localized CLI formatting.
