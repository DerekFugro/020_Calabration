"""Load Extrinsic with Capture's own Old School folders (Derek, 2026-12-07):
the camera and serial come from Capture's logs, and a whole site folder gives a camera list."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import cv2
import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _position(folder, camera="", serial=""):
    folder.mkdir(parents=True)
    cv2.imwrite(str(folder / "1.jpg"), np.full((60, 80, 3), 128, np.uint8))
    (folder / "01_pos.csv").write_text("a,b\n1,2\n")
    if camera:
        log = {"camera": camera, "serial": serial, "started": "2026-11-29T16:14:23",
               "old_school": {"camera": camera, "serial": serial, "rating": {"passed": True}}}
        (folder / "CAPTURE_20261129_161423.json").write_text(json.dumps(log), encoding="utf-8")


def _site(tmp_path):
    site = tmp_path / "ExtrinsicAran59_20261129_155909"
    for n in (1, 2):
        _position(site / "ROW" / f"Position{n}", "ROW", "103032")
        _position(site / "ForwardRight" / f"Position{n}", "ForwardRight", "102365")
    return site


def test_camera_and_serial_from_capture_logs(tmp_path):
    from src.extrinsic.oldschool import scan_old_school
    cams = {c.camera: c for c in scan_old_school(str(_site(tmp_path)))}
    assert cams["ROW"].from_capture() == ("ROW", "103032")
    assert cams["ForwardRight"].from_capture() == ("ForwardRight", "102365")
    _position(tmp_path / "old" / "ROW" / "20260403.143424")            # old ARAN folder: no log
    assert scan_old_school(str(tmp_path / "old"))[0].from_capture() == ("", "")


def test_positions_that_disagree_give_no_serial(tmp_path):
    from src.extrinsic.oldschool import scan_old_school
    _position(tmp_path / "ROW" / "Position1", "ROW", "103032")
    _position(tmp_path / "ROW" / "Position2", "ROW", "999")
    assert scan_old_school(str(tmp_path))[0].from_capture() == ("ROW", "")


def _window():
    from src.widgets.app_window import AppWindow
    w = AppWindow(use_db=False)
    w.open_tab("extrinsic")
    return w


def test_site_folder_pick_camera_fills_the_bar(app, tmp_path, monkeypatch):
    site = _site(tmp_path)
    w = _window(); ex = w.extrinsic
    shown = []

    def pick(_parent, _title, _label, items, start, _editable):
        shown.append(list(items))
        return next(i for i in items if i.startswith("ROW")), True
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getItem", pick)
    ex.folder.setText(str(site)); ex._load_folder(); app.processEvents()
    assert shown and any(s.startswith("ForwardRight  -  2 positions") for s in shown[0])
    assert ex._cs is not None and ex._cs.camera == "ROW"
    assert w.bar.camera == "ROW" and w.bar.serial == "103032"
    assert ex.folder.text() == str(site)                                # the folder stays
    assert "from Capture's log" in ex.camera_lbl.text() and "folder ROW" in ex.camera_lbl.text()
    w.close()


def test_cancel_the_camera_list(app, tmp_path, monkeypatch):
    site = _site(tmp_path)
    w = _window(); ex = w.extrinsic
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getItem", lambda *a: ("", False))
    ex.folder.setText(str(site)); ex._load_folder()
    assert ex._cs is None and w.bar.camera == ""
    w.close()


def test_bar_shows_another_camera_asks_first(app, tmp_path):
    site = _site(tmp_path)
    w = _window(); ex = w.extrinsic
    w.bar.select_camera("ForwardRight", "102365"); app.processEvents()
    asked = []
    ex._ask_switch = lambda *a: asked.append(a) or False                # Keep ForwardRight
    ex.folder.setText(str(site / "ROW")); ex._load_folder(); app.processEvents()
    assert asked and asked[0][2] == "ROW"
    assert w.bar.camera == "ForwardRight" and ex._cs.camera == "ROW"
    assert "the folder says ROW" in ex.camera_lbl.text()
    ex._ask_switch = lambda *a: True                                    # Use ROW
    ex._load_folder(); app.processEvents()
    assert w.bar.camera == "ROW" and w.bar.serial == "103032"
    assert ex._cs is not None and ex.folder.text() == str(site / "ROW")
    w.close()


def test_old_aran_folder_leaves_the_bar_alone(app, tmp_path):
    _position(tmp_path / "Old School" / "ROW" / "20260403.143424")
    w = _window(); ex = w.extrinsic
    ex.folder.setText(str(tmp_path / "Old School")); ex._load_folder()
    assert ex._cs is not None and w.bar.camera == ""
    w.close()


def test_van_comes_from_the_files(app, tmp_path, monkeypatch):
    """Derek 2026-12-08: the van from Capture's log; old folders only fill an empty van box."""
    from src.extrinsic.oldschool import scan_old_school
    site = _site(tmp_path)
    for p in site.rglob("CAPTURE_*.json"):
        d = json.loads(p.read_text(encoding="utf-8")); d["van"] = "ARAN59"; p.write_text(json.dumps(d), encoding="utf-8")
    assert scan_old_school(str(site / "ROW"))[0].van_from_files() == "ARAN59"
    w = _window(); ex = w.extrinsic
    w.bar.van_edit.setText("ARAN12")
    ex.folder.setText(str(site / "ROW")); ex._load_folder(); app.processEvents()
    assert w.bar.van == "ARAN59" and w.bar.camera == "ROW" and ex._cs is not None
    assert "van ARAN59 (from Capture's log)" in ex.camera_lbl.text()
    w.close()
    old = tmp_path / "ARAN62_2026-04-04" / "Old School"
    _position(old / "ROW" / "20260404.084356")
    w = _window(); ex = w.extrinsic
    w.bar.van_edit.setText("ARAN12")
    ex.folder.setText(str(old)); ex._load_folder()
    assert w.bar.van == "ARAN12" and "the folder says van ARAN62" in ex.camera_lbl.text()
    w.close()


def test_list_says_saved_and_next_camera_starts_at_the_next_one(app, tmp_path, monkeypatch):
    site = _site(tmp_path)
    saved = site / "ROW" / "ARAN59_ROW_103032_Extrinsic_20261208_140300"
    saved.mkdir()
    import src.superseded as sup
    monkeypatch.setattr(sup, "extrinsic_results",
                        lambda folder: [saved] if os.path.basename(str(folder)) == "ROW" else [])
    from src.widgets.extrinsic_screen import ExtrinsicScreen
    monkeypatch.setattr(ExtrinsicScreen, "_saved_data", staticmethod(lambda f: ({"grade": {"passed": True}}, None)))
    w = _window(); ex = w.extrinsic
    seen = []

    def pick(_parent, _title, _label, items, start, _editable):
        seen.append((list(items), start))
        return items[start], True
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getItem", pick)
    ex.folder.setText(str(site)); ex._load_folder(); app.processEvents()
    items, start = seen[0]
    row = next(i for i in items if i.startswith("ROW"))
    assert "saved 2026-12-08 14:03, PASS" in row
    assert not ex.next_btn.isHidden() and ex.next_btn.isEnabled()
    ex._cs = next(c for c in __import__("src.extrinsic.oldschool", fromlist=["x"]).scan_old_school(str(site))
                  if c.camera == "ForwardRight")
    ex._next_camera(); app.processEvents()                     # after ForwardRight: ROW is saved, so back round
    items, start = seen[-1]
    assert items[start].startswith("ForwardRight")             # only ForwardRight is not saved
    assert ex._cs.camera == "ForwardRight" and w.bar.camera == "ForwardRight"   # picked from the list: no question
    w.close()


_POS_HEAD = "time1_s,lat_deg,lon_deg,height_m,roll_deg,pitch_deg,heading_deg,speed_mps\n"


def _pos_position(folder, n, ppk=None):
    """A Capture position with a POS CSV; ppk = None (real-time), 'fixed'/'float' (+ report), 'noreport'."""
    _position(folder, "ROW", "103032")
    (folder / "01_pos.csv").unlink()
    csv = folder / f"0{n}_ROW_Position{n}.csv"
    csv.write_text(_POS_HEAD + "".join(f"{i},37.6,-77.5,28.4,0.1,0.2,68.0,0\n" for i in range(5)))
    if ppk:
        (folder / (csv.name + ".old")).write_text(csv.read_text())
    if ppk in ("fixed", "float"):
        pct = 99 if ppk == "fixed" else 34
        (folder / f"0{n}_ROW_Position{n}_PPK_report.html").write_text(
            f"<table><tr><th>Fixed during this stop</th><td>{pct}% ({ppk})</td></tr>"
            "<tr><th>Realistic accuracy (95%)</th><td>39 cm horizontal, 41 cm vertical (whole session)</td></tr></table>")


def test_ppk_state_per_position(tmp_path):
    """Derek 2026-12-08: show which positions were post-processed (the POS app keeps the
    real-time CSV as .csv.old and writes <name>_PPK_report.html)."""
    from src.extrinsic.oldschool import ppk_summary, ppk_text, scan_old_school
    cam = tmp_path / "ExtrinsicAran59_20261202_150301" / "ROW"
    for n, kind in ((1, "fixed"), (2, "float"), (3, "noreport"), (4, None)):
        _pos_position(cam / f"Position{n}", n, kind)
    s = {x.name: x for x in scan_old_school(str(cam.parent))[0].setups}
    assert s["Position1"].pose_csv.endswith(".csv")                         # never the .csv.old
    assert ppk_text(s["Position1"].ppk) == "PPK fixed 99%"
    assert ppk_text(s["Position2"].ppk) == "PPK float (34% fixed, about 39 cm)"
    assert ppk_text(s["Position3"].ppk) == "PPK done (no report)"
    assert ppk_text(s["Position4"].ppk) == "real-time POS (not post-processed)"
    assert ppk_summary(s.values()) == "PPK: 1 fixed, 1 float, 1 with no report, 1 real-time only"
    assert ppk_summary([s["Position4"]]) == "POS: real-time only (not post-processed)"
    s["Position2"].left_out = "rated NOT PASSED when collected (the van moved)"
    assert "float" not in ppk_summary(s.values())                           # left-out positions not counted


def test_ppk_shown_on_the_screen(app, tmp_path):
    cam = tmp_path / "ExtrinsicAran59_20261202_150301" / "ROW"
    _pos_position(cam / "Position1", 1, "fixed")
    _pos_position(cam / "Position2", 2, "float")
    w = _window(); ex = w.extrinsic
    ex.folder.setText(str(cam)); ex._load_folder(); app.processEvents()
    items = [ex.setups.item(i).text() for i in range(ex.setups.count())]
    assert "PPK fixed 99%" in items[0] and "PPK float (34% fixed, about 39 cm)" in items[1]
    assert "⚠ PPK: 1 fixed, 1 float" in ex.camera_lbl.text()
    w.close()
