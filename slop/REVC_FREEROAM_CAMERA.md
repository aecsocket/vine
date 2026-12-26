# REVC_FREEROAM_CAMERA — free-roam camera state/update (V0)

Status: **implemented and passing isolated tests** (worktree
`exp-revc-port`, branch `exp/revc-port`). Owned files:
- `vine-city/revc/core/camera.vi` (replaced placeholder)
- `vine-city/experiments/revc-slice/tests_camera.vi`
- `slop/REVC_FREEROAM_CAMERA.md`

Cross-links: `slop/REVC_FREEROAM.md` (master tracker),
`slop/REVC_VERTICAL_SLICE.md` (existing slice chase camera),
`slop/REVC_FREEROAM_PLAYER.md` (camera-relative movement/aim hooks),
`slop/REVC_FREEROAM_VEHICLE.md` (vehicle heading/speed input).
Collision contract: `vine-city/revc/collision/collision.vi` (`collision_world_line`),
owned by the collision workstream.

## Scope and reference study

Read-only reference files inspected:
- `vine-city/references/reVC/src/core/Cam.cpp`, `core/Camera.h`:
  - `CCam::Process_FollowPed` / `Process_FollowPedWithMouse`: on-foot orbit
    chase (`fBaseDist=1.7`, `fAngleDist=2.0`, `fTranslateCamUp=0.8`,
    `fStickSens=0.01`, `DefaultFOV=70`, pitch clamp
    `[-89.5°, 45°]`, `fMouseAvoidGeomReturnRate=0.92`), right-stick
    look-around, line-of-sight camera clipping, smoothed camera distance.
  - `CCam::Process_BehindCar` / `Process_FollowCar_SA` /
    `Cam_On_A_String_Unobscured`: vehicle chase behind/above the car,
    velocity/heading-follow yaw, camera collision, distance limits.
  - `CCamera::AvoidTheGeometry`: target→desired-eye line clip and
    near-plane/frustum handling.
- `vine-city/references/reVC/src/core/Camera.h`: `DefaultFOV`, `DEFAULT_NEAR`.
- `vine-city/references/reVC/src/core/Pad.cpp` / `Pad.h`: right-stick
  `LookAroundLeftRight` / `LookAroundUpDown` / vehicle gun stick axes.
- Asset data under `vine-city/references/gtavc` was not needed for camera
  math (no parsed camera config files in VC for these values; they are
  code constants).

This port intentionally extracts a compact, deterministic orbit-chase subset
rather than transliterating the 9.6k-line `CCam`/`CCamera` global-state
machinery. `vine-city/revc/core/camera.vi` has no `&IO`, no `from_file`, no
kernel/threads/globals, and no `#librw` import.

## Public API (exact signatures)

Constants:
- Modes: `CAM_MODE_ON_FOOT = 0`, `CAM_MODE_AIM = 1`, `CAM_MODE_VEHICLE = 2`,
  `CAM_MODE_FIXED = 3`, `CAM_MODE_KEEP = 255` (target sentinel: keep current).
  Aliases: `CAM_MODE_ON_FOOT_CHASE`, `CAM_MODE_ON_FOOT_AIM`,
  `CAM_MODE_VEHICLE_CHASE`.
- Geometry/focal:
  - On-foot chase: horiz 4.5 m, height 1.5 m, target chest 1.2 m,
    focal `1.7` (`CAM_ON_FOOT_*`).
  - On-foot aim: horiz 2.2 m, height 0.5 m, target 1.35 m, shoulder +0.5 m
    (camera right), focal `2.4` (1.41x zoom), aim point 20 m along look ray.
  - Vehicle chase: horiz 7.5 m, height 3.5 m above a 1.0 m target anchor,
    focal `1.7`, reverse-view threshold `CAM_VEHICLE_REVERSE_SPEED = -0.5`.
  - `CAM_BASE_FOCAL = 1.7`; `zoom = focal / CAM_BASE_FOCAL`.
- Look/smoothing/collision:
  - `CAM_PITCH_MIN = -1.10` (look down ~63°), `CAM_PITCH_MAX = 0.55`
    (look up ~31.5°), `CAM_STICK_DEADZONE = 0.12`,
    `CAM_LOOK_YAW_RATE = 2.6 rad/s`, `CAM_LOOK_PITCH_RATE = 1.6 rad/s`.
  - `CAM_POS_DAMP = 18`, `CAM_HEADING_DAMP = 7`, `CAM_YAW_DAMP = 11`,
    `CAM_FOCAL_DAMP = 12` (1/s exponential smoothing).
  - `CAM_COLLISION_MARGIN = 0.15` m; `CAM_MAX_TIME_STEP = 0.25` s.

Types:
- `pub struct* CameraTarget(pub { pos: Vec3, heading: F32, speed: F32, mode: N32 })`
  - `camera_target_new(pos, heading)` (`mode=CAM_MODE_KEEP`, speed 0)
  - `camera_target_with_mode(pos, heading, speed, mode)`
  - `camera_target_on_foot(pos, heading)` (`mode=CAM_MODE_ON_FOOT`)
  - `camera_target_vehicle(pos, heading, speed)` (`mode=CAM_MODE_VEHICLE`;
    `speed` is signed forward speed for reverse view)
- `pub struct* FreeCamera(pub { mode, yaw, pitch, distance, height,
  shoulder_offset, eye, target, focal, zoom, smooth_pos, smooth_heading,
  look_yaw, look_pitch, look_input_x, look_input_y, collision_hit,
  collision_distance, initialized })`

Construction/lifecycle:
```vine
pub fn free_camera_new() -> FreeCamera
pub fn free_camera_reset(&c: &FreeCamera)
pub fn free_camera_set_mode(&c: &FreeCamera, mode: N32)
```
`set_mode` applies that mode's geometry/pitch defaults and clears look
offset; calling it with the current mode is a no-op (so per-frame
`set_mode(&cam, mode)` calls do not erase look input). The first update after
new/reset/mode-switch snaps `smooth_pos`, `smooth_heading`, `yaw`, `pitch`;
`focal`/`zoom` still damp toward the new mode focal (smooth zoom transition;
reset sets focal immediately to 1.7).

Update:
```vine
pub fn free_camera_update(
  &c: &FreeCamera,
  &target: &CameraTarget,
  &pad: &Pad,
  &db: &CollisionDB,
  &w: &CollisionWorld,
  time_step: F32,
)

pub fn free_camera_set_on_foot_input(
  &c: &FreeCamera,
  target_pos: Vec3,
  target_heading: F32,
  &pad: &Pad,
  &db: &CollisionDB,
  &w: &CollisionWorld,
  time_step: F32,
)

pub fn free_camera_set_vehicle_input(
  &c: &FreeCamera,
  target_pos: Vec3,
  target_heading: F32,
  forward_speed: F32,
  &pad: &Pad,
  &db: &CollisionDB,
  &w: &CollisionWorld,
  time_step: F32,
)
```
`free_camera_set_on_foot_input` keeps `CAM_MODE_AIM` if already aimed,
otherwise selects `CAM_MODE_ON_FOOT` (switches out of vehicle/fixed).
`free_camera_set_vehicle_input` selects `CAM_MODE_VEHICLE`.
`time_step` is explicit seconds (e.g. `timer_get_time_step_seconds()`);
`<= 0` acts as 0, values above 0.25 are clamped. Right-stick look input is
ignored when `pad_are_player_controls_disabled(&pad)` is true. Empty
collision world/db never hits.

Accessors (renderer bridge and player/weapon integration):
```vine
free_camera_mode, free_camera_eye, free_camera_target, free_camera_focal,
free_camera_zoom, free_camera_yaw, free_camera_pitch, free_camera_distance,
free_camera_height, free_camera_shoulder_offset, free_camera_smooth_pos,
free_camera_smooth_heading, free_camera_collision_hit,
free_camera_collision_distance, free_camera_view_heading,
free_camera_aim_heading, free_camera_look_dir, free_camera_forward,
free_camera_right, free_camera_look_dot
```
- `free_camera_view_heading` and `free_camera_aim_heading` return camera yaw
  (radians, reVC heading convention: 0 faces +Y, forward=(-sin h, cos h)).
- `free_camera_look_dir` returns normalized `(target - eye)`; for AIM this is
  exactly the intended yaw/pitch ray; it falls back to the yaw/pitch vector if
  collision collapses eye onto target.
- `free_camera_forward` / `free_camera_right` are horizontal unit vectors for
  camera-relative movement; `free_camera_look_dot` reports alignment between
  the actual eye→target vector and the intended yaw/pitch ray.
- Renderer bridge stays in the experiment: convert eye/target Vec3 to
  `#librw::render::V3` and call
  `scene::camera_look_at_focal(eye, target, (0,0,1), free_camera_focal(&c),
  near, far, w, h)`. `camera.vi` never imports `#librw`.

## Math / formulas

Heading/yaw convention matches `#revc::math::mat4_from_pos_rot_z` /
`vec3_heading`:
- `forward(yaw) = (-sin yaw, cos yaw, 0)`
- `right(yaw) = (cos yaw, sin yaw, 0)`
- `look = (forward.x*cos(pitch), forward.y*cos(pitch), sin(pitch))`
- `pitch` is look-ray elevation: positive looks up, negative looks down.
  Right stick +X orbits right (`look_yaw -= rx*2.6*dt`), +Y looks down
  (`look_pitch -= ry*1.6*dt`). Deadzone is radial remap of 0.12→0..1.
  Holding stick rotates at rate; `look_yaw` persists on release (no
  auto-recenter).

Mode defaults are computed from horizontal distance `h` and height `v`:
- spherical orbit `distance = sqrt(h^2 + v^2)`
- default pitch `= -atan2(v, h)`
- anchor = smoothed target pos + `(0, 0, target_height)`
- desired eye = `anchor + right*shoulder - look*distance`
- chase target = anchor; aim target = `eye + look_dir * 20`
- for default on-foot this gives eye `4.5 m` behind and `1.5 m` above the
  `1.2 m` chest anchor; aim gives eye `2.2 m` behind, `0.5 m` above and
  `0.5 m` to camera-right of a `1.35 m` anchor.

Smoothing (`dt` clamped 0..0.25):
- `k = 1 - exp(-rate*dt)` (`F32.exp`), `lerp` / wrap-aware angle lerp.
- `smooth_pos` → target.pos at 18/s (14/s vehicle)
- `smooth_heading` → base heading at 7/s (12/s aim, 4.5/s vehicle)
- `yaw` → `smooth_heading + look_yaw` at 11/s (14/s aim, 6.5/s vehicle)
- `pitch` is set directly from clamped `mode_base_pitch + look_pitch`, with
  look_pitch folded back to avoid windup at the clamp.
- `focal` → mode focal at 12/s; `zoom = focal / 1.7`.
- Vehicle base heading = `target.heading`; if
  `target.speed < -0.5` it becomes `wrap(target.heading + pi)` so the camera
  swings to the front of the car and looks back along reverse travel
  (following reVC FollowCar_SA velocity-heading behavior). Fixed mode uses
  world heading 0 + manual yaw.

Camera collision:
- `hit = collision_world_line(&db, &w, anchor, desired_eye)`; if hit with
  `hit.distance < segment_length`, the eye is placed on the anchor side at
  `anchor + dir * max(hit.distance - 0.15, 0)` where `dir` is the normalized
  anchor→desired-eye segment; `collision_hit=true`,
  `collision_distance=hit.distance`. This is mathematically equivalent to
  backing off the wall's outward normal by 0.15 m while staying robust to
  normal sign/face-choice differences in the collision stub; the stub's
  current `ray_box` returns a normal pointing along the ray for entry faces,
  so trusting `hit.point - hardcoded normal*0.15` would be fragile.
- `height` is updated to final `eye.z - anchor.z`; collision never lets the eye
  pass behind the wall face (verified synthetic wall behind player).

## Alternatives considered

1. **Full `CCam`/`CCamera` port** (all ~40 modes, cutscene/flyby/sniper/train,
   interpolation, static-statics, global `TheCamera`, `CWorld::ProcessLineOfSight`
   and `CGame`/`CPad` coupling).
   - Attractive for eventual parity, but 9.6k lines, heavy global state and
     entity/streaming dependencies; too large for free-roam V0 and hard to test
     without the full game state/collision stack.
   - **Deferred**: current orbit-chase subset covers free-roam chase/aim/
     vehicle. Later modes can be added behind the same `FreeCamera`/mode switch
     once entities/cutscenes exist.
2. **Literal `Process_FollowPedWithMouse` formula** (`fBaseDist=1.7`,
   `fAngleDist=2.0`, `Cos(Alpha)` distance falloff, `fTranslateCamUp=0.8`,
   `Beta` as source angle from target, `WellBufferMe` speed-limit buffer).
   - Faithful to reVC mouse-cam, but `Process_FollowPed`/car code in VC is
     split/inconsistent (`fBaseDist` compared to an angle in one branch),
     chart values are tuned for 70° FOV and keyboard/mouse, and direct global
     statics (`Alpha`, `Beta`, `Distance`, `Source`) violate explicit state.
   - **Rejected for V0** in favor of clean spherical orbit parameters (4.5 m /
     1.5 m / 1.2 m chest, 2.2 m aim / 0.5 m shoulder) that match expected
     game feel and are easy to verify; constants live at top of `camera.vi` for
     later tuning/parity work.
3. **Collision via `hit.point - normal * 0.15`** (task's primary suggestion).
   - Simple if normals are guaranteed outward; current collision stub's
     slab normal points along the ray on entry, so subtracting 0.15 m along
     that normal would push the eye *into* the wall. Using segment-direction
     backoff (`hit.distance - 0.15` from anchor) is invariant to normal sign
     and guarantees no penetration for any convex/box hit; matches "or nearest
     safe". Revisit normal-offset placement when the collision agent finalizes
     triangle normals (can add lateral push-out using `hit.normal` then).
   - **Selected** segment backoff; collision flag/distance still exposed.
4. **Couple directly to `#librw::scene::camera_look_at_focal` / `render::Camera`**
   inside `revc/core/camera.vi`.
   - Would remove conversion boilerplate in slice integration, but violates
     the pure-revc library rule / `#librw` independence and makes camera state
     untestable without renderer types.
   - **Rejected**; pure state + getters, experiment conversion function.
5. **Pad-only polling inside camera (`pad_get_right_stick_*` raw I32)** vs
   normalized `ControllerState` getters.
   - Normalized getters avoid re-deriving `/32767` and keep deadzone in one
     place; camera still receives `&Pad` explicitly so disabled-control gating
     is respected. **Selected.**
6. **Auto-recenter look offset** (decay `look_yaw` to 0 after release).
   - Gives GTA-like return-behind-player while moving, but complicates
     deterministic orbit tests and can fight aim. **Deferred**; currently
     manual offset persists until reset/mode switch (documented limitation).

## Verification

Isolated verification (used while parallel workstream files were temporarily
mid-edit and `revc.vi` did not compile as a whole): copied current
`camera.vi`, `math.vi`, `pad.vi`, `collision.vi` into a temp `#revc` library
with a minimal `revc.vi` exporting those modules and ran:

```sh
./target/release/hivm vine-city/experiments/revc-slice/tests_camera.vi \
  --lib /tmp/opencode/revc_testlib/revc --lib vine-city/librw \
  --lib hivm/hivm --headless
```

Result: all 33 checks `ok=true` and final `ALL_REVC_CAMERA_TESTS ok=true`:
- `new_defaults`, `on_foot_behind_heading0`,
  `on_foot_behind_heading_halfpi`, `look_dir_axes`
- `look_deadzone`, `right_stick_changes_yaw`, `pitch_clamp_down/up`
- `yaw_damped_converges`, `position_damped_converges`,
  `disabled_controls_no_look`, `on_foot_wrapper_mode`
- `aim_closer_and_shoulder`, `aim_zoom_focal`,
  `aim_heading_and_far_target`, `aim_right_stick_heading`,
  `aim_preserved_by_on_foot_input`
- `vehicle_behind_heading0`, `vehicle_follow_move_heading`,
  `vehicle_right_stick_orbit`, `vehicle_reverse_camera_front`,
  `vehicle_forward_returns_behind`, `vehicle_wrapper_mode`
- `empty_world_no_hit`, `wall_behind_pulls_camera_in`,
  `wall_margin_no_penetration`
- `set_mode_vehicle`, `set_mode_aim`, `set_mode_same_is_noop`,
  `reset_defaults`, `reset_on_foot_frame`, `target_mode_switch_and_keep`,
  `fixed_mode`, `deterministic_repeated_updates`, `zero_negative_dt_safe`

Exact requested command (run against worktree `vine-city/revc`) was attempted;
at the time of writing it fails before reaching tests due to unrelated
in-progress syntax errors in other agents' files (`revc/weapons/weapon.vi`,
`revc/vehicles/vehicle.vi`, `revc/renderer/hud.vi` in the shared worktree). Re-run once those
land; no camera test edits are expected.

Test fixture specifics (`tests_camera.vi`):
- Synthetic wall behind player: box `x[-5,5] y[-5,-2] z[0,6]` plus ground
  `z[-1,0]`. Desired eye `(0,-4.5,2.7)`, ray hits face `y=-2` at segment
  distance ~2.108; eye pulled to `y≈-1.857` (> -2 face, margin ~0.15),
  `collision_hit=true`; empty world gives `collision_hit=false`.
- Aim expected eye `(0.5, -2.2, 1.85)` (anchor 1.35 + 0.5), focal ramps
  1.7→2.4, aim-target distance 20 m, aim heading == view heading.
- Vehicle expected eye `(10, 20-7.5, 1.0+3.5)` heading 0; reverse speed -5
  rotates yaw to pi and eye to `+y` (in front looking back), forward speed
  returns behind.

## Limitations / next experiments

- No weapon zoom/FOV interpolation, sniper/rocket/first-person modes,
  look-behind button, mouse acceleration, cinematic/fixed coordinate cameras,
  cutscene or top-down modes.
- No auto-recenter of `look_yaw` on movement; no yaw limit (full 360° orbit).
- Collision checks only the single anchor→eye ray; no near-plane frustum
  sphere sweep (`CCamera::AvoidTheGeometry` second stage), no camera-vs-ped/
  vehicle ignore filtering; the collision contract currently has no
  `pIgnoreEntity` list. If the final collision API adds entity/placement
  filtering, pass a filtered world or add an ignore handle parameter.
- Vehicle mode uses a single signed forward speed; no roll/tilt, speed-based
  FOV widening, boat/heli/bike parameters, or trailer/train views.
- Aim zoom ramps via `focal` exponential damping; if exact per-frame FOV
  interpolation parity is needed later, expose target FOV and camera speed.
- Camera state is heap `struct*` consistent with other revc modules; if the
  integration moves to linear state, fields can be copied into a record
  without changing the update formulas.
- Next: wire experiment render loop conversion `Vec3 -> render::V3` +
  `scene::camera_look_at_focal`, validate screenshot on-foot/aim/vehicle
  views with real Littleha collision geometry, and revisit normal-based
  lateral push-out after collision agent finalizes normals.
