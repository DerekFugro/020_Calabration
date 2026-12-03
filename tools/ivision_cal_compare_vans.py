"""ivision_cal_compare_vans.py - the iVision .cal exporter against the old GCP tool's own .cal files.

    .venv\\Scripts\\python.exe tools\\ivision_cal_compare_vans.py [--data <folder with <VAN>_*\\>] [--out <folder>]

For each van folder (Images\\Static\\<camera>\\<setup>\\, Posdata\\export_*.txt, Calibration\\*.cal):
copies the camera folders (never runs on the original), solves each camera with this app (lens =
the PG interior RWC beside the photos, as the old tool used), puts every setup in the van with the
post-processed POS (the van parked at that setup: found by position near the ARAN csv position and
by time near the folder time), and writes the .cal numbers both ways (normal and _newLeverArms) next to
the old tool's .cal.  The old tool re-tuned the lens in its solve; that alone moved ARAN71 ROW by
up to 0.03 deg and 13 mm (docs/ivision_cal/convention.md).
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import multiprocessing
import os
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
STEP = 20                       # keep every 20th POS row (200 Hz -> 10 Hz)


def utc_offset_h(d: datetime) -> int:
    """US Eastern: EDT (UTC-4) from the 2nd Sunday in March to the 1st Sunday in November."""
    def nth_sunday(y, m, n):
        x = datetime(y, m, 1)
        x += timedelta(days=(6 - x.weekday()) % 7)
        return x + timedelta(weeks=n - 1)
    return 4 if nth_sunday(d.year, 3, 2) <= d < nth_sunday(d.year, 11, 1) else 5


def gps_sow(local: datetime) -> float:
    utc = local + timedelta(hours=utc_offset_h(local))
    sunday = (utc - timedelta(days=(utc.weekday() + 1) % 7)).replace(hour=0, minute=0, second=0, microsecond=0)
    return (utc - sunday).total_seconds() + 18


def read_pos(van_dir: Path, lat0: float, lon0: float) -> np.ndarray:
    """POS rows near the site (within ~400 m), every STEP-th row: the 20 export columns."""
    out = []
    for f in sorted((van_dir / "Posdata").glob("export*.txt")):
        with open(f) as fh:
            for i, ln in enumerate(fh):
                if i % STEP:
                    continue
                t = ln.split()
                if len(t) != 20:
                    continue
                try:
                    r = [float(x) for x in t]
                except ValueError:
                    continue
                if abs(r[5] - lat0) < 0.004 and abs(r[6] - lon0) < 0.005:
                    out.append(r)
    return np.array(out)


def parked_pose(P: np.ndarray, lat, lon, t_guess, window_s=300.0, longest=False):
    """The POS while parked at this setup: stationary rows within 2.5 m of the csv position.
    longest=False: the stretch closest in time to t_guess (folder time + the van's clock offset).
    longest=True: the longest such stretch within window_s (used to measure the clock offset)."""
    from src.extrinsic.oldschool import VanPose
    m_lat = 111_000.0
    m_lon = 111_000.0 * math.cos(math.radians(lat))
    dist = np.hypot((P[:, 5] - lat) * m_lat, (P[:, 6] - lon) * m_lon)
    speed = np.hypot(P[:, 11], P[:, 12])
    ok = (dist < 2.5) & (speed < 0.05) & (np.abs(P[:, 0] - t_guess) < window_s)
    if ok.sum() < 20:
        return None, None
    idx = np.where(ok)[0]
    # split into stretches (gaps > 10 s)
    breaks = np.where(np.diff(P[idx, 0]) > 10)[0]
    parts = np.split(idx, breaks + 1)
    parts = [p for p in parts if len(p) >= 20]
    if not parts:
        return None, None
    if longest:
        best = max(parts, key=len)
    else:
        best = min(parts, key=lambda p: abs(np.median(P[p, 0]) - t_guess))
    r = np.median(P[best], axis=0)
    hd = np.degrees(np.angle(np.mean(np.exp(1j * np.radians(P[best, 10]))))) % 360
    info = dict(t=float(r[0]), dt_s=float(r[0] - t_guess), n=len(best), dist_m=float(np.median(dist[best])))
    return VanPose(roll=r[8], pitch=r[9], heading=hd, lat=r[5], lon=r[6], elevation=r[4],
                   gps_status="sbet", rows=len(best), spread_deg=0.0, source="pos", elevation_unit="m"), info


def rwc_lens(cam_dir: Path):
    v = sorted(cam_dir.glob("PGInteriorCalibration*.RWC"))[-1].read_text().splitlines()[1].split(",")
    f, cx, cy = float(v[3]), float(v[6]), float(v[7])
    K = np.array([[f, 0, cx], [0, f, cy], [0, 0, 1.0]])
    D = np.array([float(v[8]), float(v[9]), float(v[11]), float(v[12]), float(v[10])])
    return K, D


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=r"F:\AranApps\Surveyor\OLD Docs\TestData\LA25")
    ap.add_argument("--out", default=r"F:\AranApps\SurveyorTest_iVision")
    a = ap.parse_args()
    sys.path.insert(0, str(ROOT))
    from src.extrinsic import ivision_cal
    from src.extrinsic.control import load_site
    from src.extrinsic.oldschool import scan_old_school
    from src.extrinsic.run import run_camera
    from src.extrinsic.solve import in_van, rot_mean

    run = Path(a.out) / datetime.now().strftime("Vans_%Y%m%d_%H%M%S")
    run.mkdir(parents=True)
    lines, table = [], []

    def say(*x):
        t = " ".join(str(v) for v in x)
        print(t, flush=True); lines.append(t)

    site = load_site("Richmond")
    keys = ("heading", "pitch", "roll", "right", "forward", "up")
    jkeys = ("HeadingOffset", "PitchOffset", "RollOffset", "RightLeverArm", "ForwardLeverArm", "UpLeverArm")
    for van_dir in sorted(Path(a.data).iterdir()):
        if not (van_dir / "Posdata").is_dir():
            continue
        van = van_dir.name.split("_")[0]
        say(f"\n##### {van}  ({van_dir})")
        # the van PC clock vs GPS time: the longest parked stretch at each setup's csv position
        # within +-2 h of its folder time; the median offset is used for every setup (ARAN59 was ~1 h off)
        from src.extrinsic.oldschool import read_van_pose
        csvs = [c for c in glob.glob(str(van_dir / "Images" / "Static" / "*" / "2*" / "*.csv"))]
        v0 = read_van_pose(csvs[0])
        P = read_pos(van_dir, v0.lat, v0.lon)
        say(f"POS rows near the site: {len(P)} (every {STEP}th)")
        dts = []
        for c in csvs:
            vp = read_van_pose(c)
            name = Path(c).parent.name
            if vp is None:
                continue
            _sp, inf = parked_pose(P, vp.lat, vp.lon, gps_sow(datetime.strptime(name[:15], "%Y%m%d.%H%M%S")),
                                   window_s=7200, longest=True)
            if inf and inf["n"] > 300:
                dts.append(inf["dt_s"])
        clock = float(np.median(dts)) if dts else 0.0
        say(f"PC clock vs GPS: {clock:+.0f} s (median of {len(dts)} setups; spread "
            f"{(np.ptp(dts) if dts else 0):.0f} s)")
        for cal in sorted((van_dir / "Calibration").glob("*.cal")):
            ref = json.loads(cal.read_text(encoding="utf-8-sig"))["CameraPosition"]
            cam = ref["CameraName"]
            src = van_dir / "Images" / "Static" / cam
            dst = run / van_dir.name / cam
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("*.db"))
            cs = scan_old_school(str(dst))[0]
            K, D = rwc_lens(dst)
            say(f"\n=== {van} {cam} serial {ref['SerialNumber']}: {len(cs.setups)} setups")
            res = run_camera(cs, site, K, D)
            say(f"App grade: {res.headline} {'; '.join(res.reasons)}")
            Rs = []
            for sr in res.setups:
                s = sr.setup
                if s.van is None:
                    say(f"  {s.name}: no csv pose"); sr.passed = False; continue
                t_guess = gps_sow(datetime.strptime(s.name[:15], "%Y%m%d.%H%M%S")) + clock
                sp, info = parked_pose(P, s.van.lat, s.van.lon, t_guess)
                probs = "; ".join(p for p in sr.problems if not p.startswith("target "))
                if sp is None:
                    say(f"  {s.name}: no parked POS found near the csv position ({probs or 'solve ok'})")
                    sr.passed = False; continue
                if sr.solve is None:
                    say(f"  {s.name}: not solved ({probs})"); continue
                when = datetime.strptime(s.name[:8], "%Y%m%d").date()
                s.van = sp
                in_van(sr.solve, sp, site, when)
                say(f"  {s.name}: {sr.solve.n_points} targets, miss {sr.solve.loo_rms_mm:.1f} mm, "
                    f"{'used' if sr.passed else 'not used'}; POS {info['n']} rows, {info['dist_m']:.2f} m from csv, "
                    f"gps {info['t']:.1f}, off guess {info['dt_s']:+.0f} s" + (f"  ({probs})" if probs else ""))
                if sr.passed:
                    Rs.append(sr.solve.R_bc)
            if not Rs:
                say("  nothing to compare"); continue
            res.R_bc = rot_mean(Rs)
            old_v = ivision_cal.cal_values(res, site)                  # the normal .cal (old tool's way)
            main_v = ivision_cal.cal_values(res, site, old_up=False)   # _newLeverArms
            old_ref = [ref[k] for k in jkeys]
            say("                     " + "  ".join(f"{k:>8s}" for k in keys))
            say("old tool .cal        " + "  ".join(f"{x:8.3f}" for x in old_ref))
            for tag, v in (("new normal .cal     ", old_v), ("new _newLeverArms   ", main_v)):
                vals = [v[k] for k in keys]
                say(tag + " " + "  ".join(f"{x:8.3f}" for x in vals)
                    + "   diff " + " ".join(f"{x - y:+.3f}" for x, y in zip(vals, old_ref)))
            table.append(dict(van=van, camera=cam, setups=len(Rs), old=old_ref,
                              main=[main_v[k] for k in keys], oldstyle=[old_v[k] for k in keys]))
    if table:
        say("\n##### Summary: normal .cal minus old tool .cal (should be near 0), _newLeverArms minus old tool")
        say(f"{'van camera':22s} n   " + " ".join(f"{k[:5]:>6s}" for k in keys) + "  |  " + " ".join(f"{k[:5]:>6s}" for k in keys))
        for t in table:
            d1 = np.array(t["oldstyle"]) - np.array(t["old"])
            d2 = np.array(t["main"]) - np.array(t["old"])
            say(f"{t['van'] + ' ' + t['camera']:22s} {t['setups']}   " + " ".join(f"{x:+6.3f}" for x in d1)
                + "  |  " + " ".join(f"{x:+6.3f}" for x in d2))
    (run / "SUMMARY.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (run / "summary.json").write_text(json.dumps(table, indent=1), encoding="utf-8")
    say(f"\nWritten: {run / 'SUMMARY.txt'}")
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
