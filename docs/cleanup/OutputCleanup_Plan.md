# Output cleanup — plan

Goal: each save makes **one folder per camera result**. The camera is in the folder name. The
files people act on sit at the top. Everything else goes in a subfolder.

Status: decisions made (Derek, 2026-12-07):
D1 = one report, the HTML check page (the PDF is dropped) · D2 = keep YAML, JSON, CSV and RWC,
all in `Details\` (small, and standard formats we may use later) · D3 = lens side too, and each
camera-position result keeps a copy of the lens it was solved with (`Lens\`) · D4 = old results
stay as they are and still open and still move to `Superseded\`.

Phase 1 done 2026-12-07: `src/result_names.py` + `tests/test_result_names.py` (17 tests). The
folder time has seconds (`_154737`, not `_1547`), so two saves in the same minute can't clash.

Phase 2 done 2026-12-07: camera position writes the new layout (`outputs.export_camera`); the
app re-opens, supersedes and opens the report for both layouts (`outputs.saved_files`,
`saved_setup_dir`, `superseded.extrinsic_results` sorts old and new names by time). Until
Phase 3 the PDF is kept as `Details\report.pdf`; "Open report" already opens `REPORT.html`.
Checked on a fresh ARAN71 ROW copy in the app: save, save again (first moved to `Superseded\`),
re-open (overlay from `Setups\`), and the Dec 3 old-layout result still reads.
Phase 3 done 2026-12-07: the camera-position PDF is gone (`src/extrinsic/report.py` removed).
The HTML page gained what only the PDF had: the grade warnings, camera height (NAVD88), the
forward/right spread, the RWC angles, and a folded card with every per-setup number (range,
pan/tilt/roll, lever arms, up, seed), every problem and the notes. `Lens\` holds
`lens_used.yaml` (the exact numbers used and their source; written every time, also for a
lens from this session's Load Intrinsic, which may have no file) and a copy of the lens file
when it came from one (plus its PDF for our `CAL_*.yaml`). Checked on a fresh ARAN71 ROW copy:
folder listed, `lens_used.yaml` read (numbers match the `.cal`), the page looked at in Edge.
Not checked on real data: a lens from this session's Load Intrinsic (unit test only).
Found on the way, not from this change: a second Solve of the same folder can give a different
grade, because the solve is not exactly repeatable and that data sits on the 20 mm limit.

Phase 4 done 2026-12-07: the lens side writes `<van>_<camera>_<serial>_Lens_<date>\` with
`…_REPORT.pdf` and the fleet XML on top (`NOT_PASSED_` on those and the folder),
`Details\result.yaml` (now also records `photo_folder`) and every other format in `Formats\`.
Re-open (`previous_runs`, `load_saved`), Superseded, the van-scan serial and the CLI `--save`
know both layouts; `tests/test_lens_layout.py` (7 tests). Checked on a fresh copy of the
ARAN67 ROW lens photos (CLI `--save`, 159 photos, PASS): the folder and files are as above,
the PDF looked at, the fleet XML numbers match, the old `CAL_` pair moved to `Superseded\`,
the new result is found and re-opens to the photo folder, and the camera-position lens copy
takes `result.yaml` plus the report. Not checked: a Save clicked in the app itself (the same
code runs underneath, but the window was not driven), and a NOT_PASSED lens on real data.
The CLI does not move earlier results to `Superseded\` (it never did); only the app's Save does.

Phase 5 done 2026-12-07: README ("Files written", Load Intrinsic, the NOT_PASSED note, the
code map) and the write-up doc v1.5 (output tables rewritten for both layouts, the workflow
diagram's save boxes, the lens-input line, a note that pre-1.5 results still open), with
`020_Calabration_Writeup_v1.5.pdf` / `.docx` in `F:\AranApps\Surveyor`. Compared against the
real saves above (ARAN67 ROW lens, ARAN71 ROW camera position). The cleanup is finished; nothing
is committed yet.

Tags: [code] = read from the source · [data] = seen in a real save · [inference] = my reading.

---

## 1. What a save writes today

**Camera position** (`src/extrinsic/outputs.py`) [code, data: ARAN71 ROW, 2026-12-03]:

```
<camera folder>\Extrinsic_20261203_154737\
  <stem>_CHECK.html              office page (PASS/FAIL, checks, photos)
  <stem>_extrinsic.pdf           report (the app's "Open report" button opens this)
  <stem>_extrinsic.yaml          everything (the app reads this to re-open a result)
  <stem>_extrinsic.json          same as the YAML
  <stem>_setups.csv              one row per setup
  PGExteriorCalibration_....RWC  old exe format
  <van>_<cam>_<serial>_<UTC>-UTC.cal                 iVision, push this
  <van>_<cam>_<serial>_<UTC>-UTC_newLeverArms.cal    iVision test
  <setup>\  EOP copy, targets.json, targets.png      one per setup
```

Also: an EOP beside each photo (the old Old School layout), and older results in
`Superseded\`. A camera that did not pass gets `NOT_PASSED_` on every file.

**Lens** (`src/output_writer.py`, `src/export_formats.py`) [code]:

```
<photo folder>\
  CAL_<serial>_<date>.yaml       the app's own record
  CAL_<serial>_<date>.pdf        report
  Calibration_<date>\            10 formats (fleet XML, PG RWC, OpenCV, ROS, Kalibr, ...)
```

The problems:
- No camera or van in the folder name, so a folder copied out loses who it belongs to.
- Two reports (PDF and `_CHECK.html`) that overlap.
- The YAML and JSON hold the same data.
- 8 top-level files: it's not clear which one to open or push.
- `NOT_PASSED_` is on every file, not on the folder you see first.

## 2. The new layout

**Camera position:**

```
<camera folder>\[NOT_PASSED_]ARAN71_ROW_106304_Extrinsic_2026-12-03_154737\
  [NOT_PASSED_]ARAN71_ROW_106304_REPORT.html         the one report (D1)
  [NOT_PASSED_]ARAN71_ROW_106304_2026-12-03-20-47-37-UTC.cal      push this
  Details\
    result.yaml                  the app reads this to re-open the result
    result.json
    setups.csv
    PGExteriorCalibration_....RWC
    <...>_newLeverArms.cal
  Lens\                          copy of the lens file it was solved with (D3)
  Setups\<setup>\
    <photo>.EOP, <photo>_targets.png, <photo>.targets.json
```

**Lens** (if D3 = yes):

```
<photo folder>\[NOT_PASSED_]ARAN71_ROW_106304_Lens_2026-12-03_154737\
  [NOT_PASSED_]ARAN71_ROW_106304_REPORT.pdf
  [NOT_PASSED_]..._fleet.xml     the file the fleet uses
  Details\  result.yaml (the app's own record)
  Formats\  the other formats
```

Rules:
- The **report and the `.cal`** keep the full van_camera_serial name, because they get sent
  around alone. Files inside `Details\` and `Setups\` get short names.
- **`NOT_PASSED_`** goes on the folder, the report and the `.cal` only. The `.cal` keeps it so it
  can't be pushed by accident.
- **Unchanged:** the EOP beside each photo, `Superseded\`, `NotUsed\`, the `.cal` name
  that RCC expects.
- The van is blank when the top bar has none; then the name starts with the camera.

## 3. Decisions (Derek, 2026-12-07)

- **D1 — one report:** the HTML check page. The camera-position PDF is dropped; "Open report"
  opens the HTML. (The lens side keeps its PDF: it has only one report.)
- **D2 — data files:** keep all of them (YAML, JSON, CSV, RWC) in `Details\`. They are small
  and standard formats we may use later.
- **D3 — lens side too**, same pattern. A camera-position save also copies the lens it was
  solved with into its own `Lens\` folder: the lens file if one was picked, or the lens
  result's YAML (and its report) if it came from this session's Load Intrinsic.
- **D4 — old results:** folders saved before this change are left exactly as they are. The app
  still opens them and still moves them to `Superseded\` on the next save. Nothing renamed.

## 4. Phases (each one tested before the next)

| Phase | Work | Done when |
|---|---|---|
| 1 | **One naming helper** (`src/result_names.py`): folder name, report name, `NOT_PASSED_` rule, van-blank rule. Unit tests. | Tests pass. |
| 2 | **Camera position layout.** `outputs.py` writes the new tree. Readers updated: re-open a saved result (`extrinsic_screen.py`), Superseded (`superseded.py`, old and new folder names), Open report, the Save message, `tools/oldschool_dryrun.py`. | Real save on a fresh ARAN71 copy: folder opened, every file checked, the app re-opens it, a second save moves the first to `Superseded\`. Screenshots. |
| 3 | **One report** per D1: anything only the PDF had moves into the HTML page; "Open report" opens the HTML. **Lens copy** per D3 into `Lens\`. | The page opened and read; nothing lost from the PDF; the lens copy opened and matches the one used. |
| 4 | **Lens layout** (if D3). `output_writer.py`, `export_formats.py`, `one_camera_screen.py`, Superseded, and the extrinsic lens picker if it looks for `CAL_*.yaml`. | Real lens run on a copy of a board folder; files opened; Camera position still finds the lens. |
| 5 | **Docs.** README "Files written", the write-up doc to v1.5 with PDF + Word copies in `F:\AranApps\Surveyor`. | Docs match a real save. |

Every phase runs the full test suite and saves on a **fresh copy** of real data (never the
original). Nothing is committed until Derek asks.

## 5. Not in scope

- Changing what the numbers are (angles, lever arms, grades).
- Capture's folders (`Position<N>\`, `CAPTURE_*.json`).
- Moving or renaming any result already on a van or in the office.
