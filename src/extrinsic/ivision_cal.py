"""ivision_cal.py — the iVision .cal file (what RCC pushes to iVision), same layout as the old
GCP tool's (GcpCal.Core CalibrationParameters.cs).

    <Vehicle>_<Camera>_<Serial>_<yyyy-MM-dd-HH-mm-ss>-UTC.cal     (NOT_PASSED_ in front if not passed)

    <same name>_newLeverArms.cal                                   the same with this app's up lever arm

Conventions: docs/ivision_cal/convention.md.  Decisions (Derek, 2026-12-03):
  * The normal file matches the old GCP tool, which iVision was built and tested with: the old
    models work, so they stay until our own iVision test says otherwise.
      - heading the old tool's way: the POS true heading used as UTM grid heading (iVision chains
        the camera onto a UTM van pose with the POS heading as it is, so this is what fits it);
      - up lever arm with the old tool's control-height error (site.yaml old_tool_up_offset_m,
        -0.456 m at Richmond; a site without it gets this app's up, with a warning).
  * _newLeverArms: the same file with this app's up lever arm (the real camera height above the
    POS point) - for the iVision test.  Heading, pitch, roll as in the normal file.
  * The true-north heading is kept in the result's YAML only (no .cal gets it).
  * lens = the lens the camera was solved with, unchanged; CalibrationDate = Old School collection;
  * forward / right lever arms from the van's VBS GPS position (about ±0.3 m: warned).
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np

from src.extrinsic.solve import ENU2NED, rot_mean, rot_zyx

P = np.array([[0, 1, 0], [1, 0, 0], [0, 0, -1.0]])      # van forward, right, down -> right, forward, up
Q = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0.0]])      # OpenCV camera -> the old tool's camera axes
ARAN_FT = 0.3048                                         # ARAN ReviewData Elevation (ft, ellipsoid)

LEVER_WARNING = ("iVision .cal: forward / right lever arms come from the van's VBS GPS position "
                 "(about ±0.3 m).")
OLD_UP_NOTE = ("iVision .cal: the up lever arm is made the old GCP tool's way ({off:+.3f} m from its control "
               "heights at {site}), as iVision has been tested with. The real camera height above the POS point "
               "is in the _newLeverArms file.")
NEW_UP_NOTE = ("iVision .cal (_newLeverArms): the up lever arm is the real camera height above the POS point "
               "(site geoid {n:g} m, checked with NGS GEOID18). Use it for the iVision test; the normal file "
               "keeps the old tool's value.")
NO_OLD_UP = ("iVision .cal: the old tool's height error at {site} is not known (site.yaml old_tool_up_offset_m), "
             "so the normal file has this app's up lever arm too.")


def cal_angles(R_bc: np.ndarray) -> tuple[float, float, float]:
    """Heading, pitch, roll offsets (deg) as the .cal holds them, from R_bc (OpenCV camera -> van FRD)."""
    R = P @ R_bc @ Q.T
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, R[2, 1]))))
    roll = math.degrees(math.atan2(-R[2, 0], R[2, 2]))
    heading = -math.degrees(math.atan2(-R[0, 1], R[1, 1]))
    return heading, pitch, roll


def _when(sr) -> datetime | None:
    s = sr.setup
    if getattr(s, "when", None):
        return s.when
    for n, fmt in ((15, "%Y%m%d.%H%M%S"), (8, "%Y%m%d")):     # old ARAN setup folder names
        try:
            return datetime.strptime(s.name[:n], fmt)
        except ValueError:
            continue
    return None


def collected(cam) -> datetime | None:
    """When the camera's Old School photos were taken (the first setup used)."""
    ts = [t for t in (_when(sr) for sr in cam.setups if sr.solve is not None) if t is not None]
    return min(ts) if ts else None


def _van_h_nad83(van, when: date) -> float | None:
    """The van's GPS height as NAD83(2011) ellipsoid height (m); None if not known."""
    h = getattr(van, "elevation", float("nan"))
    if h is None or not math.isfinite(h):
        return None
    if getattr(van, "elevation_unit", "m") == "ft":
        h *= ARAN_FT
    from pyproj import Transformer
    from src.extrinsic.geo import decimal_year
    _lo, _la, h83, _t = Transformer.from_crs(7912, 6319, always_xy=True).transform(
        van.lon, van.lat, h, decimal_year(when))           # ITRF2014 -> NAD83(2011), about +1.3 m in VA
    return float(h83)


def _day(sr) -> date:
    t = _when(sr)
    return t.date() if t else date.today()


def utm_true_north_deg(lat: float, lon: float) -> float:
    """UTM grid azimuth (deg) of true north at lat, lon (WGS84 UTM zone of the point)."""
    from pyproj import Transformer
    zone = int((lon + 180) // 6) + 1
    t = Transformer.from_crs(4326, (32600 if lat >= 0 else 32700) + zone, always_xy=True)
    e0, n0 = t.transform(lon, lat)
    e1, n1 = t.transform(lon, lat + 1e-4)
    return float(np.degrees(np.arctan2(e1 - e0, n1 - n0)))


def _R_nb(van, site, when: date, old: bool = False) -> np.ndarray:
    """Van body -> site grid NED.  old=True copies the old GCP tool: it used the POS true heading
    as UTM grid heading, so its van is turned by the UTM grid angle (1.52 deg at Richmond)."""
    from src.extrinsic.geo import true_north_in_grid_deg
    corr = true_north_in_grid_deg(van.lat, van.lon, site.crs, when)
    if old:
        corr -= utm_true_north_deg(van.lat, van.lon)
    return rot_zyx(van.heading + corr, van.pitch, van.roll)


def setup_lever(sr, site, old: bool = False) -> np.ndarray | None:
    """Camera minus the POS point in the van frame: right, forward, up (m).  Up is nan without a height.

    old=True: the van turned the way the old GCP tool had it (see _R_nb)."""
    from src.extrinsic.geo import latlon_to_grid_m
    van, sol = sr.setup.van, sr.solve
    if van is None or sol is None:
        return None
    when = _day(sr)
    R_nb = _R_nb(van, site, when, old)
    e, n = latlon_to_grid_m(van.lat, van.lon, site.crs, when)
    cam = np.asarray(sol.cam_enh, float)
    h83 = _van_h_nad83(van, when)
    van_H = (h83 - site.geoid_n_m) if h83 is not None else cam[2]   # NAVD88 H = h - N
    out = P @ (R_nb.T @ (ENU2NED @ (cam - np.array([e, n, van_H]))))
    if h83 is None:
        out[2] = math.nan
    return out


def cal_values(cam, site, grid_heading: bool = True, old_up: bool = True) -> dict:
    """The CameraPosition numbers and the notes that go with them.

    Defaults = the normal .cal (the old GCP tool's way, see the module text).
    old_up=False: this app's up lever arm (the _newLeverArms file).
    grid_heading=False, old_up=False: the true-north numbers (kept in the YAML only)."""
    if cam.R_bc is None:
        raise ValueError("no camera place to write")
    used = [sr for sr in cam.setups if sr.passed and sr.solve is not None]
    old = grid_heading
    if old:
        dset = [sr for sr in used if getattr(sr, "counts_for_direction", False)] or used
        Rs = []
        for sr in dset:
            if sr.setup.van is None:
                continue
            when = _day(sr)
            R_nc = _R_nb(sr.setup.van, site, when) @ sr.solve.R_bc
            Rs.append(_R_nb(sr.setup.van, site, when, old=True).T @ R_nc)
        if not Rs:
            raise ValueError("no setup with a van position")
        h, p, r = cal_angles(rot_mean(Rs))
    else:
        h, p, r = cal_angles(cam.R_bc)
    levs = [(sr, lv) for sr in used if (lv := setup_lever(sr, site, old)) is not None]
    if not levs:
        raise ValueError("no setup with a van position")
    rf = np.mean([lv[:2] for _sr, lv in levs], axis=0)
    tall = [lv[2] for sr, lv in levs if getattr(sr, "counts_for_height", False) and math.isfinite(lv[2])]
    ups = tall or [lv[2] for _sr, lv in levs if math.isfinite(lv[2])]
    warnings = [LEVER_WARNING]
    if ups:
        up = float(np.mean(ups))
        if not old_up:
            warnings.append(NEW_UP_NOTE.format(n=site.geoid_n_m))
        elif site.old_tool_up_offset_m is not None:
            up += site.old_tool_up_offset_m
            warnings.append(OLD_UP_NOTE.format(off=site.old_tool_up_offset_m, site=site.name))
        else:
            warnings.append(NO_OLD_UP.format(site=site.name))
    else:
        up = float(cam.up_ground_m)
        warnings.append("iVision .cal: no van GPS height in the pose files, so the up lever arm is the camera "
                        "height above the pavement, not above the POS point. Do not push it to iVision as is.")
    if any(getattr(sr.setup.van, "source", "") == "aran" for sr, _lv in levs):
        warnings.append("iVision .cal: the van pose came from ARAN ReviewData csv files. On ARAN71 (2026-12-03) "
                        "their heading read 0.75-0.9 deg above the post-processed POS and their GPS heights "
                        "jumped 0.6 m between setups, so the lever arms came out 0.5-0.8 m off. Do not push "
                        "this .cal to iVision; collect with Capture's POS log.")
    return dict(heading=h, pitch=p, roll=r, right=float(rf[0]), forward=float(rf[1]), up=up,
                date=collected(cam), warnings=warnings)


def cal_text(cam, serial: str, values: dict, width: int, height: int) -> str:
    K, D = np.asarray(cam.K, float), np.asarray(cam.D, float).ravel()
    D = np.concatenate([D, np.zeros(max(0, 5 - D.size))])
    when = values["date"] or datetime.now()
    doc = {
        "CameraPosition": {
            "CameraName": cam.camera,
            "SerialNumber": str(serial),
            "CalibrationDate": when.strftime("%Y-%m-%dT%H:%M:%S"),
            "HeadingOffset": float(values["heading"]),
            "PitchOffset": float(values["pitch"]),
            "RollOffset": float(values["roll"]),
            "UpLeverArm": float(values["up"]),
            "ForwardLeverArm": float(values["forward"]),
            "RightLeverArm": float(values["right"]),
        },
        "CameraModel": {
            "Parameters": {
                "PixelWidth": int(width), "PixelHeight": int(height),
                "Cx": float(K[0, 2]), "Cy": float(K[1, 2]), "Fx": float(K[0, 0]), "Fy": float(K[1, 1]),
                "K1": float(D[0]), "K2": float(D[1]), "K3": float(D[4]), "P1": float(D[2]), "P2": float(D[3]),
            },
            "PixelWidth": int(width),
            "PixelHeight": int(height),
            "PixelCenter": f"{int(width) // 2},{int(height) // 2}",
        },
        "CalibrationStatistics": None,
    }
    return json.dumps(doc, indent=2)


def _photo_size(cam) -> tuple[int, int]:
    import cv2
    for sr in cam.setups:
        img = cv2.imread(sr.setup.photo) if getattr(sr.setup, "photo", "") else None
        if img is not None:
            return img.shape[1], img.shape[0]
    return 0, 0


NEW_LEVER_SUFFIX = "_newLeverArms"


def write_cal(cam, site, serial: str, intrinsic, out_dir, now: datetime | None = None,
              values: dict | None = None, suffix: str = "") -> Path:
    """Write the .cal into out_dir; NOT_PASSED_ in front when the camera did not pass;
    suffix (e.g. NEW_LEVER_SUFFIX) goes just before .cal."""
    values = values or cal_values(cam, site)
    w, h = (getattr(intrinsic, "width", 0), getattr(intrinsic, "height", 0)) if intrinsic else (0, 0)
    if not (w and h):
        w, h = _photo_size(cam)
    utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    pre = "" if cam.passed else "NOT_PASSED_"
    path = Path(out_dir) / f"{pre}{cam.van}_{cam.camera}_{serial}_{utc:%Y-%m-%d-%H-%M-%S}-UTC{suffix}.cal"
    path.write_text(cal_text(cam, serial, values, w, h), encoding="utf-8")
    return path
