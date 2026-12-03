# iVision `.cal` — the old GCP tool's conventions (Phase 1 result)

Found 2026-12-03 with `F:\GCPCalibrationtool\GcpCalApp\tools\AngleProbe` (calls the Fugro
libraries the old tool ships with). [probe] = printed by that program.

## Frames

| Frame | Axes | Source |
|---|---|---|
| Van ("ENU" axis definition) | x = right, y = forward, z = up | [probe] `AxisDefinitions.ENU`: Forward (0,1,0), Right (1,0,0), Up (0,0,1) |
| Camera (inside Yaeccap) | x = right, y = looking direction, z = up in the picture | [probe] ROW solve rotation is almost identity for a forward camera |
| World | x = easting, y = northing, z = ellipsoid height (the POS export) | [code] `GetVehiclePoses` |

`CameraInVehiclePose` maps camera coordinates into van coordinates; its translation is the
camera position in the van frame. So the lever arms are simply its x, y, z:
RightLeverArm = x, ForwardLeverArm = y, UpLeverArm = z. [code + probe]

## Angles

With R = camera → van rotation (as above):

    R = Rz(-Heading) · Rx(Pitch) · Ry(Roll)

Rz, Rx, Ry = right-handed rotations about the van's z (up), x (right), y (forward) axes.
Heading is clockwise seen from above, Pitch is nose up, Roll is right side down.

Inverse (what the `.cal` holds, degrees):

    Pitch   = asin(R[2,1])
    Roll    = atan2(-R[2,0], R[2,2])
    Heading = -atan2(-R[0,1], R[1,1])

Checked [probe]: the composition order matches `PitchRollHeading.ToQuaternionENU` to 1e-16
(the 5 other orders are off by 0.05-0.19); the inverse matches `FromQuaternion(q, ENU)` on 60
random rotations to 3e-12 deg.

The van's own pose is built the same way from the POS heading, pitch and roll
(`ToQuaternionENU(pitch, roll, heading)`), so a camera pointing straight ahead and level reads
0, 0, 0.

## From the new app's numbers

The new app keeps `R_bc` = OpenCV camera (x right, y down, z view) → van forward, right, down.

    P = [[0,1,0],[1,0,0],[0,0,-1]]    van FRD  -> van ENU-style (right, forward, up)
    Q = [[1,0,0],[0,0,1],[0,-1,0]]    OpenCV camera -> Yaeccap camera
    R = P · R_bc · Qᵀ

## The old tool's ROW result, reproduced [probe]

ARAN71 ROW 106304, its unit-test inputs:

| | Heading | Pitch | Roll | Right | Forward | Up |
|---|---|---|---|---|---|---|
| Reference `.cal` | -4.7696 | -1.5767 | 0.2332 | -0.0067 | -2.0365 | 1.8208 |
| Probe, lens re-tuned (old way) | -4.7696 | -1.5767 | 0.2332 | -0.0067 | -2.0365 | 1.8208 |
| Probe, lens kept (D2) | -4.7673 | -1.5499 | 0.2285 | -0.0075 | -2.0239 | 1.8138 |

Keeping the lens instead of re-tuning it moves this camera by at most 0.03 deg and 13 mm.

## Phase 2 result (2026-12-03, `tools/ivision_cal_compare.py`)

ARAN71 copies, same lens as the old tool (its PG interior RWC), van pose from the SBET:

| | Heading | Pitch | Roll | Right | Forward | Up |
|---|---|---|---|---|---|---|
| ROW old tool | -4.767 | -1.549 | 0.232 | -0.007 | -2.024 | 1.814 |
| ROW new app | -6.271 | -1.517 | 0.234 | 0.283 | -1.774 | 2.264 |
| ForwardRight old tool (2 setups) | 37.642 | -1.982 | -0.246 | -0.213 | -2.171 | 2.028 |
| ForwardRight new app (same 2) | 36.115 | -1.942 | -0.200 | 0.030 | -1.792 | 2.474 |

* Pitch and roll agree within 0.06 deg.
* Heading: the new app is 1.50-1.53 deg lower. UTM 18 grid north is 1.52 deg off true north at
  Richmond; the new app turns the POS true heading into grid heading, the old tool appears to use
  it as grid heading as it is [inference]. Open: which one iVision expects.
* Up: 0.45 m higher. Control point 50: the old file (VA_site_UTM_ellip_adj) has h 28.058 m; the
  new survey gives 205.768 ftUS NAVD88 = 62.718 m, + N (-32.89) = 29.828 m NAD83(2011),
  - 1.314 m (NAD83 -> ITRF here) = 28.514 m. The 0.456 m gap is in the control heights, not the
  solve. Settled 2026-12-03: NGS GEOID18 at 37 36 19.08 N, 77 29 30.12 W = -32.890 m (±0.039),
  the same as site.yaml. The old files show target 50 as 62.834 m NAVD88 (VA_test_bed_UTM),
  28.174 m ellipsoid (VA_site_UTM_ellip: 34.66 m taken off), then 28.058 m (_adj: lowered
  0.116 m to match the survey, 62.718 m). The right step here is 32.89 + 1.314 = 34.20 m, so
  the old control heights are 0.46 m too low and the old `.cal` UpLeverArm about 0.45 m too
  small. The new app's up lever arm is the one to trust [data + inference].
* Forward / right: 0.24-0.38 m apart (the old tool also lets the van position move 0.25 m).
* With the ARAN csv pose (what the app uses on old folders) the heading is a further 0.8 deg off.

## The SBET text export (Derek's POSPac MMS settings, 2026-12-03)

Export > Settings: Output format ASCII; metres, decimal degrees; height **Ellipsoid, WGS84**
(geoid model greyed out); mapping frame **WGS84 UTM North 18, datum transform NONE**, epoch =
the mission date; all records; post-processed solution. The ARAN71 file's own header agrees:
"WGS84 Height Output Selected", lever arms 0 / 0 / 0, boresight 0. So the heights the old tool
read are WGS84 ellipsoid (what this app converts with ITRF2014 -> NAD83(2011)), and the position
is the SBET's own reference point. The HEADING column is the POS heading [header]; that it is
true heading and not UTM grid heading is from Applanix practice [training data] — a check of
travel direction against it was too noisy on this file (slow parking-lot moves, max 3.3 m/s).

## Three more vans (2026-12-03, `tools/ivision_cal_compare_vans.py`)

Data: `OLD Docs\TestData\LA25` — ARAN57 (13 Oct 2024), ARAN59 (29 Sep 2024), ARAN65 (5 Dec 2024),
ROW / ForwardRight / RearLeft each, Richmond, with the old tool's own `.cal` files and the POS
exports. Each setup's POS = the van parked there (stationary, within 2.5 m of the ARAN csv
position, nearest the folder time + the van PC's clock offset: ARAN57 -7 s, ARAN59 **+3612 s**,
ARAN65 +14 s). Lens = the PG interior RWC beside the photos.

* **SBET HEADING is true heading** [data]: on ARAN57's road drive (to 21 m/s) the true-north
  bearing from lat/lon minus HEADING was +0.06 deg median over 4,913 straight samples; the UTM
  grid angle there is 1.47 deg. So the old tool's 1.5 deg heading error is confirmed.
* **Up:** the old-tool-way numbers (now the normal `.cal`) within 2 cm of the old `.cal` on all 9
  cameras: the 0.456 m control-height error holds on every van. This app's own up (now the
  `_newLeverArms.cal`) is 0.41-0.47 m higher, as on ARAN71.
* **Same inputs, two solvers:** the old solver (AngleProbe, same photos, the old EOP picks, the same
  POS moments, lens kept) against this app's old-tool-way numbers, 9 cameras: heading median 0.03
  deg (largest 0.32, ARAN57 ForwardRight), pitch median 0.03 (largest 0.11), roll ≤ 0.04, up ≤ 1.4 cm.
  Right / forward 0.07-0.41 m apart (VBS-class, D1 warning; sign follows the camera's side — not
  explained yet).
* **The old `.cal` files themselves** differ from the old solver run on the same photos and POS by up
  to 0.7 deg in pitch and 1.5 deg in heading (roll, up and lever arms agree). So the old runs must have
  used other van poses for the photos — the photo times came from the van database's distance
  stamps, made with the DMI simulator on [inference]. The old `.cal` angles are only as good as that
  time lookup; this app ties photos to the POS by folder and position instead.

## How iVision uses the `.cal` — and the files written (Derek, 2026-12-03)

iVision puts the van at UTM easting / northing with the POS heading as it is, does no datum or geoid
work, and reads the lens distortion as [K1, K2, P1, P2, K3] [from Derek's paste of iVision's
calibration usage]. So the old tool's "POS heading = grid heading" habit matches what iVision does,
and its 1.5 deg heading "error" cancels out inside iVision [inference]. The old files were tested
with iVision, so:

| File | Heading | Up lever arm |
|---|---|---|
| `<van>_<camera>_<serial>_<UTC>-UTC.cal` (push this) | old tool's way (POS heading on the UTM grid) | old tool's way (`old_tool_up_offset_m`, -0.456 m at Richmond) |
| `<same name>_newLeverArms.cal` | old tool's way | this app's: the real camera height above the POS point |
| YAML `ivision_cal_true_north_record` only | true north | this app's |

ARAN71 ROW (a fresh copy, 2026-12-03): the two files agree in every number but up (2.596 vs
3.052 m, exactly 0.456 apart).

## Lever arm reference point (open — Phase 2)

The old tool's lever arms are relative to the POS export position (SBET exported with zero lever
arms, ellipsoid heights). On ARAN71 that point sits 0.4-0.8 m above the control heights near
the van [probe: van z 28.43-28.81 m, first control points 28.06-28.08 m], so the `.cal`
UpLeverArm is **not** the camera height above the pavement. Phase 2 checks which of the new
app's numbers matches: `up_gps_m` (camera minus POS height) is the likely one [inference].
