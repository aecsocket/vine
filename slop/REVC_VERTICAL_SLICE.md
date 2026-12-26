# REVC_VERTICAL_SLICE — Vine reVC port V0 goal and plan

Branch: `exp/revc-port` (worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-port`), branched from
`vine-city` after merging `exp/librw-port` (commit `5950dd1d`).
Free-roam follow-up workstreams and progress tracker: `slop/REVC_FREEROAM.md`.
Reference sources stay read-only under `vine-city/references/reVC` and
`vine-city/references/gtavc`; never commit assets or references.
Audio is explicitly out of scope for V0.

## Goal (V0 "Littleha drive slice")

Get a deterministic, headless **reVC game-core vertical slice** running in
Vine with real Vice City data, reusing `#librw` for rendering:

1. Port a meaningful first set of reVC core units into `vine-city/revc/`
   (owned state, handles/pools, fixed-step time, input/pad state, world
   sectors, script bytecode VM core, handling/transmission + kinematic
   vehicle slice, math/placeable transforms).
2. Run real VC data through the slice: `data/main.scm` header/object/mission
   table, `data/handling.cfg`, real Littleha IDE/IPL/IMG world and a real
   Infernus vehicle asset.
3. Tick a deterministic slice game loop: timer/clock/pad -> script VM ->
   vehicle handling update -> world sector placement -> chase camera.
4. Render several frames through `#librw` (world + dynamic vehicle) to PPM,
   with a stats JSON and state hashes, and verify determinism/nonblank output.
5. Document limits honestly: this is a vertical slice, not full reVC
   gameplay parity; audio, full collision/physics, full 1,313-command script
   compatibility, HUD/UI, save/load, peds/AI, weapons/combat, full-city
   streaming are follow-up work.

## Acceptance checks for V0

- `vine-city/revc` library has **no** `&IO`, host file paths/`from_file`,
  capability coupling or host threads/`Arc`/`Mutex` (checked by verify script).
- Core unit tests pass:
  - math/placeable transforms match reVC formulas (`Vector.h/.cpp`,
    `Placeable.cpp`, `Matrix.cpp` subset);
  - `CTimer` deterministic `Update` formulas (time step, logical frames,
    pause/scale/clamp) and `CClock` update/set/query/store semantics;
  - `CPad`/`CControllerState` clear/input/getters (accelerate, brake,
    handbrake, steering, horn subset) match reVC defaults;
  - `CPool` handle format (index << 8 | 7-bit id) alloc/wrap/free/lookup;
  - `CWorld` sector coords/add/remove/query and sector lists;
  - script loader parses real `data/main.scm` header: variable space 34336,
    used objects 204, main/offset metadata (204596/32408/97 mission scripts),
    and extracts object names/offsets; synthetic SCM executes WAIT/GOTO/
    arithmetic/compare/IF/GOSUB/RETURN/START_NEW_SCRIPT/TERMINATE paths;
  - handling parser finds INFERNUS/CHEETAH rows and transmission ratio/gear/
    drive-acceleration formulas match reVC for known inputs.
- Slice game scenario:
  - load Littleha placements and render the real world;
  - spawn a real Infernus scene from `gta3.img` + `models/generic/wheels.DFF`;
  - run N deterministic fixed ticks with scripted pad inputs (accelerate/turn/
    brake), updating timer/clock/script/vehicle/world/chase camera;
  - render start/mid/end frames (PPM), write `slice_stats.json` with positions/
    heading/speed/gear/clock/script counters/state hash;
  - re-run produces identical hashes/PPMs; PNG previews + contact sheet saved.
- Top-level verify script (`vine-city/experiments/revc-slice/verify.py`)
  checks all of the above and fails closed.

## Workstreams

| Workstream | Files | Status |
|---|---|---|
| Goal/plan + skeleton + branch | `slop/REVC_VERTICAL_SLICE.md`, `vine-city/revc/revc.vi` | done |
| Core math/timer/clock/pad/pool/world | `revc/{math,timer,clock,pad,pool,world}.vi`, `experiments/revc-slice/tests_core.vi` | done — 132/132 checks pass (`ALL_REVC_CORE_TESTS ok=true`) |
| Script loader/VM core | `revc/control/script.vi`, `experiments/revc-slice/tests_script.vi` | done — 9/9 script checks pass; real `main.scm` header/object/mission table + synthetic VM tests |
| Handling/transmission/vehicle slice | `revc/vehicles/vehicle.vi`, `experiments/revc-slice/tests_vehicle.vi` | done — 44/44 checks pass; 106 handling rows, Infernus/Cheetah values, transmission + kinematic tests |
| Slice integration + rendering | `experiments/revc-slice/{slice.vi,run.py,verify.py,README.md}` | done — real Littleha world + real IMG Infernus+wheels, 120 ticks, 3 rendered frames, `verify.py` 45/45 PASS |
| Notes/evidence + commit | this note + `slop/LIBRW_INTEGRATION.md`, `out/`, screenshots | done (see evidence below) |

## Design decisions / alternatives (V0)

- **Data-oriented owned GameState (selected)**: modules take explicit `&`
  state; arrays/pools store values; handles are `I32` encoded as
  `(slot << 8) | id7` matching reVC `CPool` (`POOLFLAG_ID=0x7f`,
  `POOLFLAG_ISFREE=0x80`). No global mutable statics or raw pointer graphs.
- **C++ class/global transliteration (rejected)**: `static` fields and
  cross-linked `CEntity*` lists would recreate shared aliasing and cannot map
  cleanly to Vine ownership.
- **Script VM slice vs full 1,313 commands (deferred)**: port the loader/header
  and core control+arithmetic+comparison commands (roughly `0..99` flow/var
  core plus `IF/GOTO_IF/START_NEW_SCRIPT/GOSUB/RETURN/TERMINATE`) so the VM
  executes real bytecode entry/loops and synthetic scenarios; unknown commands
  fail with an explicit command id/unsupported count rather than silently
  mis-executing. Extend command coverage in later milestones.
- **Vehicle slice vs full `CAutomobile::ProcessControl` (deferred)**: port
  `handling.cfg` parsing, `cTransmission` gear ratios/gear selection/drive
  acceleration faithfully, then a simplified planar kinematic move/steer/brake
  update driven by `CPad` (no suspension/wheel collision/damage/water/AI).
  This is enough to move/render a real vehicle through the world and validate
  core tick ordering; full vehicle physics is a follow-up.
- **Render slice**: reuse `#librw::gta::world` world cache/instances and
  `#librw::scene` vehicle load (Infernus + wheels); draw dynamic atomics with
  world instances in one frame via existing public `render` APIs. No host
  rasterizer/GPU path; no `&IO` inside `vin-city/revc`.
- **Audio ignored for V0** (per request); capability/stub not implemented.
- **Tracked outputs**: commit small logs/JSON/hash evidence and selected
  PPM/PNG screenshots (like librw-world); large raw assets remain references.

## Open questions / risks

- Renderer speed: current Vine software renderer is seconds/frame for world
  scenes; V0 uses a small resolution and a few frames only, not gameplay speed.
- Full world loading: V0 uses the Littleha IDE/IPL cluster (existing tested
  pipeline), not all 71 `gta_vc.dat` directives; full-city streaming next.
- `main.scm` startup executes many commands beyond the V0 script subset; V0
  validates real header/object/mission metadata and a synthetic SCM
  execution path plus a bounded real-bytecode smoke trace.
- Player/ped controller and collisions are not in V0; vehicle moves on a
  kinematic path for demonstration, so visual ground placement is approximate.


## V0 result (completed)

Branch `exp/revc-port` now contains the ported V0 slice. Verification command:

```sh
python3 vine-city/experiments/revc-slice/run.py
```

It runs `tests_core.vi`, `tests_script.vi`, `tests_vehicle.vi`, `slice.vi`,
and `verify.py`. Observed:

- Unit suites: **ALL_REVC_CORE_TESTS ok=true** (132 checks),
  **ALL_REVC_SCRIPT_TESTS ok=true**, **ALL_REVC_VEHICLE_TESTS ok=true**.
- `verify.py`: **45/45 PASS** (`out/verification.json ok=true`).
- Boundary checks: no `&IO`, host `from_file`, kernel/capability coupling,
  placeholders, or shared-mutable/thread constructs inside `vine-city/revc/`.
- Real `data/main.scm`: 1,269,133 bytes, var space 34,336, 204 used object
  names (203 non-empty), main script size 204,596, largest mission 32,408,
  97 missions, 0 exclusive, offsets first 204,596 / last 1,261,703. Real
  startup smoke: `SCRIPT_NAME` -> `main` then unsupported command `362`
  (`DO_FADE`) at ip 39,662; VM stops cleanly with `last_unsupported=362`.
- Real `data/handling.cfg`: 106 vehicle rows parsed; INFERNUS=11,
  CHEETAH=14; converted INFERNUS values `max_velocity=1.18000054`,
  `max_cruise_velocity=0.983333707`, `engine_accel=0.00115999999`,
  `brake_deceleration=0.00439999998` (matched independently in verify.py).
- World + slice: Littleha 666 placements / 103 nonempty sectors; streamed
  radius 220 m -> 72 drawn placements / 78 instances / 80 models / 31 TXDs;
  car at `(-1080,-540,11.5)` on the Littleha road; 120 deterministic ticks at
  33.333 ms:
  - tick 0: pos `(-1080,-540,11.5)`, heading 0, speed 0, gear 1
  - tick 60: pos `(-1080,-531.434,11.5)`, heading 0, speed 0.160432756, gear 2
  - tick 120: pos `(-1081.556,-519.760,11.5)`, heading 0.202587545, speed
    -0.0271760803, gear 0 (brake from rest selects reverse per reVC
    `ProcessControlInputs` semantics)
  - state hash **1848565296**; final world sector 2346; 1 world entity.
- Rendered frames (`out/slice_tick_{000,060,120}.ppm`, 480×270):
  non-background pixels 120,451 / 120,263 / 118,311; distinct PPM SHA-256:
  `093b88e6...`, `ed9111cc...`, `2065a173...`. PNG previews and
  `out/slice_contact_sheet.png` also saved; copies in
  `slop/screenshots/revc-vslice/`.
- Determinism: second full slice run produced identical `slice_stats.json`
  (`state_hash=1848565296`) and byte-identical PPM SHA-256s.
- Runtime: slice ~182 s single-threaded on host (world load/model decoding
  ~most of it; 1.55 GiB RSS), unit suites ~3 s, verify <1 s.

Observed deviations/limits for V0:
- Real script startup stops at first unsupported command 362; the test slice
  does not depend on real mission script driving gameplay yet.
- Vehicle controller is the documented kinematic slice after faithful
  handling/transmission parsing/math; not full `CAutomobile::ProcessControl`
  wheel/suspension/collision physics. Brake-from-rest reverse behavior is
  retained from reVC input logic.
- Rendering uses world instances + transformed Infernus atomics; static
  world only; no player ped, collisions, HUD, audio, save/load, full-city
  streaming, or weather/timecycle/water.
- 480×270 headless PPM output; no Display-cap present in this experiment yet
  (asset reads go through kernel `Asset` cap; renderer stays library-only).
- Probe file `probe_render.vi` used during development was removed after the
  integrated slice matched/validated; `run.py` auto-generates PNGs when
  ImageMagick `magick` is present.

Next after V0:
1. Expand script command coverage (e.g. 362 DO_FADE and startup commands) and
   run real `main.scm` further with entity/player/world hooks.
2. Port actual player/camera/vehicle control loop functions and collision
   queries; replace kinematic vehicle slice with `CAutomobile`/physics subset.
3. Add full-map `gta_vc.dat` loading/streaming residency, ped/vehicle models,
   HUD/text/menus, save/load, audio capability later.
4. Performance path: profile world model/texture decode and renderer; wire
   tiled/parallel backend and target frame budget before gameplay claims.


## V0 driving clip (video evidence)

Goal requested: short video of the Infernus driving; lower resolution when
frame time is too long. Added `vine-city/experiments/revc-slice/video.vi` +
`run_video.py` (reuses the same real Littleha world/Infernus/ported core; no
audio).

Final capture settings and evidence:
- Source render: **240×135**, stream distance 60 m, `draw_distance_scale`
  0.35, per-frame frustum culling (12 loaded/visible instances -> ~3.4k–4.0k
  triangles/frame), fresh Device/color/depth/stencil per frame.
- Timeline: 75 ticks @ 33.33 ms (2.5 s simulation), frame every 3 ticks =
  26 source frames; playback at 7 source fps (slow-motion 0.7×). Ticks 0..60
  accelerate straight; 61..75 add left steering (`left_stick_x=-64`,
  heading reaches 0.1053 rad, speed 0.19023, gear 2 at tick 75); brake phase
  from slice schedule (ticks >84) intentionally not included to keep the
  drive/steering view pleasant and avoid the sparse braking/edge frames.
- Encode: 2× nearest upscale to **480×270**, 24 fps motion-interpolated
  H.264 CRF 18 yuv420p MP4 (`infernus_drive.mp4`, 83 frames, 3.458 s,
  349,194 bytes, SHA-256 `74ff665bdb59ea54fa8dcf13992451de2ae0895d381e32b35552e8e16b914cfa`),
  plus looping GIF (`infernus_drive.gif`, 26 frames/7 fps, 3.71 s,
  1,250,650 bytes) and 5-point contact sheet
  (`infernus_drive_contact_sheet.png`).
- Run cost: full video render ~196–199 s wall on host (`run_video.py` default
  measured 199.3 s: world/asset load ~26 s + 26 frames ~170 s, ~5–7 s/frame
  at source res); encode/GIF/sheet <2 s.
  `run_video.py` 8/8 checks pass (`video_report.json ok=true`).
- `video_stats.json`: state hash `2590018584`, final pos
  `[-1080.20996,-527.031006,11.5]`, heading 0.105291657, speed 0.19023101,
  gear 2, world 666 placements / 10 drawn / 12 instances / 11 models /
  7 TXDs.

Options considered for the clip:
1. Full 480×270 or 320×180 at stream 180/draw scale 1.4–1.6, 41+ frames:
   rendered slowly (~20–25 s/frame) and the first 320×180 shared-Device /
   shared-Buffer reuse attempt grew to ~9 GB and OOMed after 3 frames. Fresh
   target/Device per frame fixed completion, but full-quality 41+ frames was
   still ~10+ minutes. Rejected for V0 clip.
2. 240×135 native, stream 60, draw scale 0.35, 26 frames, slow-motion
   playback + 24fps `minterpolate` + 2× nearest upscale (selected): ~196 s
   total, 3.46 s clip, buildings/road/lamp/trees/bench remain visible for the
   whole 75-tick capture. Draw scale 0.35 was chosen over 1.0 (39 instances /
   8,490 tris, ~10 s/frame) and over 0.6 (untested full render) to keep V0
   turnaround practical.
3. Render full 120-tick drive including turn/brake: 41 frames completed in
   270 s, but the last ~20 frames look sparse (only 3 drawn instances; car
   leaves the reduced streaming footprint and reverses slightly during brake
   from rest). Rejected in favor of the 0..75 tick acceleration+steering clip.
4. Use only full-res slice frames (3 frames) and interpolate: rejected;
   interpolation across 20 m/120 ticks would not be actual driving.

Latest artifacts in `slop/screenshots/revc-vslice/`: `infernus_drive.mp4`,
`infernus_drive.gif`, `infernus_drive_contact_sheet.png`; in
`vine-city/experiments/revc-slice/out/`: same + `video_stats.json`,
`video_report.json`, `video.log` (raw PPM frames are generated by
`run_video.py` and removed after encode by default; pass `--keep-frames`).
