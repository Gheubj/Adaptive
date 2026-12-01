from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

import psutil

from adaptive_local.hardware.schemas import (
    AvailabilityStatus,
    CacheInfo,
    CPUInfo,
    DeviceTopology,
    DriverInfo,
    EvidenceKind,
    GPUInfo,
    MeasurementEvidence,
    MemoryInfo,
    MemoryNode,
    NumaNode,
    StorageInfo,
    SystemInfo,
)

COMMAND_TIMEOUT_SECONDS = 3.0
KNOWN_UTILITIES = (
    "lscpu",
    "lsblk",
    "lspci",
    "nvidia-smi",
    "rocminfo",
    "vulkaninfo",
    "sycl-ls",
    "systemd-detect-virt",
)


def command_output(arguments: list[str], timeout: float = COMMAND_TIMEOUT_SECONDS) -> str | None:
    executable = shutil.which(arguments[0])
    if executable is None:
        return None
    try:
        completed = subprocess.run(
            [executable, *arguments[1:]],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            env={"PATH": os.environ.get("PATH", "")},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return (completed.stdout or completed.stderr).strip()


def parse_lscpu_json(text: str) -> dict[str, str]:
    try:
        rows = json.loads(text).get("lscpu", [])
    except (json.JSONDecodeError, AttributeError):
        return {}
    result: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        field, data = row.get("field"), row.get("data")
        if isinstance(field, str) and isinstance(data, str):
            result[field.rstrip(":").strip().lower()] = data.strip()
    return result


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return None


def _parse_size(value: str | None) -> int | None:
    if not value:
        return None
    match = re.fullmatch(r"\s*([0-9.]+)\s*([KMGT]i?B|[KMGT])?\s*", value, re.I)
    if not match:
        return None
    amount = float(match.group(1))
    unit = (match.group(2) or "B").upper()
    power = {
        "B": 0,
        "K": 1,
        "KB": 1,
        "KIB": 1,
        "M": 2,
        "MB": 2,
        "MIB": 2,
        "G": 3,
        "GB": 3,
        "GIB": 3,
        "T": 4,
        "TB": 4,
        "TIB": 4,
    }.get(unit)
    return int(amount * 1024**power) if power is not None else None


def _cpuinfo() -> dict[str, str]:
    text = _read_text(Path("/proc/cpuinfo")) or ""
    result: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            result.setdefault(key.strip().lower(), value.strip())
    return result


def _cpu_affinity() -> tuple[int, ...]:
    try:
        return tuple(sorted(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        process = psutil.Process()
        try:
            return tuple(sorted(process.cpu_affinity()))
        except (AttributeError, psutil.Error):
            count = psutil.cpu_count() or 1
            return tuple(range(count))


def _numa_nodes() -> tuple[NumaNode, ...]:
    nodes = []
    for path in sorted(Path("/sys/devices/system/node").glob("node[0-9]*")):
        cpulist = _read_text(path / "cpulist") or ""
        cpu_ids = parse_cpu_list(cpulist)
        total = free = None
        meminfo = _read_text(path / "meminfo") or ""
        for line in meminfo.splitlines():
            if "MemTotal:" in line:
                total = int(line.split()[-2]) * 1024
            elif "MemFree:" in line:
                free = int(line.split()[-2]) * 1024
        nodes.append(
            NumaNode(
                node_id=int(path.name.removeprefix("node")),
                cpu_ids=cpu_ids,
                memory_total_bytes=total,
                memory_free_bytes=free,
            )
        )
    return tuple(nodes)


def parse_cpu_list(value: str) -> tuple[int, ...]:
    result: set[int] = set()
    for part in value.split(","):
        part = part.strip()
        try:
            if "-" in part:
                start, end = (int(item) for item in part.split("-", 1))
                result.update(range(start, end + 1))
            elif part:
                result.add(int(part))
        except ValueError:
            continue
    return tuple(sorted(result))


def collect_cpu() -> CPUInfo:
    info = _cpuinfo()
    lscpu_text = command_output(["lscpu", "--json"])
    lscpu = parse_lscpu_json(lscpu_text) if lscpu_text else {}
    flags = tuple(sorted(set((info.get("flags") or info.get("features") or "").split())))
    affinity = _cpu_affinity()
    online = parse_cpu_list(_read_text(Path("/sys/devices/system/cpu/online")) or "")
    frequency = psutil.cpu_freq()
    caches = []
    for path in sorted(Path("/sys/devices/system/cpu/cpu0/cache").glob("index*")):
        level = _read_text(path / "level")
        if not level or not level.isdigit():
            continue
        shared = parse_cpu_list(_read_text(path / "shared_cpu_list") or "")
        caches.append(
            CacheInfo(
                level=int(level),
                kind=(_read_text(path / "type") or "unknown").lower(),
                size_bytes=_parse_size(_read_text(path / "size")),
                shared_cpu_count=len(shared) or None,
                evidence=(MeasurementEvidence(kind=EvidenceKind.SYSTEM_FILE, source=str(path)),),
            )
        )
    physical = psutil.cpu_count(logical=False)
    logical = psutil.cpu_count(logical=True)
    vendor = info.get("vendor_id") or info.get("cpu implementer") or lscpu.get("vendor id")
    model = info.get("model name") or info.get("hardware") or platform.processor() or None
    return CPUInfo(
        vendor=vendor,
        model=model,
        architecture=platform.machine(),
        microarchitecture=None,
        physical_cores=physical,
        logical_threads=logical,
        available_cpu_ids=online or tuple(range(logical or 0)),
        affinity_cpu_ids=affinity,
        smt=(logical > physical) if physical and logical else None,
        numa_nodes=_numa_nodes(),
        caches=tuple(caches),
        current_frequency_hz=int(frequency.current * 1_000_000) if frequency else None,
        maximum_frequency_hz=int(frequency.max * 1_000_000)
        if frequency and frequency.max
        else None,
        # /proc/cpuinfo reports features exposed by the kernel, not raw silicon CPUID.
        hardware_flags=(),
        process_flags=flags,
        evidence=(
            MeasurementEvidence(kind=EvidenceKind.SYSTEM_FILE, source="/proc/cpuinfo"),
            MeasurementEvidence(kind=EvidenceKind.SYSTEM_API, source="psutil/os affinity"),
        ),
    )


def _cgroup_memory_limit() -> int | None:
    candidates = (
        Path("/sys/fs/cgroup/memory.max"),
        Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"),
    )
    for path in candidates:
        value = _read_text(path)
        if value and value != "max" and value.isdigit():
            limit = int(value)
            if limit < 1 << 60:
                return limit
    return None


def collect_memory() -> MemoryInfo:
    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()
    nodes = tuple(
        MemoryNode(
            node_id=node.node_id,
            total_bytes=node.memory_total_bytes,
            free_bytes=node.memory_free_bytes,
        )
        for node in _numa_nodes()
    )
    return MemoryInfo(
        total_bytes=memory.total,
        available_bytes=memory.available,
        used_bytes=memory.used,
        swap_total_bytes=swap.total,
        swap_used_bytes=swap.used,
        shared_bytes=getattr(memory, "shared", None),
        cgroup_limit_bytes=_cgroup_memory_limit(),
        numa_nodes=nodes,
        evidence=(MeasurementEvidence(kind=EvidenceKind.SYSTEM_API, source="psutil"),),
    )


_VENDORS = {"0x10de": "NVIDIA", "0x1002": "AMD", "0x8086": "Intel"}


def collect_gpus() -> tuple[GPUInfo, ...]:
    result = []
    drm = Path("/sys/class/drm")
    cards = [path for path in drm.glob("card[0-9]*") if path.name[4:].isdigit()]
    for card in sorted(cards):
        device_path = card / "device"
        vendor_id = _read_text(device_path / "vendor")
        device_code = _read_text(device_path / "device")
        pci_address = None
        try:
            pci_address = device_path.resolve().name
        except OSError:
            pass
        driver = None
        try:
            driver = (device_path / "driver").resolve().name
        except OSError:
            pass
        vram_total = _read_text(device_path / "mem_info_vram_total")
        vram_used = _read_text(device_path / "mem_info_vram_used")
        temperature = None
        power_watts = None
        for hwmon in device_path.glob("hwmon/hwmon*"):
            raw_temperature = _int_or_none(_read_text(hwmon / "temp1_input"))
            raw_power = _int_or_none(_read_text(hwmon / "power1_average"))
            if raw_temperature is not None:
                temperature = raw_temperature / 1000
            if raw_power is not None:
                power_watts = raw_power / 1_000_000
        is_integrated = (
            _read_text(device_path / "class") or ""
        ).lower() == "0x030000" and not vram_total
        display_name = None
        if pci_address:
            pci_description = command_output(["lspci", "-D", "-s", pci_address])
            if pci_description and ": " in pci_description:
                display_name = pci_description.split(": ", 1)[1]
        result.append(
            GPUInfo(
                device_id=f"drm:{card.name}",
                vendor=_VENDORS.get((vendor_id or "").lower(), vendor_id),
                name=display_name or f"PCI {vendor_id or 'unknown'}:{device_code or 'unknown'}",
                kind="integrated" if is_integrated else "unknown",
                dedicated_vram_bytes=int(vram_total)
                if vram_total and vram_total.isdigit()
                else None,
                used_vram_bytes=int(vram_used) if vram_used and vram_used.isdigit() else None,
                shared_memory_bytes=None,
                unified_memory=True if is_integrated else None,
                pci_address=pci_address,
                driver_name=driver,
                driver_version=None,
                temperature_celsius=temperature,
                power_watts=power_watts,
                numa_node=_int_or_none(_read_text(device_path / "numa_node"), allow_negative=False),
                evidence=(
                    MeasurementEvidence(kind=EvidenceKind.SYSTEM_FILE, source=str(device_path)),
                ),
            )
        )
    return tuple(result)


def _int_or_none(value: str | None, *, allow_negative: bool = True) -> int | None:
    try:
        parsed = int(value) if value is not None else None
    except ValueError:
        return None
    return parsed if parsed is not None and (allow_negative or parsed >= 0) else None


def collect_topology(gpus: tuple[GPUInfo, ...]) -> tuple[DeviceTopology, ...]:
    rows = []
    for gpu in gpus:
        path = Path("/sys/bus/pci/devices") / gpu.pci_address if gpu.pci_address else None
        current_speed = _read_text(path / "current_link_speed") if path else None
        maximum_speed = _read_text(path / "max_link_speed") if path else None
        generation = _pcie_generation(current_speed)
        current_width = (
            _int_or_none(_first_token(_read_text(path / "current_link_width"))) if path else None
        )
        rows.append(
            DeviceTopology(
                device_id=gpu.device_id,
                pci_generation_current=generation,
                pci_generation_maximum=_pcie_generation(maximum_speed),
                link_width_current=current_width,
                link_width_maximum=_int_or_none(_first_token(_read_text(path / "max_link_width")))
                if path
                else None,
                numa_node=gpu.numa_node,
                p2p_status=(
                    AvailabilityStatus.NOT_APPLICABLE
                    if len(gpus) < 2
                    else AvailabilityStatus.UNKNOWN
                ),
                theoretical_bandwidth_bytes_per_second=_pcie_bandwidth(generation, current_width),
                evidence=(MeasurementEvidence(kind=EvidenceKind.SYSTEM_FILE, source=str(path)),)
                if path
                else (),
            )
        )
    return tuple(rows)


def _first_token(value: str | None) -> str | None:
    return value.split()[0] if value else None


def _pcie_generation(value: str | None) -> float | None:
    if not value:
        return None
    try:
        speed = float(value.split()[0])
    except ValueError:
        return None
    return {2.5: 1.0, 5.0: 2.0, 8.0: 3.0, 16.0: 4.0, 32.0: 5.0, 64.0: 6.0}.get(speed)


def _pcie_bandwidth(generation: float | None, width: int | None) -> float | None:
    per_lane = {
        1.0: 250e6,
        2.0: 500e6,
        3.0: 985e6,
        4.0: 1.969e9,
        5.0: 3.938e9,
        6.0: 7.563e9,
    }
    if generation is None or width is None:
        return None
    return per_lane[generation] * width


def collect_storage(workspace: Path, model_path: Path | None = None) -> tuple[StorageInfo, ...]:
    target = workspace.resolve()
    partitions = []
    for partition in psutil.disk_partitions(all=False):
        mount = Path(partition.mountpoint)
        try:
            target.relative_to(mount)
        except ValueError:
            continue
        partitions.append(partition)
    partition = max(partitions, key=lambda item: len(item.mountpoint), default=None)
    mount_point = partition.mountpoint if partition else str(target.anchor)
    usage = shutil.disk_usage(mount_point)
    device = partition.device if partition else None
    kind = "unknown"
    if device:
        name = Path(device).name
        if name.startswith("nvme"):
            kind = "nvme"
        else:
            rotational = _read_text(
                Path("/sys/class/block") / re.sub(r"\d+$", "", name) / "queue/rotational"
            )
            if rotational == "0":
                kind = "ssd"
            elif rotational == "1":
                kind = "hdd"
    return (
        StorageInfo(
            mount_point=mount_point,
            device=device,
            filesystem=partition.fstype if partition else None,
            kind=kind,
            total_bytes=usage.total,
            free_bytes=usage.free,
            model_storage=bool(
                model_path and model_path.resolve().is_relative_to(Path(mount_point))
            ),
            evidence=(MeasurementEvidence(kind=EvidenceKind.SYSTEM_API, source="psutil/shutil"),),
        ),
    )


def collect_system(runtime_path: Path) -> tuple[SystemInfo, tuple[DriverInfo, ...]]:
    utilities = tuple(name for name in KNOWN_UTILITIES if shutil.which(name))
    virt = command_output(["systemd-detect-virt"])
    container = None
    if Path("/.dockerenv").exists():
        container = "docker"
    elif Path("/run/.containerenv").exists():
        container = "container"
    llama_version = None
    if runtime_path.is_file() and os.access(runtime_path, os.X_OK):
        llama_version = command_output([str(runtime_path), "--version"])
    system = SystemInfo(
        operating_system=platform.system(),
        os_version=platform.version(),
        kernel_version=platform.release(),
        architecture=platform.machine(),
        python_version=sys.version.split()[0],
        containerization=container,
        virtualization=virt if virt and virt != "none" else None,
        available_utilities=utilities,
        llama_cpp_version=llama_version,
        evidence=(MeasurementEvidence(kind=EvidenceKind.SYSTEM_API, source="platform"),),
    )
    drivers = []
    for module in Path("/sys/module").glob("*/version"):
        if module.parent.name in {"amdgpu", "nvidia", "i915", "xe"}:
            drivers.append(
                DriverInfo(
                    name=module.parent.name,
                    version=_read_text(module),
                    evidence=(
                        MeasurementEvidence(kind=EvidenceKind.SYSTEM_FILE, source=str(module)),
                    ),
                )
            )
    return system, tuple(drivers)
