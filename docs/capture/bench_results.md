# Bench results — Phase 1 (SurveyorCapture)

**Where / when:** ARAN99-SERVER (bench PC), 2026-11-13 ~16:55, `tools/capture_bench.py`
(read only: open, read 10 frames, save one JPEG, close; no settings changed).
**Hardware:** Magewell **Pro Capture Dual HDMI 4K+** (HDMI, not the SDI model the spec
names), **nothing plugged into either input**. The bench PC's GOX cameras are on the
BitFlow CoaXPress card (Phase 9), which DirectShow does not see.
**ARAN:** FR Video Service, FR Poslv Service running (FR.Subsystems.Video.Module up);
FR VideoQC Service stopped.

## Raw output
```
3 video inputs (DirectShow order = cv2.CAP_DSHOW index):
  0: Video (00-1 Pro Capture Dual HDMI 4K+)
  1: Video (00-0 Pro Capture Dual HDMI 4K+)
  2: OBS Virtual Camera
no size requested: 00-1 and 00-0 opened in 0.07-0.2 s, 10/10 frames, ~30 fps, delivered 640x480
3840x2160 requested: both delivered 3840x2160, 10/10 frames, ~28 fps
1920x1080 requested (00-0): delivered 1920x1080, ~29.5 fps
OBS Virtual Camera: did not open (OpenCV: "can't be used to capture by index")
FOURCC reported: not a real code (OpenCV hands back converted BGR frames)
```

## The four questions
1. **OpenCV DSHOW index ↔ `video_inputs()` order — ANSWERED on ARAN59 (below).** The order
   lists **00-1 before 00-0**, so numbers must never be assumed (as the spec says).
   With no signal both inputs show the same picture, so which index is which input
   can't be seen. Needs a source on one input (e.g. a laptop's HDMI into 00-0).
   **Answered on ARAN59 (2026-11-14, `ARAN59_results.md`):** order 00-1, 00-0, 01-0, 01-1;
   Capture finds inputs by name, and the Magewell library's board/channel = the "BB-C"
   in the name.
2. **Full native size — ANSWERED on ARAN59.** The card delivers **whatever size is asked**
   (640x480, 1920x1080, 3840x2160 all came back as asked). With **no size asked it
   silently gives 640x480** — so Capture must always ask for the expected size
   (database/XML), exactly as the spec says. A camera's real native size can only be
   checked with a camera on the input (a van, e.g. ARAN69).
   **Answered on ARAN59 (2026-11-14, `ARAN59_results.md`):** ROW, ForwardRight and
   RearLeft each send 1920 × 1080 interlaced at 29.97 frames/s (read from the Magewell
   library), matching the van database (ACS). Asking for 3840 × 2160 makes the card upscale.
3. **Busy (ARAN holds the input) — NOT NEEDED: Capture never shares with ARAN.** With FR Video Service running,
   both inputs still opened at once: on this PC ARAN's video module does not use the
   Magewell inputs (its cameras are on BitFlow). Needs a van where ARAN collects
   through the Magewell card.
   **Decided 2026-11-17 (Derek):** ACS and the FR services must be stopped before Capture
   connects to any camera (Magewell or BitFlow) or starts the POS logger. Capture checks
   (`src/capture/aran_check.py`: `FR.ACS.exe` and every running `FR …` service) and refuses
   with "ARAN is running (…). … Close ACS and stop the FR services, then press Try again."
   So what a busy input looks like no longer matters. Seen on ARAN59 that day with ACS open:
   FR Video, Poslv, Dmi, Data Manager, Message and Backup services running.
4. **Pixel formats offered — NOT ANSWERED (not needed for v1).** OpenCV does not list them (the FOURCC it
   reports is not a real code). Needs DirectShow `IAMStreamConfig` (or the Magewell
   SDK, Phase 7). Not needed for v1: OpenCV converts to BGR.

## New finding that changes the plan
**With no signal the card sends a full-size "No Signal" colour-bar picture** (white,
yellow, cyan, green, magenta, red, blue, black bars with a "No Signal" box), at
whatever size was asked, ~30 fps. Capture would happily save it as a lens photo.
→ Phase 2 adds a **no-signal check** on the frame (the 8 bar colours at fixed
positions) and Capture refuses to grab it, telling the crew in plain words:
"ROW: no signal from the camera (the card shows its colour bars). Check the cable
and that the camera is on." The Magewell SDK (Phase 7) could replace this later.

## GOX on the BitFlow card — first look for Phase 9 (2026-11-14, ARAN99)
Tools: Derek's DP_CXP app (`G:\DP\Camera_Apps\DP_CXP`, Python 3.10 + BitFlow `BFModule`
2.0.3), read-only probe + a 2 s passthrough recording; no board or camera setting changed.
FR Video Service was stopped; no program had the board open.

- **Board:** one BitFlow **Claxon-CXP4** (board 0). Boards 1–3 don't exist.
- **Camera:** JAI **GOX-16205C-CXP**, serial **000312**, firmware 1.1.6.2,
  **BayerRG8, 3840x2160, 1 byte/pixel**, exposure 12 ms, ~36 fps, free-run
  (TriggerMode Off), loaded from the card's SysReg setup.
- **Recording:** 3 frames in 2.5 s, 0 dropped, 8,294,400 bytes each (= 3840x2160).
  The script wrote raw frames at only ~1.2 fps; fine for single lens photos, not yet
  understood (not needed for Capture).
- **Colour:** the camera says BayerRG; with OpenCV the correct conversion is
  `cv2.COLOR_BayerBG2BGR` (checked by eye: brown cabinets, beige curtain).
  `COLOR_BayerRG2BGR` swaps red and blue.
- **Trap 1 — GenICam settings:** the probe fails with "Board opened but no camera
  responded (GenICam Runtime exception)" when the process lacks the machine's
  `GENICAM_GENTL64_PATH` / `GENICAM_CACHE_V3_0` settings (seen from a remote session
  started before they were set). A normal desktop start has them. Capture should load
  them from the machine settings if missing.
- **Trap 2 — wrong board number:** opening a board that doesn't exist pops up a
  modal BitFlow "Internal SDK Error" dialog that waits for a click (the process hangs).
  Capture must only open boards Windows lists (`Get-PnpDevice`: "BitFlow Claxon-CXP4").
- BitFlow ships `BFModule` wheels for Python 3.8/3.10/3.12 (per DP_CXP README); this
  app runs on 3.12.

## The 12x8 board on 4K GOX photos (2026-11-14)
OpenCV's chessboard finders (SB and classic) read only about half of Derek's GOX photos
of the 12x8 board, including clean, flat, fully visible ones. Ruled out: finder settings,
the board's turn, OpenCV version (4.13 and 5.0 identical). The board's corner markers
(two sit where a white square would be) break the chessboard pattern at 4 corners.
Fix: the board's own finder `src/marker_finder.py` (fallback only). 50 timer photos: 25
read by OpenCV, 38 with the board finder; its corners match OpenCV's to a median 0.001 px
where both read a photo. Also found: a detection with corners in the added white border
crashed the whole run (now "not found").

