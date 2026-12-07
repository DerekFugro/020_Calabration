"""superseded.py - one current result per camera (Derek, 2026-11-11).

When a new result is saved, the earlier ones are moved into a Superseded\\ subfolder
beside them, not deleted: the folder stays clean (one current result), and an earlier
result can still be found if the new one turns out worse or the office already used it.
The move happens only after the new result is written, so a camera always has a result.

  Load Intrinsic   photo folder:   <van>_<camera>_<serial>_Lens_<date>\\ (before: CAL_*.yaml / .pdf,
                                   NOT_PASSED_ too, and Calibration_<date>\\)
  Load Extrinsic   camera folder:  <van>_<camera>_<serial>_Extrinsic_<date>\\ (Extrinsic_<date>\\ before)
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

FOLDER = "Superseded"
_CAL = re.compile(r"^(?:NOT_PASSED_)?CAL_.+_\d{8}_\d{6}(?:_\d+)?\.(?:ya?ml|pdf)$", re.I)
_CAL_DIR = re.compile(r"^Calibration_\d{8}_\d{6}$", re.I)


def _list(folder, keep) -> list[Path]:
    p = Path(folder)
    if not p.is_dir():
        return []
    return sorted(c for c in p.iterdir() if keep(c))


def intrinsic_results(folder) -> list[Path]:
    """Saved Load Intrinsic results in a photo folder: <van>_<camera>_<serial>_Lens_<date> folders,
    and from before the cleanup CAL_*.yaml / .pdf and Calibration_<date> folders."""
    from src.result_names import LENS, is_result_folder
    return _list(folder, lambda c: (c.is_file() and _CAL.match(c.name))
                 or (c.is_dir() and (_CAL_DIR.match(c.name) or is_result_folder(c.name, LENS))))


def extrinsic_results(folder) -> list[Path]:
    """Saved Load Extrinsic results in a camera's Old School folder, oldest first.
    Both names: <van>_<camera>_<serial>_Extrinsic_<date> and the older Extrinsic_<date>."""
    from datetime import datetime
    from src.result_names import EXTRINSIC, folder_time, is_result_folder
    found = _list(folder, lambda c: c.is_dir() and is_result_folder(c.name, EXTRINSIC))
    return sorted(found, key=lambda p: (folder_time(p.name) or datetime.min, p.name))


def move_to_superseded(paths, folder, sub: str = "") -> list[Path]:
    """Move each path into <folder>\\Superseded\\[<sub>\\] (a name already there gets _2, _3 ...).
    Returns where they went.  A file that can't be moved is left where it is."""
    paths = [Path(p) for p in paths if Path(p).exists()]
    if not paths:
        return []
    dest = Path(folder) / FOLDER / sub if sub else Path(folder) / FOLDER
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    for p in paths:
        target = dest / p.name
        n = 2
        while target.exists():
            target = dest / f"{p.stem}_{n}{p.suffix}"
            n += 1
        try:
            shutil.move(str(p), str(target))
            out.append(target)
        except OSError:
            pass
    return out
