# Implementation Plan for SurveyorCapture (SurveyorCalibration photo collection program)

> Gated phases. After each phase, run the full test suite, report results, and
> wait for "proceed". Do not advance if any test fails. Each phase must leave the
> codebase in a runnable state. The proceed decision is made at the strongest
> model tier (currently Claude Opus 5).
>
> Version 1 = Phases 1–5. Phases 6–9 are later; they are listed so the design
> leaves room for them — do not build them early.
>
> **Phase 0 (calibration app start screen) comes first** and does not need any
> capture hardware (Derek, 2026-11-13).

## Phase 0 — Start screen, Home, van database choice (calibration app)
**Complexity:** Moderate
**Goal:** the app opens on the start screen described in the Instructions
("Start screen"), with the van database status and tick box, and a Home button in
the main window that leaves nothing behind.

### Tasks
1. `src/widgets/start_screen.py`: `StartScreen` — database status (background
   lookup, reuse `src/widgets/db_worker.py` / `camera_db.lookup_cached`), "Use the van
   database" tick box (ticked when found), the five choices. "Collect lens photos"
   and "Collect Old School photos" greyed out until Capture exists (Phase 4 / 8).
2. `main.py`: show the start screen first; `--folder <path>` skips it.
3. Main window: remove the two placeholder Capture tabs; open on the chosen tab;
   top bar follows the database choice (`CameraBar`: no lookup when off, usual
   camera list, typed serial, label "van database: off"); run logs record it.
4. **Home** button in the main window: same reset as a camera change on every tab;
   disabled while running; asks before leaving an unsaved result; back to the start
   screen (database status kept, no new lookup unless the van PC changed).
5. Tests: start screen with database found / not found / unticked; Home clears every
   tab (folder, lens, result, setups, report link); Home disabled while running.

### Done when:
- [x] All tests pass.
- [x] Real check on Aran99-Server (2026-11-13, `_check\phase0_check.py`): start → Calibrate lens (ARAN54 ROW lens, database
      unticked) → Camera position (solve ARAN54 ROW) → Home → Calibrate lens with
      another camera: screenshots show nothing from the first camera; files written
      are only the expected ones.
- [x] Derek uses the start screen and main window on ARAN99 (2026-11-14).

---

## Phase 1 — Environment Setup + bench test
**Complexity:** Moderate
**Goal:** dependencies installed, and the three hardware unknowns answered on a real
Magewell PC before any GUI is written.

### Dependencies
| Tool / Library | Version | Purpose |
|----------------|---------|---------|
| Python | 3.12.10 | runtime |
| comtypes | 1.4.x (verify latest) | DirectShow device names |
| opencv-contrib-python | 5.0.0.93 | DirectShow grab |
| pytest | 9.0.3 | tests |

### Tasks
1. Read CONTEXT.md and both standards files. Add `comtypes>=1.4` to
   `requirements.txt`; install with `uv pip install -r requirements.txt`.
2. Write `src/capture/__init__.py` (empty) and `src/capture/dshow_names.py`:
   `video_inputs() -> list[str]` — DirectShow video input friendly names in
   enumeration order (ICreateDevEnum, CLSID_VideoInputDeviceCategory).
3. Write a read-only bench script `tools/capture_bench.py` (not part of the app)
   that, for each input: prints its name and index; opens it with `CAP_DSHOW`;
   requests the size given on the command line (or none); reads 10 frames;
   prints delivered size, frames/s, and how long open took; saves one JPEG to an
   output folder given on the command line; closes.
4. **With Derek's OK**, run it on ARAN99 (and later ARAN69-SERVER) while ARAN
   collection is NOT running, then again while ARAN holds the inputs. Record in
   `docs/capture/bench_results.md`:
   - Do OpenCV DSHOW indexes match the `video_inputs()` order? (name ↔ index)
   - Does each camera deliver its full native size (any size, e.g. 3840×2160,
     1920×1080)? What happens with no size requested?
   - Can a second program open an input ARAN already holds? (first connect wins —
     record what the failure looks like: open fails / black frames / timeout).
   - Which pixel formats are offered.
5. If any answer breaks the plan (e.g. index order doesn't match), STOP and report
   before Phase 2.

### Done when:
- [x] `comtypes` installed; `requirements.txt` updated; existing tests pass.
- [x] `bench_results.md` answers the questions that matter (ARAN99 + ARAN59).
      *Index order and native size answered on ARAN59 (2026-11-14). Busy input: not needed,
      Capture refuses while ACS or an FR service runs (Derek, 2026-11-17, `aran_check.py`).
      Pixel formats: not answered, not needed for v1 (OpenCV gives BGR).*
- [x] Derek has read the bench results and said "proceed".

---

## Phase 2 — Core logic (no GUI)
**Complexity:** Moderate
**Goal:** everything Capture does, testable without a camera.

### Dependencies
| Tool / Library | Version | Purpose |
|----------------|---------|---------|
| numpy | 2.x | frames |
| opencv-contrib-python | 5.0.0.93 | DShowSource, JPEG write |
| pyodbc | 5.4.0 | through camera_db only |

### Tasks
1. `src/capture/source.py`: `FrameSource` protocol, `OpenResult` (ok, message,
   delivered width/height), `DShowSource`, `FakeSource` (any size; can simulate
   busy, no signal, wrong size).
2. `src/capture/cameras.py`: `CaptureCamera` dataclass (`name, port, serial: str,
   width, height, source, pc`) and the three list sources:
   `from_database(van)` (via `src/camera_db.lookup_cached`; add a read-only
   `port` field to `CameraRow` and its SELECT if missing — only allowed change to
   camera_db), (no Settings XML — Derek, 2026-11-13),
   `from_ports()` (names from `dshow_names.video_inputs()`, user names them later).
   `resolve_index(port) -> int | None` matches by name.
3. `src/capture/sizes.py`: expected size = database/XML size, else largest
   reported; `size_warning(expected, delivered) -> str | None` (plain English).
4. `src/capture/saver.py`: safe file names `<Camera>_<YYYYMMDD_HHMMSS_mmm>.jpg`,
   never overwrite (`_2`, `_3`…), JPEG quality setting, full frame, non-ASCII-path
   safe write.
5. `src/capture/capture_log.py`: `CAPTURE_<date>_<time>.json`, atomic rewrite after
   each grab, fields as in the Instructions; serials kept as text.
6. `src/capture/errors.py`: append to `%LOCALAPPDATA%\SurveyorCalibration\capture_errors.log`,
   rotate at 5 MB, never log passwords.
7. Tests (all with `FakeSource`): database and ports-only list sources, name→index,
   sizes 1920×1080, 3840×2160 and 2448×2048, mismatch warning, never-overwrite, log
   append, busy handling, **no-signal colour bars refused** (bench_results.md), serial
   `0103043` kept as text.
8. `tests/test_capture_boundary.py`: scan imports — `src/capture` imports only the
   allowed `src.*` modules; nothing outside `src/capture` imports `src.capture`.

### Done when:
- [x] All new tests and the existing 216 pass (run on ARAN99; no card needed).
- [x] Boundary test passes.
- [x] No GUI code yet; nothing in the calibration app changed except the optional
      `port` field in camera_db.

---

## Phase 3 — GUI (CaptureWindow)
**Complexity:** Complex
**Goal:** the crew can pick a camera, see it live, and grab.

### Dependencies
| Tool / Library | Version | Purpose |
|----------------|---------|---------|
| PySide6 | 6.11.1 | GUI |

### Tasks
1. `src/capture/grabber.py`: `GrabWorker(QThread)` — opens the source, emits
   preview frames (downscaled for display, max ~15 frames/s to the GUI), holds the
   latest full frame, saves on request, emits plain-English status. Never blocks
   the GUI. Closes the camera on window close.
2. `src/capture/window.py`: `CaptureWindow` with the layout in the Instructions
   (5-method pattern, named widgets, `src/styles.py` palette and constants).
   Dynamic widgets: `_create_camera_item`, `_create_thumbnail_widget` with
   populate/clear methods.
3. Grab three ways: Grab button, Space bar (configurable in Advanced), Countdown
   (3 s default, big 3-2-1 overlay). Disable Grab while saving; show count and
   last thumbnail.
4. Save folder picker (remembered in QSettings `SidewalkProfiler/SurveyorCapture`).
   If no folder is chosen, Grab asks for one first.
5. Busy/no-signal message + "Try again". Warning if `VideoModuleName` ≠ this PC.
6. "Advanced…" dialog: JPEG quality (80–100, default 95), countdown seconds
   (1–10, default 3), grab key.
7. `src/capture/__main__.py` + command line `--van --camera --folder`.
8. pytest-qt-free GUI smoke test: build the window with `FakeSource` offscreen
   (`QT_QPA_PLATFORM=offscreen`), grab 3 photos, check files and log.

### Done when:
- [x] `uv run python -m src.capture` opens the window (checked on ARAN99) without errors.
- [x] Offscreen GUI test passes; all tests pass.
- [ ] Human review of the layout (screenshot at 1280×720 and full screen) — Derek
      says it's clear for field crew. *Derek has used it live on the GOX (2026-11-14);
      no formal layout sign-off yet.*

---

## Phase 4 — Integration + packaging
**Complexity:** Moderate
**Goal:** Capture ships in the same Setup.exe and both programs launch each other.

### Dependencies
| Tool / Library | Version | Purpose |
|----------------|---------|---------|
| PyInstaller | 6.x | second exe |
| Inno Setup | 6.7.3 | installer |

### Tasks
1. Calibration app start screen: enable "Collect lens photos" (Phase 0 built it
   greyed out). It starts Capture with `QProcess.startDetached` (source run: same
   Python with `-m src.capture`; installed: `SurveyorCapture.exe` next to
   `SurveyorCalibration.exe`), passing `--van`, and `--no-db` when "Use the van
   database" is unticked. It must not import `src.capture`.
2. `main.py`: add `--folder <path>` to open the calibration app on a folder (if
   missing). Capture's "Open in calibration app" uses it.
3. `installer/SurveyorCalibration.spec`: add a second Analysis/EXE for
   `src/capture/__main__.py` named `SurveyorCapture`, sharing the same COLLECT folder
   (MERGE or one COLLECT with both EXEs) so libraries aren't duplicated.
4. `installer/SurveyorCalibration.iss`: Start-menu entry "SurveyorCapture"; optional desktop
   icon.
5. Build with `installer\build.ps1 -Test`; install on DPDEV; both exes start;
   buttons launch each other.

### Done when:
- [x] Setup.exe installs both; both start; launch buttons work both ways (ARAN99,
      2026-11-14, installed copy, screenshots).
- [x] Removing `src/capture` (scratch worktree, 2026-11-14) leaves the calibration app
      starting and its tests passing (only the launch button reports Capture missing).
- [x] All tests pass.
- Note: the installed copy on ARAN99 is older than today's code (no GOX module, no Auto
  grab, no board finder). Rebuild only when Phase 5 is done (Derek, 2026-11-14).

---

## Phase 5 — Field test (v1 acceptance)
**Complexity:** Moderate
**Goal:** prove the full loop on real vans.

### Tasks
1. With Derek's OK, install on ARAN99, then ARAN69-SERVER.
2. Pick ROW from the database list; grab 30+ board photos; open in the calibration
   app; lens must grade PASS at the camera's native size.
3. Repeat with a 1920×1080 camera (e.g. RearLeft) — 10+ photos at 1920×1080.
4. With ARAN collection running: Capture shows the busy message, stays responsive.
5. Database unreachable / unticked test: ports-only mode, serial typed.
6. Record results in `docs/capture/field_test_v1.md`.

### Done when:
- [ ] All success criteria in the Instructions met and recorded.
- [ ] Derek signs off v1. Commit, build Setup.exe, GitHub release (ask first).

---

## Added 2026-11-14 — Auto grab (Derek's request, before Phase 6)
For one person holding the board. **Smart:** saves the exact frame looked at when the
whole board is found (the calibration app's finder), held still for two looks, and in a
new place / size / tilt / turn compared with every saved photo; big text on the picture;
stops at a Target. **Timer:** saves every N seconds (default 2) whatever is in it.
`src/capture/autograb.py`, tests in `tests/test_capture_autograb.py`. Replayed on 95 GOX
photos: kept 29 (the app used 31); Timer used for a 50-photo GOX set (38 usable with the
board finder, PASS). Phase 6 can reuse its board finding for the live coverage display.

**Changed 2026-11-14 (Derek): Smart removed** - live board finding while collecting could
be frustrating. Capture now has **Take 50 photos** (one every 2 s, no board finding;
`autograb.BATCH`, `EVERY_S`). The calibration app grades the folder; a NOT PASSED that is
not a hard stop says what is missing (`grading.GradeReport.missing`) and shows **Take 50
more**, which starts Capture with `--camera` and `--add-to <folder>`: new photos go
straight into that folder (no new subfolder; only that camera; the base folder setting is
kept). Tests: `tests/test_capture_autograb.py`, `tests/test_take_more.py`.

## Phase 6 — Live board guidance (later)
**Complexity:** Complex
**Goal:** while previewing, show board found / 3×3 coverage filled / blur / count.
Uses `src.detector`, `src.board`, `src.boards`, `src.coverage` (allowed one-way
imports). Run detection on a downscaled copy in its own worker, at most ~2/s;
never slow the preview or the grab. Coverage counts grabbed photos only.
**Done when:** coverage shown matches what the calibration app reports for the same
folder; preview stays smooth on the van PC.

## Phase 7 — Magewell signal status (later, optional)
**Complexity:** Moderate
**Goal:** say "no signal on ROW" or show the input format before opening, using
`LibMWCapture.dll` (`MWCaptureInitInstance`, `MWRefreshDevice`,
`MWGetChannelCount`, `MWGetChannelInfoByIndex`, `MWOpenChannelByPath`,
`MWGetVideoSignalStatus`, `MWCloseChannel`, `MWCaptureExitInstance`) through
ctypes, read only. Fall back silently if the DLL isn't installed. Check the SDK
licence before shipping the DLL. Never call firmware, EDID, LED or input-source
setters.

**Started 2026-11-14 (ARAN59):** `src/capture/magewell.py` reads the camera's own size,
frame rate and interlace when an input opens (DLL loaded from System32, not shipped).
Broadcast cameras send what they are set to (1K/4K, 30-60 frames/s) and the card scales to
the size asked, so when the ACS (database) size differs Capture warns, asks once whether
the crew knew, logs `camera_signal` / `scaling` in CAPTURE_*.json, and still takes the
photos at the ACS size (Derek). Magewell inputs are read once a second (a Grab reads at
once); Auto grab looks only at new frames; Timer default 1 s. ARAN59: all three cameras
1920 x 1080i at 29.97 frames/s; board/channel from the DLL = the "BB-C" in the input name.
Not done yet: "no signal" before opening.

## Phase 8 — Extrinsic (Old School) collection (built 2026-11-15; van test 2026-11-29; site test to do)
**Complexity:** Complex — two programs (Surveyor Capture + the POS logger,
`E:\DP\POSProcessor`, repo `DerekFugro/POSProcessing`).

### What Derek decided (2026-11-15)
- **Surveyor's Capture takes the photos.** ARAN's video is off; there is no ARAN CSV.
- **New files only.** Old ARAN collections and their CSVs are never read by this flow.
- **One camera at a time:** the crew does every position for one camera, then the next.
- Capture **starts the POS logger** (`app.py --surveyor`, see the POS app's
  `docs/Comunication4OtherApps.md`). At each position the crew clicks **Save image**:
  Capture makes `<site>\<camera>\PositionN\`, saves the photo there, and sends the POS
  logger a `mark` **with that folder**, so the POS CSV is written into the same folder.
- The POS logs **1 minute** per position (the van stays parked). Derek: 5 minutes was too long,
  then 2 (2026-12-02), then 1 minute (2026-12-08).
- Old School uses the **POS logger's values as they are** (position, heading, roll, pitch).

### Folder layout
```
<root picked by the crew>\ExtrinsicAran<XX>_<YYYYMMDD_HHMMSS>\
  ROW\
    Position1\  ROW_<serial>_<time>.jpg (a few)   <POS mark>.csv   CAPTURE_*.json (with the rating)
    Position2\  ...
  RearLeft\
    Position1\  ...
  SurveyorPOS_YYYYMMDD_HHMMSS\  LV_1_*.000 ...  marks.csv   (the full POS recording)
```

### Tasks
1. **POS app (POSProcessing repo, its own commit):** `mark` takes an optional `"folder"`.
   When given, the CSV goes in that folder (not `<session>\marks\`); `marks.csv` in the
   session folder still lists every mark with its full path. Protocol stays version 1
   (the field is optional). Update `Comunication4OtherApps.md` and its tests.
   **Done 2026-11-15, POSProcessing `f514b5a` (protocol 2)** [from the POS app's report]:
   the folder must already exist (Capture makes it first), else `ok: false` + error and no
   mark number used; `mark_done` / `closed_marks` carry `complete, rows, green_whole_time,
   worst_light, worst_message, max_rms_n/e/d_m, roll/pitch/heading_spread_deg, time_type,
   first/last_time1_s`; the mark CSV gained `light, message` columns; `hello` says
   `protocol: 2` (Capture must refuse `folder` marks on 1). `height_m` = ellipsoidal metres;
   position = the POS reference point (no lever arm added); 300 s = ~15 000 rows by the POS
   clock, and the mark still ends on time by the PC clock if navigation stops (fewer rows).
2. **POS link in Capture** (`src/capture/pos_link.py`, no Qt in the protocol part): start
   `pythonw.exe app.py --surveyor --out <site folder>` with pipes, read lines on a thread,
   `status` / `mark` / `quit`; never kill it except as a last resort (wait ~10 s for `bye`).
   Not found / no `logging` in 30 s → plain message, Save image stays off.
   **Done 2026-11-15** (`PosLink`; tests with `tests/fake_pos_logger.py`). Real check on
   ARAN59 (POSView open, POS app protocol 2): green in 4.6 s (OmniSTAR G2, 33 satellites);
   a 15 s mark into `ROW\Position1` gave 750 rows, green the whole time, RMS 0.35/0.35/0.45 m,
   spread ≤ 0.017°; a missing folder was refused; quit → `bye`, exit 0, not killed. Files
   opened: the mark CSV, `marks.csv` (full path) and one `.000` in `SurveyorPOS_<date time>`.
3. **Capture, Old School mode** (`--old-school <site folder>`): same window and camera bar,
   one camera picked; the POS light (green / orange / red + the POS app's message) shown
   big; **Save image** only when `ok_to_collect` is true; after Save, a 1-minute countdown
   ("Keep the van parked") until `mark_done`; then the position's rating (below) and
   "Move to the next position" or "Redo this position". The next
   free `PositionN` is found from the folder (a redo never overwrites).
4. **Old School reader** (`src/extrinsic/oldschool.py`): also read the POS mark CSV columns
   (`lat_deg, lon_deg, height_m, roll_deg, pitch_deg, heading_deg, align_status, rms_*`).
   The date for true north comes from the CSV / capture log, not the folder name
   (`setup_date` reads `YYYYMMDD` from the name today; `Position1` has none).
   Height is metres, ellipsoidal (ARAN CSVs were feet) — shown as raw only, as today.
   Pick the sharpest of the position's photos; skip positions rated NOT PASSED.
   **Done 2026-11-15:** POS columns read (source "pos", height in metres); the photo is the
   log's `best_photo`; the date from the log's `started`; Position2 sorts before Position10;
   NOT PASSED positions are listed "(left out: NOT PASSED)" and never solved. For POS data
   "moved while parked" is roll / pitch only; heading wander is shown and logged apart.
   Real check: copies of the two ARAN59 ROW positions read correctly (15 000 rows each).
   **Seen:** the 5-minute mean heading of the parked van was 68.61° at 17:10 and 68.06° at
   17:28 (0.55° apart, same spot). The camera's pan from the solve moves with it [inference].
   Not checked: a solve with real targets (no control site at ARAN59's parking lot).
   **Built 2026-11-15** (`oldschool.py` folder names + rating, `oldschool_panel.py`, window
   Old School mode). Real check on ARAN59 (ROW, POS app, one full 5-minute position): green in
   5 s; 5 photos 1920 x 1080 (sharpness ~770); 15 000 POS rows, green the whole time, RMS
   0.35/0.35/0.45 m; clean `bye`. It first said "the van moved": the van was parked (position
   within 2.4 cm, speed 0, roll / pitch 0.025°) but the **POS heading wandered 0.21°** in 5
   minutes (68.07° at 16:43, 68.58° at 17:10). "Moved" now uses position, speed, roll and
   pitch only; the heading spread is logged. The same position re-rated: PASS.
   Derek (2026-11-15): heading wander is **logged only**, never a reason for NOT PASSED.
   **Installed POS app** (`C:\Program Files\Fugro Roadware\ACSApps\POSProcessing\POSProcessing.exe`,
   POSProcessing `27adab2`) is used first; the source folder only when no install is found.
   Same real check with it (17:28): green in 3.6 s; 5 photos; 15 000 rows green the whole
   time; van still (1 cm, speed 0, heading wander 0.10° logged); **Position 1: PASS**;
   `bye`, exit 0, no POSProcessing.exe left running.
5. **Start screen:** "Collect Old School photos" turns on and opens Capture in Old School mode.
   **Done 2026-11-15** (`--old-school [root]`).
6. **Tests:** fake POS logger (a small script speaking the same JSON lines) for the link and
   the window; reader on a made-up mark CSV; folder numbering; Capture boundary test kept.

### Settled with Derek (2026-11-15)
- **Site folder:** the app asks the crew for a **root** folder once, then builds
  `<root>\ExtrinsicAran<XX>_<YYYYMMDD_HHMMSS>\` itself (XX = van number). The POS logger's
  `--out` is that folder.
- **Photos per position:** a few (e.g. 5, 1 s apart), **all kept**; the calibration app
  uses the sharpest one. `oldschool.py` must pick among several photos (it takes the first today).
- **During the logging (1 minute):** wait. Save image is off until the POS CSV is done; one camera
  per position.
- **POS goes orange / red:** each position is **rated** (images and POS data), not just kept
  or dropped. Rating rules: below, to confirm with Derek.

### Position rating (agreed 2026-11-15; exact limits set on the first real van run)
Shown when the logging ends, one line, PASS / NOT PASSED like the rest of the app:
- **POS:** PASS if the light stayed green the whole minute (full navigation, 5+
  satellites, position RMS < 1 m) and the van did not move (roll / pitch / heading spread
  small). Otherwise NOT PASSED: "POS lost accuracy" or "the van moved".
- **Photos:** PASS if at least one photo is sharp and has a picture (not the card's
  "no signal" screen). Otherwise NOT PASSED: "the photos are blurry", "the photos are too plain to use" (a real but
  flat view, e.g. ARAN59 RearLeft 2026-11-29), or "the camera sent no picture" (no signal only).
- NOT PASSED → "Redo this position"; the folder is kept, its rating saved in the log, and
  the solve skips it.
- **No "targets in view" check** (tried 2026-12-07, shelved by Derek): the target finders mark
  every dark round blob and leave the sorting to the solve, so a plain count gave 46-64 on the
  shop yard (no targets) and 20-180 on real site walls. If it comes back: a disc-with-white-cross
  shape test, warning only (marked photos: `E:\DP\SurveyorTest_OldSchool\TargetCountCheck\`).

### Crew and office flow (Derek, 2026-12-07 / 08)
- **Capture:** the crew picks ROW, does its 5 to 7 positions, then the next camera (pick it in
  the camera list; no closing in between, or a new site folder and POS recording start).
  When all cameras are done, **Finish collection** (under Save image, off while a position
  logs) asks with the positions passed per camera, warns when a camera has fewer than 5, then
  closes Capture, which stops the POS recording cleanly (`bye`). Closing the window still works
  the same way.
- **Camera position (Load Extrinsic):** pick the whole `ExtrinsicAran<XX>_<date time>` folder
  and choose the camera from a list ("ROW - 5 positions", "RearLeft - 3 positions, 3 NOT
  PASSED", "saved 2026-12-08 14:03, PASS" once saved). A camera's own folder still works.
- The **van, camera and serial** in the top bar come from Capture's log (`CAPTURE_*.json`); the
  van from the folder name for old ARAN folders, and only into an empty van box. If the bar
  shows another camera, the app asks which is right, except when the camera was just picked
  from the list. The van database still checks the serial (green tick or warning).
- The **lens** is still picked by the user (or this session's Load Intrinsic result); the lens
  check compares its camera, serial, photo size and date with the bar.
- **PPK state per position** (Derek, 2026-12-08): after the POS app's post-processing a position
  folder holds the real-time CSV as `.csv.old`, a new post-processed `.csv` (only latitude,
  longitude, height change) and `<name>_PPK_report.html`. Load Extrinsic reads the new `.csv` and
  shows "PPK fixed 99%", "PPK float (34% fixed, about 39 cm)", "PPK done (no report)" or
  "real-time POS (not post-processed)" per position; the camera line and the camera list give the
  counts of the positions used ("⚠ PPK: 2 fixed, 3 float"); results and the report keep it
  (`pos_ppk`, "POS position" column). The POS app writes `PPK_Output\` (not `PPK\`) and, on
  `F:\ExtrinsicAran59_20261202_150301`, no `ppk_status.json`, so the app goes by the files beside
  each CSV. That example: 2 of 6 ROW positions fixed; Position 5 is "90% (float)" though the POS
  app's notes say 90%+ is fixed.
- **Next camera...** (top right, when the folder holds several cameras) opens the list again,
  starting at the next camera not saved; it asks first if a solved result is not saved.
- Checked 2026-12-08: real calibration app + ARAN59 van database on a copy of the 2026-11-29
  van-test folder; Capture with a stand-in camera and POS app
  (`E:\DP\SurveyorTest_OldSchool\Cleanup_20261208_151501\screens\`). Not yet: the "saved"
  label after a real save, Finish with the van's real cameras and POS.

### Done when
- [x] POS app: `mark` with a folder writes the CSV there (tests + a real POS run; POS app's
      report 2026-11-15, not re-checked from this repo).
- [x] The whole process on a made-up Richmond day (`tools/oldschool_dryrun.py`, real apps,
      fake camera + fake POS, 2026-11-15): 5 ROW positions, the one with the van creeping
      0.5 m rated NOT PASSED and left out; Camera position solved the other 4 and gave back
      the camera place to 0.007° and 1 mm, PASS; Save all formats wrote every file.
- [x] Real data complete (`tools/oldschool_pos_check.py`, 2026-11-15): two real 5-minute
      ROW positions on ARAN59 (one with the installed POS app): full POS recording 50 a
      second, no gaps, groups 1/2/3, lever arms; each position CSV 15 000/15 000 readings,
      the same as the recording; 5/5 photos open, 1920 x 1080, taken within 1 s of the mark.
- [x] Closing Capture stops the POS logger cleanly (`bye`, exit 0, not killed).
- [x] Van test on ARAN59, parked (`tools/oldschool_fulltest.py`, 2026-11-29, settings then:
      3 positions, 5 minutes): ForwardRight 3/3 PASS, ROW 3/3 PASS, RearLeft 3 NOT PASSED (its view
      is a flat grey surface: contrast 7.4); closing mid-position asks first; POS recording closed
      cleanly (45.3 min, 50 a second, no gaps); every position CSV in its recording; all 45 photos
      1920 x 1080, taken while logging. Results: `E:\DP\SurveyorTest_OldSchool\FullTest_20261129_155907\`.
      The POS sat orange "Fine alignment" first; restarting the PCS fixed it.
- [ ] On a van, the full test with today's settings: 1 minute, 5 to 7 positions per camera, ROW
      first, Finish collection at the end (Derek, when ready).
  Derek 2026-11-29: at least 5 positions per camera, up to 7; the crew picks ROW, does all its
  positions, then the next camera. They align one camera at a time and may take a long while
  between positions: Capture waits for their Save image (no time limit).
- [ ] Camera position (Load Extrinsic) solves that folder at a surveyed site; report looked at.

**POS recording for POSPac MMS (2026-12-07):** the full recording
(`SurveyorPOS_<date time>\LV_1_*.000`) is the PCS logging port's bytes as they come, split
like USB logging, so MMS should read it like a USB log; not yet tried in MMS. It holds only the
groups ticked in POSView (Logging > Ethernet Logging). The truck USB logs (ARAN69 sample) have
1, 2, 3, 4, 5, 9, 10, 11, 99, 10001, 10006, 10009 + 25 setup messages; ARAN59's Ethernet
logging (2026-11-15) lacked **5** (event, rare) and **10009** (second antenna raw GNSS) — Derek
to tick them. Check a recording with `tools/pos_groups.py <SurveyorPOS folder>`.

**Found 2026-11-15:** ARAN59's PC clock was **59 minutes fast** and not synced ("Local CMOS
Clock"); photo times come from the PC, POS times from GNSS. Old School ties photos to POS
data by folder, so it was not affected; the data check measures the offset. Derek set the
clock (afterwards ~70 s off internet time). Check the clock before a real test.

## Phase 9 — CoaXPress cameras (GOX started 2026-11-14)
**Complexity:** Complex — BitFlow frame grabber, via the BitFlow SDK, as a second
`FrameSource` (`src/capture/bitflow.py`). Derek's answers (2026-11-14):
- GOX only for now (JAI GOX-16205C-CXP); Spark later.
- Open with the camera setup loaded in BitFlow SysReg. Switch the FrameStart trigger Off
  (free run) while Capture has the camera; **put the trigger back on close**.
- Exposure and frame rate are left alone. Photos: full size JPEG, like the Magewell.
- **Refuse while ARAN's FR Video Service is running.**
- Code copied from Derek's DP_CXP app (his OK): DLL folders, TLParamsLocked unlock, close order.
- BitFlow's Python module is not on PyPI: install the cp312 wheel from the BitFlow
  release (`uv pip install BFModule-2.0.3-cp312-cp312-win_amd64.whl`). Not in Setup.exe yet:
  read the BitFlow SDK licence first (ask Derek).
- Trigger restore checked on ARAN99's GOX (2026-11-14): found FrameStart On / Line7;
  Off while Capture is open (20/20 frames at once); On again after close. Hard kill while
  open: camera left Off, restore file kept; the next open + close put it back On.
**Done when:** [x] live picture + Grab on the GOX; [x] trigger restored on close and after a
crash (checked on the camera); [x] a lens from GOX photos grades PASS in the calibration app
(2026-11-14: 95 photos by Derek, 31 used, all 9 areas done, RMS 0.45 px, steady 3 mm at 10 m).

---

## Agent routing per phase (capability-based, with named defaults)

Route by tier; the strongest tier is the default and supervisor. Pair the tier
with the current default model so this survives model renames.

*Model names verified July 2026 — confirm they are still current if this spec
is much older than that.*

| Tier | Default model | Model string | Use for |
|------|---------------|--------------|---------|
| Strongest | Claude Opus 5 | `claude-opus-5` | Architecture, spec review, security review, complex/cross-file debugging, phase-gate decisions |
| Mid | Claude Sonnet 5 | `claude-sonnet-5` | Feature implementation, boilerplate, refactors, test writing |
| Cheapest | Claude Haiku 4.5 | `claude-haiku-4-5-20251001` | Renames, formatting, trivial one-line edits |

| Phase | Recommended tier (current default) |
|-------|-----------------------------------|
| 1 — Environment Setup + bench test | strongest (Opus 5 / `claude-opus-5`) — hardware on a van PC |
| 2 — Core logic | mid (Sonnet 5 / `claude-sonnet-5`); strongest for camera_db change and XML parsing (security) |
| 3 — GUI | mid (Sonnet 5) + human review step |
| 4 — Integration + packaging | mid (Sonnet 5) |
| 5 — Field test | strongest (Opus 5) + Derek |
| 6–9 — Later phases | strongest (Opus 5) for design, mid for implementation |
| Trivial mechanical edits (any phase) | cheapest (Haiku 4.5 / `claude-haiku-4-5-20251001`) |
| Phase-gate decisions (every phase) | strongest (Opus 5) — never delegated |

When in doubt, use the strongest tier. Escalate anything questionable.

---

## Total estimate
| Phase | Complexity |
|-------|------------|
| 1 — Environment Setup + bench test | Moderate |
| 2 — Core logic | Moderate |
| 3 — GUI | Complex |
| 4 — Integration + packaging | Moderate |
| 5 — Field test | Moderate |
| 6 — Live board guidance (later) | Complex |
| 7 — Magewell signal status (later) | Moderate |
| 8 — Extrinsic collection (later) | Complex |
| 9 — CoaXPress (later) | Complex |
