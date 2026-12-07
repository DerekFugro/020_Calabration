"""Cleanup D3: a camera-position result keeps the lens it was solved with (Lens\\)."""

from datetime import datetime

import numpy as np
import yaml

from src.extrinsic.intrinsic_source import Intrinsic, write_lens_copy

K = np.array([[2000.0, 0, 960], [0, 2001.0, 540], [0, 0, 1]])
D = np.array([0.1, -0.2, 0.001, 0.002, 0.3])


def _read(folder):
    return yaml.safe_load((folder / "lens_used.yaml").read_text(encoding="utf-8"))


def test_session_lens_writes_the_numbers_only(tmp_path):
    intr = Intrinsic(K, D, "106304", "Load Intrinsic this session: X (PASS)", True, width=1920, height=1080,
                     date=datetime(2026, 12, 1, 9, 0), date_what="Lens photos taken", camera="ROW")
    files = write_lens_copy(intr, tmp_path / "Lens")
    assert [f.name for f in files] == ["lens_used.yaml"]
    d = _read(tmp_path / "Lens")
    assert d["source"].startswith("Load Intrinsic this session") and d["copied_file"] == ""
    assert d["camera_matrix"]["data"] == K.ravel().tolist() and d["dist_coeffs"]["data"] == D.tolist()
    assert d["image_resolution"] == {"width": 1920, "height": 1080} and d["date"] == "2026-12-01T09:00:00"


def test_lens_file_and_its_pdf_are_copied(tmp_path):
    src = tmp_path / "photos"
    src.mkdir()
    (src / "CAL_106304_20261201_090000.yaml").write_text("serial_number: '106304'\n")
    (src / "CAL_106304_20261201_090000.pdf").write_bytes(b"%PDF")
    intr = Intrinsic(K, D, "106304", "x (PASS)", True, path=str(src / "CAL_106304_20261201_090000.yaml"))
    files = write_lens_copy(intr, tmp_path / "Lens")
    assert sorted(f.name for f in files) == ["CAL_106304_20261201_090000.pdf", "CAL_106304_20261201_090000.yaml",
                                             "lens_used.yaml"]
    assert _read(tmp_path / "Lens")["copied_file"] == "CAL_106304_20261201_090000.yaml"
    assert (src / "CAL_106304_20261201_090000.yaml").exists()          # copied, never moved


def test_xml_lens_is_copied(tmp_path):
    x = tmp_path / "ARAN71_ROW_106304_intrinsic_cal.xml"
    x.write_text("<x/>")
    intr = Intrinsic(K, D, "106304", "x (not graded by this app)", False, "not graded", path=str(x))
    names = sorted(f.name for f in write_lens_copy(intr, tmp_path / "Lens"))
    assert names == ["ARAN71_ROW_106304_intrinsic_cal.xml", "lens_used.yaml"]


def test_no_lens_writes_nothing(tmp_path):
    assert write_lens_copy(None, tmp_path / "Lens") == [] and not (tmp_path / "Lens").exists()
