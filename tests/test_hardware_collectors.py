from pathlib import Path

from adaptive_local.hardware.collectors import parse_cpu_list, parse_lscpu_json

FIXTURES = Path(__file__).parent / "fixtures"


def test_lscpu_fixture_parsing_and_missing_utility_output():
    parsed = parse_lscpu_json((FIXTURES / "lscpu_x86_64.json").read_text())
    assert parsed["architecture"] == "x86_64"
    assert parsed["vendor id"] == "AuthenticAMD"
    assert parse_lscpu_json("not json") == {}


def test_cpu_affinity_list_parser():
    assert parse_cpu_list("0-2,4,8-9") == (0, 1, 2, 4, 8, 9)
    assert parse_cpu_list("bad,3") == (3,)


def test_cross_platform_fixtures_are_explicitly_synthetic():
    assert "Synthetic" in (FIXTURES / "macos_system_profiler.json").read_text()
    assert "Synthetic" in (FIXTURES / "nvidia_smi_multi_gpu.csv").read_text()
    assert "Synthetic" in (FIXTURES / "windows_cim_gpu.json").read_text()
