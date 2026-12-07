"""report_screen.py — One camera, step 2: the result.

Top, always in view: the one line the crew needs (PASS — you're done, or
NOT PASSED — get N more photos) and the 3x3 squares, each saying "Done" or
how many more photos to take there and how.  Everything below is
information only: why, photos left out, the numbers.
Emits save_requested(), new_calibration_requested() and take_more_requested() (the
"Take 50 more" button: shown when another batch of photos can fix a NOT PASSED).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.board import BoardConfig
from src.calibrator import CalibrationResult
from src.coverage import GOOD, POOR, WEAK, compute_grid, limits_text
from src.grading import PHOTO_BATCH, REPEAT_MAX_MRAD
from src.styles import (
    BUTTON_H, MARGIN, SPACING,
    C_TEXT_DIM,
    C_AMBER, C_AMBER_BG, C_GREEN, C_GREEN_BG, C_RED, C_RED_BG,
)

# 3x3 coverage grid colours: (text/border, background) per status
_GRID_COLOURS = {
    GOOD: (C_GREEN, C_GREEN_BG),
    WEAK: (C_AMBER, C_AMBER_BG),
    POOR: (C_RED,   C_RED_BG),
}
_GRID_CELL_W = 150
_GRID_CELL_H = 50

# ── Layout constants ─────────────────────────────────────────────────────────
_KEY_W        = 200
_MATRIX_CELL  = 80
_MAX_DIST     = 14     # max distortion coefficients pre-allocated


class ReportScreen(QWidget):
    """Grade banner, details, camera parameters, Save and New Calibration buttons."""

    save_requested                  = Signal()
    new_calibration_requested       = Signal()
    check_requested                 = Signal()      # loaded result: process the photos again and compare
    take_more_requested             = Signal()      # NOT PASSED: open Capture to add another batch here

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._create_widgets()
        self._create_layouts()
        self._connect_signals()
        self._apply_styles()
        self._load_initial_state()

    # ── Widget Construction ───────────────────────────────────────────────────
    def _create_widgets(self) -> None:
        # Title
        self.title_label = QLabel("Calibration Report")

        # Grade banner (src/grading.py): pass/fail + what to shoot next
        self.folder_label  = QLabel("")
        self.folder_label.setWordWrap(True)
        self.folder_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.folder_label.setStyleSheet("color: rgb(170,170,170); font-size: 9pt;")
        # Shown only for a loaded (already saved) calibration
        self.loaded_label  = QLabel("")
        self.loaded_label.setWordWrap(True)
        self.loaded_label.setStyleSheet("color: rgb(230,180,40); font-size: 9pt;")
        self.loaded_label.hide()
        self.grade_banner  = QLabel("")
        self.grade_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.grade_banner.setWordWrap(True)
        self.grade_details = QLabel("")
        self.grade_details.setWordWrap(True)
        self.grade_details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        # Scroll area for the results body
        self.scroll_area    = QScrollArea()
        self.scroll_content = QWidget()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setWidget(self.scroll_content)

        # ── Summary KV labels ──────────────────────────────────────────────
        self.rms_key_label        = QLabel("RMS Reprojection Error:")
        self.rms_val_label        = QLabel("—")

        self.images_key_label     = QLabel("Images Used:")
        self.images_val_label     = QLabel("—")

        self.focal_key_label      = QLabel("Focal Length:")
        self.focal_val_label      = QLabel("—")

        self.principal_key_label  = QLabel("Principal Point:")
        self.principal_val_label  = QLabel("—")

        self.resolution_key_label = QLabel("Image Resolution:")
        self.resolution_val_label = QLabel("—")

        # ── 3x3 image coverage section ─────────────────────────────────────
        self.grid_section_label = QLabel("Details")
        self.grid_frame         = QFrame()
        self.grid_cells = [[QLabel("—") for _ in range(3)] for _ in range(3)]
        # "This lens" panel beside the squares: lens steady, sharpness, which camera, photos
        self.steady_box         = QLabel("")
        self.steady_box.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.steady_box.setWordWrap(True)
        self.steady_box.setTextFormat(Qt.TextFormat.RichText)
        self._who = ("", "", "", "")      # van, camera, serial, image folder
        self.grid_legend        = QLabel(limits_text())
        self.grid_legend.setWordWrap(True)
        self.grid_advice        = QLabel("")
        self.grid_advice.setWordWrap(True)
        self.grid_advice.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        # ── Camera matrix section ──────────────────────────────────────────
        self.matrix_section_label = QLabel("Camera Matrix")
        self.matrix_frame         = QFrame()
        self.matrix_frame.setFrameShape(QFrame.Shape.Box)
        # 3×3 grid of value labels
        self.matrix_labels = [
            [QLabel("—") for _ in range(3)]
            for _ in range(3)
        ]

        # ── Distortion coefficients section ───────────────────────────────
        self.dist_section_label = QLabel("Distortion Coefficients")
        self.dist_frame         = QFrame()
        self.dist_frame.setFrameShape(QFrame.Shape.Box)
        self.dist_key_labels = [QLabel(n) for n in
                                ["k1","k2","p1","p2","k3",
                                 "k4","k5","k6","s1","s2",
                                 "s3","s4","tx","ty"]]
        self.dist_val_labels = [QLabel("—") for _ in range(_MAX_DIST)]

        # ── Board parameters section ───────────────────────────────────────
        self.board_section_label  = QLabel("Board Parameters")
        self.board_squares_key    = QLabel("Squares X × Y:")
        self.board_squares_val    = QLabel("—")
        self.board_cell_key       = QLabel("Cell Size (mm):")
        self.board_cell_val       = QLabel("—")
        self.board_marker_key     = QLabel("Marker Size (mm):")
        self.board_marker_val     = QLabel("—")
        self.board_dict_key       = QLabel("Detection:")
        self.board_dict_val       = QLabel("—")

        # ── Action buttons ─────────────────────────────────────────────────
        # The buttons sit in the top bar row (OneCameraScreen.actions; Derek, 2026-11-11), like Load Extrinsic.
        self.save_button    = QPushButton("Save all formats")
        self.save_button.setToolTip("One result folder next to the photos: <van>_<camera>_<serial>_Lens_<date> "
                                    "(report and fleet XML on top, Details\\, Formats\\)")
        self.save_button.setObjectName("primary_button")
        self.save_button.setFixedHeight(BUTTON_H)
        self.save_button.setEnabled(False)

        self.new_cal_button = QPushButton("New Calibration")
        self.new_cal_button.setFixedHeight(BUTTON_H)
        # Pop-up photo check (src/viewer: separate window, reads the files beside the photos)
        self.view_button = QPushButton("View photos...")
        self.view_button.setFixedHeight(BUTTON_H)
        self.view_button.clicked.connect(self._open_viewer)
        self.check_button = QPushButton("Check by re-running")
        self.check_button.setFixedHeight(BUTTON_H)
        self.check_button.setToolTip("Process the photos again with this app (nothing in the folder changes) "
                                     "and compare with the saved lens.")
        self.check_button.clicked.connect(self.check_requested.emit)
        self.check_button.hide()
        self.more_button = QPushButton(f"Take {PHOTO_BATCH} more")
        self.more_button.setFixedHeight(BUTTON_H)
        self.more_button.setToolTip(f"Open SurveyorCapture on this camera and folder to take another {PHOTO_BATCH} "
                                    "photos; then open them here again.")
        self.more_button.clicked.connect(self.take_more_requested.emit)
        self.more_button.hide()
        self.wants_more = False

        # ── Outlier panel (hidden until bad images found) ──────────────────
        self.outlier_group   = QGroupBox("Photos left out automatically")
        self.outlier_label   = QLabel()
        self.outlier_label.setWordWrap(True)
        self.outlier_group.hide()

    # ── Layout ────────────────────────────────────────────────────────────────
    def _create_layouts(self) -> None:
        # 3x3 coverage grid
        self.cov_grid = QGridLayout(self.grid_frame)
        self.cov_grid.setSpacing(4)
        self.cov_grid.setContentsMargins(0, 0, 0, 0)
        for r in range(3):
            for c in range(3):
                lbl = self.grid_cells[r][c]
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl.setMinimumSize(_GRID_CELL_W, _GRID_CELL_H)
                self.cov_grid.addWidget(lbl, r, c)


        # Camera matrix inner grid
        self.matrix_grid = QGridLayout(self.matrix_frame)
        self.matrix_grid.setSpacing(2)
        for r in range(3):
            for c in range(3):
                lbl = self.matrix_labels[r][c]
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl.setFixedSize(_MATRIX_CELL, 24)
                self.matrix_grid.addWidget(lbl, r, c)

        # Distortion coefficients inner grid
        self.dist_grid = QGridLayout(self.dist_frame)
        self.dist_grid.setSpacing(2)
        for i in range(_MAX_DIST):
            self.dist_key_labels[i].setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.dist_val_labels[i].setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.dist_val_labels[i].setFixedWidth(72)
            self.dist_grid.addWidget(self.dist_key_labels[i], 0, i)
            self.dist_grid.addWidget(self.dist_val_labels[i], 1, i)

        # Summary form (key-value pairs)
        self.summary_layout = QGridLayout()
        self.summary_layout.setSpacing(SPACING)
        self.summary_layout.setColumnMinimumWidth(0, _KEY_W)
        pairs = [
            (self.rms_key_label,        self.rms_val_label),
            (self.images_key_label,     self.images_val_label),
            (self.focal_key_label,      self.focal_val_label),
            (self.principal_key_label,  self.principal_val_label),
            (self.resolution_key_label, self.resolution_val_label),
        ]
        for row, (key_lbl, val_lbl) in enumerate(pairs):
            self.summary_layout.addWidget(key_lbl, row, 0)
            self.summary_layout.addWidget(val_lbl, row, 1)

        # Outlier panel layout
        self.outlier_layout = QVBoxLayout()
        self.outlier_layout.setSpacing(SPACING)
        self.outlier_layout.addWidget(self.outlier_label)
        self.outlier_group.setLayout(self.outlier_layout)

        # Scroll content layout
        self.scroll_main_layout = QVBoxLayout(self.scroll_content)
        self.scroll_main_layout.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        self.scroll_main_layout.setSpacing(SPACING * 2)
        self.scroll_main_layout.addWidget(self.grid_section_label)
        self.scroll_main_layout.addWidget(self.grade_details)
        self.scroll_main_layout.addWidget(self.grid_advice)
        self.scroll_main_layout.addWidget(self.grid_legend)
        self.scroll_main_layout.addWidget(self.outlier_group)
        self.scroll_main_layout.addLayout(self.summary_layout)
        self.scroll_main_layout.addWidget(self.matrix_section_label)
        self.scroll_main_layout.addWidget(self.matrix_frame)
        self.scroll_main_layout.addWidget(self.dist_section_label)
        self.scroll_main_layout.addWidget(self.dist_frame)
        self.scroll_main_layout.addWidget(self.board_section_label)
        self.scroll_main_layout.addLayout(self._build_board_layout())
        self.scroll_main_layout.addStretch()

        # Button row
        self.button_layout = QHBoxLayout()       # the buttons themselves are in the top bar row
        self.button_layout.setSpacing(SPACING)

        # Top-level layout
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        self.main_layout.setSpacing(SPACING)
        self.main_layout.addWidget(self.title_label)
        self.main_layout.addWidget(self.folder_label)
        self.main_layout.addWidget(self.loaded_label)
        self.main_layout.addWidget(self.grade_banner)
        top = QHBoxLayout(); top.setSpacing(SPACING)
        top.addWidget(self.grid_frame, 1)            # at least half the width
        top.addWidget(self.steady_box, 1)
        self.main_layout.addLayout(top)              # compact: the details get the room
        self.main_layout.addWidget(self.scroll_area, stretch=1)
        self.main_layout.addLayout(self.button_layout)

    def _build_board_layout(self) -> QGridLayout:
        """Helper: build the board parameters KV grid (used only in _create_layouts)."""
        self.board_kv_layout = QGridLayout()
        self.board_kv_layout.setSpacing(SPACING)
        self.board_kv_layout.setColumnMinimumWidth(0, _KEY_W)
        board_pairs = [
            (self.board_squares_key, self.board_squares_val),
            (self.board_cell_key,    self.board_cell_val),
            (self.board_marker_key,  self.board_marker_val),
            (self.board_dict_key,    self.board_dict_val),
        ]
        for row, (k, v) in enumerate(board_pairs):
            self.board_kv_layout.addWidget(k, row, 0)
            self.board_kv_layout.addWidget(v, row, 1)
        return self.board_kv_layout

    # ── Signals & Slots ───────────────────────────────────────────────────────
    def _connect_signals(self) -> None:
        self.save_button.clicked.connect(self._on_save_button_clicked)
        self.new_cal_button.clicked.connect(self._on_new_cal_button_clicked)

    # ── Styling ───────────────────────────────────────────────────────────────
    def _apply_styles(self) -> None:
        self.title_label.setStyleSheet(
            "font-size: 14pt; font-weight: bold; padding-bottom: 4px;"
        )
        dim = f"rgb({C_TEXT_DIM[0]},{C_TEXT_DIM[1]},{C_TEXT_DIM[2]})"
        for lbl in (
            self.matrix_section_label, self.dist_section_label,
            self.board_section_label, self.grid_section_label,
        ):
            lbl.setStyleSheet(
                f"font-size: 9pt; font-weight: bold; color: {dim};"
                "border-bottom: 1px solid rgb(60,60,60); padding-bottom: 2px;"
            )
        self.outlier_group.setStyleSheet(
            "QGroupBox { border: 1px solid rgb(183,28,28); border-radius: 4px;"
            " margin-top: 8px; font-weight: bold; color: rgb(229,115,115); }"
            "QGroupBox::title { subcontrol-origin: margin; left: 8px; }"
        )
        self.outlier_label.setStyleSheet("color: rgb(229,115,115); font-size: 9pt;")
        self.grid_legend.setStyleSheet(f"font-size: 8pt; color: {dim};")
        self.grid_advice.setStyleSheet("font-size: 9pt;")
        for lbl in (
            self.rms_key_label, self.images_key_label, self.focal_key_label,
            self.principal_key_label, self.resolution_key_label,
            self.board_squares_key, self.board_cell_key,
            self.board_marker_key, self.board_dict_key,
        ):
            lbl.setStyleSheet("font-weight: bold; font-size: 9pt;")
        for lbl in self.dist_key_labels:
            lbl.setStyleSheet(f"font-size: 8pt; color: {dim};")

    # ── Initial State ─────────────────────────────────────────────────────────
    def _load_initial_state(self) -> None:
        # Hide all distortion labels until real data arrives
        for i in range(_MAX_DIST):
            self.dist_key_labels[i].hide()
            self.dist_val_labels[i].hide()

    # ── Business Logic ────────────────────────────────────────────────────────
    def set_data(
        self,
        cal_result: CalibrationResult,
        board_config: BoardConfig,
        image_folder: str = "",
        van: str = "",
        camera: str = "",
        serial: str = "",
    ) -> None:
        """Called by MainWindow after calibration completes."""
        self._who = (van, camera, serial, image_folder)
        from src.photo_folders import folder_lines
        self.folder_label.setText("\n".join(folder_lines(cal_result, image_folder)))
        self._update_summary(cal_result)
        self._update_matrix(cal_result.camera_matrix)
        self._update_dist(cal_result.dist_coeffs)
        self._update_board(board_config)
        self._update_outliers(cal_result)
        self._update_grid(cal_result, getattr(cal_result, "grade", None))
        self._update_grade(cal_result)
        self.save_button.setEnabled(True)

    def _update_grade(self, cal_result: CalibrationResult) -> None:
        """Show the grade: PASS, or what to shoot next."""
        import html
        g = getattr(cal_result, "grade", None)
        self.wants_more = bool(g is not None and getattr(g, "wants_more", False))
        if g is None:
            self.grade_banner.hide(); self.grade_details.hide()
            return
        fg, bg = (C_GREEN, C_GREEN_BG) if g.passed else (C_RED, C_RED_BG)
        self.grade_banner.setText(getattr(g, "action", g.headline))
        self._update_panel(cal_result, g)
        self.grade_banner.setStyleSheet(
            f"font-size: 13pt; font-weight: bold; padding: 5px; border-radius: 4px;"
            f"color: rgb({fg[0]},{fg[1]},{fg[2]}); background: rgb({bg[0]},{bg[1]},{bg[2]});"
        )
        parts = []
        rp = g.repeatability
        if rp is not None:
            parts.append(f"<b>Repeatability:</b> about {rp.at_10m_mm:.0f} mm at 10 m "
                         f"({rp.est_error_p95_mrad:.2f} mrad). Limit {REPEAT_MAX_MRAD * 10:g} mm.")
        parts += [f"<b>STOP:</b> {html.escape(s)}" for s in g.hard_stops]
        parts += [f"&bull; {html.escape(r)}" for r in g.reasons]
        parts += [f"<span style='color:#e0b050'>&#9888; {html.escape(w)}</span>"
                  for w in getattr(g, "warnings", [])]
        bl = getattr(g, "blur_median_px", float("nan"))
        if bl == bl:
            parts.append(f"<b>Sharpness:</b> dot edge blur {bl:.1f} px (sharp is about 1 px).")
        # Per-area photos are in the squares; only the rest is listed here.
        from src.coverage import COL_NAMES, ROW_NAMES
        areas = tuple(f"{r}-{c}" for r in ROW_NAMES for c in COL_NAMES) + ("Centre",)
        other = [c for c in g.coaching if not c.startswith(areas)]
        if other:
            parts.append("<b>Also:</b>")
            parts += [f"&nbsp;&nbsp;&rarr; {html.escape(c)}" for c in other]
        if g.worst_images:
            parts.append("<b>Worst photos:</b> " + ", ".join(
                f"{html.escape(Path(p).name)} ({e:.1f} px)" for p, e in g.worst_images))
        if not g.passed:
            parts.append("<i>Saving still writes every file next to the photos.</i>")
        self.grade_details.setText("<br>".join(parts))
        self.grade_banner.show(); self.grade_details.show()

    def set_loaded(self, note: str) -> None:
        """A saved calibration was loaded (note) or a fresh run is shown ('')."""
        self.loaded_label.setText(note)
        self.loaded_label.setVisible(bool(note))
        self.check_button.setVisible(bool(note))
        self.check_button.setEnabled(True)
        self.title_label.setText("Calibration Report (loaded)" if note else "Calibration Report")

    def _open_viewer(self) -> None:
        from src.viewer import open_viewer
        open_viewer(self._who[3], parent=self)

    def _update_panel(self, cal_result, g) -> None:
        """Beside the squares: the four things to check before Save, tick or warning each."""
        import html
        import math
        from src.extrinsic.lens_check import date_range_text
        from src.grading import blur_limits
        from src.utils import FROM_FOLDER, photos_taken
        ok, warn, bad = (C_GREEN, "&#10003;"), (C_AMBER, "&#9888;"), (C_RED, "&#10007;")

        def row(state, title, value, note=""):
            col, sym = state
            return (f"<div style='margin:3px 0'><span style='color:rgb({col[0]},{col[1]},{col[2]}); "
                    f"font-weight:bold'>{sym} {title}</span>&nbsp; {value}"
                    + (f"<br><span style='font-size:8pt; color:rgb(150,150,150)'>{note}</span>" if note else "")
                    + "</div>")
        rows = []
        st, big, small = g.steady if hasattr(g, "steady") else ("none", "-", "")
        rows.append(row({"good": ok, "poor": bad}.get(st, warn), "Lens steady",
                        f"<span style='font-size:12pt; font-weight:bold'>{html.escape(big)}</span>",
                        html.escape(small)))
        w, h = (tuple(cal_result.image_size) + (0, 0))[:2]
        blur = getattr(g, "blur_median_px", math.nan)
        if math.isnan(blur):
            rows.append(row(warn, "Sharpness", "not measured"))
        else:
            soft, fail = blur_limits(int(w))
            state, word = (ok, "sharp") if blur <= soft else ((warn, "soft") if blur <= fail else (bad, "too blurry"))
            rows.append(row(state, "Sharpness", f"{blur:.1f} px, {word}",
                            f"dot edge blur; soft above {soft:.1f} px, fails above {fail:.1f} px for this photo size"))
        van, cam, serial, folder = self._who
        missing = [n for n, v in (("van", van), ("camera", cam), ("serial", serial)) if not v]
        rows.append(row(warn if missing else ok, "Camera",
                        html.escape(f"{van or '? van'} · {cam or '? camera'} · serial {serial or '?'}"),
                        ("Missing: " + ", ".join(missing) + ". These name the saved files.") if missing
                        else "These name the saved files."))
        f, l, how = photos_taken(folder) if folder else (None, None, "")
        rows.append(row(ok if how == FROM_FOLDER else warn, "Photos",
                        html.escape(f"{w} × {h} · taken {date_range_text(f, l)}"),
                        html.escape(f"Date from the {how}." if how else "No date found.")))
        self.steady_box.setText("".join(rows))
        self.steady_box.setStyleSheet("background: rgb(36,36,36); border: 1px solid rgb(70,70,70); "
                                      "border-radius: 5px; padding: 6px 10px; font-size: 9pt;")
        self.steady_box.show()

    def _update_grid(self, cal_result: CalibrationResult, g=None) -> None:
        """Fill the 3x3 squares: what to do in each, then the numbers small."""
        try:
            grid = compute_grid(cal_result)
        except Exception as exc:  # noqa: BLE001 — never block the report
            for row in self.grid_cells:
                for lbl in row:
                    lbl.setText("—")
                    lbl.setStyleSheet("")
            self.grid_advice.setText(f"Coverage grid not available: {exc}")
            return
        for row in grid.cells:
            for cell in row:
                lbl = self.grid_cells[cell.row][cell.col]
                fg, bg = _GRID_COLOURS[cell.status]
                err = "—" if cell.points == 0 else f"{cell.rms_px:.2f} px"
                big, how = g.area_todo(cell) if g is not None and hasattr(g, "area_todo") else ("", "")
                lbl.setText(
                    f"<span style='font-size:8pt'>{cell.name}</span>&nbsp; "
                    f"<span style='font-size:12pt; font-weight:bold'>{big}</span>"
                    + (f"<br><span style='font-size:8pt'>{how}</span>" if how else "")
                    + f"<br><span style='font-size:7pt'>{cell.points} points · fit {err} · "
                      f"angles {cell.tilt_spread_deg:.0f}°</span>"
                )
                lbl.setToolTip(
                    ("\n".join(cell.problems()) or "Good") + "\n\n"
                    f"fit {err}: on average, the dots in this area sit this far (in pixels) from where "
                    "the finished lens says they should be. Smaller is better. It is shown for "
                    "information only: it does not decide PASS.")
                lbl.setStyleSheet(
                    f"background: rgb({bg[0]},{bg[1]},{bg[2]});"
                    f"border: 1px solid rgb({fg[0]},{fg[1]},{fg[2]});"
                    f"color: rgb({fg[0]},{fg[1]},{fg[2]});"
                    "border-radius: 5px; font-size: 8pt; padding: 3px 6px;"
                )
        advice = grid.advice()
        if advice:
            self.grid_advice.setText(
                f"{grid.count(POOR)} red, {grid.count(WEAK)} yellow, "
                f"{grid.count(GOOD)} green.<br>" + "<br>".join(advice)
            )
        else:
            self.grid_advice.setText("All 9 areas are green.")

    def _update_summary(self, cal: CalibrationResult) -> None:
        cam = cal.camera_matrix
        self.rms_val_label.setText(f"{cal.rms:.4f} px")
        self.images_val_label.setText(str(cal.image_count_used))
        self.focal_val_label.setText(
            f"fx = {cam[0,0]:.2f} px     fy = {cam[1,1]:.2f} px"
        )
        self.principal_val_label.setText(
            f"cx = {cam[0,2]:.2f} px     cy = {cam[1,2]:.2f} px"
        )
        self.resolution_val_label.setText(
            f"{cal.image_size[0]} × {cal.image_size[1]} px"
        )

    def _update_matrix(self, camera_matrix) -> None:
        for r in range(3):
            for c in range(3):
                self.matrix_labels[r][c].setText(f"{camera_matrix[r, c]:.4f}")

    def _update_dist(self, dist_coeffs) -> None:
        flat = dist_coeffs.flatten().tolist()
        n = len(flat)
        for i in range(_MAX_DIST):
            visible = i < n
            self.dist_key_labels[i].setVisible(visible)
            self.dist_val_labels[i].setVisible(visible)
            if visible:
                self.dist_val_labels[i].setText(f"{flat[i]:.6f}")

    def _update_board(self, cfg: BoardConfig | None) -> None:
        if cfg is None:                                   # never crash the report over the board box
            for k, v in ((self.board_squares_key, self.board_squares_val), (self.board_cell_key, self.board_cell_val),
                         (self.board_marker_key, self.board_marker_val)):
                v.setText("—")
            self.board_squares_key.setText("Board:")
            self.board_squares_val.setText("not known (not in the board library)")
            self.board_dict_val.setText("—")
            return
        if cfg.is_dots:
            self.board_squares_key.setText("Board:")
            self.board_squares_val.setText(cfg.name)
            self.board_cell_key.setText("Dots:")
            self.board_cell_val.setText(str(cfg.num_corners))
            self.board_marker_key.setText("Layout file:")
            self.board_marker_val.setText(Path(cfg.layout_csv).name)
            self.board_dict_val.setText("Random-dot board, dot centroids")
            return
        self.board_squares_key.setText("Squares X × Y:")
        self.board_cell_key.setText("Cell Size (mm):")
        self.board_marker_key.setText("Marker Size (mm):")
        self.board_squares_val.setText(f"{cfg.squares_x} × {cfg.squares_y}")
        self.board_cell_val.setText(
            f"{cfg.cell_width_mm:.4f} × {cfg.cell_height_mm:.4f}"
        )
        self.board_marker_val.setText("—")
        self.board_dict_val.setText("Plain chessboard (ArUco ignored)")

    def _on_save_button_clicked(self) -> None:
        self.save_requested.emit()

    def _on_new_cal_button_clicked(self) -> None:
        self.new_calibration_requested.emit()

    def _update_outliers(self, cal_result: CalibrationResult) -> None:
        """List the photos src/auto_clean.py left out (no button: it is automatic)."""
        import pathlib
        removed = list(getattr(cal_result, "auto_removed", []) or [])
        if not removed:
            self.outlier_group.hide()
            return
        lines = [f"• {pathlib.Path(p).name}  —  {why}" for p, why in removed]
        self.outlier_label.setText(
            f"{len(removed)} photo(s) fit much worse than the rest or were blurry, so they were "
            "left out and the camera was calibrated again.  They stay in the folder.\n\n"
            + "\n".join(lines))
        self.outlier_group.show()
