from collections.abc import Callable

from adaptive_local.optimization.autotune.schemas import CandidateConfiguration


def tpe_order(
    candidates: tuple[CandidateConfiguration, ...],
    objective: Callable[[CandidateConfiguration], float],
    *,
    seed: int,
    maximum_trials: int,
) -> tuple[CandidateConfiguration, ...]:
    try:
        import optuna
    except ImportError as error:
        raise RuntimeError("TPE requires the optional 'autotune' extra (Optuna)") from error

    by_id = {item.candidate_id: item for item in candidates}
    evaluated: list[str] = []
    values: dict[str, float] = {}

    def evaluate(trial):
        candidate_id = trial.suggest_categorical("candidate_id", tuple(by_id))
        evaluated.append(candidate_id)
        if candidate_id not in values:
            values[candidate_id] = objective(by_id[candidate_id])
        return values[candidate_id]

    study = optuna.create_study(
        direction="maximize",
        sampler=optuna.samplers.TPESampler(seed=seed, n_startup_trials=min(3, maximum_trials)),
    )
    study.optimize(evaluate, n_trials=min(maximum_trials, len(candidates)), catch=(Exception,))
    seen = set()
    return tuple(by_id[item] for item in evaluated if not (item in seen or seen.add(item)))
