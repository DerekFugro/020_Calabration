"""window.py - CaptureWindow: pick a camera, see it live, grab full-size board photos.

Layout (docs/capture/Capture_Instructions.md):
  top     Van, Use the van database, Camera list, where the list came from, Try again
          (Windows inputs only: which camera it is, its serial, its size)
  centre  live preview, never stretched; camera, port, serial, expected / delivered size, and
          what the camera itself sends (Magewell: size, frame rate; updated once a second)
  bottom  folder, photo count, Grab, Countdown, Take 50 photos (one every 2 s), last photos,
          Open in calibration app, Advanced...
Adding mode (add_to / --add-to): the calibration app's "Take 50 more" opens Capture on the photo
folder it graded; new photos go straight into that folder (no new subfolder).
Old School mode (old_school / --old-school, Phase 8): asks for a root folder, makes
ExtrinsicAran<XX>_<date time> in it, starts the POS logger, and shows the Old School panel
(POS light, Save image, 2-minute wait, rating) instead of the lens-photo buttons.
  status  plain words
Read only towards ARAN: opens, reads and closes one input; changes no settings.
When the camera's own size is not the ACS (database) size the card is scaling the picture:
Capture warns, asks once whether the crew knew, logs the answer, and still takes the photos
at the ACS size (Derek, 2026-11-14).
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QSettings, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QKeySequenceEdit, QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QScrollArea, QSpinBox,
    QDoubleSpinBox,
    QVBoxLayout, QWidget,
)

from src.capture import cameras as cam_list
from src.capture import sizes
from src.capture.capture_log import CaptureLog
from src.styles import BUTTON_H, INPUT_H, MARGIN, SPACING, STYLESHEET_MAIN

ORG, APP = "SidewalkProfiler", "SurveyorCapture"
CAMERA_NAMES = ["ROW", "ForwardLeft", "ForwardRight", "Left", "Right", "RearLeft", "RearRight", "PAVE"]
SIZES = ["3840 x 2160", "1920 x 1080", "2880 x 1860", "2448 x 2048"]
DIM = "color: rgb(150,150,150);"


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


class _ListWorker(QThread):
    """The camera list from the van database, without freezing the window."""
    done = Signal(object, str)

    def __init__(self, van: str, names, parent=None) -> None:
        super().__init__(parent)
        self.van, self.names = van, names

    def run(self) -> None:
        try:
            cams, msg = cam_list.from_database(self.van, self.names)
        except Exception as exc:  # noqa: BLE001
            cams, msg = [], f"Could not read the van database: {exc}"
        self.done.emit(cams, msg)


class AdvancedDialog(QDialog):
    def __init__(self, quality: int, countdown_s: int, grab_key: str, parent=None) -> None:
        super().__init__(parent)
        self._values = (quality, countdown_s, grab_key)
        self._create_widgets()
        self._create_layouts()
        self._connect_signals()
        self._apply_styles()
        self._load_initial_state()

    def _create_widgets(self) -> None:
        self.setWindowTitle("Advanced")
        self.quality = QSpinBox(); self.quality.setRange(80, 100)
        self.countdown = QSpinBox(); self.countdown.setRange(1, 10); self.countdown.setSuffix(" s")
        self.key = QKeySequenceEdit()
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)

    def _create_layouts(self) -> None:
        f = QFormLayout(self)
        f.addRow("JPEG quality:", self.quality)
        f.addRow("Countdown:", self.countdown)
        f.addRow("Grab key:", self.key)
        f.addRow(self.buttons)

    def _connect_signals(self) -> None:
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

    def _apply_styles(self) -> None:
        self.setStyleSheet(STYLESHEET_MAIN)

    def _load_initial_state(self) -> None:
        q, c, k = self._values
        self.quality.setValue(q); self.countdown.setValue(c); self.key.setKeySequence(QKeySequence(k))

    def values(self) -> tuple[int, int, str]:
        return self.quality.value(), self.countdown.value(), self.key.keySequence().toString() or "Space"


class CaptureWindow(QMainWindow):
    """source_factory(camera, index) -> FrameSource and names (the Windows inputs) can be given
    for tests and PCs without a card; otherwise the real DirectShow inputs are used."""

    def __init__(self, van: str = "", camera: str = "", folder: str = "", use_db: bool = True,
                 source_factory=None, names: list[str] | None = None, parent=None, add_to: str = "",
                 old_school: bool = False, os_root: str = "", pos_factory=None) -> None:
        super().__init__(parent)
        self._old_school, self._os_root, self._pos_factory = old_school, os_root, pos_factory
        self._os = None               # OldSchoolPanel in Old School mode
        self._os_paths: list = []     # photos saved for the position being collected
        self._args = (van, camera, folder, use_db)
        self._add_to = Path(add_to) if add_to else None   # photos go straight into this folder
        self._factory, self._names = source_factory, names
        self._cams: list = []
        self._cam = None
        self._worker = None
        self._list_worker = None
        self._log = None
        self._session = None          # this camera's subfolder in the base folder (first Grab)
        self._delivered = None
        self._signal = None            # magewell.CameraSignal of the open camera (None = not known)
        self._scaling = None           # {...} when the card scales the camera's picture (for the log)
        self._scaling_asked = {}       # (port, expected) -> the crew's answer, asked once per window
        self._count = 0
        self._countdown_left = 0
        self._busy_saving = False
        self._auto = None             # AutoGrabThread while auto grab runs
        self._closing = False          # a closing window never (re)opens a camera
        self._listed_for = None        # (van, database on) the camera list was made for
        self._create_widgets()
        self._create_layouts()
        self._connect_signals()
        self._apply_styles()
        self._load_initial_state()

    # ── widgets ──────────────────────────────────────────────────────────────
    def _create_widgets(self) -> None:
        from src.version import app_version
        self.setWindowTitle(f"SurveyorCapture   {app_version()}")
        self.van_edit = QLineEdit(); self.van_edit.setFixedWidth(110); self.van_edit.setPlaceholderText("e.g. ARAN69")
        self.use_db = QCheckBox("Use the van database")
        self.camera_combo = QComboBox(); self.camera_combo.setMinimumWidth(380)
        self.list_label = QLabel("")
        self.list_label.setWordWrap(True)          # a long "could not read the database" must not widen the window
        self.try_btn = QPushButton("Try again")
        # Windows inputs only: the crew says which camera, its serial and size
        self.name_combo = QComboBox(); self.name_combo.setEditable(True); self.name_combo.addItems(CAMERA_NAMES)
        self.name_combo.setCurrentIndex(-1); self.name_combo.setPlaceholderText("Which camera?")
        self.serial_edit = QLineEdit(); self.serial_edit.setPlaceholderText("Serial (camera label)"); self.serial_edit.setFixedWidth(160)
        self.size_combo = QComboBox(); self.size_combo.addItems(SIZES); self.size_combo.setCurrentIndex(-1)
        self.size_combo.setPlaceholderText("Camera size?")
        self.user_row = QWidget()
        self.preview = QLabel("No camera yet"); self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(QSize(480, 270))
        self.overlay = QLabel("", self.preview); self.overlay.setAlignment(Qt.AlignmentFlag.AlignCenter); self.overlay.hide()
        self.info = QLabel("")
        self.folder_edit = QLineEdit(); self.folder_edit.setPlaceholderText("Base folder: each camera gets its own subfolder")
        self.browse_btn = QPushButton("Browse...")
        self.count_label = QLabel("0 photos")
        self.grab_btn = QPushButton("Grab")
        self.countdown_btn = QPushButton("Countdown")
        from src.capture.autograb import BATCH, EVERY_S
        self.auto_btn = QPushButton(f"Take {BATCH} photos")
        self.auto_btn.setToolTip("Saves a photo by itself every few seconds - move the board between photos. "
                                 "Stops at the count. The calibration app sorts them out.")
        self.every_label = QLabel("every")
        self.every_spin = QDoubleSpinBox(); self.every_spin.setRange(1.0, 60.0); self.every_spin.setSingleStep(0.5)
        self.every_spin.setValue(EVERY_S); self.every_spin.setSuffix(" s"); self.every_spin.setToolTip("Seconds between photos")
        self.target_spin = QSpinBox(); self.target_spin.setRange(5, 200); self.target_spin.setValue(BATCH)
        self.target_spin.setToolTip("How many photos to take")
        self.folder_title = QLabel("Base folder:")
        self.auto_label = QLabel("", self.preview); self.auto_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.auto_label.hide()
        self.thumbs = QWidget()
        self.thumbs_scroll = QScrollArea()
        self.open_cal_btn = QPushButton("Open in calibration app")
        self.advanced_btn = QPushButton("Advanced...")
        self.status = QLabel("")
        if self._old_school:
            from src.capture.oldschool_panel import OldSchoolPanel
            self._os = OldSchoolPanel(self._pos_factory, self)

    def _create_layouts(self) -> None:
        top = QHBoxLayout(); top.setSpacing(SPACING)
        top.addWidget(QLabel("Van:")); top.addWidget(self.van_edit); top.addWidget(self.use_db)
        top.addSpacing(SPACING); top.addWidget(QLabel("Camera:")); top.addWidget(self.camera_combo, 1)
        top.addWidget(self.try_btn)
        ur = QHBoxLayout(self.user_row); ur.setContentsMargins(0, 0, 0, 0); ur.setSpacing(SPACING)
        ur.addWidget(QLabel("This input is camera:")); ur.addWidget(self.name_combo)
        ur.addWidget(QLabel("Serial:")); ur.addWidget(self.serial_edit)
        ur.addWidget(QLabel("Size:")); ur.addWidget(self.size_combo); ur.addStretch(1)
        tl = QHBoxLayout(self.thumbs); tl.setContentsMargins(0, 0, 0, 0); tl.setSpacing(6); tl.addStretch(1)
        self._thumb_layout = tl
        self.thumbs_scroll.setWidget(self.thumbs); self.thumbs_scroll.setWidgetResizable(True)
        self.thumbs_scroll.setFixedHeight(112); self.thumbs_scroll.setFrameShape(QFrame.Shape.NoFrame)
        fold = QHBoxLayout(); fold.setSpacing(SPACING)
        fold.addWidget(self.folder_title); fold.addWidget(self.folder_edit, 1); fold.addWidget(self.browse_btn)
        fold.addWidget(self.count_label)
        acts = QHBoxLayout(); acts.setSpacing(SPACING)
        acts.addWidget(self.grab_btn, 2); acts.addWidget(self.countdown_btn, 1)
        acts.addWidget(self.target_spin); acts.addWidget(self.auto_btn, 1)
        acts.addWidget(self.every_label); acts.addWidget(self.every_spin)
        acts.addWidget(self.open_cal_btn); acts.addWidget(self.advanced_btn)
        central = QWidget()
        lay = QVBoxLayout(central); lay.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN); lay.setSpacing(SPACING)
        lay.addLayout(top); lay.addWidget(self.list_label); lay.addWidget(self.user_row)
        lay.addWidget(self.preview, 1); lay.addWidget(self.info)
        lay.addLayout(fold); lay.addLayout(acts)
        if self._os is not None:
            lay.addWidget(self._os)
        lay.addWidget(self.thumbs_scroll); lay.addWidget(self.status)
        self.setCentralWidget(central)

    def _connect_signals(self) -> None:
        self.van_edit.editingFinished.connect(self._refresh_cameras)
        self.use_db.toggled.connect(lambda _on: self._refresh_cameras())
        self.camera_combo.currentIndexChanged.connect(lambda _i: self._camera_chosen())
        self.try_btn.clicked.connect(self._start_camera)
        self.size_combo.currentIndexChanged.connect(lambda _i: self._start_camera())
        self.name_combo.currentTextChanged.connect(lambda _t: self._sync_buttons())
        self.serial_edit.textChanged.connect(lambda _t: self._sync_buttons())
        self.browse_btn.clicked.connect(self._browse)
        self.folder_edit.textChanged.connect(lambda _t: self._folder_changed())
        self.grab_btn.clicked.connect(lambda: self._grab(False))
        self.countdown_btn.clicked.connect(self._start_countdown)
        self.auto_btn.clicked.connect(self._toggle_auto)
        self.target_spin.valueChanged.connect(lambda _v: self._auto_button_text())
        self.open_cal_btn.clicked.connect(self._open_calibration)
        self.advanced_btn.clicked.connect(self._advanced)
        self._tick = QTimer(self); self._tick.setInterval(1000); self._tick.timeout.connect(self._countdown_step)
        if self._os is not None:
            self._os.want_photos.connect(self._os_take_photos)
            self._os.busy_changed.connect(self._os_busy)
            self._os.rated.connect(self._os_rated)
            self._os.finish_requested.connect(self._os_finish)

    def _apply_styles(self) -> None:
        self.setStyleSheet(STYLESHEET_MAIN)
        for b in (self.try_btn, self.browse_btn, self.open_cal_btn, self.advanced_btn):
            b.setFixedHeight(BUTTON_H)
        for w in (self.van_edit, self.camera_combo, self.folder_edit, self.serial_edit, self.name_combo, self.size_combo):
            w.setFixedHeight(INPUT_H)
        self.grab_btn.setObjectName("primary_button"); self.grab_btn.setMinimumHeight(56)
        self.countdown_btn.setMinimumHeight(56)
        self.grab_btn.setStyleSheet("font-size: 16pt; font-weight: bold;")
        self.countdown_btn.setStyleSheet("font-size: 13pt;")
        self.preview.setStyleSheet("background: black; color: rgb(150,150,150); font-size: 14pt;")
        self.overlay.setStyleSheet("color: white; font-size: 120pt; font-weight: bold; background: rgba(0,0,0,90);")
        self.list_label.setStyleSheet(DIM); self.info.setStyleSheet(DIM)
        self.count_label.setStyleSheet("font-weight: bold;")
        self.resize(1280, 720)

    def _load_initial_state(self) -> None:
        van, camera, folder, use_db = self._args
        s = QSettings(ORG, APP)
        self._quality = int(s.value("jpeg_quality", 95))
        self._countdown_s = int(s.value("countdown_s", 3))
        self._grab_key = str(s.value("grab_key", "Space"))
        self._shortcut = QShortcut(QKeySequence(self._grab_key), self)
        self._shortcut.activated.connect(lambda: self._grab(False))
        if not van:
            from src.van_scan import van_from_computer
            van = van_from_computer() if use_db else ""
        self.van_edit.setText(van)
        if self._os is not None:
            self.setWindowTitle(self.windowTitle() + "   -   Old School")
            self.folder_title.setText("Site folder:")
            self.folder_edit.setReadOnly(True); self.folder_edit.setPlaceholderText("Pick the folder for the Old School photos")
            self.browse_btn.setText("Pick folder...")
            for w in (self.grab_btn, self.countdown_btn, self.auto_btn, self.target_spin, self.every_label,
                      self.every_spin, self.open_cal_btn, self.advanced_btn):
                w.hide()
            self._shortcut.setEnabled(False)          # no grab key: Save image is the only way
            QTimer.singleShot(0, self._os_begin)
        elif self._add_to is not None:
            self.folder_title.setText("Adding to:")
            self.folder_edit.setText(str(self._add_to)); self.folder_edit.setReadOnly(True)
            self.browse_btn.setEnabled(False)
        else:
            self.folder_edit.setText(folder or str(s.value("folder", "") or ""))
        self._want_camera = camera
        self.use_db.blockSignals(True); self.use_db.setChecked(use_db); self.use_db.blockSignals(False)
        self.user_row.hide()
        self._sync_buttons()
        self._refresh_cameras()
        if self._add_to is not None:
            self._say(f"Adding photos to {self._add_to.name} (the calibration app asked for more). "
                      f"Press Take {self.target_spin.value()} photos when the board is ready.", "")

    # ── the camera list ──────────────────────────────────────────────────────
    def _inputs(self) -> list[str]:
        if self._names is None:
            from src.capture.dshow_names import video_inputs
            self._names = video_inputs()
        return self._names

    def _refresh_cameras(self) -> None:
        van = self.van_edit.text().strip().upper()
        key = (van, self.use_db.isChecked())
        if self._os is not None and self._os.busy:
            return                     # Old School: never change the camera during a position
        if self._closing or key == self._listed_for:
            return                     # e.g. focus leaving the van box on close: nothing changed
        self._listed_for = key
        self._stop_camera()
        names = self._inputs()
        if self.use_db.isChecked() and van:
            self.list_label.setText(f"Looking up {van}'s cameras in the van database...")
            self._list_worker = _ListWorker(van, names, self)
            self._list_worker.done.connect(self._db_list_done)
            self._list_worker.start()
        else:
            self._populate_camera_list(cam_list.from_ports(names), "Cameras: the inputs Windows reports. "
                                       "Say which camera each one is, and type its serial.")

    def _db_list_done(self, cams, msg) -> None:
        if self._closing:
            return
        if cams:
            self._populate_camera_list(cams, f"Cameras: from the van database ({self.van_edit.text().strip().upper()}).")
        else:
            self._populate_camera_list(cam_list.from_ports(self._inputs()),
                                       f"{msg}  Using the inputs Windows reports instead.")

    def _create_camera_item(self, cam) -> None:
        """One entry in the camera list (greyed out when Capture can't use it)."""
        text = cam.label if cam.supported else f"{cam.name}  -  {cam.why}"
        self.camera_combo.addItem(text)
        if not cam.supported:
            item = self.camera_combo.model().item(self.camera_combo.count() - 1)
            item.setEnabled(False)

    def _clear_camera_list(self) -> None:
        self.camera_combo.blockSignals(True)
        self.camera_combo.clear()
        self.camera_combo.blockSignals(False)

    def _populate_camera_list(self, cams, where: str) -> None:
        self._clear_camera_list()
        self._cams = list(cams)
        self.camera_combo.blockSignals(True)
        for c in self._cams:
            self._create_camera_item(c)
        self.camera_combo.setPlaceholderText("Pick the camera..." if self._cams else "No cameras found")
        pick = -1
        if self._want_camera:
            pick = next((i for i, c in enumerate(self._cams) if c.supported and
                         c.name.lower() == self._want_camera.lower()), -1)
        self.camera_combo.setCurrentIndex(pick)
        self.camera_combo.blockSignals(False)
        self.list_label.setText(where)
        self._camera_chosen()

    # ── one camera ───────────────────────────────────────────────────────────
    def _camera_chosen(self) -> None:
        self._stop_camera()
        i = self.camera_combo.currentIndex()
        self._cam = self._cams[i] if 0 <= i < len(self._cams) else None
        self._log, self._session, self._delivered = None, None, None
        self._clear_thumbnails(); self._count = 0; self.count_label.setText("0 photos")
        user = self._cam is not None and self._cam.source == "user"
        self.user_row.setVisible(user)
        if user:
            self.size_combo.blockSignals(True); self.size_combo.setCurrentIndex(-1); self.size_combo.blockSignals(False)
        self.preview.setPixmap(QPixmap()); self.preview.setText("No camera yet" if self._cam is None else "Opening...")
        self._start_camera()

    def _expected(self):
        if self._cam is None:
            return None
        e = sizes.expected_size(self._cam)
        if e is None and self.size_combo.currentIndex() >= 0:
            w, h = self.size_combo.currentText().split(" x ")
            e = (int(w), int(h))
        return e

    def camera_name(self) -> str:
        if self._cam is None:
            return ""
        return self._cam.name or self.name_combo.currentText().strip()

    def serial(self) -> str:
        if self._cam is None:
            return ""
        return self._cam.serial if self._cam.source == "database" else self.serial_edit.text().strip()

    def _start_camera(self) -> None:
        self._stop_camera()
        if self._closing:
            return
        cam = self._cam
        if cam is None:
            self._sync_buttons(); return
        if not cam.supported:
            self._say(cam.why, "amber"); self._sync_buttons(); return
        want = self._expected()
        if want is None:
            self.preview.setText("Pick the camera's size (top) to start the picture.")
            self._say("This input's size isn't known: pick the camera's size.", "amber"); self._sync_buttons(); return
        from src.capture import bitflow
        if bitflow.is_bitflow_port(cam.port):
            index = None
        else:
            index = cam_list.resolve_index(cam.port, self._inputs())
            if index is None:
                self._say(f"{cam.name or cam.port}: its input ({cam.port}) is not on this PC.", "red"); self._sync_buttons(); return
        if self._factory is not None:
            src = self._factory(cam, index)
        elif index is None:
            src = bitflow.BitFlowSource(bitflow.board_number(cam.port), self.camera_name())
        else:
            from src.capture.source import DShowSource
            src = DShowSource(index, self.camera_name(), port=cam.port)
        from src.capture.grabber import GrabWorker
        self._no_signal, self._warning = False, ""
        self._worker = GrabWorker(src, want[0], want[1], self.camera_name(), self)
        self._worker.opened.connect(self._opened)
        self._worker.preview.connect(self._show_preview)
        self._worker.saved.connect(self._saved)
        self._worker.refused.connect(self._refused)
        self._worker.stopped.connect(lambda m: (self._say(m, "red"), self._sync_buttons()))
        self._worker.start()
        self._say(f"Opening {self.camera_name() or cam.port}...", "")
        self._sync_buttons()

    def _stop_camera(self) -> None:
        if self._auto is not None:
            self._stop_auto()
        if self._worker is not None:
            w, self._worker = self._worker, None
            w.stop()
        self._delivered = None
        self._signal, self._scaling = None, None
        self._sync_buttons()

    def _opened(self, r) -> None:
        if not r.ok:
            self.preview.setPixmap(QPixmap()); self.preview.setText("No picture")
            self._say(r.message, "red"); self._sync_buttons(); return
        self._delivered = (r.width, r.height)
        self._signal = getattr(r, "signal", None)
        kind = sizes.scaling(self._expected(), self._signal)
        warn = [w for w in (sizes.size_warning(self._expected(), self._delivered, self.camera_name()),
                            cam_list.other_pc_warning(self._cam)) if w]
        if kind:
            e = self._expected()
            warn.append(f"{self.camera_name() or 'The camera'} sends {self._signal.text()}; photos are taken at "
                        f"{e[0]} x {e[1]} (the card is {kind}).")
        self._warning = "  ".join(warn)            # stays up: a later "live" never hides it
        self._opened_again()
        self._update_info(0.0)
        self._sync_buttons()
        if kind:
            QTimer.singleShot(0, self._check_scaling)

    def _check_scaling(self) -> None:
        """Ask once whether the crew knew the card scales this camera; the photos stay at the ACS size."""
        cam, e, sig = self._cam, self._expected(), self._signal
        kind = sizes.scaling(e, sig)
        if cam is None or not kind or self._closing:
            return
        key = (cam.port, e)
        if key not in self._scaling_asked:
            self._scaling_asked[key] = self._ask_scaling(
                sizes.scaling_question(e, sig, self.camera_name(), cam.source == "database"))
        knew = self._scaling_asked[key]
        self._scaling = {"camera_signal": sig.text(), "camera_size": f"{sig.width}x{sig.height}",
                         "interlaced": sig.interlaced, "camera_fps": sig.fps,
                         "photo_size": f"{e[0]}x{e[1]}", "card": kind, "crew_knew": knew}
        if self._log is not None:
            self._log.data["scaling"] = self._scaling; self._log.write()
        if knew is False:
            self._warning += "  Check this camera's ACS settings."
            self._opened_again()

    def _ask_scaling(self, text: str) -> bool:
        """Yes = the crew knew.  (Tests replace this.)"""
        b = QMessageBox.question(self, "Camera size is not the ACS size", text,
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                 QMessageBox.StandardButton.Yes)
        return b == QMessageBox.StandardButton.Yes

    def _update_info(self, fps: float) -> None:
        c = self._cam
        if c is None:
            self.info.setText(""); return
        e = self._expected()
        sig = self._signal
        rate = (f"   ·   camera sends {sig.text()}" if sig is not None and sig.locked
                else f"   ·   {fps:.0f} frames/s" if fps else "")
        self.info.setText(f"Camera {self.camera_name() or '?'}   ·   input {c.port}   ·   serial {self.serial() or '?'}   ·   "
                          f"expected {e[0]} x {e[1]}" + (f"   ·   delivered {self._delivered[0]} x {self._delivered[1]}"
                                                         if self._delivered else "") + rate)

    def _show_preview(self, img, no_signal: bool, fps: float) -> None:
        pm = QPixmap.fromImage(img).scaled(self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
        self.preview.setPixmap(pm)
        self._update_info(fps)
        if no_signal != getattr(self, "_no_signal", None):
            self._no_signal = no_signal
            if no_signal:
                self._say(f"{self.camera_name() or 'This input'}: no signal from the camera (the card shows its "
                          "colour bars). Check the cable and that the camera is on.", "red")
            elif self._delivered:
                self._opened_again()
            self._sync_buttons()

    def _opened_again(self) -> None:
        if getattr(self, "_warning", ""):
            self._say(self._warning, "amber")
        else:
            self._say(f"{self.camera_name() or 'The camera'} is live.", "green")

    # ── grab ─────────────────────────────────────────────────────────────────
    def _ready_to_grab(self) -> bool:
        return (self._worker is not None and self._delivered is not None and not getattr(self, "_no_signal", False)
                and not self._busy_saving and bool(self.camera_name()))

    def _grab(self, countdown: bool) -> None:
        if not self._ready_to_grab():
            if self._cam is not None and self._cam.source == "user" and not self.camera_name():
                self._say("Say which camera this input is (top) before grabbing.", "amber")
            return
        if not self._ensure_session():
            return
        self._busy_saving = True
        self._sync_buttons()
        self._pending_countdown = countdown
        self._worker.request_grab(str(self._session), self._quality, countdown)

    def _ensure_session(self) -> bool:
        """The base folder (ask if empty) and this camera's subfolder + log (made once).
        Adding mode: the folder the calibration app graded, for the camera it named only."""
        if self._add_to is not None:
            if self._want_camera and self.camera_name().lower() != self._want_camera.lower():
                self._say(f"These photos are for {self._want_camera}: pick {self._want_camera}, "
                          f"not {self.camera_name() or 'this input'}.", "red")
                return False
            if not self._add_to.is_dir():
                self._say(f"The folder {self._add_to} is not there any more.", "red"); return False
            if self._log is None:
                self._session = self._add_to
                self._start_log()
            return True
        if self._os is not None:
            return self._session is not None and self._os.busy      # the position folder
        folder = self.folder_edit.text().strip()
        if not folder:
            self._browse()
            folder = self.folder_edit.text().strip()
            if not folder:
                return False
        if self._log is None:
            from src.capture.saver import session_folder
            try:
                self._session = session_folder(folder, self.camera_name(), self.serial())
            except OSError as exc:
                self._say(f"Could not make a folder in {folder}: {exc}", "red"); return False
            self._start_log()
        return True

    def _start_log(self) -> None:
        self._log = CaptureLog(self._session, self.van_edit.text().strip().upper(), self.camera_name(),
                               self._cam.source, self._cam.port, self.serial(), self._expected(),
                               self._delivered, self.use_db.isChecked())
        if self._signal is not None:
            self._log.data["camera_signal"] = self._signal.text()
        if self._scaling is not None:
            self._log.data["scaling"] = self._scaling
        if self._add_to is not None:
            self._log.data["added_to_folder"] = True
        self._log.write()

    # ── auto grab (one person: hold the board, Capture saves) ────────────────
    def _auto_button_text(self) -> None:
        if self._auto is None:
            self.auto_btn.setText(f"Take {self.target_spin.value()} photos")

    def _toggle_auto(self) -> None:
        if self._auto is not None:
            self._stop_auto("Stopped.")
            return
        if not self._ready_to_grab() or not self._ensure_session():
            return
        from src.capture.autograb import AutoGrabThread
        every, n = self.every_spin.value(), self.target_spin.value()
        self._auto = AutoGrabThread(self._worker, n, parent=self, every_s=every)
        self._auto.state.connect(self._auto_state)
        self._auto.want_save.connect(self._auto_save)
        self._auto_says(f"{n} PHOTOS, ONE EVERY {every:g} S")
        self._auto.start()
        self.auto_btn.setText("Stop")
        self._say(f"Taking {n} photos, one every {every:g} s: move the board to a new place and angle "
                  "between photos, all over the picture.", "")
        self._sync_buttons()

    def _stop_auto(self, msg: str = "", colour: str = "") -> None:
        a, self._auto = self._auto, None
        if a is not None:
            a.stop()
            if self._os is not None:
                self._os.photos_done(list(self._os_paths))     # done, stopped or the camera went
        self.auto_label.hide()
        self._auto_button_text()
        if msg:
            self._say(msg, colour)
        self._sync_buttons()

    def _auto_says(self, text: str, colour: str = "white") -> None:
        self.auto_label.setStyleSheet(f"color: {colour}; font-size: 36pt; font-weight: bold; "
                                      "background: rgba(0,0,0,110); padding: 8px;")
        self.auto_label.setText(text)
        self.auto_label.setGeometry(0, 0, self.preview.width(), 90)
        self.auto_label.show(); self.auto_label.raise_()

    def _auto_state(self, what: str, n: int, target: int) -> None:
        if self._auto is None:
            return
        from src.capture.autograb import SAY
        if self._os is not None:
            if what == "done":
                self._stop_auto(f"Saved {n} photos in {self._session.name}.", "green")
                self.auto_label.hide()
            else:
                self._auto_says(f"PHOTO  {n} / {target}" if what == "saved" else f"NO PICTURE   {n} / {target}",
                                "rgb(60,220,60)" if what == "saved" else "rgb(230,180,40)")
            return
        if what == "done":
            self._stop_auto(f"Done: {n} photos. Press Open in calibration app to grade them.", "green")
            self._auto_says(f"DONE  {n} / {target}", "rgb(60,220,60)")
            QTimer.singleShot(4000, self.auto_label.hide)
            return
        if what == "saved":
            self._auto_says(f"SAVED  {n} / {target}", "rgb(60,220,60)")
        else:
            self._auto_says(f"{SAY.get(what, what.upper())}   {n} / {target}",
                            "rgb(230,180,40)")

    def _auto_save(self, frame, _sig) -> None:
        if self._auto is None or self._worker is None or self._busy_saving or not self._ensure_session():
            if self._auto is not None:
                self._auto.answer(False)
            return
        self._busy_saving = True
        self._pending_countdown = False
        self._worker.request_grab(str(self._session), self._quality, False, frame=frame)

    def _saved(self, path: str, w: int, h: int, countdown: bool, thumb) -> None:
        if self._log is not None:
            self._log.add(Path(path), w, h, countdown)
        if self._os is not None:
            self._os_paths.append(path)
        self._count += 1
        self.count_label.setText(f"{self._count} photo{'s' if self._count != 1 else ''}")
        self._create_thumbnail_widget(thumb, Path(path).name)
        self._grab_done(f"Saved {Path(path).name} ({w} x {h}) in {Path(path).parent.name}.", "green")
        if self._auto is not None:
            self._auto.answer(True)

    def _refused(self, msg: str) -> None:
        self._grab_done(msg, "red")
        if self._auto is not None:
            self._auto.answer(False)

    def _grab_done(self, msg: str, colour: str) -> None:
        self._busy_saving = False
        self._say(msg, colour)
        self._sync_buttons()

    def _start_countdown(self) -> None:
        if not self._ready_to_grab() or self._tick.isActive():
            return
        self._countdown_left = self._countdown_s
        self.overlay.setGeometry(self.preview.rect()); self.overlay.setText(str(self._countdown_left)); self.overlay.show()
        self._tick.start()

    def _countdown_step(self) -> None:
        self._countdown_left -= 1
        if self._countdown_left > 0:
            self.overlay.setText(str(self._countdown_left)); return
        self._tick.stop(); self.overlay.hide()
        self._grab(True)

    # ── last photos ──────────────────────────────────────────────────────────
    def _create_thumbnail_widget(self, img, name: str) -> None:
        lbl = QLabel(); lbl.setPixmap(QPixmap.fromImage(img)); lbl.setToolTip(name)
        self._thumb_layout.insertWidget(0, lbl)
        self.thumbs_scroll.show()
        while self._thumb_layout.count() > 13:                # keep the last 12 (+ the stretch)
            it = self._thumb_layout.takeAt(self._thumb_layout.count() - 2)
            if it.widget():
                it.widget().deleteLater()

    def _clear_thumbnails(self) -> None:
        self.thumbs_scroll.hide()                       # no empty strip: the preview gets the room
        while self._thumb_layout.count() > 1:
            it = self._thumb_layout.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    # ── folder, calibration app, advanced ────────────────────────────────────
    def _browse(self) -> None:
        if self._os is not None:
            if self._os.site is None:
                self._os_begin()
            return
        d = QFileDialog.getExistingDirectory(self, "Folder for the photos", self.folder_edit.text())
        if d:
            self.folder_edit.setText(d)

    def _folder_changed(self) -> None:
        self._log, self._session = None, None                  # a new base folder: new session folder
        if self._add_to is None:                                # adding mode never changes the saved base folder
            QSettings(ORG, APP).setValue("folder", self.folder_edit.text().strip())
        self._sync_buttons()

    def _camera_args(self) -> list[str]:
        return ["--camera", self.camera_name()] if self.camera_name() else []

    def _open_calibration(self) -> None:
        folder = str(self._session) if self._session else self.folder_edit.text().strip()
        if not folder:
            return
        if getattr(sys, "frozen", False):
            exe = Path(sys.executable).with_name("SurveyorCalibration.exe")
            ok = QProcess.startDetached(str(exe), ["--folder", folder] + self._camera_args())
        else:
            root = _project_root()
            ok = QProcess.startDetached(sys.executable, [str(root / "main.py"), "--folder", folder] + self._camera_args(),
                                        str(root))
        ok = ok[0] if isinstance(ok, tuple) else ok
        self._say("Opening the calibration app on this folder..." if ok else
                  "Could not start the calibration app.", "" if ok else "red")

    def _advanced(self) -> None:
        d = AdvancedDialog(self._quality, self._countdown_s, self._grab_key, self)
        if d.exec():
            self._quality, self._countdown_s, self._grab_key = d.values()
            s = QSettings(ORG, APP)
            s.setValue("jpeg_quality", self._quality); s.setValue("countdown_s", self._countdown_s)
            s.setValue("grab_key", self._grab_key)
            self._shortcut.setKey(QKeySequence(self._grab_key))

    # ── state ────────────────────────────────────────────────────────────────
    def _sync_buttons(self) -> None:
        ready = self._ready_to_grab()
        auto = self._auto is not None
        self.grab_btn.setEnabled(ready and not auto); self.countdown_btn.setEnabled(ready and not auto)
        self.auto_btn.setEnabled(auto or (ready and self._worker is not None))
        self.target_spin.setEnabled(not auto); self.every_spin.setEnabled(not auto)
        self.try_btn.setEnabled(self._cam is not None and self._cam.supported)
        self.open_cal_btn.setEnabled(bool(self.folder_edit.text().strip()))
        if self._os is not None:
            self.browse_btn.setEnabled(self._os.site is None)
            self._os.set_camera(self.camera_name(), self.serial(), ready and not auto)

    def _say(self, text: str, colour: str = "") -> None:
        c = {"green": "rgb(60,200,60)", "amber": "rgb(230,180,40)", "red": "rgb(255,107,107)"}.get(colour, "rgb(200,200,200)")
        self.status.setStyleSheet(f"color: {c}; font-size: 11pt;")
        self.status.setText(text)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if self.overlay.isVisible():
            self.overlay.setGeometry(self.preview.rect())
        if self.auto_label.isVisible():
            self.auto_label.setGeometry(0, 0, self.preview.width(), 90)

    # ── Old School (Phase 8) ─────────────────────────────────────────────────
    def _ask_root(self) -> str:
        """The root folder for this Old School collection.  (Tests replace this.)"""
        last = str(QSettings(ORG, APP).value("old_school_root", "") or "")
        return QFileDialog.getExistingDirectory(self, "Folder for the Old School photos", last)

    def _os_begin(self) -> None:
        """Root folder -> ExtrinsicAran<XX>_<date time> -> start the POS logger in it."""
        if self._os is None or self._os.site is not None or self._closing:
            return
        root = self._os_root or self._ask_root()
        if not root:
            self._say("Pick the folder for the Old School photos (Pick folder...).", "amber"); return
        from src.capture.oldschool import site_folder_name
        site = Path(root) / site_folder_name(self.van_edit.text().strip())
        try:
            site.mkdir(parents=True)
        except OSError as exc:
            self._say(f"Could not make a folder in {root}: {exc}", "red"); return
        if not self._os_root:
            QSettings(ORG, APP).setValue("old_school_root", root)
        self.folder_edit.setText(str(site))
        self._os.start(site)
        self._sync_buttons()

    def _ask_finish(self, text: str) -> bool:
        """Finish collection: close Capture?  (Tests replace this.)"""
        b = QMessageBox.question(self, "Finish collection", text,
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                 QMessageBox.StandardButton.No)
        return b == QMessageBox.StandardButton.Yes

    def _os_finish(self) -> None:
        """Finish collection (Derek, 2026-12-08): ask, then close; closing stops the POS recording cleanly."""
        if self._os is None or self._os.busy:
            return
        site = self._os.site
        text = ("Finish the Old School collection?\n\n" + self._os.finish_summary()
                + "\n\nThis stops the POS recording and closes Capture."
                + (f"\nEverything is saved in:\n{site}" if site else ""))
        if self._ask_finish(text):
            self.close()

    def _os_busy(self, busy: bool) -> None:
        """While a position is collected the camera can't change."""
        for w in (self.camera_combo, self.van_edit, self.use_db, self.try_btn, self.name_combo,
                  self.serial_edit, self.size_combo):
            w.setEnabled(not busy)
        if not busy:
            self._sync_buttons()

    def _os_take_photos(self, folder, n: int, every: float) -> None:
        self._session, self._log, self._os_paths = Path(folder), None, []
        if not self._ready_to_grab() or self._auto is not None:
            self._os.photos_done([]); return
        self._start_log()
        self._clear_thumbnails()
        from src.capture.autograb import AutoGrabThread
        self._auto = AutoGrabThread(self._worker, n, parent=self, every_s=every)
        self._auto.state.connect(self._auto_state)
        self._auto.want_save.connect(self._auto_save)
        self._auto_says(f"PHOTO  0 / {n}", "white")
        self._auto.start()
        self._say(f"Taking {n} photos into {Path(folder).name}...", "")
        self._sync_buttons()

    def _os_rated(self, folder, data: dict) -> None:
        if self._log is None or self._log.folder != Path(folder):
            if self._cam is not None:
                self._session = Path(folder); self._start_log()
            else:                       # no photos and no camera: still keep the rating
                self._log = CaptureLog(folder, self.van_edit.text().strip().upper(), data.get("camera", ""),
                                       "", "", data.get("serial", ""), None, None, self.use_db.isChecked())
        self._log.data["old_school"] = data
        self._log.write()
        self._session, self._log = None, None

    def _ask_close(self) -> bool:
        """A position is still logging: close anyway?  (Tests replace this.)"""
        b = QMessageBox.question(self, "Position not finished",
                                 "A position is still being logged. If you close now it will be NOT PASSED. Close?",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                 QMessageBox.StandardButton.No)
        return b == QMessageBox.StandardButton.Yes

    def closeEvent(self, e) -> None:
        if self._os is not None and self._os.busy and not self._closing and not self._ask_close():
            e.ignore(); return
        self._closing = True
        if self._os is not None:
            self._os.close_pos()
        self._tick.stop()
        self._stop_camera()
        if self._list_worker is not None:
            self._list_worker.wait(8000)
        super().closeEvent(e)
