# revc-slice — reVC V0 vertical slice (Littleha drive)

Goal: a deterministic headless Vine reVC slice using real Vice City data and
reusing `#librw` for rendering. Audio is out of scope for V0. See
`slop/REVC_VERTICAL_SLICE.md` for the goal, acceptance checks, alternatives
and limitations; `slop/REVC_PORT_INDEX.md` has the full reVC source index and
effort estimate.

## What runs

- `vine-city/revc/` library (no `&IO`, no host file reads, no shared mutable
  state/threads):
  - `math.vi`: reVC `CVector`/`CMatrix`/`CPlaceable` subset.
  - `timer.vi`: `CTimer` FIX_BUGS deterministic timer.
  - `clock.vi`: `CClock` update/set/query/store.
  - `pad.vi`: `CPad`/`CControllerState` control subset.
  - `pool.vi`: `CPool` 7-bit-id handle semantics.
  - `world.vi`: 80x80 sector grid/add/remove/update/radius queries.
  - `script.vi`: real `main.scm` header/object/mission table parser +
    SCM VM core (`WAIT`, `GOTO`, vars/arithmetic/comparisons, `GOSUB`,
    `RETURN`, `START_NEW_SCRIPT`, `TERMINATE`, `ANDOR`, `IF`, `SCRIPT_NAME`).
  - `vehicle.vi`: `handling.cfg` parser + `ConvertDataToGameUnits`,
    `cTransmission` gear ratios/gear select/drive acceleration, and a
    documented kinematic vehicle step driven by `CPad`.
- `tests_core.vi`, `tests_script.vi`, `tests_vehicle.vi`: unit/oracle tests.
- `slice.vi`: real `main.scm` + `handling.cfg` + Littleha IDE/IPL/IMG world +
  Infernus DFF/TXD from `gta3.img` + `models/generic/wheels.DFF`; runs 120
  deterministic fixed ticks with scripted pad inputs (accelerate, steer,
  brake), updates timer/clock/clock/script/world/vehicle, renders start/mid/
  end frames through `#librw` to `out/slice_tick_{000,060,120}.ppm`, writes
  `out/slice_stats.json` and a state signature.
- `run.py` runs all suites + slice and calls `verify.py`.
- `verify.py` independently checks library boundary, unit logs, real
  main.scm/handling.cfg oracle values, timeline state, nonblank/distinct PPM
  frames, and deterministic state hash.
- `video.vi` + `run_video.py`: short driving clip capture. Renders 26 PPM
  frames at **240×135** (ticks 0..75, step 3; stream 60 m / draw scale 0.35,
  per-frame frustum culling, fresh target/Device per frame), then encodes:
  - `out/infernus_drive.mp4` — 480×270 (2× nearest), 24 fps motion-interpolated
    H.264, ~3.46 s (83 frames), CRF 18 yuv420p, ~349 KB
  - `out/infernus_drive.gif` — 480×270 looping GIF, 26 source frames, ~1.25 MB
  - `out/infernus_drive_contact_sheet.png` — 5-point contact sheet
  - `out/video_stats.json`, `out/video_report.json`, `out/video.log`
  Re-run/re-encode: `python3 vine-city/experiments/revc-slice/run_video.py`
  (full render ~199 s; `--reuse-frames` rebuilds video from existing frames).

## Run

```sh
export PATH="$HOME/.cargo/bin:$PATH"
python3 vine-city/experiments/revc-slice/run.py
```

## Evidence

See `out/` (logs, `slice_stats.json`, `slice_tick_*.ppm`, verification,
media hashes) and `slop/REVC_VERTICAL_SLICE.md`.

## Limits (V0)

- Script VM supports the core command subset above; real `main.scm` startup
  smoke executes through `SCRIPT_NAME` and stops at the first unsupported
  command (`362` DO_FADE in the snapshot at this commit).
- Vehicle update is a deterministic kinematic slice after the faithful
  handling/transmission core, not full reVC suspension/wheel/collision physics.
- World is the Littleha cluster, not full-city streaming; static exterior only.
- No audio, peds/AI, weapons, HUD/frontend, save/load, weather/timecycle/water,
  or collision queries in V0.
- Frames use the software `#librw` rasterizer in a headless script (PPM
  export); performance is prototype-level, not 30 fps gameplay. The video
  uses source 240×135 with fewer streamed/drawn placements (10 drawn/12
  instances, ~3.4–4.0k triangles) because 480×270/full-scene frames took ~25 s
  each and a 320×180 shared-target attempt OOMed; 26 frames at 240×135 took
  ~196 s total on host. The clip covers acceleration + slight left steering
  (ticks 0..75), contains no audio, and ends before the braking/reverse part.
