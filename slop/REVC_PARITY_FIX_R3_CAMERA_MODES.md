# REVC_PARITY_FIX_R3_CAMERA_MODES — remaining H-9 camera modes and hooks

Branch/worktree: `exp/revc-fix-r3-camera-modes`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-r3-camera-modes`)
based on `exp/revc-parity` @ `b7cc86c5`.

Reference (read-only): `vine-city/references/reVC/src/core/Cam.cpp`,
`Camera.cpp`, `Camera.h`; config baseline `IMPROVED_CAMERA`, `FREE_CAM`,
`GTA_PC_CONTROLS`, `PC_PLAYER_CONTROLS`, `GTA_SCENE_EDIT`.

Owned files changed:

- `vine-city/revc/core/cam.vi`
- `vine-city/revc/core/camera.vi`
- `vine-city/experiments/revc-slice/tests_parity_core_game_frontend.vi`
- this note (copied to main `slop/`)

No runtime (`play.vi`, `freeroam.vi`, `runtime_bridge.vi`) or other module was
modified. Existing public APIs (`cam_process_*`, `camera_rig_*`,
`free_camera_*`, `CamInput` existing fields/defaults) are preserved; all new
context/output fields live in additive `CamResidualContext` (`inp.res`).

Cross-links: `slop/REVC_PARITY_FIX_R2_CAMERA.md`,
`slop/REVC_PARITY_FIX_CAMERA_FRONTEND.md`,
`slop/REVC_PARITY_AUDIT_ROUND2.md` / `_RESOLUTION.md`.

## Mode-by-mode status (reference dispatch completeness)

Reference `CCam::Process` switch covers numeric modes 0..46. Dispatch now
matches every active reference case; commented-out cases fall through to the
reference `default:` vectors (`Source=(0,0,0)`, `Front=(0,1,0)`,
`Up=(0,0,1)`), while the four explicit no-op break cases keep vectors.

| Mode(s) | Implementation | Status / notes |
|---|---|---|
| `MODE_BEHINDBOAT` (22) | `cam_process_behind_boat` | **Faithful (explicit hooks)**. Water level input + buffered WellBufferMe + `FixerForGoingBelowGround=0.4`; boat bbox dimensions (`dim_x/y/z`); zoom alpha tables / RC-free boat index; small-boat ZOOM_1 `-0.2` + size clamp 10; cull-zone 1st-person water asin branch; beta speed mults from move speed; orbit source; AvoidTheGeometry; DPad/left-stick roll with FIX_BUGS fwd-speed 180/210 and angle diff; Up/Front orthonormalization; non-vehicle clears `ResetStatics`; look-direction beta restore. Write-only reference statics (`TargetWhenChecksWereOn`, `CenterObscuredWhenChecksWereOn`, `WaterZAddition`) omitted (no observable reads). `FREE_CAM` dispatch routes to `Process_FollowCar_SA`. |
| `MODE_SYPHON_CRIM_IN_FRONT` (28) | `cam_process_syphon_crim_in_front` | **Faithful**. `TargetDist = pedZoomSmooth*0.5+4`, zOffset = `TargetDist-2.65` clamp 0, `(1,1,z)` fallback, aiming angle wrap, reset sign flip of `player_in_front_syphon_angle_offset` (>0 only), MODE_SYPHON weapon gate, source xy orbit, syphon target z offset, AvoidTheGeometry, Front/GetVectorsReady. fDist=0 guard uses 0 vector rather than reference NaN (test-edge safeguard). |
| `MODE_SPECIAL_FIXED_FOR_SYPHON` (35) | `cam_process_special_fixed_for_syphon` | **Faithful**. Fixed source, fudge target + syphon z offset, AvoidTheGeometry with prior FOV, post-avoid `Front.z += zOffset`, GetVectorsReady, `Up += fixedModeUpOffset`, Left/Front re-orthonormalization, FOV default at end (reference order). |
| `MODE_PED_DEAD_BABY` (29) | `cam_process_peds_dead_baby` (+ `_world`) | **Faithful with explicit target/time hooks**. Ped PED_MID (`has_ped_mid`/`ped_mid_pos`) or vehicle pos+`col_box_max_z`; reset source target+2 / water clamp `Water+1.5`; `rig.time_last_change`; right vector from target forward × up normalized z0; rise `0.04*dt` gated by sphere test result; waft amplitude 2 / rate 600 / time caps 1000/2000; tilt `-0.35`; Up recompute; AvoidTheGeometry then clears `move_cam_to_avoid_geom` like reference. World wrapper uses sphere queries at `CamPos+(0,0,0.2)`/`CamPos+0.2*WaftFront` radius 0.3 and world avoid push-out. |
| `MODE_ARRESTCAM_ONE` (32) | `cam_process_arrest_cam_one`, helpers | **Faithful with explicit selection context**. `GetLookAlongGroundPos` (+ `_world` vertical ground query), `GetLookFromLampPostPos` (candidate array: static/upz>0.9/isLampPost/LOS clear, nearest `abs(17-dist)`), `GetLookOverShoulderPos` (3m right, 5m behind, z clamps `-0.7071`, min 8m from player). Reset mode lists for ped/vehicle + cop roll thresholds 0.5/0.65, cop vs `arrest_player` near-ped scan, cop consumption, ALONGGROUND random variant mapping (`<1..<4 else`), all-fail keeps `ResetStatics=true` retry; non-reset z clamp, right/left ground rotation with `0.1*dt` + ground snap `+0.7` or `+0.05*dt`, lamp translation `0.1*dt`, sphere-block skip, AvoidTheGeometry found/else branches. Persistent mode/cop state on `CamTrack` (`arrest_cam_mode/cop_valid/cop_pos`). |
| `MODE_ARRESTCAM_TWO` (33) | `cam_process_arrest_cam_two` | **Faithful with explicit LOS/context**. Reset-only one-shot; `arrest_is_active_cam` selects other/active source; two dirs ±80°; 11.5m orbit; target +0.4*ToCamera; per-side explicit LOS; success z+5.5, target -0.8*ToCamera xy +2.2z, fudge/front/vectors, reset false; both-fail leaves reset false (reference clears before loop). |
| `MODE_LIGHTHOUSE` (38) | `cam_process_light_house` | **Faithful**. Fixed `(474.3,-1717.6)`; timer state on `CamTrack.lighthouse_timer`; top/outside/inside transitions ±24s/dt; mode 0/1/2 source/front exact ordering (mode2 z=57.5 then 5m offset; mode1 2m offset; mode0 +4/back 4/min z55); Up fixed offset; FOV default / train FOV. |
| `MODE_SNIPER_RUNABOUT` 39, `ROCKETLAUNCHER_RUNABOUT` 40, `1STPERSON_RUNABOUT` 41, `M16_1STPERSON_RUNABOUT` 42, `FIGHT_CAM_RUNABOUT` 43 | `cam_process_first_person_ped_on_pc` | **Faithful with explicit skeleton/attach hooks**. FOV default except sniper runabout; run-close-wall clear; `has_rw_object` nil early return; head delta fallback (`1.23*fwd + pos.z+0.59`) vs head-bob buffered matrix (`gait_sway_buffer`, ped matrix from axes+pos); mouse/pad look selection and quadratic rates; beta wrap `[-PI,PI)` (runabout unlike 1stPerson); alpha clamps; attached beta from `GetForward().Heading()` + attach type offsets, **including reference's `else if(BetaOffset < PI) += TWO_PI` quirk**, clamp ±attachRotStep; look target 0.4 forward; alpha anim output; ped rotation writeback via `CVector::Heading`; sniper-runabout continuous FOV zoom from explicit zoom inputs, motion blur 180/255/180/120, FOV clamp [15,70]; near clip 0.05 end. |
| `MODE_EDITOR` (44) | `cam_process_editor` | **Faithful with explicit scene-edit context**. Reset source `(796,-937,40)`; near DEFAULT_NEAR/FOV default; stick alpha/beta increments; follow-actor / recording (7m forward) / fixed heading+source targets; current position/heading outputs; alpha clamp ±89.5°; speed from square/left-mouse vs cross/right-mouse ±0.1 clamp ±70; forward move; z floor -450; teleport output captured before sector clamp; sector clamp 5..75 on both axes; vectors-ready; shadow store flag; controls disable left false. HUD strings renderer hook omitted. |
| `MODE_FOLLOWPED` FREE_CAM | `cam_process_follow_ped_rotation` (+ `_world`) | **Faithful (explicit-hit + world wrappers)**. `r.free_cam` dispatch after mouse-cam check (matches reference `#ifdef PC_PLAYER_CONTROLS` then `#ifdef FREE_CAM`); target z syphon offset, DoAverageOnVector, +0.75 base; shooting gate (`aiming_shooting && !weapon_disables_shooting`, caller maps weapon types); reset beta/alpha/dist clamp; pad look rates 1/20 & 0.6/20 (reference mouse block is commented out, same); beta/alpha wraps & clamps; walking-toward-camera target alpha clamp 27°/-3° on move speed; WellBufferMe alpha; force-behind/shooting recenter WellBufferMe + 0.06 stop threshold; transition beta twice (reference duplicate); front/source/target base-offset restore; shared FollowPed clip + sphere loop; vectors-ready. |
| `MODE_CAM_ON_A_STRING` / `MODE_BEHINDBOAT` FREE_CAM | `cam_process_follow_car_sa` | **Implemented subset/faithful table core**. Full `CARCAM_SET` table for 8 vehicle classes (car/bike/heli/plane/boat/rc-car/rc-heli-plane/firetruck) with LCS zoom alpha arrays; class selection by explicit model IDs (MI_FIRETRUCK/RCBANDIT/RCBARON/RCGOBLIN/RCRAIDER + flags); radius-to-stay-outside / heli 0.6 up shift / RC extra distances; min distance type 0.65 zoom1; CA max/min; FOV speed rise + 0.98^dt decay + [70,100] clamp; look-behind/cam-directly-in-front/behind flags; reset history + garage state; right-heading/velocity heading orbit beta with perpendicular speed, clamps, car position distance clamp, `justCameOutOfGarage` heading; alpha max allowed geometry (bbox min.y/max.x/turn speed, wings-on-ground explicit); zoom alpha + max blend; steering/car-gun mouse/stick inputs + Voodoo correctAlpha; beta/alpha speed smoothing, limits, last-angle deadband; source/front/history; async LOS + sphere clip via shared helper (explicit context); RC z clamp, water level clamp, rhino/firetruck car gun LR/UD update outputs. Traffic-light predicate and audio turret SFX are external hooks (documented); `cheat5` skips freecam on CamOnAString like reference. |
| `MODE_AIMING` (5), `MODE_NONE`, `MODE_BILL`, `CHEESYZOOM`, `REACTION`, `FOLLOW_PED_WITH_BIND`, `CHRIS`, train/blood/woowoo/pillows/look-at-cars, `MODE_TOPDOWN`, `GTACLASSIC`, `CIRCLE`, `TOP_DOWN_PED` | dispatch/default | **Faithful dispatch**: commented-out cases hit default vectors; explicit `break` no-op cases leave vectors; `MODE_CAMERA` -> Sniper; `MODE_HELICANNON_1STPERSON` -> M16. |

## Geometry / input / model hooks added

- **Multi near-ped scan**: `CamNearPed { pos, move_speed, is_dead, is_arrest_player }`
  array (`inp.res.near_peds`) replaces the single near-ped sample in
  `ProcessSpecialHeightRoutines` (dead skipped, highest eligible with exact
  dist-sq 2.1 / speed-diff 75 vs 7.5 ratios) and `ClipIfPedInFrontOfPlayer`;
  legacy single `near_ped_*` remains fallback when array empty.
- **`ClipIfPedInFrontOfPlayer`**: implemented standalone and called from
  `cam_track_process` for SNIPER/ROCKET/M16/1STPERSON/HELICANNON/CAMERA or
  explicit `weapon_first_person_on` (first non-dead near ped, forward ±90°,
  dist<1.25 → near clip `DEFAULT_NEAR-(1.25-dist)` floored 0.05).
- **Camera-vs-ped sphere iterations**: shared explicit clip helper refactored
  to local source/near state (avoids Vine interaction-net alias-cycle issue
  inside loops); world variant runs up to 6 dynamic `collision_world_sphere`
  queries with near-clip shrinking and 0.1 forward nudge; both
  `Process_FollowPedWithMouse` and `Process_FollowPed_Rotation` have
  `_world` wrappers (model-info ped classification).
- **World collision/height query helpers + wrappers**: `cam_world_line_query`,
  `cam_world_sphere_query`, `cam_world_vertical_query`,
  `cam_world_ground_z_query`; `_world` wrappers for FollowPedWithMouse,
  FollowPed_Rotation, PlayerFallenWater, PedsDeadBaby; arrest along-ground
  world query; existing `camera_rig_avoid_the_geometry_with_world` retained
  (also fixed fallback-front field aliasing by copying `view_matrix.forward`).
- **Controls mapping**: `cam_map_wheel_cam_pad` (left/right shoulder2 cancel),
  `cam_map_sniper_controls` (CURMODE = controllerAffected ? pad.mode : 0:
  square/cross vs square/triangle zoom, triangle/circle/square force-behind,
  look-behind ped/car, look left/right, mouse x/y, wheel bound/active, steering
  /car-gun raw axes), `cam_map_editor_controls` (pad1 sticks + explicit keys).
- **Model lookup**: `CamVehicleModelLookup` + `cam_vehicle_model_lookup`
  (`CModelInfo::GetModelInfo` vehicle type flags / front seat position /
  col handle) + `cam_input_apply_vehicle_model`; model ID predicates
  (`cam_model_is_rc_heli/plane/car/sparrow_hunter/predator`) and effective
  lookups used in BehindBoat/CamOnAString/WorkOutCamHeight/WheelCam/RotCam/
  FollowCar_SA. Reference `Process_Syphon` and `Process_ModelView` contain no
  `CModelInfo` lookup; none was fabricated there. 1st-person front-seat comes
  from explicit `seat_pos` which `cam_input_apply_vehicle_model` can fill.
- **LookBehind/LookLeft/LookRight** geometry completed: AvoidTheGeometry
  clips in vehicle/ped branches; 1st-person boat z-0.5, bike driver-head
  forward distance, heli up/front; LookLeft/Right boat handling height-offset
  input, TopRight (`col_box_max_x`) vs TopLeft (`col_box_min_x`) height clamp,
  exact left `-cross(Front,Up)` vs right `cross(Front,Up)`, boat driver neck
  offsets 0.7/0.3 right + 0.2 up, bike 1.45m source shift.
- **Backward compatibility**: new fields grouped in `CamResidualContext`
  (`inp.res`) initialized by `cam_residual_context_new()` from
  `cam_input_new()`; existing `CamInput` field names/order unchanged; new
  `CamTrack`/`CameraRig` fields additive; `cam_track_init`/`camera_rig_init`
  reset `previous_mode`, `first_person_run_close_to_wall` while leaving
  function-static mode state (boat water buffer, lighthouse timer, arrest
  state, runabout initial head, follow-car statics, editor speed) at
  construction defaults as reference `Init` does not clear its statics.

## Alternatives considered / rejected / deferred

1. **Put new fields directly on `CamInput`** — attempted; Vine type search
   hit `search limit reached when finding impl of Fork/Drop[CamInput]` at
   ~210 fields. Grouped into explicit `CamResidualContext` (`inp.res`), keeping
   defaults/back-compat and passing toolchain limits.
2. **Return world query results via globals/callbacks** — rejected: purity
   boundary; explicit `*_world` wrappers accept `&CollisionDB/&CollisionWorld`
   and write through existing context structs.
3. **Make all mode processors take collision world args directly** — rejected:
   breaks existing signatures/tests/runtime_bridge; explicit `CamInput` hooks
   preserved and world adapters added alongside.
4. **Fabricate model lookup for Syphon/ModelView** — rejected: reference has
   no model lookup in those processors; documented instead.
5. **Fake reference's write-only BehindBoat statics / dead `WaterZAddition`** —
   rejected: no observable behavior; omitted and documented.
6. **Remove reference attach-beta `< PI` quirk in runabout** — rejected:
   reference literally emits `else if(BetaOffset < PI) BetaOffset += TWOPI`;
   ported verbatim and tested (+step clamp).
7. **Redirect all legacy `free_camera_*` users to `CameraRig`** — deferred
   (outside file ownership/allowed modules; play/freeroam/runtime_bridge
   unchanged).
8. **Real engine entity/model/world mutation hooks** — still external by
   design: ped skeleton/head/neck/mid, vehicle flags/model store, water level,
   collision results, arrests cops/lamps/LOS/ground, car-gun/teleport/shadow
   writes are explicit inputs/outputs; `FollowCar_SA` traffic-light predicate
   and audio turret side effects omitted; `LookBehind/LookLeft/LookRight` are
   invoked via existing `cam_track_apply_look_input` rather than inside
   `cam_track_process` (same explicit dispatch split as earlier rounds).
9. **Vine interaction-net alias cycles inside struct-mutating while loops** —
   encountered and avoided by staging `mut_source`/`mut_near` in local
   temporaries in clip loops and copying `view_matrix.forward` before passing
   to clip/push-out (vertical camera fallback previously triggered
   `net created a vicious circle`). No behavior change; documented for future
   loop code in this module.

## Verification

Build: `cargo build --release -p hivm` — succeeded (existing unrelated hivm
lib warnings only).

| Command | Result |
|---|---|
| `./target/release/hivm vine-city/experiments/revc-slice/tests_camera.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | `ALL_REVC_CAMERA_TESTS ok=true` (35 checks, unchanged) |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_core_game_frontend.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | **431/431 checks `ok=true`**, `ALL_REVC_PARITY_CORE_GAME_FRONTEND_TESTS ok=true` (+98 checks vs round-2 333; +138 vs round-1 293); new suites `camera_residual_modes_parity`, `camera_arrest_hooks_parity`, `camera_geometry_hooks_parity`, `camera_control_model_dispatch_parity` |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_modules.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | `ALL_REVC_PARITY_MODULE_TESTS ok=true` |
| Boundary audit `verify_freeroam.check_boundary` | 5/5 PASS: `structure.revc_aligned_tree`, `boundary.no_raw_io_or_kernel_in_revc`, `boundary.no_host_file_reads_in_revc`, `boundary.no_shared_mutable_or_threads`, `boundary.no_placeholder_modules` |

Not run: full freeroam/play golden hash/scenario suites (not required by
scope; existing runtime call sites and public signatures unchanged).
