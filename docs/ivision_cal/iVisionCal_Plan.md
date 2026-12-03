# iVision `.cal` exporter — plan

Goal: **Camera position → Save all formats** also writes the `.cal` file the office uploads
to iVision with RCC "Push to Server", so nobody has to run the old GCP tool.

Status: plan agreed 2026-12-03. Decisions (Derek, 2026-12-03):
D1 = write our lever arms, with a ±0.3 m warning · D2 = our graded lens, unchanged ·
D3 = Old School collection date (default, not asked; say if not) · D4 = write
`NOT_PASSED_…cal` · D5 = yes, a test program in GcpCalApp is OK · D6 = heading
true-north-correct (not the old tool's UTM-grid heading, 1.5 deg off at Richmond).
Phase 1 and 2 results: `convention.md`. Phase 3 (exporter + tests) done 2026-12-03;
Geoid checked with NGS (-32.890 m, matches site.yaml): the old tool's up lever arms were
about 0.45 m too small (its control heights), ours stand.

**D7 (Derek, 2026-12-03) replaces D6 for the files written:** the old tool's `.cal` files were
written and tested with iVision, so the normal `.cal` is made the old tool's way (POS heading
used as UTM grid heading, up with `old_tool_up_offset_m`). A second file
`<same name>_newLeverArms.cal` has the same heading with this app's up lever arm. No true-north
`.cal`: iVision puts the van on UTM E/N with the POS heading as it is and does no datum or geoid
work (Derek, from iVision's calibration usage), so the old heading convention fits it
[inference]. The true-north numbers are kept in the YAML (`ivision_cal_true_north_record`).
A site with no `old_tool_up_offset_m` gets this app's up in both files, with a warning.

Tags: [code] = read from the source · [data] = seen in a real file · [inference] = my reading.

---

## 1. The file we must write

Written by the old tool (`CalibrationParameters.WriteCalibrationParametersToFile`,
GCP tool 1.0.3) [code]. Reference sample: `TestInput\ARAN71_20230312\ARAN71_ROW_106304_2023-05-16-16-19-07-UTC.cal.v100.ref` [data].

**Name:** `<Vehicle>_<Camera>_<Serial>_<yyyy-MM-dd-HH-mm-ss>-UTC.cal` (UTC time of writing),
e.g. `ARAN71_ROW_106304_2023-05-16-16-19-07-UTC.cal`.

**Body:** JSON, 2-space indent, keys in this order, full-precision numbers:

```json
{
  "CameraPosition": {
    "CameraName": "ROW",
    "SerialNumber": "106304",
    "CalibrationDate": "2023-03-12T17:01:00",
    "HeadingOffset": -4.769620487330147,
    "PitchOffset": -1.57671460442765,
    "RollOffset": 0.23319472943585473,
    "UpLeverArm": 1.8208384308400767,
    "ForwardLeverArm": -2.036461427021957,
    "RightLeverArm": -0.006686202101745685
  },
  "CameraModel": {
    "Parameters": {
      "PixelWidth": 1920, "PixelHeight": 1080,
      "Cx": 937.36, "Cy": 542.53, "Fx": 2045.69, "Fy": 2042.93,
      "K1": 0.119, "K2": 0.757, "K3": -1.751, "P1": 0.000324, "P2": -0.00214
    },
    "PixelWidth": 1920,
    "PixelHeight": 1080,
    "PixelCenter": "960,540"
  },
  "CalibrationStatistics": null
}
```

- `CalibrationDate`: ISO, no time zone, no fraction (C# `DateTime` default) [code].
- `PixelCenter`: `"<w/2>,<h/2>"`, integer division [code].
- Angles in degrees, lever arms in metres, vehicle frame forward / right / up [code].
- Camera names the old tool knows: ROW, ForwardLeft, ForwardRight, Left, Right, RearLeft,
  RearRight, Rear [code]. Ours already use the same names (`src/van_scan.py`).
- RCC checks the serial against the video devices on the iVision server (CS doc) — ours comes
  from the van database, so it should already match [inference].

## 2. Where each value comes from in the new app

| `.cal` field | New app source | Known? |
|---|---|---|
| CameraName, SerialNumber, Vehicle | camera bar / van database | yes |
| CalibrationDate | Old School collection date (Capture log) — **D3** | needs decision |
| Heading/Pitch/RollOffset | `cam.R_bc` (camera → van, averaged over passed setups) | **convention unknown (U1)** |
| Forward/RightLeverArm | `cam.lever_frd` (from the van's GPS position, VBS, about ±0.3 m) | **reference point + accuracy (U2)** |
| UpLeverArm | `cam.up_ground_m` (camera above the surveyed pavement) | **reference point (U2)** |
| Camera model | the lens result used for the solve — **D2** | needs decision |

## 3. Unknowns to settle before the exporter is trusted

**U1 — angle convention (the main risk).** The old tool gets its angles from
`PitchRollHeading.FromQuaternion(CameraInVehiclePose.Rotation, AxisDefinitions.ENU)` in
Fugro.Geometry, with Yaeccap's camera axes [code]. Neither library's source is here. The ROW
sample (−4.8°, −1.6°, 0.2°) says "all zero = camera looking straight ahead, level" [inference],
but the rotation order and signs are not known. Our own RWC angles are already marked
UNVERIFIED for the same reason (`src/extrinsic/outputs.py RWC_NOTE`).
How to settle: Phase 1 below.

**U2 — lever arm reference point and accuracy.** The old tool's lever arms are from the POS
output point used in the post-processed export ("at the CRP", GCP doc) [code + doc]. Ours:
forward/right from the van's live GPS position, up = height above the pavement
(`src/extrinsic/solve.py in_van`) [code]. The ROW sample (forward −2.04 m, up 1.82 m) fits a
reference point on the ground at the front of the van, the same point the new app assumes
[inference]. Forward/right from VBS are only good to about ±0.3 m [code warning]; the old
tool's came from the SBET [doc]. Whether iVision needs better than ±0.3 m is not known.

## 4. Decisions for Derek

- **D1 — lever arms:** write ours as they are (VBS, ±0.3 m, with a warning in the report), or
  take forward/right/up from somewhere better (a van survey, the van database, the old `.cal`
  for that van)?
- **D2 — lens values in the `.cal`:** our graded lens (recommended: it is the one that was
  checked), or re-tune the lens in the position solve like the old tool did?
- **D3 — CalibrationDate:** the Old School collection date (recommended), or today? (The office
  now edits the date by hand to one week before the project starts — Office SOP.)
- **D4 — a camera that did not pass:** write `NOT_PASSED_<name>.cal` like every other file
  (recommended: consistent, and RCC users will see the prefix), or write no `.cal` at all so it
  can never be uploaded?
- **D5 — Phase 1 harness:** OK to add a small test program inside
  `F:\GCPCalibrationtool\GcpCalApp` (it has the Fugro DLLs), or keep that folder untouched?

## 5. Phases (each one gated: do not start the next until its "done when" is met)

| Phase | Work | Done when |
|---|---|---|
| 1 | **Pin the angle convention.** (a) If D5 = yes: tiny C# program in GcpCalApp feeds known rotations to `PitchRollHeading.FromQuaternion` and prints the angles → exact rule. (b) Either way: write the rule as a Python function + unit tests. | Rule written in `docs/ivision_cal/convention.md`; reproduces the ROW sample's angles from the old tool's own solve. |
| 2 | **Same-answer check on ARAN 71** (`TestInput\ARAN71_20230312`: ROW 4 setups, ForwardRight 5, RearLeft 6, Richmond, 12 Mar 2023). Copy it (never run on the original — the app moves files). Run Camera position on each camera with the lens XML in that folder. Get the old tool's `.cal` for ForwardRight and RearLeft from GcpCalApp's test run. Compare. Script: `tools/ivision_cal_compare.py`. | Table of new vs old for all 3 cameras: angles, lever arms. Agreement limits agreed with Derek (suggest angles 0.1°, up 0.05 m, forward/right 0.3 m). Differences explained. |
| 3 | **Exporter.** `src/extrinsic/ivision_cal.py: write_cal(cam, serial, intrinsic, out_dir, when)`; called from `export_camera`; listed in Save all formats; `NOT_PASSED_` per D4. Tests: key order and types match the sample; a C#-style reader test (load the sample, write ours, compare shapes); name format; not-passed handling. | `uv run pytest` green; the `.cal` opened and checked by eye against the sample. |
| 4 | **Screens and docs.** Report and `_CHECK.html` say a `.cal` was written and where; README "Files written"; the write-up doc gets a new version (PDF + Word). | Screens checked by screenshot. |
| 5 | **Real test.** Derek: a real Old School folder (ARAN59) → Save all formats → RCC "Push to Server" to the iVision **DEV** environment. (Derek pushes; I do not.) | RCC accepts the file; the camera shows in iVision DEV with sensible angles. |

## 6. Not in scope

- Pushing to iVision, SharePoint, Salesforce or the tracker.
- Re-tuning the lens inside the position solve (only if D2 says so; then it becomes its own plan).
- Changing how the position is solved.

## 7. Risks

| Risk | Plan |
|---|---|
| Angle rule wrong by a sign or axis order | Phase 1 exact rule + Phase 2 three-camera check (ROW, FR, RL point three different ways, so a wrong rule shows) |
| ARAN 71 (2023) has no tennis balls → no height from the pavement | Phase 2 reports it; up lever arm then compared only where the app can solve it [inference: tennis balls may be newer than 2023] |
| VBS lever arms too rough for iVision | D1 |
| RCC rejects something small (date format, key order) | Phase 3 matches the sample exactly; Phase 5 proves it |
