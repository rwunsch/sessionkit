"""What launchd says about the kit's jobs: state, never discovery.

The code lives in sessionplatform.services.launchd now; this module keeps the
kit's names for it, so `sessionkit.launchd.X` is the same object as the
platform's X. The seam is unchanged: SESSIONKIT_LAUNCHCTL still names the
launchctl to run (SESSIONPLATFORM_LAUNCHCTL, when set, wins).
"""

from __future__ import annotations

from sessionplatform.services.launchd import (
    DEFAULT_LAUNCHCTL,
    LAUNCHCTL_ENV,
    LAUNCHCTL_VARS,
    PREFIX,
    TIMEOUT_S,
    UNREACHABLE_RC,
    Failed,
    Launchd,
    Listed,
    Printed,
    Ran,
    Unreachable,
    agents_dir,
    domain,
    kickstart,
    launchctl,
    listed,
    parse_list,
    parse_print,
    plist,
    plist_labels,
    plist_path,
    printed,
    program,
    target,
    uid,
)

__all__ = [
    "DEFAULT_LAUNCHCTL",
    "LAUNCHCTL_ENV",
    "LAUNCHCTL_VARS",
    "PREFIX",
    "TIMEOUT_S",
    "UNREACHABLE_RC",
    "Failed",
    "Launchd",
    "Listed",
    "Printed",
    "Ran",
    "Unreachable",
    "agents_dir",
    "domain",
    "kickstart",
    "launchctl",
    "listed",
    "parse_list",
    "parse_print",
    "plist",
    "plist_labels",
    "plist_path",
    "printed",
    "program",
    "target",
    "uid",
]
