import json

from test_hardware_schema import minimal_profile

from adaptive_local.hardware.cache import cache_key, read_cache, write_cache


def test_cache_hit_integrity_and_atomic_write(tmp_path):
    path = tmp_path / "nested" / "profile.json"
    profile = minimal_profile()
    write_cache(path, profile)
    assert read_cache(path, cache_key(profile)) == profile
    assert not list(path.parent.glob(f".{path.name}.*"))


def test_cache_invalidation_and_corruption(tmp_path):
    path = tmp_path / "profile.json"
    profile = minimal_profile()
    write_cache(path, profile)
    assert read_cache(path, "different") is None
    wrapper = json.loads(path.read_text())
    wrapper["payload"]["profile"]["schema_version"] = "broken"
    path.write_text(json.dumps(wrapper))
    assert read_cache(path) is None
    path.write_text("not-json")
    assert read_cache(path) is None


def test_cache_key_changes_with_runtime_environment():
    profile = minimal_profile()
    changed = profile.model_copy(
        update={"system": profile.system.model_copy(update={"kernel_version": "different-kernel"})}
    )
    assert cache_key(profile) != cache_key(changed)
