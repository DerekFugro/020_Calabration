"""Shared test setup.

Settings isolation (2026-11-14): the app's screens save to the Windows registry through
QSettings(org, app).  Tests must never write there, or the real app opens on a pytest temp
folder (seen in the Phase 4 check).  Every QSettings(org, app) in these modules is sent to an
.ini file in a temp folder for the whole test run.
ARAN check (2026-11-17): tests act as if ARAN is not running; tests/test_aran_check.py
switches it on where it matters.
"""
import importlib

import pytest
from PySide6.QtCore import QSettings

_MODULES = ("src.capture.window", "src.widgets.camera_bar", "src.widgets.setup_screen")


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path_factory, monkeypatch):
    folder = tmp_path_factory.getbasetemp() / "qsettings"
    folder.mkdir(exist_ok=True)

    def ini(org="test", app="test", *rest):
        return QSettings(str(folder / f"{org}_{app}.ini"), QSettings.Format.IniFormat)

    try:                                 # tests never see the real ARAN (ACS may run on a van PC)
        from src.capture import aran_check
        monkeypatch.setattr(aran_check, "running", lambda: [])
    except ModuleNotFoundError:
        pass

    for name in _MODULES:
        try:
            module = importlib.import_module(name)
        except ModuleNotFoundError:      # e.g. src/capture removed: the calibration app stands alone
            continue
        monkeypatch.setattr(module, "QSettings", ini)
    yield

