# Phase 5 cgroup v2 Blocker

## Read-only environment diagnosis

- Kernel: `7.0.0-31-generic`.
- Cgroup filesystem: `cgroup2fs` (v2).
- Current process cgroup: `/user.slice/user-1000.slice/user@1000.service/app.slice/app-org.chromium.Chromium-8129.scope`.
- Visible controllers: `cpuset cpu io memory hugetlb pids rdma misc dmem`.
- `/sys/fs/cgroup/cgroup.procs`: not writable by the current user.

## Status

Software acceptance is **PASSED** using an injected cgroup filesystem fixture: explicit scope,
membership, controller, permission, write/readback, partial rollback, and restoration behavior are
covered deterministically. This is not real kernel evidence. Real cgroup validation is **BLOCKED**:
the current cgroup root and `cgroup.procs` are not writable. No real cgroup was created, modified,
or populated during this diagnosis.

## Missing prerequisite

The owner must provide a dedicated, delegated writable cgroup-v2 child scope for the Adaptive
process, with writable `cgroup.procs` and only the controllers intended for the experiment. The
scope must not be the root cgroup, an interactive user-session scope, or a scope containing other
applications.

## Safe validation plan

1. Use an isolated Linux VM or a dedicated user systemd scope created by the owner.
2. Confirm the child scope path, delegation, writable files, and available controllers read-only.
3. Move only a freshly launched Adaptive-owned runtime PID after PID/create-time ownership checks.
4. Record previous values, apply only bounded reversible controls, verify effective values, then
   restore and verify cleanup.
5. Stop immediately on permission, ownership, cleanup, or health-check failure.

Adaptive will not request root access, use sudo, modify the root cgroup, change a user session, or
move unrelated processes.
