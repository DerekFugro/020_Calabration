"""oldschool.py — find Old School setups and read what each one holds.

<van Old School folder>/<camera>/<setup timestamp>/
    *.jpg (or .bmp)        the photo (the .bmp is a decoded copy of the .jpg)
    *.EOP                  ignored: the app finds the targets itself and writes its own EOP
    ReviewData_*.csv or *Processed*.csv   the van's Applanix values while parked
    *.gcp                  ignored: the site control file is used instead
<camera>/PGExteriorCalibration*.RWC, PGInteriorCalibration*.RWC   old exe results (compare)

SurveyorCapture's Old School mode (Phase 8, 2026-11-15) makes
ExtrinsicAran<XX>_<date time>/<camera>/Position<N>/
    <camera>_<time>.jpg x 5   the photo used is the sharpest (the log's best_photo)
    NN_<camera>_Position<N>.csv   the POS logger's 1 minute: lat_deg, lon_deg, height_m
                           (ellipsoidal, METRES), roll_deg, pitch_deg, heading_deg ... used as
                           they are (Derek); the date comes from the log, not the folder name
    CAPTURE_*.json         Capture's log with the position's rating: NOT PASSED is left out

After the POS app's post-processing (PPK) a position folder also holds
    NN_<camera>_Position<N>.csv.old         the real-time CSV, kept; the .csv is post-processed
    NN_<camera>_Position<N>_PPK_report.html  "Fixed during this stop 99% (fixed)" / "34% (float)"
Only latitude, longitude and height change; roll, pitch, heading stay real-time.  Each setup's
`ppk` says which it is (Derek, 2026-12-08: show it in Load Extrinsic).

Setups in folders named DO NOT USE, Bad, or with "(do not use)" are skipped.
"""

from __future__ import annotations

import csv
import glob
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from src.van_scan import camera_from_name, van_from_path

# "do not use", "Do_Not_Use", "Don't Use", "Dont Use", or a folder called Bad
SKIP_RE = re.compile(r"do(?:[\s_]*not|n['\u2019]?t)[\s_]*use|(^|[\\/])bad([\\/]|$)", re.I)


@dataclass
class VanPose:
    roll: float
    pitch: float
    heading: float          # true north, deg
    lat: float
    lon: float
    elevation: float        # as written in the csv (units / datum: see report)
    gps_status: str
    rows: int
    spread_deg: float       # largest attitude spread while parked
    source: str = "aran"    # "aran" (ReviewData / Processed csv) or "pos" (the POS logger's csv)
    elevation_unit: str = "ft"   # ARAN csvs: feet; the POS logger: metres (ellipsoidal)
    heading_spread_deg: float = 0.0   # heading wander while parked (logged only)


@dataclass
class Setup:
    folder: str
    name: str
    photo: str = ""
    photo_id: int = 0
    pose_csv: str = ""
    van: VanPose | None = None
    problems: list = field(default_factory=list)
    when: datetime | None = None    # when the photo was taken (Capture's log); None = from the name
    left_out: str = ""              # why the solve skips it (e.g. rated NOT PASSED when collected)
    capture_camera: str = ""        # camera and serial from Capture's log ('' for old ARAN folders)
    capture_serial: str = ""
    capture_van: str = ""
    ppk: dict = field(default_factory=dict)   # ppk_state() of the POS CSV; {} for ARAN csvs


@dataclass
class CameraSetups:
    folder: str
    camera: str
    van: str
    setups: list = field(default_factory=list)
    old_exterior_rwc: str = ""
    old_interior_rwc: str = ""

    def from_capture(self) -> tuple[str, str]:
        """(camera, serial) from Capture's logs when every position agrees; '' where they don't
        or there is no log (old ARAN folders).  Derek 2026-12-07: our own data fills the top bar."""
        cams = {camera_from_name(s.capture_camera) or s.capture_camera for s in self.setups if s.capture_camera}
        sers = {s.capture_serial for s in self.setups if s.capture_serial}
        return (next(iter(cams)) if len(cams) == 1 else "", next(iter(sers)) if len(sers) == 1 else "")

    def van_from_files(self) -> str:
        """The van from Capture's logs when they agree, else from the folder names ('' if neither says)."""
        vans = {s.capture_van.upper() for s in self.setups if s.capture_van}
        return next(iter(vans)) if len(vans) == 1 else self.van


def _first_col(header, name):
    for i, h in enumerate(header):
        if h.strip().lower() == name.lower():
            return i
    return None


# ARAN csv column -> the POS logger's column for the same value
POS_COLS = {"Roll": "roll_deg", "Pitch": "pitch_deg", "Heading": "heading_deg", "Latitude": "lat_deg",
            "Longitude": "lon_deg", "Elevation": "height_m", "GPS Status": "align_status"}


def read_van_pose(path: str) -> VanPose | None:
    with open(path, newline="", encoding="utf-8", errors="ignore") as fh:
        rd = csv.reader(fh)
        hdr = next(rd, None)
        if not hdr:
            return None
        pos = _first_col(hdr, "lat_deg") is not None and _first_col(hdr, "Latitude") is None
        cols = {k: _first_col(hdr, POS_COLS[k] if pos else k) for k in POS_COLS}
        if any(cols[k] is None for k in ("Roll", "Pitch", "Heading", "Latitude", "Longitude")):
            return None
        vals, status = [], []
        for row in rd:
            try:
                vals.append([float(row[cols[k]]) for k in ("Roll", "Pitch", "Heading", "Latitude", "Longitude")]
                            + [float(row[cols["Elevation"]]) if cols["Elevation"] is not None else np.nan])
                if cols["GPS Status"] is not None:
                    status.append(row[cols["GPS Status"]].strip())
            except (ValueError, IndexError):
                continue
    if not vals:
        return None
    a = np.array(vals)
    if not pos:
        # ARAN ReviewData Roll and Pitch are percent slope (100 * tan(angle)), not degrees.
        # ARAN71 2023-03-12, 6 positions: atan(x/100) matches the post-processed POS within
        # 0.03 deg; read as degrees they were up to 1.8x too big.  The POS logger writes degrees.
        a[:, :2] = np.degrees(np.arctan(a[:, :2] / 100.0))
        # The ARAN Heading read 0.75-0.9 deg above the post-processed POS heading on the same
        # positions (not a units issue; cause not known yet).  Used as it is.
    hd = a[:, 2]
    hd_c = np.degrees(np.angle(np.mean(np.exp(1j * np.radians(hd)))))      # circular mean
    hd_dev = (hd - hd_c + 180) % 360 - 180
    # The POS heading wanders on a parked van (ARAN59 2026-11-15: 0.1-0.2 deg in 5 min while the
    # position stayed within 2 cm): for POS data "moved" is roll / pitch only and the heading
    # wander is kept apart (Derek: log it, never fail on it).  The mean over the logging is used.
    hd_spread = float(np.ptp(hd_dev))
    tilt = float(max(np.ptp(a[:, 0]), np.ptp(a[:, 1])))
    spread = tilt if pos else max(tilt, hd_spread)
    med = np.median(a, axis=0)
    st = max(set(status), key=status.count) if status else ""
    return VanPose(roll=float(med[0]), pitch=float(med[1]), heading=float(hd_c % 360),
                   lat=float(med[3]), lon=float(med[4]), elevation=float(med[5]),
                   gps_status=st, rows=len(a), spread_deg=spread,
                   source="pos" if pos else "aran", elevation_unit="m" if pos else "ft",
                   heading_spread_deg=hd_spread)


def _capture_log(folder: str) -> dict:
    """Capture's log in a Position folder (the newest one that has an old_school part), else {}."""
    for p in sorted(glob.glob(os.path.join(folder, "CAPTURE_*.json")), reverse=True):
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and isinstance(d.get("old_school"), dict):
            return d
    return {}


def setup_key(name: str):
    """Position2 before Position10; other names as they are."""
    m = re.fullmatch(r"(?i)position(\d+)", name)
    return (0, int(m.group(1)), "") if m else (1, 0, name)


def _setup(folder: str) -> Setup:
    s = Setup(folder=folder, name=os.path.basename(folder))
    jpg = sorted(glob.glob(os.path.join(folder, "*.jpg")) + glob.glob(os.path.join(folder, "*.jpeg")))
    bmp = sorted(glob.glob(os.path.join(folder, "*.bmp")))
    s.photo = (jpg or bmp or [""])[0]
    log = _capture_log(folder)
    if log:
        osd = log["old_school"]
        s.capture_camera = str(osd.get("camera") or log.get("camera") or "").strip()
        s.capture_serial = str(osd.get("serial") or log.get("serial") or "").strip()
        s.capture_van = str(log.get("van") or "").strip()
        best = (osd.get("rating") or {}).get("best_photo") or ""
        if best and os.path.isfile(os.path.join(folder, best)):
            s.photo = os.path.join(folder, best)
        try:
            s.when = datetime.fromisoformat(str(log.get("started", "")))
        except ValueError:
            pass
        rating = osd.get("rating") or {}
        if rating.get("passed") is False:
            why = "; ".join(rating.get("reasons") or []) or "no reason given"
            s.left_out = f"rated NOT PASSED when collected ({why})"
    if s.photo:
        try:
            s.photo_id = int(os.path.splitext(os.path.basename(s.photo))[0])
        except ValueError:
            pass
    else:
        s.problems.append("no photo")
    csvs = (glob.glob(os.path.join(folder, "*Processed*.csv")) + glob.glob(os.path.join(folder, "ReviewData*.csv"))
            + sorted(glob.glob(os.path.join(folder, "*.csv"))))
    for c in csvs:                       # first csv that has the Applanix columns
        v = read_van_pose(c)
        if v is not None:
            s.pose_csv, s.van = c, v
            if getattr(v, "source", "") == "pos":
                s.ppk = ppk_state(c)
            break
    if s.van is None:
        s.problems.append("no van pose (ReviewData / Processed csv)")
    return s


_PPK_FIXED_RE = re.compile(r"Fixed during this stop\s*</th>\s*<td>\s*(\d+(?:\.\d+)?)\s*%\s*\((fixed|float)\)", re.I)
_PPK_ACC_RE = re.compile(r"Realistic accuracy[^<]*</th>\s*<td>\s*(\d+(?:\.\d+)?)\s*cm horizontal", re.I)


def ppk_state(csv_path: str) -> dict:
    """Was this POS mark CSV post-processed?  From the POS app's files beside it:
    {"state": "fixed" | "float" | "processed" (no report) | "realtime", "fixed_pct", "acc_cm"}."""
    if not csv_path:
        return {}
    if not os.path.isfile(csv_path + ".old"):
        return {"state": "realtime"}
    out = {"state": "processed"}
    rep = os.path.splitext(csv_path)[0] + "_PPK_report.html"
    try:
        with open(rep, encoding="utf-8", errors="replace") as fh:
            txt = fh.read()
    except OSError:
        return out
    m = _PPK_FIXED_RE.search(txt)
    if m:
        out.update(state=m.group(2).lower(), fixed_pct=float(m.group(1)))
    a = _PPK_ACC_RE.search(txt)
    if a:
        out["acc_cm"] = float(a.group(1))
    return out


def ppk_text(ppk: dict) -> str:
    """Short words for one position: 'PPK fixed 99%', 'PPK float (34% fixed, about 39 cm)', ..."""
    st = (ppk or {}).get("state", "")
    if st == "fixed":
        return f"PPK fixed {ppk.get('fixed_pct', 0):.0f}%"
    if st == "float":
        acc = f", about {ppk['acc_cm']:.0f} cm" if ppk.get("acc_cm") is not None else ""
        return f"PPK float ({ppk.get('fixed_pct', 0):.0f}% fixed{acc})"
    if st == "processed":
        return "PPK done (no report)"
    if st == "realtime":
        return "real-time POS (not post-processed)"
    return ""


def ppk_summary(setups) -> str:
    """For a camera: '' (no POS data), 'POS: real-time only (not post-processed)', or the counts
    of the positions the solve uses, e.g. 'PPK: 2 fixed, 3 float'."""
    used = [s for s in setups if s.ppk and not getattr(s, "left_out", "")]
    if not used:
        return ""
    n = {k: sum(1 for s in used if s.ppk.get("state") == k) for k in ("fixed", "float", "processed", "realtime")}
    if n["realtime"] == len(used):
        return "POS: real-time only (not post-processed)"
    parts = [f"{n['fixed']} fixed"] + ([f"{n['float']} float"] if n["float"] else []) \
        + ([f"{n['processed']} with no report"] if n["processed"] else []) \
        + ([f"{n['realtime']} real-time only"] if n["realtime"] else [])
    return "PPK: " + ", ".join(parts)


def scan_old_school(root: str) -> list[CameraSetups]:
    """Every camera folder under root that holds setup folders with a photo."""
    out = {}
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if not SKIP_RE.search(x)]
        if SKIP_RE.search(d):
            continue
        if not any(f.lower().endswith((".jpg", ".jpeg", ".bmp")) for f in files):
            continue
        if not any(f.lower().endswith(".csv") for f in files):     # the van pose file
            continue
        cam_dir = os.path.dirname(d)
        cam = camera_from_name(os.path.basename(cam_dir))
        cs = out.get(cam_dir)
        if cs is None:
            cs = CameraSetups(folder=cam_dir, camera=cam, van=van_from_path(cam_dir))
            ext = sorted(glob.glob(os.path.join(cam_dir, "PGExteriorCalibration*.RWC")))
            itr = sorted(glob.glob(os.path.join(cam_dir, "PGInteriorCalibration*.RWC")))
            cs.old_exterior_rwc = ext[-1] if ext else ""
            cs.old_interior_rwc = itr[-1] if itr else ""
            out[cam_dir] = cs
        cs.setups.append(_setup(d))
    for cs in out.values():
        cs.setups.sort(key=lambda s: setup_key(s.name))
    return sorted(out.values(), key=lambda c: (c.camera, c.folder))
