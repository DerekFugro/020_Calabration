"""ivision_cal_compare.py - iVision .cal plan, Phase 2: does the new app give the old tool's answer?

    .venv\\Scripts\\python.exe tools\\ivision_cal_compare.py --data <ARAN71_20230312> --out <folder>

Copies the ROW and ForwardRight camera folders of the old GCP tool's ARAN71 test data (never runs
on the original), solves them with this app (same lens as the old tool: its PG interior RWC) and
turns the result into .cal numbers (docs/ivision_cal/convention.md).  Each setup is put in the van
twice: with the ARAN csv pose (what the app uses) and with the post-processed POS (SBET, what the
old tool used), so pose differences and solve differences can be told apart.

Old tool numbers: AngleProbe "solve" mode (GcpCalApp/tools/AngleProbe), lens kept as given, the
same SBET export.  ForwardRight: the SBET covers only its first two setups, so the old tool used
those two.
"""

from __future__ import annotations

import argparse
import glob
import math
import multiprocessing
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent

# AngleProbe solve, estimate_intrinsic False (heading, pitch, roll deg; right, forward, up m)
OLD = {"ROW": dict(setups=None, hpr=(-4.7673, -1.5490, 0.2315), rfu=(-0.0074, -2.0239, 1.8136)),
       "ForwardRight": dict(setups=("20230312.113123", "20230312.113358"),
                            hpr=(37.6422, -1.9819, -0.2458), rfu=(-0.2126, -2.1707, 2.0284))}
P = np.array([[0, 1, 0], [1, 0, 0], [0, 0, -1.0]])      # van FRD -> right, forward, up
Q = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0.0]])      # OpenCV camera -> Yaeccap camera


def cal_angles(R_bc):
    R = P @ R_bc @ Q.T
    p = math.degrees(math.asin(max(-1.0, min(1.0, R[2, 1]))))
    r = math.degrees(math.atan2(-R[2, 0], R[2, 2]))
    h = -math.degrees(math.atan2(-R[0, 1], R[1, 1]))
    return h, p, r


def gps_time(setup_name):
    """ARAN71 2023-03-12: folder time is EDT on a PC clock 222 s fast (fitted on ROW)."""
    t = setup_name.split(".")[1]
    return int(t[:2]) * 3600 + int(t[2:4]) * 60 + int(t[4:]) + 4 * 3600 + 18 - 222


def read_sbet(data):
    rows = []
    with open(glob.glob(os.path.join(data, "Posdata", "**", "export*.txt"), recursive=True)[0]) as fh:
        for ln in fh:
            t = ln.split()
            if len(t) == 20:
                try:
                    rows.append([float(x) for x in t])
                except ValueError:
                    pass
    return np.array(rows)


def sbet_pose(S, name):
    from src.extrinsic.oldschool import VanPose
    g = gps_time(name)
    k = int(np.argmin(abs(S[:, 0] - g)))
    if abs(S[k, 0] - g) > 1:
        return None, None
    r = S[k]
    return VanPose(roll=r[8], pitch=r[9], heading=r[10] % 360, lat=r[5], lon=r[6], elevation=r[4],
                   gps_status="sbet", rows=1, spread_deg=0.0, source="pos", elevation_unit="m"), r[4]


def lever_rfu(sol, van, h_ell, site, when):
    """Camera minus the POS point in the van frame (right, forward, up), heights ellipsoidal."""
    from src.extrinsic.geo import latlon_to_grid_m, true_north_in_grid_deg
    from src.extrinsic.solve import ENU2NED, rot_zyx
    corr = true_north_in_grid_deg(van.lat, van.lon, site.crs, when)
    R_nb = rot_zyx(van.heading + corr, van.pitch, van.roll)
    e, n = latlon_to_grid_m(van.lat, van.lon, site.crs, when)
    from pyproj import Transformer
    from src.extrinsic.geo import decimal_year
    # SBET heights are WGS84 (ITRF); the control is NAD83(2011) + NAVD88: about 1.3 m apart here
    _lo, _la, h83, _t = Transformer.from_crs(7912, 6319, always_xy=True).transform(
        van.lon, van.lat, h_ell, decimal_year(when))
    cam = np.array(sol.cam_enh, float)
    d = cam - np.array([e, n, h83 - site.geoid_n_m])            # NAVD88 H = h - N
    return P @ (R_nb.T @ (ENU2NED @ d))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=r"F:\GCPCalibrationtool\fugro.acs.calibration.gcp\TestInput\ARAN71_20230312")
    ap.add_argument("--out", default=r"F:\AranApps\SurveyorTest_iVision")
    a = ap.parse_args()
    sys.path.insert(0, str(ROOT))
    from src.extrinsic.control import load_site
    from src.extrinsic.oldschool import scan_old_school
    from src.extrinsic.run import run_camera
    from src.extrinsic.solve import in_van, rot_mean

    run = Path(a.out) / datetime.now().strftime("Compare_%Y%m%d_%H%M%S")
    lines = []

    def say(*x):
        t = " ".join(str(v) for v in x)
        print(t, flush=True); lines.append(t)

    site = load_site("Richmond")
    S = read_sbet(a.data)
    say(f"Data: {a.data}\nCopy: {run}\nSBET GPS time {S[0, 0]:.0f}-{S[-1, 0]:.0f}")
    for cam, old in OLD.items():
        src_dir = Path(a.data) / "Images" / "Static" / cam
        dst = run / "ARAN71_20230312" / cam
        shutil.copytree(src_dir, dst)
        rwc = sorted(dst.glob("PGInteriorCalibration*.RWC"))[-1]
        v = rwc.read_text().splitlines()[1].split(",")
        f, cx, cy = float(v[3]), float(v[6]), float(v[7])
        K = np.array([[f, 0, cx], [0, f, cy], [0, 0, 1.0]])
        D = np.array([float(v[8]), float(v[9]), float(v[11]), float(v[12]), float(v[10])])   # k1 k2 p1 p2 k3
        cs = [c for c in scan_old_school(str(dst))][0]
        say(f"\n=== {cam}: {len(cs.setups)} setups, lens {rwc.name} (f {f:.2f}, c {cx:.1f} {cy:.1f})")
        res = run_camera(cs, site, K, D, progress_cb=None)
        say(f"App grade: {res.headline} {'; '.join(res.reasons)}")
        per = {"csv": [], "sbet": []}
        levs = []
        for sr in res.setups:
            name = sr.setup.name
            probs = "; ".join(p for p in sr.problems if not p.startswith("target "))
            if sr.solve is None:
                say(f"  {name}: not solved ({probs})"); continue
            when = sr.setup.when.date() if sr.setup.when else datetime.strptime(name[:8], "%Y%m%d").date()
            Rc = sr.solve.R_bc.copy()                            # put in the van with the ARAN csv pose
            hc = cal_angles(Rc)
            line = (f"  {name}: {sr.solve.n_points} targets, miss {sr.solve.loo_rms_mm:.1f} mm, "
                    f"{'used' if sr.passed else 'not used'}"
                    f" | csv pose h {hc[0]:8.3f} p {hc[1]:7.3f} r {hc[2]:7.3f}")
            sp, h_ell = sbet_pose(S, name)
            if sp is not None:
                in_van(sr.solve, sp, site, when)
                hs = cal_angles(sr.solve.R_bc)
                lv = lever_rfu(sr.solve, sp, h_ell, site, when)
                line += (f" | sbet pose h {hs[0]:8.3f} p {hs[1]:7.3f} r {hs[2]:7.3f}"
                         f" lever R {lv[0]:7.3f} F {lv[1]:7.3f} U {lv[2]:6.3f}")
                if sr.passed and (old["setups"] is None or name in old["setups"]):
                    per["sbet"].append(sr.solve.R_bc.copy()); levs.append(lv)
            if sr.passed and (old["setups"] is None or name in old["setups"]):
                per["csv"].append(Rc)
            say(line + (f"  ({probs})" if probs else ""))
        say(f"Old tool (lens kept):       h {old['hpr'][0]:8.3f} p {old['hpr'][1]:7.3f} r {old['hpr'][2]:7.3f}"
            f"  R {old['rfu'][0]:7.3f} F {old['rfu'][1]:7.3f} U {old['rfu'][2]:6.3f}")
        if per["csv"]:
            h = cal_angles(rot_mean(per["csv"]))
            say(f"App, ARAN csv pose ({len(per['csv'])}):    h {h[0]:8.3f} p {h[1]:7.3f} r {h[2]:7.3f}"
                f"   diff h {h[0] - old['hpr'][0]:+.3f} p {h[1] - old['hpr'][1]:+.3f} r {h[2] - old['hpr'][2]:+.3f}")
        if per["sbet"]:
            h = cal_angles(rot_mean(per["sbet"]))
            L = np.mean(levs, axis=0)
            say(f"App, SBET pose ({len(per['sbet'])}):        h {h[0]:8.3f} p {h[1]:7.3f} r {h[2]:7.3f}"
                f"  R {L[0]:7.3f} F {L[1]:7.3f} U {L[2]:6.3f}"
                f"   diff h {h[0] - old['hpr'][0]:+.3f} p {h[1] - old['hpr'][1]:+.3f} r {h[2] - old['hpr'][2]:+.3f}"
                f"  R {L[0] - old['rfu'][0]:+.3f} F {L[1] - old['rfu'][1]:+.3f} U {L[2] - old['rfu'][2]:+.3f}")
        if per["sbet"]:
            # the exporter itself, fed the SBET poses: main .cal and the old-tool-style copy
            from src.extrinsic import ivision_cal
            keep_R = res.R_bc
            for sr in res.setups:
                sp, _h = sbet_pose(S, sr.setup.name)
                if sp is None or (old["setups"] is not None and sr.setup.name not in old["setups"]):
                    sr.passed = False
                else:
                    sr.setup.van = sp
            res.R_bc = rot_mean(per["sbet"])
            for tag, kw in (("exporter, normal .cal ", {}),
                            ("exporter, _newLeverArms", dict(old_up=False)),
                            ("true-north record     ", dict(grid_heading=False, old_up=False))):
                v = ivision_cal.cal_values(res, site, **kw)
                say(f"{tag}:     h {v['heading']:8.3f} p {v['pitch']:7.3f} r {v['roll']:7.3f}"
                    f"  R {v['right']:7.3f} F {v['forward']:7.3f} U {v['up']:6.3f}"
                    f"   diff h {v['heading'] - old['hpr'][0]:+.3f} p {v['pitch'] - old['hpr'][1]:+.3f}"
                    f" r {v['roll'] - old['hpr'][2]:+.3f}  R {v['right'] - old['rfu'][0]:+.3f}"
                    f" F {v['forward'] - old['rfu'][1]:+.3f} U {v['up'] - old['rfu'][2]:+.3f}")
            res.R_bc = keep_R
        if res.R_bc is not None:
            h = cal_angles(res.R_bc)
            say(f"App as it is (all setups it used, csv pose): h {h[0]:8.3f} p {h[1]:7.3f} r {h[2]:7.3f}"
                f"  lever F {res.lever_frd[0]:.3f} R {res.lever_frd[1]:.3f}, height above pavement {res.up_ground_m:.3f}")
    (run / "SUMMARY.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    say(f"\nWritten: {run / 'SUMMARY.txt'}")
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
