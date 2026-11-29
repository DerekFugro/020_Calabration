"""oldschool_fulltest.py - Old School collection on the real van, van parked (Phase 8).

    .venv\\Scripts\\python.exe tools\\oldschool_fulltest.py [--positions 3] [--seconds 300]

Real SurveyorCapture (Old School mode), real cameras from the van database, real POS logger
(the installed POSProcessing.exe).  Driven like a crew would: for each camera, Save image at
each position and wait out the logging.  The van does not move, so every position is the same
spot: this checks that everything works and every file lands in the right place, not the
camera place.
Also checks: closing while a position logs asks first (answer No: nothing stops).
Then: the calibration app's Camera position screen opens each camera folder (no solve: no
targets here), and tools/oldschool_pos_check.py checks every photo and all the POS data.
Output: <out>\\FullTest_<date time>\\ (the site folder, screens, SUMMARY.txt).
App settings go to a file there, never the registry.
"""

from __future__ import annotations

import argparse
import multiprocessing
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POS_PY = Path(r"E:\DP\POSProcessor\.venv\Scripts\python.exe")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=r"E:\DP\SurveyorTest_OldSchool")
    ap.add_argument("--van", default="ARAN59")
    ap.add_argument("--positions", type=int, default=3)
    ap.add_argument("--seconds", type=float, default=300.0)
    ap.add_argument("--cameras", default="", help="comma list; default all usable")
    a = ap.parse_args()
    sys.path.insert(0, str(ROOT))
    run = Path(a.out) / datetime.now().strftime("FullTest_%Y%m%d_%H%M%S")
    run.mkdir(parents=True)
    lines: list[str] = []

    def say(*x):
        t = f"{datetime.now():%H:%M:%S} " + " ".join(str(v) for v in x)
        print(t, flush=True); lines.append(t)
        (run / "SUMMARY.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    import importlib
    from PySide6.QtCore import QSettings
    (run / "_settings").mkdir()
    for name in ("src.capture.window", "src.widgets.camera_bar", "src.widgets.setup_screen"):
        importlib.import_module(name).QSettings = \
            lambda org="x", app="x", *r: QSettings(str(run / "_settings" / f"{org}_{app}.ini"), QSettings.Format.IniFormat)

    from src.capture import aran_check
    found = aran_check.running()
    if found:
        say("STOP:", aran_check.message(found, "run this test", "then run it again")); return 1

    from PySide6.QtWidgets import QApplication, QMessageBox
    from src.styles import build_dark_palette
    app = QApplication([sys.argv[0]]); app.setPalette(build_dark_palette()); app.setStyle("Fusion")
    messages = []
    QMessageBox.information = staticmethod(lambda *x, **k: messages.append(("info", x[1:3])))
    QMessageBox.warning = staticmethod(lambda *x, **k: messages.append(("warning", x[1:3])))

    def pump(s):
        t = time.time()
        while time.time() - t < s:
            app.processEvents(); time.sleep(0.03)

    def wait(cond, s):
        t = time.time()
        while time.time() - t < s:
            app.processEvents()
            if cond():
                return True
            time.sleep(0.05)
        return False

    shot = [0]

    def grab(widget, what):
        shot[0] += 1
        widget.grab().save(str(run / f"screen_{shot[0]:02d}_{what}.png"))

    # ── 1. SurveyorCapture, Old School mode, real cameras and POS ─────────────
    from src.capture.window import CaptureWindow
    w = CaptureWindow(van=a.van, use_db=True, old_school=True, os_root=str(run))
    w.show(); pump(1)
    if not wait(lambda: w._cams and "Looking up" not in w.list_label.text(), 60):
        say("No camera list:", w.list_label.text()); return 1
    want = [c.strip().lower() for c in a.cameras.split(",") if c.strip()]
    cams = [(i, c) for i, c in enumerate(w._cams) if c.supported and (not want or c.name.lower() in want)]
    say(f"{w.list_label.text()}  Testing: {', '.join(c.name for _i, c in cams)}; "
        f"{a.positions} positions each, {a.seconds:.0f} s POS logging each.")
    if not wait(lambda: w._os._ready or w._os._problem, 90):
        say("POS logger never got ready:", w._os.light_text.text()); return 1
    say(f"POS: {w._os.light.text()} {w._os.light_text.text()}")
    say(f"Site folder: {w.folder_edit.text()}")
    asked = []
    for ci, (idx, cam) in enumerate(cams):
        w.camera_combo.setCurrentIndex(idx)
        if not wait(lambda: w._os.save_btn.isEnabled(), 120):
            say(f"{cam.name}: Save image never came on: {w.status.text()} | {w._os.light_text.text()}")
            grab(w, f"{cam.name}_not_ready"); continue
        pump(2); grab(w, f"{cam.name}_ready")
        for k in range(a.positions):
            wait(lambda: w._os.save_btn.isEnabled(), 120)
            w._os._mark_secs = a.seconds
            w._os.save_btn.click()
            say(f"{cam.name} position {k + 1}: Save image pressed")
            if ci == 0 and k == 0:
                pump(3); grab(w, f"{cam.name}_taking_photos")
            if ci == 0 and k == 0:
                pump(30); grab(w, f"{cam.name}_keep_parked")
            if ci == len(cams) - 1 and k == a.positions - 1:      # close while logging: must ask
                pump(20)
                w._ask_close = lambda: (asked.append(True), False)[1]
                w.close(); pump(1)
                say(f"  close while logging: asked {len(asked)} time(s); window still open: {w.isVisible()}; "
                    f"position still logging: {w._os.busy}")
            wait(lambda: not w._os.busy, a.seconds + 120)
            say(f"  {w._os.result.text()}")
            say(f"  {w._os.tally.text()}")
        grab(w, f"{cam.name}_done")
    site_dir = Path(w.folder_edit.text())
    w._ask_close = lambda: True
    w.close(); pump(3)
    say(f"POS logger closed cleanly: {bool(w._os.pos.bye) and not w._os.pos.killed}")
    for kind, m in messages:
        say(f"  ({kind}) {m[0]}: {m[1]}")

    # ── 2. the calibration app, Camera position: does it read each camera folder ─
    from src.widgets.launcher import Launcher
    L = Launcher(); L.show(); pump(1)
    win = L.open_main("extrinsic", use_db=False); pump(1)
    ex = win.extrinsic
    for _i, cam in cams:
        win.bar.van_edit.setText(a.van); win.bar.role_combo.setCurrentText(cam.name)
        win.bar.serial_input.setText(cam.serial); pump(0.5)
        ex.folder.setText(str(site_dir / cam.name)); ex._load_folder(); pump(1)
        say(f"Camera position, {cam.name}: {ex.setups.count()} setups: "
            + ", ".join(ex.setups.item(i).text().strip() for i in range(ex.setups.count())))
        grab(win, f"camera_position_{cam.name}")
    win.close(); pump(1)

    # ── 3. every file in the right place ────────────────────────────────────
    say("Files:")
    for p in sorted(site_dir.rglob("*")):
        if p.is_file():
            say(f"  {p.relative_to(site_dir)}  ({p.stat().st_size / 1e3:.0f} kB)")
    r = subprocess.run([str(POS_PY), str(ROOT / "tools" / "oldschool_pos_check.py"), str(site_dir)],
                       capture_output=True, text=True, cwd=str(ROOT))
    for t in (r.stdout + r.stderr).splitlines():
        say(t)
    say(f"Everything is in: {run}")
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
