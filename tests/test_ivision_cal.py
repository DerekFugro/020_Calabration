"""iVision .cal exporter (src/extrinsic/ivision_cal.py)."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from src.extrinsic import ivision_cal as ic

# The old tool's own .cal (ARAN71_ROW_106304_2023-05-16-16-19-07-UTC.cal), layout only.
SAMPLE = json.loads("""{
  "CameraPosition": {"CameraName": "ROW", "SerialNumber": "106304", "CalibrationDate": "2023-03-12T17:01:00",
    "HeadingOffset": -4.769620487330147, "PitchOffset": -1.57671460442765, "RollOffset": 0.23319472943585473,
    "UpLeverArm": 1.8208384308400767, "ForwardLeverArm": -2.036461427021957, "RightLeverArm": -0.006686202101745685},
  "CameraModel": {"Parameters": {"PixelWidth": 1920, "PixelHeight": 1080, "Cx": 937.362611056645,
      "Cy": 542.535637570894, "Fx": 2045.6996707466226, "Fy": 2042.9352959559585, "K1": 0.11929189019019243,
      "K2": 0.7577159777559961, "K3": -1.7519187958761542, "P1": 0.000324283693303402, "P2": -0.00214632098734785},
    "PixelWidth": 1920, "PixelHeight": 1080, "PixelCenter": "960,540"},
  "CalibrationStatistics": null}""")


def qmat(x, y, z, w):
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def test_straight_ahead_level_camera_is_zero():
    R_bc = np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0.0]])     # OpenCV z (view) = van forward
    assert np.allclose(ic.cal_angles(R_bc), (0, 0, 0), atol=1e-12)


@pytest.mark.parametrize("q, p, r, h", [
    ((-0.6472298212793065, -0.6421318314898619, 0.41046723868041546, 0.016640775351755833),
     -33.27711735668838, 142.41171399270777, 102.0672629975724),
    ((0.4937831856543105, 0.5432754957045107, -0.5544509749427955, 0.39193624190304527),
     -12.43759931368452, 94.57783568455925, 96.02360688242598),
    ((-0.634042586245546, 0.0158781949645461, -0.7132177577960139, -0.29842639245910113),
     20.84130920092901, -77.92679247710676, -151.50816670259124)])
def test_angles_match_the_old_library(q, p, r, h):
    """Samples printed by Fugro's PitchRollHeading.FromQuaternion(q, ENU) (AngleProbe, 2026-12-03)."""
    R_old = qmat(*q)                                     # camera (old axes) -> van right, forward, up
    R_bc = ic.P.T @ R_old @ ic.Q                          # the same rotation as this app keeps it
    assert ic.cal_angles(R_bc) == pytest.approx((h, p, r), abs=1e-9)


def _cam(passed=True):
    return SimpleNamespace(camera="ROW", van="ARAN71", passed=passed, setups=[],
                           K=np.array([[2045.7, 0, 937.4], [0, 2042.9, 542.5], [0, 0, 1.0]]),
                           D=np.array([0.119, 0.757, 0.000324, -0.00214, -1.75]))


VALUES = dict(heading=-6.27, pitch=-1.52, roll=0.23, right=0.28, forward=-1.77, up=2.26,
              date=datetime(2023, 3, 12, 11, 16, 0), warnings=[])


def test_layout_matches_the_old_tools_file(tmp_path):
    p = ic.write_cal(_cam(), None, "106304", SimpleNamespace(width=1920, height=1080), tmp_path,
                     now=datetime(2026, 12, 3, 18, 5, 9, tzinfo=timezone.utc), values=VALUES)
    assert p.name == "ARAN71_ROW_106304_2026-12-03-18-05-09-UTC.cal"
    d = json.loads(p.read_text(encoding="utf-8"))

    def shape(x):
        return {k: shape(v) for k, v in x.items()} if isinstance(x, dict) else type(x).__name__
    assert json.dumps(shape(d)) == json.dumps(shape(SAMPLE))          # same keys, same order, same types
    cp, m = d["CameraPosition"], d["CameraModel"]
    assert cp["CalibrationDate"] == "2023-03-12T11:16:00" and cp["HeadingOffset"] == -6.27
    assert (cp["RightLeverArm"], cp["ForwardLeverArm"], cp["UpLeverArm"]) == (0.28, -1.77, 2.26)
    assert m["PixelCenter"] == "960,540" and m["Parameters"]["K3"] == -1.75 and m["Parameters"]["P2"] == -0.00214


def test_not_passed_camera_gets_the_prefix(tmp_path):
    p = ic.write_cal(_cam(passed=False), None, "106304", SimpleNamespace(width=1920, height=1080), tmp_path,
                     now=datetime(2026, 12, 3, 18, 5, 9, tzinfo=timezone.utc), values=VALUES)
    assert p.name.startswith("NOT_PASSED_ARAN71_ROW_106304_")


def test_new_lever_arms_file_name(tmp_path):
    p = ic.write_cal(_cam(), None, "106304", SimpleNamespace(width=1920, height=1080), tmp_path,
                     now=datetime(2026, 12, 3, 18, 5, 9, tzinfo=timezone.utc), values=VALUES,
                     suffix=ic.NEW_LEVER_SUFFIX)
    assert p.name == "ARAN71_ROW_106304_2026-12-03-18-05-09-UTC_newLeverArms.cal"


def _solved_cam(monkeypatch):
    """A camera with two setups; the van turn and lever arm are faked so only the up rule is tested."""
    monkeypatch.setattr(ic, "_R_nb", lambda van, site, when, old=False: np.eye(3))
    monkeypatch.setattr(ic, "setup_lever", lambda sr, site, old=False: np.array([0.3, -1.8, 2.2]))
    R_bc = np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0.0]])
    srs = [SimpleNamespace(passed=True, counts_for_direction=True, counts_for_height=True,
                           solve=SimpleNamespace(R_bc=R_bc),
                           setup=SimpleNamespace(name=f"S{i}", when=datetime(2026, 11, 29, 10, i),
                                                 van=SimpleNamespace(source="pos")))
           for i in range(2)]
    return SimpleNamespace(R_bc=R_bc, setups=srs, up_ground_m=2.9)


def test_normal_cal_uses_the_old_tools_up_and_new_lever_arms_uses_ours(monkeypatch):
    cam = _solved_cam(monkeypatch)
    site = SimpleNamespace(name="Richmond", old_tool_up_offset_m=-0.456, geoid_n_m=-32.89)
    normal = ic.cal_values(cam, site)
    new = ic.cal_values(cam, site, old_up=False)
    assert normal["up"] == pytest.approx(2.2 - 0.456) and new["up"] == pytest.approx(2.2)
    assert (normal["right"], normal["forward"]) == (new["right"], new["forward"]) == pytest.approx((0.3, -1.8))
    assert normal["heading"] == new["heading"]                      # same (old tool's) heading in both
    assert any("old GCP tool's way" in w for w in normal["warnings"])
    assert any("_newLeverArms" in w for w in new["warnings"])


def test_site_without_old_offset_warns_and_keeps_our_up(monkeypatch):
    cam = _solved_cam(monkeypatch)
    site = SimpleNamespace(name="Elsewhere", old_tool_up_offset_m=None, geoid_n_m=-30.0)
    v = ic.cal_values(cam, site)
    assert v["up"] == pytest.approx(2.2)
    assert any("not known" in w and "Elsewhere" in w for w in v["warnings"])


def test_old_tool_style_inputs_for_richmond():
    """The two old-tool habits the normal .cal keeps (ARAN71 check, 2026-12-03)."""
    from src.extrinsic.control import load_site
    assert ic.utm_true_north_deg(37.6053, -77.4917) == pytest.approx(1.521, abs=0.001)
    assert load_site("Richmond").old_tool_up_offset_m == pytest.approx(-0.456)


def test_setup_date_from_old_folder_name():
    sr = SimpleNamespace(setup=SimpleNamespace(name="20230312.111600", when=None), solve=object())
    assert ic.collected(SimpleNamespace(setups=[sr])) == datetime(2023, 3, 12, 11, 16, 0)
