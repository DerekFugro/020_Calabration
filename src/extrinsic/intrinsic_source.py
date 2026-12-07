"""intrinsic_source.py — the lens calibration a camera's extrinsic is solved with.

Accepted (Derek, 2026-11-03: a lens that did not pass may be used for now, with a warning):
  * this session's Load Intrinsic result for the camera, passed or not;
  * our lens result (<…_Lens_<date>>/Details/result.yaml, or an older CAL_*.yaml), passed or not;
  * a fleet intrinsic XML (<VAN>_<Camera>_<Serial>_intrinsic_cal.xml), ours or older ones,
    including NOT_PASSED_ files.
Anything that did not pass, or was never graded by this app, carries a `warning` that is
shown on the screen, in the results and on the office check page.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import yaml


@dataclass
class Intrinsic:
    K: np.ndarray
    D: np.ndarray
    serial: str
    source: str            # shown in every result
    graded_pass: bool      # passed this app's grade
    warning: str = ""      # set when the lens did not pass or was never graded
    width: int = 0         # photo size the lens was made from (0 = not in the file)
    height: int = 0
    date: datetime | None = None
    date_what: str = ""    # what the date is, in words ("Lens photos taken")
    camera: str = ""       # camera the lens was made for (ROW, ForwardLeft, ...); '' if the file doesn't say
    path: str = ""         # the lens file it was read from ('' = this session's Load Intrinsic result)


def write_lens_copy(intr: "Intrinsic | None", folder) -> list:
    """Cleanup D3: keep with a camera-position result the lens it was solved with.
    Always lens_used.yaml (the exact numbers used and where they came from); plus a copy of the
    lens file itself when it came from one (and its PDF report beside it, for our CAL_*.yaml).
    Returns the files written."""
    import shutil
    from pathlib import Path
    if intr is None:
        return []
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rec = {"source": intr.source, "serial": intr.serial, "camera": intr.camera,
           "graded_pass": bool(intr.graded_pass), "warning": intr.warning,
           "image_resolution": {"width": int(intr.width), "height": int(intr.height)},
           "date": intr.date.isoformat(timespec="seconds") if intr.date else "", "date_what": intr.date_what,
           "camera_matrix": {"rows": 3, "cols": 3, "data": [float(v) for v in np.asarray(intr.K, float).ravel()]},
           "dist_coeffs": {"order": "k1 k2 p1 p2 k3",
                           "data": [float(v) for v in np.asarray(intr.D, float).ravel()[:5]]},
           "copied_file": os.path.basename(intr.path) if intr.path else ""}
    out = [folder / "lens_used.yaml"]
    out[0].write_text(yaml.safe_dump(rec, sort_keys=False, allow_unicode=True), encoding="utf-8")
    src = Path(intr.path) if intr.path else None
    if src is not None and src.is_file():
        files = [src]
        if src.suffix.lower() in (".yaml", ".yml"):
            from src.previous_runs import report_of         # its PDF report (new lens layout or old)
            rep = report_of(src)
            files += [rep] if rep is not None else []
        for p in files:
            if p.is_file():
                shutil.copy2(p, folder / p.name)
                out.append(folder / p.name)
    return out


def _camera(name: str) -> str:
    from src.van_scan import camera_from_name
    name = (name or "").strip()
    return camera_from_name(name) or name


def from_run(run, serial: str, camera: str = "") -> Intrinsic | None:
    g = getattr(run, "grade", None)
    if run is None or run.cal is None or g is None or getattr(run, "error", ""):
        return None
    K, D = run.cal.camera_matrix.copy(), run.cal.dist_coeffs.ravel()[:5].copy()
    from src.utils import FROM_FOLDER, photos_taken
    w, h = (tuple(run.cal.image_size) + (0, 0))[:2] if getattr(run.cal, "image_size", None) is not None else (0, 0)
    first, _last, how = photos_taken(run.folder)
    extra = dict(width=int(w), height=int(h), date=first, camera=_camera(camera),
                 date_what="Lens photos taken" if how == FROM_FOLDER else "Lens photo files dated (may be the copy date)")
    if g.passed:
        return Intrinsic(K, D, serial, f"Load Intrinsic this session: {run.folder} (PASS)", True, **extra)
    return Intrinsic(K, D, serial, f"Load Intrinsic this session: {run.folder} (NOT PASSED)", False,
                     f"The lens did not pass its own check ({g.headline}). Usable for now; redo the lens.", **extra)


def _when(text):
    try:
        return datetime.fromisoformat(str(text).strip()[:19])
    except ValueError:
        return None


def from_file(path: str) -> Intrinsic:
    name = os.path.basename(path)
    not_passed = name.upper().startswith("NOT_PASSED_")
    if name.lower().endswith((".yaml", ".yml")):
        d = yaml.safe_load(open(path, encoding="utf-8"))
        g = d.get("grade") or {}
        K = np.array(d["camera_matrix"]["data"], float).reshape(3, 3)
        D = np.array(d["dist_coeffs"]["data"], float).ravel()[:5]
        serial = str(d.get("serial_number", ""))
        res = d.get("image_resolution") or {}
        pt = d.get("photos_taken") or {}
        taken = _when(pt.get("first", ""))
        from src.utils import FROM_FOLDER
        what = ("Lens photos taken" if pt.get("from") == FROM_FOLDER
                else "Lens photo files dated (may be the copy date)")
        extra = dict(width=int(res.get("width") or 0), height=int(res.get("height") or 0),
                     camera=_camera(str(d.get("camera_role") or "")),
                     date=taken or _when(d.get("calibration_datetime", "")),
                     date_what=what if taken else "Lens worked out on")
        if g and g.get("passed") and not not_passed:
            return Intrinsic(K, D, serial, f"{path} (PASS)", True, path=path, **extra)
        if g:
            return Intrinsic(K, D, serial, f"{path} (NOT PASSED)", False,
                             f"The lens did not pass its own check ({g.get('headline', '')}). "
                             "Usable for now; redo the lens.", path=path, **extra)
        return Intrinsic(K, D, serial, f"{path} (no grade)", False,
                         "The lens file has no grade from this app. Usable for now; redo the lens.", path=path, **extra)
    if name.lower().endswith(".xml"):
        from src.van_scan import read_filed_xml
        f = read_filed_xml(path)
        if f is None:
            raise ValueError(f"{name} is not an intrinsic XML this app can read.")
        K = np.array([[f["fx"], 0, f["cx"]], [0, f["fy"], f["cy"]], [0, 0, 1.0]])
        D = np.array([f["k1"], f["k2"], f["p1"], f["p2"], f["k3"]])
        m = re.search(r"_(\d+)_intrinsic_cal\.xml$", name, re.I)
        from src.van_scan import _XML_RE
        mc = _XML_RE.search(name)
        why = ("The lens file is marked NOT_PASSED." if not_passed
               else "The lens file was not graded by this app.")
        import xml.etree.ElementTree as ET
        try:
            when = _when(ET.parse(path).getroot().findtext("CalibrationDate") or "")
        except Exception:  # noqa: BLE001
            when = None
        return Intrinsic(K, D, m.group(1) if m else "", f"{path} ({'NOT PASSED' if not_passed else 'not graded by this app'})",
                         False, why + " Usable for now; redo the lens.",
                         width=int(f["width"]), height=int(f["height"]), date=when, date_what="Lens calibrated",
                         camera=_camera(mc.group("cam")) if mc else "", path=path)
    raise ValueError("Pick a lens result.yaml (in a …_Lens_<date>\\Details folder), "
                     "an older CAL_*.yaml, or an *_intrinsic_cal.xml file.")
