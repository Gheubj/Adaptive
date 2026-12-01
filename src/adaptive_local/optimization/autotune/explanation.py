from adaptive_local.optimization.autotune.schemas import TunedProfile


def explain_profile(profile: TunedProfile) -> str:
    decision = profile.validation
    lines = [
        "ADAPTIVE AUTOTUNE EXPLANATION",
        f"Hardware fingerprint: {profile.key.hardware_fingerprint}",
        f"Model SHA-256: {profile.key.model_sha256}",
        f"Runtime SHA-256: {profile.key.runtime_sha256}",
        f"Objective: {profile.key.objective.value}",
        f"Baseline: {profile.baseline.candidate_id}",
        f"Candidate: {profile.selected.candidate_id}",
        f"Independent validation: {'accepted' if decision.accepted else 'rejected'}",
        f"Median improvement: {decision.median_improvement_fraction}",
        f"95% paired CI: {decision.confidence_interval_95}",
        f"Quality gate: {decision.quality_passed}",
        f"Memory gate: {decision.memory_passed}",
    ]
    if decision.reasons:
        lines.append("Reasons: " + "; ".join(decision.reasons))
    if profile.limitations:
        lines.append("Limitations: " + "; ".join(profile.limitations))
    return "\n".join(lines)
