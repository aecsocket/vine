# REVC_PARITY_FIX_R2_CAMERA — round-2 H-9 residual camera processors

Branch/worktree: `exp/revc-fix-r2-camera`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-r2-camera`)
based on `exp/revc-parity` @ `0db1578e`.

Reference: `vine-city/references/reVC/src/core/Cam.cpp`, `Camera.cpp`,
`Camera.h` (read-only). All changes are pure Vine library code in owned files:

- `vine-city/revc/core/cam.vi`
- `vine-city/revc/core/camera.vi`
- `vine-city/experiments/revc-slice/tests_parity_core_game_frontend.vi`
- this note (copied to main `slop/`)

No experiment runtime (`play.vi`, `freeroam.vi`, `runtime_bridge.vi`) or other
module was modified. Existing public APIs/defaults are preserved; new
explicit context fields/functions are additive.

## Compile-time reference configuration

`references/reVC/src/core/config.h` defines `IMPROVED_CAMERA`, `GTA_PC_CONTROLS`,
`FIX_BUGS`, `FREE_CAM`. The ported processors follow those active reference
branches:

- `MODE_DEBUG` ports the `IMPROVED_CAMERA` `Process_Debug` branch
  (`Cam.cpp:3905-4004`), including pad1 look, left-mouse look, W/S/A/D + arrow
  speed/pan keys, teleport trigger, sector clamp, controls disable and shadow
  trigger.
- `MODE_MODELVIEW` includes the `IMPROVED_CAMERA` left-mouse distance/angle
  branch (`Cam.cpp:4178-4182`).
- `M16` and other LOS/clip branches follow `FIX_BUGS` where applicable.
- `MODE_AIMING` has `// case MODE_AIMING:` commented out in dispatch
  (`Cam.cpp:193`), so reference falls through to `default:` vectors
  (`Source=(0,0,0)`, `Front=(0,1,0)`, `Up=(0,0,1)`). It is documented as such
  and tested through `cam_track_process`, not faked as a dedicated processor.

## Mode-by-mode coverage

### MODE_AIMING — faithful default (no dedicated processor in reference)

- Reference `CCam::Process` switch comments out `MODE_AIMING`; no
  `Process_Aiming` exists. It hits `default:` each frame.
- Removed `MODE_AIMING` from the old deferred placeholder list so dispatch now
  executes the exact default vectors like the other commented-out modes.
- Test: `camera.aiming_default_vectors`.

### MODE_ROCKETLAUNCHER — `Process_Rocket` (Cam.cpp:2209-2325), implemented

- Ped-only early return before `FOV=DefaultFOV` (reference order).
- ResetStatics: `Beta = ped_rotation_cur + HALFPI`, `Alpha=0`,
  `initial_player_orientation`, failed-test latch clear, collision-check force.
- Head-frame source (`ped_head_pos` + z 0.1; fallback target z+0.75 matching
  sibling 1st-person modes), back offset 0.19 / ducking 0.8 along initial
  orientation.
- Mouse-vs-pad selection (mouse wins when nonzero), exact mouse accel and
  squared pad look accumulation, beta/alpha wraps & clamps.
- 3-unit look target, front normalize, 0.4 forward probe, explicit three LOS
  fail flags (main / left+35° / right-35° probes as supplied results), 0.4 near
  clip latch, 0.4 back-off, `GetVectorsReadyForRW`, ped rotation writeback.
- Persistent `rocket_failed_test` added to `CamTrack`.
- Tests: `camera.rocket_reset_pose`, `camera.rocket_duck_los_latch`,
  `camera.rocket_los_clear_latch`, dispatch through
  `camera.dedicated_mode_dispatch`.

### MODE_WHEELCAM — `Process_WheelCam` (Cam.cpp:3650-3731), implemented

- Ped branch: matrix (-0.3,-0.5,0.1) + position, front (1,0,0).
- Vehicle branch: `WheelPos = colModel.boundingBox.min`, `x -= 0.33`,
  `y=-2.3`, `z=0.3`, matrix transform; explicit `col_box_min_x` input.
- Heli/plane: `WheelPos.x=-1.55`; right/up from target frame, matrix transform.
- Boat driver: driver head + move_speed*dt + right/forward offsets
  (-0.5,-0.8,0.3), Predator alt (0.2,-0.2,-0.3); no driver adds z 0.6.
- Bike: x-0.33 patch, matrix source; preserves reference quirk using camera
  member `Up` (`t.up`, previous frame), not vehicle up. Fixed during review and
  covered by `camera.wheel_cam_bike_uses_cam_up`.
- Final car/ped else recomputes `Right = normalize(cross(Front,newUp))`,
  `NewUp = normalize(cross(Right,Front))`.
- Roll from `now_ms & 0x1FFFF / 0x1FFFF * TWOPI`; `Up` blend; explicit LOS
  blocked result returned as `!blocked`.
- First-person bike wheelie branch added in `Process_1stPerson` via new
  `cam_process_first_person_ex(..., now_ms)` while preserving old
  `cam_process_first_person(..., dt)` signature (delegates with now_ms=0):
  shoulder2 cancel, WheelCam call, timer 50 / timer decrement+bWheelieCam set,
  early return before ResetStatics clear, blocked resets timer/flag.
- Tests: `camera.wheel_cam_car_pose`, `camera.wheel_cam_blocked`,
  `camera.wheel_cam_ped_pose`, `camera.wheel_cam_boat_driver`,
  `camera.wheel_cam_bike_uses_cam_up`, `camera.first_person_bike_wheelie`,
  `camera.first_person_bike_wheelie_cancel`, dispatch check.

### MODE_FIGHT_CAM — `Process_Fight_Cam` (Cam.cpp:3377-3445), implemented

- Ped-only return, FOV default, `min_dist_away_from_cam_when_interpolating=3`.
- Reset Beta from `Source - CameraTarget`, 125° left/right side selection into
  `target_beta` with same tie behavior, jump-cut orientation buffer reset,
  collision-check force, BetaSpeed=0.
- `fight_weapon_just_down` re-selects side; `WellBufferMe` beta 0.015/0.007
  angular; source orbit radius 3 + z 1; buffered target orientation
  0.07/0.004; target offset 0.1 along buffered orientation; camera height
  buffer up 0.15/0.04 vs down 0.08/0.0175 using max(ped-between, near-car);
  fudge target; AvoidTheGeometry; front normalize; vectors-ready; reset false.
- Tests: `camera.fight_cam_reset_pose`,
  `camera.fight_cam_weapon_side_reselect`, dispatch check.

### MODE_SYPHON — `Process_Syphon` (Cam.cpp:3047-3175), implemented

- FOV default before ped check (reference order); syphon target z offset from
  track (`syphon_mode_target_z_offset`); aiming target from
  `rig.aiming_target_coors`.
- Exact `INIT_SYPHON_*` constants: ground dist 2.419, alpha offset -3°,
  beta offset always negated (+30° because `NegateBetaOffset` is initialized
  true and never changed), HeightDown -0.5. Static `CameraObscured` is unused
  in reference; unreachable `if(ResetStatics) Alpha=-TargetAlpha` bug is not
  faked (ResetStatics was already cleared).
- Beta/alpha wrapping, moving-surface (`ped_ground_is_moving`) halved
  WellBuffer rates, source z formula/clamp, too-close 6.5 gate.
- Explicit collision hooks `syphon_los_hit/point`, `syphon_sphere_hit/point`
  port the "collision beyond player" test, center/radius geometry, projected
  line distance, 0.9*asin offset collapse, beta/ground-distance/source.z
  update. Full AvoidTheGeometry against `target_pos + (0,0,0.75)` with original
  source z restored; vectors-ready.
- Tests: `camera.syphon_reset_pose`, `camera.syphon_moving_surface_rate`,
  `camera.syphon_clear_sphere_collapse`, dispatch check.

### MODE_PLAYER_FALLEN_WATER — `Process_Player_Fallen_Water` (Cam.cpp:3853-3867), implemented

- FOV default, source from `track.last_above_water_cam_position + 4z`, fudge
  target, pre-clip front, explicit `fallen_water_has_hit/point` LOS clip,
  vectors-ready using the pre-clip front, then final front recomputed from
  clipped source (reference order/quirk).
- Cache update (`CCam::IsTargetInWater`/water level) remains a caller hook; the
  track field is public and supplied explicitly.
- Tests: `camera.player_fallen_water_open`,
  `camera.player_fallen_water_los_clip`, dispatch check.

### MODE_MODELVIEW — `Process_ModelView` (Cam.cpp:4169-4196, IMPROVED_CAMERA), implemented

- Raw `Atan2(Front.x, Front.y)` angle (not `GetATanOfXY`), FOV default,
  left-stick x/1280, y/1000 or distance-scaled y, left-mouse mouse/2 deg
  distance and angle, min distance 1.5, fixed 0.3 rad down pitch front,
  source = target - distance*front, vectors-ready.
- New `CamInput.left_stick_y` (only x existed) plus `left_mouse_down`.
- Tests: `camera.model_view_orbit`, `camera.model_view_far_mouse`,
  `camera.model_view_min_distance`, dispatch check.

### MODE_DEBUG — `Process_Debug` improved branch (Cam.cpp:3905-4004), implemented

- Near clip DEFAULT_NEAR, FOV DEFAULT_FOV; pad1 stick y/x look plus left-mouse
  mouse/2 look; target computed *before* alpha clamp (reference order); alpha
  ±89.5 clamp.
- Persistent `debug_speed` / `debug_pan_speed_x/y` on CamTrack; speed/pan
  increment/clamp/reset exactly; forward move, camera right/up pan (reference
  uses unnormalized cross results), z -450 floor.
- Sector clamp with reference `GetSectorX/Y` = (x+2400)/50, (y+2000)/50 and
  `NUMSECTORS_X-5 = 75` on BOTH axes (reference Y quirk), lower bound 5.
- Explicit outputs for side effects: `output_debug_teleport/pos` (captured
  before sector clamp), `output_debug_disable_controls`, and
  `output_debug_store_shadow` (left-shock && big-white-light).
- HUD debug string printing is a renderer/caller hook; no host IO in library.
- Tests: `camera.debug_baseline`, `camera.debug_speed_one_frame`,
  `camera.debug_speed_persists`, `camera.debug_pan_and_reset_speed`,
  `camera.debug_look_axes`, `camera.debug_clamps_and_outputs`, dispatch check.

### MODE_FLYBY — `Process_FlyBy` + spline helpers (Cam.cpp:3490-3644), implemented

- Ported `FindSplinePathPositionFloat` and `FindSplinePathPositionVector`
  (including `MS(t)`, marker advance/end wrap, 10-float vector / 4-float scalar
  layouts, cubic coefficients, clamp, cutscene offset added to both vector
  outputs).
- `Process_FlyBy`: cutscene-finished early return; FIX_BUGS missing-path guard
  mapped to empty explicit arrays; Up=(0,0,1); `starting_spline` start/reset
  with source path finish time, pseudo/first FOV, initial markers 5/5/11/11;
  elapsed ms from `time_step_sec*1000`; progress = uiTime/finishTime; markers
  through outer mid-frame loops; active and end branches; `position_along_spline`;
  end markers reset to 0; target fudge = front point; normalized front and
  up/left re-orthonormalization; `FOV = PseudoFOV`.
- Persistent FlyBy state on CamTrack (`flyby_pseudo_fov`, `flyby_first_fov`,
  4 marker fields), rig `position_along_spline`/`cutscene_offset`/
  `starting_spline`/`cutscene_finished`; path arrays supplied explicitly on
  `CamInput` (4 `Array[F32]` fields).
- Tests: `camera.flyby_first_frame`, `camera.flyby_progress`,
  `camera.flyby_end`, `camera.flyby_cutscene_finished_early_return`,
  `camera.flyby_missing_path_noop`, dispatch check.

### Extra concrete mismatch fixed: M16 / HELICANNON dispatch + processor

- Previously `MODE_M16_1STPERSON` and `MODE_HELICANNON_1STPERSON` were routed
  to `cam_process_sniper`, but reference uses `Process_M16_1stPerson`
  (`Cam.cpp:2328-2505`). Implemented `cam_process_m16_first_person`:
  - Non-attached ped branch: head/duck offsets, [0,2PI) beta wrap, look
    accumulation (HELICANNON /128 linear-abs rates vs M16 squared rates),
    alpha clamp, 3-unit target, 0.4 probe, LOS failure latch, rotation
    writeback.
  - Attached-player branch: explicit `m16_attached`, attach rot step/type,
    parent matrix axes, head/up/forward source, beta clamp / ±PI wrap,
    `SetRotateX(Alpha)` then `RotateZ(Beta + type offset)` * parent matrix,
    Front/Up from matrix, near clip 0.4, rotation writeback and explicit
    `output_heli_orientation_delta` ±dt*0.01 when heli orientation update
    condition holds.
  - Persistent `m16_failed_test` on CamTrack.
- Tests: `camera.m16_reset_pose`, `camera.m16_helicannon_look_scale`,
  `camera.m16_attached_clamp_matrix`, dispatch check.

## AvoidTheGeometry sphere/penetration push-out (`camera_rig_avoid_the_geometry_with_hit`)

Refactored `CCamera::AvoidTheGeometry` (`Camera.cpp:1946-2045`) into two
shared pure passes:

1. **`cam_avoid_geometry_clip_lines`**: computes Beta/Alpha/Front from
   target-source (fallback forward when XY zero), initial source, primary LOS
   clip point, optional secondary back-ray near-clip replacement
   (`NewSource=back_hit` / `ClipPoint1`), and player-radius near-clip shrink
   `Max(fDist-0.5, 0.15)` (gated by explicit `player_exists`).
2. **`cam_avoid_geometry_clear_pushout`**: near-plane clear sphere test over
   provided hit point/normal; front_dist near-clip adjustment
   (DEFAULT_NEAR/0.15 branch); `ColDepth = ViewPlaneWidth - |CenterToCol|`
   (ViewPlaneWidth = tan(FOV/2)*aspect*1.15); normal normalize + sign fix so
   it always pushes away; `DistToMove = dot(-ColDepth*CenterToCol, Normal)`;
   clear-geometry vector; ped avoid-prob timer (+dt/-dt, `0.9^dt` decay) and
   direction from `cross(target_pos-NewSource, Normal).z`; WellBufferMe
   0.2/0.05; final vector *= clear_geom_amount; `move_cam_to_avoid_geom=true`.

New additive APIs (preserve old signatures):

- `CamAvoidContext` / `cam_avoid_context_new()` /
  `camera_rig_avoid_the_geometry_with_context(&r, source, target, &ctx)`:
  all LOS/back/clear-sphere hit data explicit, including `player_exists`,
  FOV, time step, fallback front, target is-ped/forward/position.
- `camera_rig_avoid_the_geometry_with_world(&r, source, target, &db, &w,
  fov, dt, target_is_ped, target_forward, target_pos)`: uses ported
  `collision_world_line` for primary + back LOS clips and
  `collision_world_sphere` (capsule query, height 0 = reference sphere at
  `NewSource + Front*Near`, radius ViewPlaneWidth) for the clear-sphere
  penetration point/normal, then the same clear push-out.
- `camera_rig_avoid_the_geometry_with_hit(&r, source, target, has_hit,
  hit_point)` compatibility wrapper delegates to context with `r.fov`,
  `r.view_matrix.forward`, `player_exists=true`; old call sites keep compiling
  and `runtime_bridge.vi` need not change.
- `cam_avoid_the_geometry` (`CamInput` explicit hit fields used by FollowPed /
  BehindCar / CamOnAString / Syphon / FightCam) now routes through the same two
  passes; behavior/tests for existing trimming unchanged.
- Tests: existing `camera.avoid_geometry_back_hit_nearclip`,
  `camera.avoid_geometry_clear_push`; new
  `camera.avoid_context_nearclip_clear_push`,
  `camera.avoid_context_player_missing_near_clip`,
  `camera.avoid_context_close_clear_nearclip_floor`,
  `camera.avoid_world_sphere_penetration_push`.

## Explicit inputs/outputs added (defaults preserve old callers)

`CamInput` new fields (all initialized to neutral defaults in `cam_input_new`):

- Syphon: `syphon_los_hit`, `syphon_los_point`, `syphon_sphere_hit`,
  `syphon_sphere_point`, `ped_ground_is_moving`.
- FightCam: `fight_weapon_just_down`.
- Fallen water: `fallen_water_has_hit`, `fallen_water_hit_point`.
- ModelView/Debug: `left_mouse_down`, `left_stick_y`, `debug_stick_x/y`,
  `debug_speed_up/down`, `debug_pan_right/left/up/down`,
  `debug_teleport_just_down`, `debug_left_shock_just_down`,
  `debug_big_white_light_switched_on`.
- WheelCam: `wheel_cam_blocked`, `col_box_min_x`, `is_predator`,
  `has_driver_head`, `driver_head_pos`, `bike_wheelie_cam`,
  `bike_wheelie_cancel`.
- M16 attached: `m16_attached`, `m16_attach_rot_step`, `m16_attach_type`,
  `attached_parent_right/forward/up`, `attached_heli_ori_positive`.
- FlyBy: `flyby_fov_path`, `flyby_up_path`, `flyby_source_path`,
  `flyby_front_path` (`Array[F32]`, default `Array::empty`).
- Outputs: `output_debug_teleport`, `output_debug_teleport_pos`,
  `output_debug_disable_controls`, `output_debug_store_shadow`,
  `output_bike_wheelie_cam`, `output_heli_orientation_delta`.

`CamTrack` new fields (initialized in `cam_track_new`):
`rocket_failed_test`, `m16_failed_test`, `debug_speed`,
`debug_pan_speed_x/y`, `flyby_pseudo_fov`, `flyby_first_fov`,
`flyby_marker_fov/up/source/front`.

## Alternatives considered / rejected / deferred

1. **Leave `MODE_AIMING` as a placeholder vector branch** — rejected: reference
   has no processor and falls to default; exact default vectors + comment/test
   is the faithful behavior.
2. **Make `MODE_AIMING` mirror `FollowPed` aim mode or invent geometry** —
   rejected: no reference implementation exists in this reVC; inventing would
   be fake parity.
3. **Add `CollisionWorld`/`CollisionDB` parameters to every mode processor** —
   rejected for purity/API stability and consistency with H-9 explicit
   `CamInput` hooks; instead processors consume explicit query results and
   `camera_rig_avoid_the_geometry_with_world` provides a world-query adapter
   for callers that already have a collision world.
4. **Keep old `_with_hit` and add only parallel `_ex` functions** — rejected:
   `_with_hit` itself was the audit finding; wrapper now delegates to full
   context logic while preserving signature.
5. **Put FlyBy path arrays as mutable globals on rig or module** — rejected:
   module globals violate purity; stored on `CamInput` explicitly and marker/
   time state on track (equivalent to reference static markers per camera).
6. **Reset/reinitialize FlyBy/debug statics in `cam_track_init`** — rejected:
   reference `CCam::Init` does not clear function-static Process_FlyBy/Debug
   state; `CamTrack` defaults are zero at construction and matching `Init`
   behavior is preserved.
7. **Port `MODE_DEBUG` non-IMPROVED branch** — rejected: reference PC config
   defines `IMPROVED_CAMERA`; documented which branch was ported. Side effects
   exposed as explicit outputs; debug HUD strings left to renderer.
8. **Mutate entity/vehicle/ped directly for teleport, shadow store, heli
   orientation, collision probes** — rejected in pure library; explicit outputs
   (`output_debug_teleport/pos`, `output_debug_store_shadow`,
   `output_heli_orientation_delta`) and probe input flags preserve behavior
   without globals.
9. **Use target vehicle `Up` in WheelCam bike branch** — rejected after exact
   reference re-read; reference uses camera member `Up` (previous track `up`),
   so ported that quirk and tested.
10. **Fake Syphon's unreachable `if(ResetStatics) Alpha=-TargetAlpha`** —
    rejected: `ResetStatics` is cleared earlier in reference so the branch can
    never execute; documented instead.
11. **Implement `MODE_M16_1STPERSON/HELICANNON` as Sniper alias (previous
    state)** — rejected: concrete dispatch mismatch; implemented reference
    processor with explicit attached hooks.
12. **Deferred/remaining outside this task's listed scope:** dedicated
    `Process_BehindBoat` (`MODE_BEHINDBOAT` still routed to CamOnAString as
    before), `Process_Syphon_Crim_In_Front`, `Process_SpecialFixedForSyphon`,
    `ProcessPedsDeadBaby`, `ProcessArrestCamOne/Two`, `Process_LightHouse`,
    `Process_1rstPersonPedOnPC` runabout modes, `Process_FollowPed_Rotation`
    (`FREE_CAM` debug/freecam toggle), and editor/other commented modes.
    Also water-level update of `last_above_water_cam_position` and live
    collision/world queries for Fight/Syphon/Follow etc remain caller hooks;
    no behavior was invented for them.

## Verification

Build: `cargo build --release -p hivm` — succeeded (existing unrelated hivm
lib warnings only).

| Command | Result |
|---|---|
| `./target/release/hivm vine-city/experiments/revc-slice/tests_camera.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | `ALL_REVC_CAMERA_TESTS ok=true` |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_core_game_frontend.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | `ALL_REVC_PARITY_CORE_GAME_FRONTEND_TESTS ok=true` (333/333 CGF checks; +40 checks vs base 293) |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_modules.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | `ALL_REVC_PARITY_MODULE_TESTS ok=true` |
| Boundary audit via `verify_freeroam.check_boundary` | 5/5 PASS: `structure.revc_aligned_tree`, `boundary.no_raw_io_or_kernel_in_revc`, `boundary.no_host_file_reads_in_revc`, `boundary.no_shared_mutable_or_threads`, `boundary.no_placeholder_modules` |

Not run in this task: full freeroam/play golden hash/scenario suites (not
required by scope; runtime_bridge call sites unchanged and `_with_hit`
signature preserved).
