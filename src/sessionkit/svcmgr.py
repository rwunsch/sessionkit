"""Which service manager runs the kit's jobs: launchd on macOS, systemd --user on Linux.

A thin adapter over sessionplatform.services, where the backends live (the
kit, and in time every family package, depends on sessionplatform).
`sessionkit service` asks `current()` for a backend and reads state, the job
files and the CLI's words from it; see sessionplatform.services for the
interface. SESSIONKIT_SERVICE_MANAGER, SESSIONKIT_LAUNCHCTL and
SESSIONKIT_SYSTEMCTL keep working as before.
"""

from __future__ import annotations

from sessionplatform.services import (
    MANAGER_VARS,
    Backend,
    Failed,
    JobSpec,
    Launchd,
    Listed,
    NoManager,
    Printed,
    Ran,
    SystemdUser,
    Unreachable,
    current,
    render_plist,
    render_unit,
)
from sessionplatform.services.systemd import parse_unit

__all__ = [
    "MANAGER_VARS",
    "Backend",
    "Failed",
    "JobSpec",
    "Launchd",
    "Listed",
    "NoManager",
    "Printed",
    "Ran",
    "SystemdUser",
    "Unreachable",
    "current",
    "parse_unit",
    "render_plist",
    "render_unit",
]
