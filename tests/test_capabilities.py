import subprocess

from adaptive_local.hardware.capabilities import probe_capabilities
from adaptive_local.hardware.schemas import GPUInfo, SystemInfo

SYSTEM = SystemInfo(
    operating_system="Linux",
    kernel_version="fixture",
    architecture="x86_64",
    python_version="3.12",
)


def test_successful_cpu_probe_and_absent_gpu_backends(monkeypatch):
    monkeypatch.setattr("adaptive_local.hardware.capabilities.shutil.which", lambda _: None)
    records = probe_capabilities(
        (), SYSTEM, runner=lambda args, timeout: subprocess.CompletedProcess(args, 0, "", "")
    )
    by_name = {record.capability_id: record for record in records}
    assert by_name["cpu"].availability_status == "verified"
    assert by_name["cuda"].availability_status == "unavailable"
    assert by_name["metal"].probe_status == "not_applicable"


def test_failed_and_timed_out_cpu_probe():
    failed = probe_capabilities(
        (), SYSTEM, runner=lambda args, timeout: subprocess.CompletedProcess(args, 1, "", "")
    )[0]
    assert failed.probe_status == "failed"

    def timeout(args, timeout):
        raise subprocess.TimeoutExpired(args, timeout)

    timed_out = probe_capabilities((), SYSTEM, runner=timeout)[0]
    assert timed_out.probe_status == "timed_out"


def test_integrated_and_multi_gpu_representation():
    integrated = GPUInfo(
        device_id="gpu:0",
        vendor="Intel",
        kind="integrated",
        unified_memory=True,
        shared_memory_bytes=None,
    )
    discrete = GPUInfo(device_id="gpu:1", vendor="NVIDIA", kind="discrete")
    assert integrated.unified_memory is True
    assert integrated.dedicated_vram_bytes is None
    assert len((integrated, discrete)) == 2
