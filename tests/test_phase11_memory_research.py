from __future__ import annotations

import importlib.util
from pathlib import Path


def _research_module():
    path = Path(__file__).parents[1] / "scripts" / "run_phase11_memory_research.py"
    spec = importlib.util.spec_from_file_location("phase11_memory_research_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_analysis_separates_calibration_from_independent_validation() -> None:
    research = _research_module()
    analysis = research._analysis(
        [
            {
                "dataset": "calibration",
                "predicted_peak_bytes": 100,
                "peak_process_tree_rss_bytes": 120,
            },
            {
                "dataset": "independent_validation",
                "predicted_peak_bytes": 100,
                "peak_process_tree_rss_bytes": 110,
            },
        ]
    )

    assert analysis["calibration_multiplier"] == 1.2
    assert analysis["independent_validation_sample_count"] == 1
    assert analysis["underestimation_count_after_calibration"] == 0


def test_unknown_architecture_is_rejected_by_admission_and_large_model_mode() -> None:
    research = _research_module()
    evidence = research._conservative_policy_evidence(1024, 16 * 1024**3)

    assert evidence["unknown_architecture_estimate_safe"] is False
    assert evidence["unknown_architecture_admission_rejected"] is True
    assert evidence["unknown_architecture_large_model_mode_feasible"] is False
