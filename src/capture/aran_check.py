"""aran_check.py - is ARAN (ACS and its FR services) running on this PC?

Derek (2026-11-17): ACS and the FR services must be stopped before Capture connects to a
camera (Magewell or BitFlow) or starts the POS logger for Old School collection.  Capture
does not try to share a camera or the POS with ARAN; it refuses and tells the crew what to
close.  The crew can stop the services themselves (Derek).

Read only: `sc query` (lists running services) and `tasklist`.  Nothing is stopped here.
Not on Windows (development, tests): nothing is reported.
"""

from __future__ import annotations

import subprocess
import sys

ACS_EXE = "FR.ACS.exe"
SERVICE_PREFIX = "FR "              # FR Video Service, FR Poslv Service, FR Dmi Service ...
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _run(cmd: list[str], timeout: float = 10) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              creationflags=_NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def running_fr_services(sc_output: str) -> list[str]:
    """FR service names from `sc query` output (which lists running services only)."""
    names = []
    for line in sc_output.splitlines():
        key, _, value = line.partition(":")
        if key.strip().upper() == "SERVICE_NAME" and value.strip().startswith(SERVICE_PREFIX):
            names.append(value.strip())
    return sorted(set(names))


def acs_open(tasklist_output: str) -> bool:
    return ACS_EXE.lower() in tasklist_output.lower()


def running() -> list[str]:
    """What of ARAN is running: 'ACS' first, then FR service names.  [] = nothing (or not Windows)."""
    if sys.platform != "win32":
        return []
    found = ["ACS"] if acs_open(_run(["tasklist", "/FI", f"IMAGENAME eq {ACS_EXE}", "/NH"])) else []
    return found + running_fr_services(_run(["sc", "query"]))


def message(found: list[str], what: str = "connect to the camera", then: str = "then press Try again") -> str:
    """Plain words for the crew."""
    return (f"ARAN is running ({', '.join(found)}). Capture can't {what} while ARAN is running. "
            f"Close ACS and stop the FR services, {then}.")
