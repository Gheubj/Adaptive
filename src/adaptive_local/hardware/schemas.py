from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class EvidenceKind(StrEnum):
    SYSTEM_API = "system_api"
    SYSTEM_FILE = "system_file"
    COMMAND = "command"
    DRIVER_QUERY = "driver_query"
    RUNTIME_PROBE = "runtime_probe"
    MEASURED_BENCHMARK = "measured_benchmark"
    DERIVED = "derived"


class ProbeStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    NOT_ATTEMPTED = "not_attempted"
    TIMED_OUT = "timed_out"
    NOT_APPLICABLE = "not_applicable"
    UNKNOWN = "unknown"


class AvailabilityStatus(StrEnum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    UNAVAILABLE = "unavailable"
    NOT_APPLICABLE = "not_applicable"
    UNKNOWN = "unknown"


class MeasurementEvidence(FrozenModel):
    kind: EvidenceKind
    source: str
    detail: str | None = None


class CacheInfo(FrozenModel):
    level: int = Field(ge=1)
    kind: str
    size_bytes: int | None = Field(default=None, ge=0)
    shared_cpu_count: int | None = Field(default=None, ge=1)
    evidence: tuple[MeasurementEvidence, ...] = ()


class NumaNode(FrozenModel):
    node_id: int = Field(ge=0)
    cpu_ids: tuple[int, ...] = ()
    memory_total_bytes: int | None = Field(default=None, ge=0)
    memory_free_bytes: int | None = Field(default=None, ge=0)


class CPUInfo(FrozenModel):
    vendor: str | None = None
    model: str | None = None
    architecture: str
    microarchitecture: str | None = None
    physical_cores: int | None = Field(default=None, ge=1)
    logical_threads: int | None = Field(default=None, ge=1)
    available_cpu_ids: tuple[int, ...] = ()
    affinity_cpu_ids: tuple[int, ...] = ()
    smt: bool | None = None
    numa_nodes: tuple[NumaNode, ...] = ()
    caches: tuple[CacheInfo, ...] = ()
    current_frequency_hz: int | None = Field(default=None, ge=0)
    maximum_frequency_hz: int | None = Field(default=None, ge=0)
    hardware_flags: tuple[str, ...] = ()
    process_flags: tuple[str, ...] = ()
    evidence: tuple[MeasurementEvidence, ...] = ()


class MemoryNode(FrozenModel):
    node_id: int = Field(ge=0)
    total_bytes: int | None = Field(default=None, ge=0)
    free_bytes: int | None = Field(default=None, ge=0)


class MemoryInfo(FrozenModel):
    total_bytes: int = Field(ge=0)
    available_bytes: int = Field(ge=0)
    used_bytes: int = Field(ge=0)
    swap_total_bytes: int = Field(ge=0)
    swap_used_bytes: int = Field(ge=0)
    shared_bytes: int | None = Field(default=None, ge=0)
    cgroup_limit_bytes: int | None = Field(default=None, ge=0)
    numa_nodes: tuple[MemoryNode, ...] = ()
    memory_type: str | None = None
    channel_count: int | None = Field(default=None, ge=1)
    configured_frequency_hz: int | None = Field(default=None, ge=0)
    evidence: tuple[MeasurementEvidence, ...] = ()


class GPUInfo(FrozenModel):
    device_id: str
    vendor: str | None = None
    name: str | None = None
    kind: Literal["discrete", "integrated", "accelerator", "unknown"] = "unknown"
    architecture: str | None = None
    dedicated_vram_bytes: int | None = Field(default=None, ge=0)
    available_vram_bytes: int | None = Field(default=None, ge=0)
    used_vram_bytes: int | None = Field(default=None, ge=0)
    shared_memory_bytes: int | None = Field(default=None, ge=0)
    unified_memory: bool | None = None
    pci_address: str | None = None
    driver_name: str | None = None
    driver_version: str | None = None
    compute_capability: str | None = None
    utilization_percent: float | None = Field(default=None, ge=0, le=100)
    temperature_celsius: float | None = None
    current_frequency_hz: int | None = Field(default=None, ge=0)
    power_watts: float | None = Field(default=None, ge=0)
    numa_node: int | None = None
    evidence: tuple[MeasurementEvidence, ...] = ()


class AcceleratorInfo(FrozenModel):
    device_id: str
    kind: Literal["npu", "accelerator", "unknown"]
    vendor: str | None = None
    name: str | None = None
    runtime_verified: bool = False
    evidence: tuple[MeasurementEvidence, ...] = ()


class StorageInfo(FrozenModel):
    mount_point: str
    device: str | None = None
    filesystem: str | None = None
    kind: Literal["nvme", "ssd", "hdd", "unknown"] = "unknown"
    total_bytes: int = Field(ge=0)
    free_bytes: int = Field(ge=0)
    model_storage: bool = False
    evidence: tuple[MeasurementEvidence, ...] = ()


class DriverInfo(FrozenModel):
    name: str
    version: str | None = None
    device_id: str | None = None
    evidence: tuple[MeasurementEvidence, ...] = ()


class SystemInfo(FrozenModel):
    operating_system: str
    os_version: str | None = None
    kernel_version: str
    architecture: str
    python_version: str
    containerization: str | None = None
    virtualization: str | None = None
    available_utilities: tuple[str, ...] = ()
    llama_cpp_version: str | None = None
    evidence: tuple[MeasurementEvidence, ...] = ()


class DeviceTopology(FrozenModel):
    device_id: str
    pci_generation_current: float | None = None
    pci_generation_maximum: float | None = None
    link_width_current: int | None = Field(default=None, ge=1)
    link_width_maximum: int | None = Field(default=None, ge=1)
    numa_node: int | None = None
    p2p_status: AvailabilityStatus = AvailabilityStatus.UNKNOWN
    interconnect: str | None = None
    theoretical_bandwidth_bytes_per_second: float | None = Field(default=None, ge=0)
    evidence: tuple[MeasurementEvidence, ...] = ()


class InterDeviceLink(FrozenModel):
    """A directional link between two accelerators.

    Discovery alone is not a throughput claim: measured and theoretical values
    are deliberately stored separately.
    """

    source_device_id: str
    target_device_id: str
    interconnect: str | None = None
    p2p_status: AvailabilityStatus = AvailabilityStatus.UNKNOWN
    theoretical_bandwidth_bytes_per_second: float | None = Field(default=None, ge=0)
    measured_bandwidth_bytes_per_second: float | None = Field(default=None, ge=0)
    measured_latency_seconds: float | None = Field(default=None, ge=0)
    numa_distance: int | None = Field(default=None, ge=0)
    evidence: tuple[MeasurementEvidence, ...] = ()


class CollectiveRuntimeInfo(FrozenModel):
    runtime: Literal["nccl", "rccl"]
    availability_status: AvailabilityStatus = AvailabilityStatus.UNKNOWN
    version: str | None = None
    evidence: tuple[MeasurementEvidence, ...] = ()
    limitation: str | None = None


class CapabilityRecord(FrozenModel):
    capability_id: Literal["cpu", "cuda", "rocm", "vulkan", "metal", "sycl", "openvino"]
    device_id: str | None = None
    hardware_present: bool | None = None
    software_present: bool | None = None
    probe_status: ProbeStatus
    availability_status: AvailabilityStatus
    backend_version: str | None = None
    evidence: tuple[MeasurementEvidence, ...] = ()
    failure_reason: str | None = None
    measured_at: datetime


class ResourceSnapshot(FrozenModel):
    measured_at: datetime
    available_ram_bytes: int = Field(ge=0)
    used_ram_bytes: int = Field(ge=0)
    swap_used_bytes: int = Field(ge=0)
    cpu_utilization_percent: float | None = Field(default=None, ge=0, le=100)
    cpu_current_frequency_hz: int | None = Field(default=None, ge=0)
    cpu_temperature_celsius: float | None = None
    thermal_throttling: bool | None = None
    gpu_metrics: tuple[GPUInfo, ...] = ()
    ac_power: bool | None = None
    battery_percent: float | None = Field(default=None, ge=0, le=100)
    evidence: tuple[MeasurementEvidence, ...] = ()


class HardwareFingerprint(FrozenModel):
    algorithm: Literal["sha256-canonical-json-v1"] = "sha256-canonical-json-v1"
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_version: str = SCHEMA_VERSION


class BenchmarkEnvironment(FrozenModel):
    measured_at: datetime
    cpu_frequency_hz: int | None = Field(default=None, ge=0)
    temperature_celsius: float | None = None
    ac_power: bool | None = None
    available_ram_bytes: int = Field(ge=0)
    process_cpu_count: int = Field(ge=1)
    notes: tuple[str, ...] = ()


class MicrobenchmarkResult(FrozenModel):
    benchmark_id: str
    implementation_version: str
    operation: str
    status: Literal["measured", "skipped", "failed"]
    buffer_size_bytes: int | None = Field(default=None, ge=0)
    data_type: str | None = None
    threads: int | None = Field(default=None, ge=1)
    repetitions: int = Field(ge=0)
    warmup_repetitions: int = Field(ge=0)
    raw_measurements: tuple[float, ...] = ()
    median: float | None = Field(default=None, ge=0)
    minimum: float | None = Field(default=None, ge=0)
    maximum: float | None = Field(default=None, ge=0)
    coefficient_of_variation: float | None = Field(default=None, ge=0)
    unit: str
    environment: BenchmarkEnvironment
    evidence: tuple[MeasurementEvidence, ...] = ()
    reason: str | None = None


class HardwareProfile(FrozenModel):
    schema_version: str = SCHEMA_VERSION
    collected_at: datetime
    cpu: CPUInfo
    memory: MemoryInfo
    gpus: tuple[GPUInfo, ...] = ()
    accelerators: tuple[AcceleratorInfo, ...] = ()
    storage: tuple[StorageInfo, ...] = ()
    system: SystemInfo
    drivers: tuple[DriverInfo, ...] = ()
    topology: tuple[DeviceTopology, ...] = ()
    interconnects: tuple[InterDeviceLink, ...] = ()
    collective_runtimes: tuple[CollectiveRuntimeInfo, ...] = ()
    capabilities: tuple[CapabilityRecord, ...] = ()
    fingerprint: HardwareFingerprint
    snapshot: ResourceSnapshot
    benchmark_results: tuple[MicrobenchmarkResult, ...] = ()
    collection_errors: tuple[str, ...] = ()

    @property
    def available_ram_bytes(self) -> int:
        return self.snapshot.available_ram_bytes

    @property
    def total_ram_bytes(self) -> int:
        return self.memory.total_bytes

    @property
    def logical_cores(self) -> int | None:
        return self.cpu.logical_threads

    @property
    def operating_system(self) -> str:
        return f"{self.system.operating_system} {self.system.kernel_version}"

    @property
    def gpu_devices(self) -> tuple[GPUInfo, ...]:
        return self.gpus

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")
