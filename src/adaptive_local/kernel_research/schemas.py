from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class KernelStatus(StrEnum):
    REFERENCE_ONLY = "reference_only"
    DETECTED = "detected"
    VERIFIED = "verified"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class KernelDescriptor:
    name: str
    operation: str
    backend: str
    status: KernelStatus
    fallback: str
    evidence: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
