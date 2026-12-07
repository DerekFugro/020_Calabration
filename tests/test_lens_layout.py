"""Output cleanup Phase 4: the lens result folder, and everything that reads it.

    <photos>\\[NOT_PASSED_]<van>_<camera>_<serial>_Lens_<date>\\
        [NOT_PASSED_]<van>_<camera>_<serial>_REPORT.pdf
        [NOT_PASSED_]<van>_<camera>_<serial>_intrinsic_cal.xml      (fleet cameras)
        Details\\result.yaml
        Formats\\  the other formats + README
Old results (CAL_*.yaml/.pdf beside the photos, Calibration_<date>\\) still work (D4).
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import yaml

from src.previous_runs import find_previous, photo_folder_of, report_of


def _new_result(photos, name="ARAN71_ROW_106304_Lens_2026-12-07_110000", passed=True, serial="106304"):
    out = photos / name
    (out / "Details").mkdir(parents=True)
    y = out / "Details" / "result.yaml"
    y.write_text(yaml.safe_dump({"serial_number": serial, "grade": {"passed": passed, "headline": "PASS" if passed
                                                                     else "NOT PASSED"}}))
    rep = out / (("" if passed else "NOT_PASSED_") + "ARAN71_ROW_106304_REPORT.pdf")
    rep.write_bytes(b"%PDF")
    return y, rep


def test_new_result_is_found_with_its_report(tmp_path):
    y, rep = _new_result(tmp_path)
    (tmp_path / "CAL_106304_20261101_120000.yaml").write_text("grade:\n  passed: false\n  headline: NOT PASSED\n")
    prev = find_previous(tmp_path)
    assert [p.yaml_path for p in prev][0] == y                       # newest first
    assert prev[0].pdf_path == rep and prev[0].serial == "106304" and prev[0].passed is True
    assert prev[0].when == datetime(2026, 12, 7, 11, 0, 0)
    assert prev[1].yaml_path.name == "CAL_106304_20261101_120000.yaml" and prev[1].pdf_path is None


def test_photo_folder_and_report_of_both_layouts(tmp_path):
    y, rep = _new_result(tmp_path, passed=False, name="NOT_PASSED_ARAN71_ROW_106304_Lens_2026-12-07_110000")
    assert photo_folder_of(y) == tmp_path and report_of(y) == rep
    old = tmp_path / "CAL_1_20260101_000000.yaml"
    old.write_text("x: 1")
    assert photo_folder_of(old) == tmp_path and report_of(old) is None
    old.with_suffix(".pdf").write_bytes(b"%PDF")
    assert report_of(old) == old.with_suffix(".pdf")
    stray = tmp_path / "Details" / "result.yaml"                    # a Details folder that isn't a result
    stray.parent.mkdir()
    stray.write_text("x: 1")
    assert photo_folder_of(stray) == tmp_path / "Details"


def test_superseded_finds_new_and_old_lens_results(tmp_path):
    from src.superseded import intrinsic_results
    _new_result(tmp_path)
    (tmp_path / "Calibration_20260401_100000").mkdir()
    (tmp_path / "CAL_1_20260401_100000.yaml").write_text("x")
    (tmp_path / "ARAN71_ROW_1_Extrinsic_2026-12-07_110000").mkdir()   # camera position: not a lens result
    assert sorted(p.name for p in intrinsic_results(tmp_path)) == [
        "ARAN71_ROW_106304_Lens_2026-12-07_110000", "CAL_1_20260401_100000.yaml", "Calibration_20260401_100000"]


def test_load_saved_new_layout_finds_the_photos(tmp_path):
    """The YAML sits two folders below the photos; the dots and run log are still found."""
    from tests.test_load_saved import _saved_folder
    from src.load_saved import load_saved
    old_yaml = _saved_folder(tmp_path)
    out = tmp_path / "ARAN69_ROW_2001964_Lens_2026-04-03_101500" / "Details"
    out.mkdir(parents=True)
    new_yaml = out / "result.yaml"
    old_yaml.rename(new_yaml)
    run = load_saved(new_yaml)
    assert run.folder == str(tmp_path) and len(run.detections) == 4 and len(run.cal.points_used) == 3
    assert run.run_log.endswith("RUN_20260403_101010.json")
    assert "LOADED from ARAN69_ROW_2001964_Lens_2026-04-03_101500" in run.loaded_note


def test_export_all_fleet_xml_on_top(tmp_path):
    from tests.test_export_and_van import _c
    from src.export_formats import FORMATS, export_all
    top = tmp_path / "NOT_PASSED_ARAN65_FORWARDRIGHT_101324_Lens_2026-11-01_090500"
    files = export_all(_c(False), top / "Formats", top_dir=top)
    on_top = [p for p in files if p.parent == top]
    assert [p.name for p in on_top] == ["NOT_PASSED_ARAN65_ForwardRight_101324_intrinsic_cal.xml"]
    inside = [p for p in files if p.parent == top / "Formats"]
    assert len(inside) == len(FORMATS) and not any(p.name.startswith("NOT_PASSED_") for p in inside)
    readme = next(p for p in inside if p.name.endswith("_README.txt")).read_text(encoding="utf-8")
    assert "intrinsic_cal.xml  (in the result folder)" in readme


def test_lens_copy_takes_the_report_of_a_new_result(tmp_path):
    from src.extrinsic.intrinsic_source import Intrinsic, write_lens_copy
    y, rep = _new_result(tmp_path / "photos")
    intr = Intrinsic(np.eye(3), np.zeros(5), "106304", "x (PASS)", True, path=str(y))
    names = sorted(p.name for p in write_lens_copy(intr, tmp_path / "Lens"))
    assert names == ["ARAN71_ROW_106304_REPORT.pdf", "lens_used.yaml", "result.yaml"]


def test_van_scan_serial_from_a_new_result(tmp_path):
    from src.van_scan import _serial_for
    photos = tmp_path / "ROW"
    _new_result(photos, serial="555")
    assert _serial_for(photos, "ROW") == ("555", "")
