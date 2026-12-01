from adaptive_local.optimization.autotune.schemas import CandidateConfiguration


def heuristic_order(
    candidates: tuple[CandidateConfiguration, ...], physical_cores: int
) -> tuple[CandidateConfiguration, ...]:
    """Prefer physical-core counts, then nearby thread counts and the runtime batch defaults."""
    return tuple(
        sorted(
            candidates,
            key=lambda item: (
                abs(item.threads - physical_cores),
                item.batch_size != 2048,
                item.threads,
                item.candidate_id,
            ),
        )
    )
