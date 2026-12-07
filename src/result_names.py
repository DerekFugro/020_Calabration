"""result_names.py - the names of a saved result's folder and its top files (cleanup plan, D1-D4).

One folder per result, named after the camera, so a folder copied out still says whose it is:

    [NOT_PASSED_]<van>_<camera>_<serial>_<Kind>_<yyyy-mm-dd>_<hhmmss>\\
        [NOT_PASSED_]<van>_<camera>_<serial>_REPORT.<ext>

Kind is "Extrinsic" (camera position) or "Lens".  NOT_PASSED_ goes on the folder, the report and
the iVision .cal only; files inside the folder's subfolders keep short names.  A blank part (no
van in the top bar) is left out.  Old folders (Extrinsic_<date>, Calibration_<date>) are still
recognised, so they open and move to Superseded as before (D4).

See docs/cleanup/OutputCleanup_Plan.md.
"""

from __future__ import annotations

import re
from datetime import datetime

NOT_PASSED = "NOT_PASSED_"
EXTRINSIC = "Extrinsic"
LENS = "Lens"
KINDS = (EXTRINSIC, LENS)

# Subfolders of a result folder.
DETAILS = "Details"      # YAML, JSON, CSV, RWC ... (small, standard formats kept for later)
SETUPS = "Setups"        # camera position: one folder per setup
LENS_COPY = "Lens"       # camera position: copy of the lens it was solved with
FORMATS = "Formats"      # lens: the other export formats

_BAD = re.compile(r'[<>:"/\\|?*\s]+')     # not allowed (or awkward) in a Windows file name
_NEW_DIR = re.compile(r"^(?:NOT_PASSED_)?(?:.+_)?(Extrinsic|Lens)_\d{4}-\d{2}-\d{2}_\d{6}(?:_\d+)?$", re.I)
_OLD_DIR = {EXTRINSIC: re.compile(r"^Extrinsic_\d{8}_\d{6}$", re.I),
            LENS: re.compile(r"^Calibration_\d{8}_\d{6}$", re.I)}


def _part(s) -> str:
    """One name part: no spaces or characters Windows refuses; upper case for van and camera."""
    return _BAD.sub("", str(s or "")).strip("._")


def prefix(passed: bool) -> str:
    return "" if passed else NOT_PASSED


def camera_stem(van, camera, serial) -> str:
    """'ARAN71_ROW_106304'; blank parts are left out ('ROW_106304' with no van)."""
    parts = [_part(van).upper(), _part(camera).upper(), _part(serial)]
    return "_".join(p for p in parts if p)


def folder_name(kind: str, van, camera, serial, when: datetime, passed: bool = True) -> str:
    """'[NOT_PASSED_]ARAN71_ROW_106304_Extrinsic_2026-12-03_154737'."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, not {kind!r}")
    stem = camera_stem(van, camera, serial)
    return f"{prefix(passed)}{stem + '_' if stem else ''}{kind}_{when:%Y-%m-%d_%H%M%S}"


def report_name(van, camera, serial, passed: bool = True, ext: str = "html") -> str:
    """'[NOT_PASSED_]ARAN71_ROW_106304_REPORT.html'."""
    stem = camera_stem(van, camera, serial)
    return f"{prefix(passed)}{stem + '_' if stem else ''}REPORT.{ext.lstrip('.')}"


def new_folder(parent, kind: str, van, camera, serial, when: datetime, passed: bool = True):
    """Make and return the result folder under parent (…_2, _3 if the name is taken)."""
    from pathlib import Path
    base = Path(parent) / folder_name(kind, van, camera, serial, when, passed)
    out, n = base, 2
    while out.exists():
        out, n = base.with_name(f"{base.name}_{n}"), n + 1
    out.mkdir(parents=True)
    return out


_TIME_NEW = re.compile(r"_(\d{4}-\d{2}-\d{2}_\d{6})(?:_\d+)?$")
_TIME_OLD = re.compile(r"_(\d{8}_\d{6})$")


def folder_time(name: str) -> datetime | None:
    """When a result folder was saved, from its name (new or old); None if the name has no time."""
    m = _TIME_NEW.search(name)
    if m:
        return datetime.strptime(m.group(1), "%Y-%m-%d_%H%M%S")
    m = _TIME_OLD.search(name)
    return datetime.strptime(m.group(1), "%Y%m%d_%H%M%S") if m else None


def is_result_folder(name: str, kind: str) -> bool:
    """True for a saved result folder of this kind: the new name or the old one (D4)."""
    m = _NEW_DIR.match(name)
    if m and m.group(1).lower() == kind.lower():
        return True
    return bool(_OLD_DIR[kind].match(name))
