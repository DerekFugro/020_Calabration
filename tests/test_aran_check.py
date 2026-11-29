"""ARAN check (Derek 2026-11-17): Capture refuses to open a camera or start the POS logger
while ACS or an FR service runs, and tells the crew what to close.  No real services here:
sample `sc query` / `tasklist` output, and aran_check.running switched on by hand."""
import sys
from pathlib import Path

import pytest

from src.capture import aran_check, source
from src.capture.pos_link import PosError, PosLink

SC = """
SERVICE_NAME: AudioSrv
DISPLAY_NAME: Windows Audio
        TYPE               : 10  WIN32_OWN_PROCESS
        STATE              : 4  RUNNING

SERVICE_NAME: FR Video Service
DISPLAY_NAME: FR Video Service
        TYPE               : 10  WIN32_OWN_PROCESS
        STATE              : 4  RUNNING

SERVICE_NAME: FR Poslv Service
DISPLAY_NAME: FR Poslv Service
        STATE              : 4  RUNNING

SERVICE_NAME: FRAMESERVER
DISPLAY_NAME: Windows Camera Frame Server
"""
TASKS_ACS = 'FR.ACS.exe                    1328 Console                    1    412,000 K\n'
TASKS_NONE = "INFO: No tasks are running which match the specified criteria.\n"
ARAN = ["ACS", "FR Poslv Service", "FR Video Service"]
REAL_RUNNING = aran_check.running                        # saved before conftest's stand-in


def test_reads_fr_services_and_acs_from_windows_output():
    assert aran_check.running_fr_services(SC) == ["FR Poslv Service", "FR Video Service"]
    assert aran_check.running_fr_services("") == []
    assert aran_check.acs_open(TASKS_ACS) and not aran_check.acs_open(TASKS_NONE)


def test_running_puts_acs_first(monkeypatch):
    monkeypatch.setattr(aran_check.sys, "platform", "win32")
    monkeypatch.setattr(aran_check, "_run", lambda cmd, timeout=10: TASKS_ACS if cmd[0] == "tasklist" else SC)
    assert REAL_RUNNING() == ARAN
    monkeypatch.setattr(aran_check, "_run", lambda cmd, timeout=10: "")
    assert REAL_RUNNING() == []


def test_message_names_what_to_close():
    m = aran_check.message(ARAN)
    assert "ACS, FR Poslv Service, FR Video Service" in m
    assert "Close ACS and stop the FR services" in m and "Try again" in m


def test_magewell_camera_never_opened_while_aran_runs(monkeypatch):
    import cv2
    monkeypatch.setattr(aran_check, "running", lambda: ARAN)
    monkeypatch.setattr(cv2, "VideoCapture", lambda *a, **k: pytest.fail("camera opened while ARAN runs"))
    r = source.DShowSource(0, "ROW", port="Video (01-0 Pro Capture Dual SDI 4K+)").open(1920, 1080)
    assert not r.ok and "ARAN is running" in r.message and "FR Video Service" in r.message


def test_pos_logger_never_started_while_aran_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(aran_check, "running", lambda: ARAN)
    fake = str(Path(__file__).with_name("fake_pos_logger.py"))
    pos = PosLink(argv=[sys.executable, fake, "--surveyor", "--out", "{out}"], cwd=str(tmp_path))
    with pytest.raises(PosError, match="ARAN is running"):
        pos.start(str(tmp_path))
    assert pos.proc is None                              # nothing started
