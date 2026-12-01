import random

from adaptive_local.optimization.autotune.schemas import CandidateConfiguration


def random_order(
    candidates: tuple[CandidateConfiguration, ...], seed: int
) -> tuple[CandidateConfiguration, ...]:
    ordered = list(candidates)
    random.Random(seed).shuffle(ordered)
    return tuple(ordered)
