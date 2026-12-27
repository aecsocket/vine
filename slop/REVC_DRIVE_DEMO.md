# REVC_DRIVE_DEMO — Littleha -> Little Haiti full-city drive video

Branch/worktree: `exp/revc-render-backend`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-render-backend`),
based on `exp/revc-port`. Related notes:
`slop/REVC_RENDER_BACKEND.md` (native render backend + selector),
`slop/REVC_FREEROAM_VEHICLE.md`, `slop/REVC_FREEROAM_COLLISION.md`,
`slop/REVC_FREEROAM_STREAMING.md`, `slop/REVC_FREEROAM_HUD.md`,
`slop/REVC_FREEROAM_CAMERA.md`.

## Goal

Render a real full-city driving demo through the opt-in native HIVM render
backend: Infernus with chase camera, HUD, real `gta_vc.dat` city data
(IDE/IPL files + collision + sector streaming), starting on a road in
Littleha and driving north/east across the `y=-319` boundary into Little
Haiti (Littleha IPL y `-1029..-312`, Little Haiti IPL y `-319..101`).
Outputs: H.264 MP4 (`640x360`, 30 fps, one simulation tick captured per
frame), animated GIF (`480x270`, 10 fps), 6-frame contact sheet, and a JSON
verification report.

Published copy for viewing:
`/var/home/boris/Projects/vine/slop/screenshots/revc-drive/drive_littleha_haiti.mp4`
(plus `.gif`, `_contact_sheet.png`, and `drive_demo_report.json`).

## Files

- `vine-city/experiments/revc-render-backend/drive_demo.vi` — full-city
  driving scenario. Spawns the Infernus + player at `(-1094.5,-448.0)` /
  `(-1094.5,-454.0)` in Littleha, follows `route_waypoints()`, updates
  vehicle physics/collision, sector streaming, chase camera and HUD, and
  renders/captures one frame per tick (`capture_every=1`, `max_ticks=650`,
  320x180 internal target written as PPM then 2x nearest-upscaled).
- `vine-city/experiments/revc-render-backend/run_drive_demo.py` — runs
  `drive_demo.vi` with `select_native.vi` + `native_backend`, encodes MP4/GIF/
  contact sheet, computes checks and writes
  `out/drive/drive_demo_report.json`.
- `vine-city/experiments/revc-render-backend/README.md` — usage summary.

## Route and spawn (selected)

Spawn stays on the clear road at `(-1094.5,-448.0)` (ground ~`10.2`), player
at `(-1094.5,-454.0)`. Validated route from the fast `route_probe9.vi`
harness (same `route_waypoints()` values, same controller, `dist < 4.0 m`
waypoint advance, simulation `time_step = 1.66665` matching `drive_demo`'s
`TICK_DELTA_MS=33.333` timer step):

```
 0 (-1095.5, -406.9)
 1 (-1098.8, -381.9)
 2 (-1099.6, -348.9)
 3 (-1100.5, -341.4)
 4 (-1088.1, -340.05)
 5 (-1078.4, -339.1)
 6 (-1067.3, -337.9)
 7 (-1056.2, -336.7)
 8 (-1047.5, -335.7)
 9 (-1039.0, -335.0)
10 (-1031.4, -333.95)
11 (-1031.75, -324.65)
12 (-1031.70, -314.6)   <- first waypoint in Little Haiti (y > -319)
13 (-1031.41, -303.95)
```

The route follows the north-bound Littleha road to the cross street at
`y ~ -335..-340`, turns east along the south lane (path nodes from
`paths.ipl` block 1548: `(-1100.49,-341.38) .. (-1039.02,-335.11)`), then
turns north on the `x ~ -1031.7` connector (path blocks 1547/1549/1551:
`(-1031.38,-333.95) -> (-1031.75,-324.64) -> (-1031.70,-314.59) ->
(-1031.41,-303.95)`) and crosses `y=-319` at about `(-1030.5,-318)`.

Controller (in `drive_demo.vi` main loop, identical to validated probe):

- `desired = atan2(-dx, dy)`, `err = wrap(desired - heading)`,
  `steer = clamp(err * 2.2, -1, 1)`.
- Speed target: `0.18` when `|err| > 0.5`, `0.30` when `|err| > 0.25`,
  otherwise `0.58` on straights, capped to `0.26` when a look-ahead check
  sees a sharp turn (segment turn > `0.6 rad`) within `24 m` of the current
  waypoint.
- Gas `0.9` when `speed < target`; brake `0.55` when
  `speed > target + 0.12`.

## Why the earlier attempts failed

1. **Original spawn `(-1085,-500)`**: the car was on/against pavement/curb
   geometry at the roadside; it barely moved (`0.4 m` over 650 ticks, health
   ended ~985) and never reached the road. Rejected in favour of relocating
   the start to the clear road at `(-1094.5,-448.0)` where the ground query
   and first probe run drove ~100 m north cleanly.
2. **Straight-north route from `(-1094.5,-448)`**: there is no straight
   north road continuation past the cross street. `paths.ipl` road nodes stop
   at the cross street; `miamiland173` at `(-1104.1,-320.6)` has collision
   protruding into the north side around `(-1100..-1106, -331..-332)`.
   Probe6 (`(-1103,-337) -> (-1092,-332.5)`) clipped it, lost ~31 health and
   took >90 ticks to slide/recover.
3. **Streamed collision hole (first full demo run)** — described above:
   narrow streaming window evicted large ground mesh `miamiland039` (and
   `lhroadc4`) and the car fell through the cross street; fixed by widening
   streaming window/caches to 75/120/128/80.
4. **North lane vs south lane of the cross street**: collision scanning with
   `collision_world_line`/`sphere` showed the building wall / `MTraffic1`
   protrusions near the north lane (`y ~ -331..-335`) and `Miamiland173`
   wall along the `x ~ -1038` connector (only ~1-2 m clearance from the
   collision wall at `x ~ -1040`). The south cross-street lane
   (`y ~ -335..-340`) and `x ~ -1031.7` connector have ~8 m clearance and
   match the drivable lane nodes.

## Alternatives considered

- **Spawn higher up the road at `(-1085,-500)` vs relocate to clear road**
  — rejected original because it was pinned on pavement/curb; selected
  `(-1094.5,-448.0)` because the first fast probe proved a clean 100 m run.
- **Interpolate frames / slow simulation vs one frame per tick** — capture
  every tick (`capture_every=1`) is already 30 fps because the timer step is
  `33.333 ms`; MP4 is encoded directly at 30 fps without `minterpolate`
  (interpolation is only kept as a fallback if `src_fps < 29`). GIF is
  downsampled to 10 fps, 480x270, and the contact sheet picks 6 evenly spaced
  frames with Littleha/Little Haiti labels based on frame `pos.y` vs `-319`.
- **Straight north route vs actual car path nodes** — rejected straight
  north (building/no continuation); selected lane path from `paths.ipl`
  blocks 1548 -> 1547/1549/1551. Also considered `x ~ -1038` connector
  (too close to building collision wall) vs `x ~ -1031.7` connector (clear).
- **Waypoint tolerance 8 m vs 4 m** — 8 m advanced early and cut the corner
  into the building; 4 m tracks the lane and turn points without orbiting.
- **Old controller `0.22/0.36/0.64`, brake `0.5/+0.15` vs validated
  `0.18/0.30/0.58`, brake `0.55/+0.12`** — higher speed made stopping
  distance ~15-20 m and overshot the north turn (probe8 turned at
  `x ~ -1021` and scraped, ending health 914). Added a simple look-ahead
  corner cap (`0.26` within 24 m of a sharp segment turn); probe9 stayed
  clean (health 1000) and finished at tick 350.
- **Probe `time_step=1.0` vs matching `drive_demo.vi` `time_step`**
  — early probes used `1.0` (50 Hz-equivalent) while the demo uses
  `1.66665` (33.3 ms timer step); final validation (`route_probe9.vi`) used
  `1.66665` so timing, braking and collision substeps match the demo.
- **Pure Vine renderer vs native HIVM selector for the demo** — the native
  backend is selected (`select_native.vi`, ~90x steady-state speedup vs Vine)
  so a full capture is feasible in ~10-20 min; pure Vine would be many times
  slower for the same full-city capture.
- **Streaming window 55/70 m, cache 64/40 vs widened 75/120 m, cache 128/80**
  — the first full demo run used the old narrow streaming window and failed
  even though the static fast probe passed: the car fell through the road
  starting at `tick=224` around `(-1073,-339)` (z dropped from `10.21` to
  `-1134` over the remaining ticks, `health` stayed `1000`, `contacts` dropped
  to 0, never reached waypoint 11/12). Collision/ground probing showed why:
  the cross-street ground collision in that stretch comes from
  `lhroadc4` (`cm=417`, placed at `(-1136.3,-345.1)`) and `miamiland039`
  (`cm=418`, placed at `(-1028.9,-419.1)` but covering `x~-1067..-1031` and
  `y~-337..-305`). Because streaming unloads whole sectors by placement
  origin/bucket rectangle, the narrow 70 m unload radius evicted the
  `miamiland039` sector while the car was still on its mesh; the static probe
  had loaded all Littleha collisions so it could not see this. Selected
  `streaming_config_new(75.0, 120.0, 128, 80)` in `drive_demo.vi` so both
  large ground models stay active along the route; rejected pre-adding only
  those two collision instances as less general/hacky and rejected keeping
  the 55/70 window (missing ground).

## Validation and measurements

Fast probe (`route_probe9.vi`, same route/controller, `time_step=1.66665`,
max 650 ticks, no rendering):

- Completed all 14 waypoints at `tick=350`, `wi=14/14`,
  `pos=(-1031.982,-307.566,10.073)`, `heading ~0.0`, `speed=0.390`,
  `health=1000.0`, `contacts=4`.
- Crossed `y=-319` between `tick=315 pos=(-1028.42,-323.91)` and
  `tick=330 pos=(-1030.76,-318.00)`; no collision health loss anywhere in
  the run.

Full native-backend demo (`run_drive_demo.py --keep-frames`):
- Report (`out/drive/drive_demo_report.json`): `ok: true` (all 18 checks
  true). `render_elapsed_s=755.155` (~12.6 min).
- Route: `ticks=350`, `frames=343`, `capture_every_ticks=1`,
  `source_fps=30.0`; start `(-1094.50024,-447.617828,10.08323)` (Littleha)
  -> end `(-1031.98181,-307.56427,10.0726385)` (Little Haiti), distance
  `153.37 m`; `waypoints=14`, `waypoint_index=14` (boundary waypoint index
  12); first Little Haiti frame `319` at `tick=327`.
- Streaming: initial active sectors `10` (`[2345,2346,2424,2425,2426,2504,
  2505,2506,2507,2585]`), final active `14` (`[2507,2585,2586,2587,2665,
  2666,2667,2668,2745,2746,2747,2748,2826,2828]`), `sectors_loaded=24`,
  `sectors_unloaded=10`, `models_loaded=87`, `models_reused=81`,
  `models_evicted=0`, `txds_loaded=37`, `collision_added=168`,
  `collision_removed=78`, `collision_active=90` (stats; log `col_active`
  reached 81-97 and 90 final sector-owned), `warnings=0` (and missing asset /
  missing collision = 0 by report check).
- Vehicle: final health `1000.0`, wheel contacts `4` (health stayed 1000
  throughout; clean run, no collisions/spinouts).
- Media: MP4 H.264 yuv420p `640x360`, 30 fps, `343` frames, `11.4333 s`,
  `3,992,806` bytes, bit_rate `2,793,800`, sha256
  `8c4d2aeec436a7c0c15483a4de1829fef17237da7ca5fe7ee6319d4775c3900f`;
  GIF `480x270`, 10 fps, `114` frames, `11.4 s`, `7,974,459` bytes, sha256
  `435fd3ee09326fdf9a62c97bfad5075834b26e2bfa40fef05a6768b26f61a38b`;
  contact sheet `7,257,738` bytes (6 panels, last labeled Little Haiti).
- Frames: 343 distinct nonblank PPM frames; contact sheet labels show
  Littleha ... Little Haiti.

## Integrated-branch rerun (`exp/revc-integrated` @ `59b29a43`)

Re-ran the full unmodified demo on the integrated branch/worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-integrated` (all
positive perf/memory/raster/input/loading experiments combined + native
render backend):

```sh
python3 vine-city/experiments/revc-render-backend/run_drive_demo.py --keep-frames
```

- Render elapsed: **`89.24 s`** (`render_elapsed_s=89.24` in
  `drive_demo_report.json`), down from `755.155 s` on
  `exp/revc-render-backend` (**~8.46× faster**), including full-city load,
  normalize, 350 ticks and 343 captures. Full command exited 0.
- Report: `out/drive/drive_demo_report.json` -> `"ok": true`, all 17 checks
  true; route/streaming/vehicle/frame results are identical to the old run:
  `ticks=350`, `frames=343`, `capture_every_ticks=1`, `source_fps=30.0`,
  start `(-1094.50024,-447.617828,10.08323)` Littleha -> end
  `(-1031.98181,-307.56427,10.0726385)` Little Haiti, `153.3739 m`,
  waypoints `14/14`, boundary waypoint `12`, first Little Haiti frame `319`
  at `tick=327`; streaming initial `10` / final `14` sectors, loaded `24`,
  unloaded `10`, models `87` loaded / `81` reused / `0` evicted, txds `37`,
  collision added `168` / removed `78` / active `90`, warnings `0`; vehicle
  health `1000.0`, contacts `4`.
- Media is byte-for-byte identical to the old run (same SHA-256): MP4 H.264
  yuv420p `640x360`, 30 fps, 343 frames, `11.4333 s`, `3,992,806` bytes,
  `2,793,800` bps (`8c4d2aeec436a7c0c15483a4de1829fef17237da7ca5fe7ee6319d4775c3900f`);
  GIF `480x270`, 10 fps, 114 frames, `11.4 s`, `7,974,459` bytes
  (`435fd3ee09326fdf9a62c97bfad5075834b26e2bfa40fef05a6768b26f61a38b`);
  contact sheet PNG `1956x858`, `7,257,738` bytes.
- Output artifacts (worktree copies in both
  `vine-city/experiments/revc-render-backend/out/drive/` and `out/drive/`,
  published copies in `/var/home/boris/Projects/vine/slop/screenshots/revc-drive/`):
  `drive_littleha_haiti.mp4`, `drive_littleha_haiti.gif`,
  `drive_littleha_haiti_contact_sheet.png`, `drive_demo_report.json`.
- Caveat: the native backend renders the same frames with identical media
  hashes, confirming parity, while the integrated runtime cuts render wall
  time to ~1.5 min. A windowed loading-screen preview capture was attempted
  on `DISPLAY=:1`, but the X11 root capture did not show the minifb window;
  `slop/screenshots/revc-drive/loading_screen.png` was not added.

## How to reproduce

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-revc-render-backend
# optional fast route validation:
./target/release/hivm /tmp/opencode/route_probe9.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# full demo (native selector, encodes + verifies):
python3 vine-city/experiments/revc-render-backend/run_drive_demo.py --keep-frames
```

`run_drive_demo.py` checks: marker `ALL_REVC_DRIVE_DEMO ok=true`; route
crosses into Little Haiti (`start.y <= -319`, `end.y in (-319,101)`,
`end.y > start.y + 120`); first/last frames show Littleha -> Little Haiti;
waypoint index >= 13 (reached boundary waypoint 12); new sectors loaded, old
sectors unloaded, sector set changed, collision instances added/removed and
active; streaming warnings/missing assets/missing collision = 0; >=40
distinct nonblank frames; vehicle contacts >=2 and health > 500; MP4 H.264
yuv420p 640x360 > 100 KB; GIF > 50 KB; contact sheet > 10 KB.

## Limitations / open items

- Native backend is an **opt-in prototype** (`native-render` feature,
  `select_native.vi`, isolated host software rasterizer); default Vine path
  remains unchanged. Not yet an HIVM FPGA/native-hardware rasterizer.
- Full `drive_demo.vi` run is dominated by the one-time IVM compile/normalize
  (~15 min) plus full-city simulation/streaming/render ticks; 350 route ticks
  + frames take ~20 min wall time. The fast probe exists to iterate route/
  controller without that cost.
- Scenario is one scripted Infernus route (`Littleha -> Little Haiti`
  crossing, ending at `y ~ -307`); it does not drive further north/east
  through the rest of Little Haiti, and there is no traffic/AI or audio.
- Route waypoints are hand-picked/validated against collision geometry and
  path nodes; large building collision meshes (`miamiland173`) and
  `MTraffic1` mast collisions extend farther than their placement points
  suggest, so other routes need collision probing.
- Frame capture is 320x180 internal upscaled 2x nearest to 640x360; MP4 is
  H.264 yuv420p 30 fps (one tick per frame), GIF 480x270 10 fps.
