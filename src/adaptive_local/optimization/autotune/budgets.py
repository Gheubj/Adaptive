from adaptive_local.optimization.autotune.schemas import TuneMode, TuningBudget


def budget_for_mode(mode: TuneMode) -> TuningBudget:
    values = {
        TuneMode.QUICK: (180, 4, 90, 1, 4),
        TuneMode.STANDARD: (900, 8, 120, 2, 6),
        TuneMode.DEEP: (3600, 16, 180, 3, 10),
    }
    wall, trials, timeout, search_reps, validation_reps = values[mode]
    return TuningBudget(
        mode=mode,
        maximum_wall_seconds=wall,
        maximum_trials=trials,
        per_trial_timeout_seconds=timeout,
        maximum_concurrent_trials=1,
        cooldown_seconds=0,
        search_repetitions=search_reps,
        validation_repetitions=validation_reps,
    )
