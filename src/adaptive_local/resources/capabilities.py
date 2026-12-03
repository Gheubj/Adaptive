from __future__ import annotations

import os
from pathlib import Path

from adaptive_local.resources.schemas import MetricStatus, StrictModel


class ControlCapability(StrictModel):
    control: str
    status: MetricStatus
    reason: str
    scope: str = "owned-child-process-only"


def detect_control_capabilities() -> tuple[ControlCapability, ...]:
    """Detect controls without creating cgroups or changing any process settings."""
    linux = os.name == "posix" and Path("/proc").exists()
    cgroup_controllers = Path("/sys/fs/cgroup/cgroup.controllers")
    cgroup_status = MetricStatus.UNAVAILABLE
    cgroup_reason = "not a Linux cgroup-v2 host"
    if linux and cgroup_controllers.is_file():
        try:
            controllers = cgroup_controllers.read_text(encoding="utf-8").strip()
            cgroup_status = MetricStatus.MEASURED
            cgroup_reason = (
                f"cgroup-v2 controllers detected: {controllers or 'none'}; "
                "delegation and writable child scope still require verification"
            )
        except OSError as error:
            cgroup_reason = f"cgroup-v2 controllers unreadable: {error.__class__.__name__}"
    priority_status = MetricStatus.MEASURED if linux else MetricStatus.UNAVAILABLE
    priority_reason = (
        "nice/ionice may only be attempted for a validated owned child process"
        if linux
        else "process priority controls are unsupported on this platform"
    )
    return (
        ControlCapability(control="cgroup-v2", status=cgroup_status, reason=cgroup_reason),
        ControlCapability(control="nice-ionice", status=priority_status, reason=priority_reason),
        ControlCapability(
            control="cpu-affinity",
            status=priority_status,
            reason="may only restrict, never expand, the owned child's initial CPU allowance",
        ),
    )
