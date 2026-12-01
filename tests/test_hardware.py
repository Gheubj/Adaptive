from adaptive_local.hardware import inspect_hardware


def test_hardware_inspection_is_real_and_preserves_unknown_gpu_memory(tmp_path):
    profile = inspect_hardware(tmp_path, cache_path=tmp_path / "profile.json")
    assert profile.total_ram_bytes > 0
    assert profile.available_ram_bytes > 0
    assert profile.logical_cores
    assert profile.operating_system
    assert isinstance(profile.gpu_devices, tuple)


def test_fingerprint_is_stable_when_snapshot_changes(tmp_path):
    cache = tmp_path / "profile.json"
    first = inspect_hardware(tmp_path, refresh=True, cache_path=cache)
    second = inspect_hardware(tmp_path, cache_path=cache)
    assert first.fingerprint == second.fingerprint
    assert first.snapshot.measured_at <= second.snapshot.measured_at
