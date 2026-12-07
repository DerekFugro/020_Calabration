"""Result folder and report names (src/result_names.py, cleanup plan Phase 1)."""

from datetime import datetime

import pytest

from src import result_names as rn

WHEN = datetime(2026, 12, 3, 15, 47, 37)


def test_folder_name_has_the_camera():
    assert rn.folder_name(rn.EXTRINSIC, "ARAN71", "ROW", "106304", WHEN) == \
        "ARAN71_ROW_106304_Extrinsic_2026-12-03_154737"
    assert rn.folder_name(rn.LENS, "ARAN71", "ROW", "106304", WHEN) == "ARAN71_ROW_106304_Lens_2026-12-03_154737"


def test_not_passed_goes_on_the_front():
    assert rn.folder_name(rn.EXTRINSIC, "ARAN71", "ROW", "106304", WHEN, passed=False) == \
        "NOT_PASSED_ARAN71_ROW_106304_Extrinsic_2026-12-03_154737"
    assert rn.report_name("ARAN71", "ROW", "106304", passed=False) == "NOT_PASSED_ARAN71_ROW_106304_REPORT.html"


def test_report_name():
    assert rn.report_name("ARAN71", "ROW", "106304") == "ARAN71_ROW_106304_REPORT.html"
    assert rn.report_name("ARAN71", "ROW", "106304", ext=".pdf") == "ARAN71_ROW_106304_REPORT.pdf"


def test_blank_van_is_left_out():
    assert rn.camera_stem("", "ROW", "106304") == "ROW_106304"
    assert rn.folder_name(rn.LENS, None, "ROW", "106304", WHEN) == "ROW_106304_Lens_2026-12-03_154737"
    assert rn.folder_name(rn.LENS, "", "", "", WHEN) == "Lens_2026-12-03_154737"
    assert rn.report_name("", "", "") == "REPORT.html"


def test_bad_characters_and_case():
    assert rn.camera_stem("aran 71", "Forward Right", "10/63:04") == "ARAN71_FORWARDRIGHT_106304"


def test_unknown_kind_is_refused():
    with pytest.raises(ValueError):
        rn.folder_name("Calibration", "ARAN71", "ROW", "1", WHEN)


@pytest.mark.parametrize("name, kind, ok", [
    ("ARAN71_ROW_106304_Extrinsic_2026-12-03_154737", rn.EXTRINSIC, True),
    ("NOT_PASSED_ARAN71_ROW_106304_Extrinsic_2026-12-03_154737", rn.EXTRINSIC, True),
    ("ROW_106304_Extrinsic_2026-12-03_154737_2", rn.EXTRINSIC, True),
    ("Extrinsic_20261203_154737", rn.EXTRINSIC, True),            # old name still found (D4)
    ("ARAN71_ROW_106304_Lens_2026-12-03_154737", rn.EXTRINSIC, False),
    ("ARAN71_ROW_106304_Lens_2026-12-03_154737", rn.LENS, True),
    ("Calibration_20261203_154737", rn.LENS, True),               # old lens folder (D4)
    ("Lens", rn.LENS, False),                                     # the Lens\ copy inside a result
    ("Superseded", rn.EXTRINSIC, False),
    ("20230312.111600", rn.EXTRINSIC, False),
])
def test_is_result_folder(name, kind, ok):
    assert rn.is_result_folder(name, kind) is ok


def test_folder_time_new_and_old():
    assert rn.folder_time("NOT_PASSED_ARAN71_ROW_106304_Extrinsic_2026-12-03_154737_2") == WHEN
    assert rn.folder_time("Extrinsic_20261203_154737") == WHEN
    assert rn.folder_time("Superseded") is None


def test_new_folder_never_reuses_a_name(tmp_path):
    a = rn.new_folder(tmp_path, rn.EXTRINSIC, "ARAN71", "ROW", "1", WHEN)
    b = rn.new_folder(tmp_path, rn.EXTRINSIC, "ARAN71", "ROW", "1", WHEN)
    assert a.is_dir() and b.is_dir() and b.name == a.name + "_2"


def test_names_round_trip():
    for kind in rn.KINDS:
        for passed in (True, False):
            assert rn.is_result_folder(rn.folder_name(kind, "ARAN59", "RL", "99", WHEN, passed), kind)
