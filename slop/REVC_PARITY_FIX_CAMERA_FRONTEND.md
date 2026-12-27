# REVC_PARITY_FIX_CAMERA_FRONTEND — H-8, H-9, M-1 camera/frontend parity fixes

Branch/worktree: `exp/revc-fix-camera-frontend`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-camera-frontend`)
based on `exp/revc-parity` @ `6e75a34e`.

Reference source is read-only under `vine-city/references/reVC/src`. All code
changes are pure Vine library code (no host IO/caps/threads); world ray/height/
skeleton query results are supplied explicitly through `CamInput` context
fields so the library boundary stays intact.

## H-8 — Camera mouse/input constants, mixing, vertical sign

Status: **fixed** in `vine-city/revc/core/cam.vi`; deterministic tests added in
`vine-city/experiments/revc-slice/tests_parity_core_game_frontend.vi`.

- **Return-rate constants:** added `CAM_FOLLOW_PED_RETURN_RATE = 0.97` and
  `CAM_MOUSE_RETURN_RATE = 0.92` with a single `cam_pow_f32(base, dt)` helper.
  - Mouse `Process_FollowPedWithMouse` distance easing now uses
    `Pow(0.92, dt)` (`Cam.cpp:1343,1515`).
  - Classic `Process_FollowPed` distance easing intentionally remains
    `Pow(0.97, dt)` (`Cam.cpp:1315`). The audit conflated the constant on
    `Cam.cpp:1343` with the classic easing at `Cam.cpp:1315` / `cam.vi:540`;
    changing classic to 0.92 would diverge from reference. A test locks both
    rates (`camera.mouse_return_rates`,
    `camera.mouse_distance_easing_092`,
    `camera.classic_distance_easing_097`).
- **Mouse/pad selection:** `cam_process_follow_ped_with_mouse` now implements
  the reference branch exactly: mouse look values are used iff
  `(mouse_x != 0 || mouse_y != 0) && !controls_disabled`, otherwise pad look
  values are used; pad input is ignored while mouse is active. Added explicit
  `controls_disabled` input (`ArePlayerControlsDisabled()`) alongside the
  existing `controls_disabled_playerinfo`.
- **Vertical sign:** pad `LookUpDown` is `+inp.look_up_down` (no negation) for
  both beta and alpha offsets, matching `Cam.cpp:1392-1400`.
- **Fade/control alpha recenter hook:** implemented the reference
  `fDefaultAlphaOrient = -0.22` recenter branch using rig fade state /
  `fade_value` and playerinfo-disabled gate (explicit fade hook; no host fade
  dependency).
- **Mouse history / ped rotation hooks:** reset frame sets explicit
  `CamInput.output_request_clear_mouse_history` (replaces direct pad call);
  `CanStrafeOrMouseControl` orientation writeback writes
  `output_ped_rotation` / `output_ped_rotation_cur` using the reference
  `CVector::Heading()` formula and fade/control gates (caller applies to ped).
- **Tests:** mouse-only vs both-active (identical, pad ignored), pad-only exact
  sensitivity/positive vertical sign, controls-disabled mouse→pad fallback,
  mouse `0.92^dt` easing, classic `0.97^dt` easing, return-rate values.

## H-9 — Camera mode processors

Status: **substantially filled with faithful geometry and explicit context** in
`core/cam.vi` / `core/camera.vi`; mode geometry/golden tests added. Full engine
entity/world mutation remains an integration hook (documented below).

### New explicit context fields (`CamInput`)
World ray/height/skeleton results are now explicit inputs rather than hidden
globals: primary/secondary/back/clear-geometry hits and sphere hits; near-ped
and three near-car ray results (vehicle flag/height/train flag); heli vertical
line hit; obscured-by-vehicle box height; firetruck gun fired/LR; ped
head/neck/rotation/ducking/strafe flags; vehicle move speed/ground movement;
sniper zoom/wheel bind input and LOS fail probes; dpad/left-stick roll inputs;
explicit outputs for pad clear-history request and ped rotation writeback.
Defaults preserve existing callers.

### `Process_FollowPed` (`cam.vi`)
- Implemented `DoAverageOnVector` 2-vector target-z averaging with reference
  reset/counter edge cases (added `previous_vector_0/1` track fields).
- Implemented ground-surface movement, transition-beta reset/use, zoom target
  selection incl. `PED_ENTER_CAR`/`PED_CARJACK` guard and close-in targets,
  `ForceCameraBehindPlayer`/shooting (incl. minigun offset), avoid-geometry
  timer rotation path with direction sign flip, `MoveState` stop/clear behavior,
  exact inline rotation `WellBuffer` speed/multiplier/limit logic, direct
  behind/in-front/standing-in-train branches, target-height buffering, fudge
  target, AvoidTheGeometry clipping, classic 0.97 distance easing and near-clip
  update.
- Implemented `ProcessSpecialHeightRoutines` explicitly: near-ped height offset
  using distance/speed-diff thresholds and zoom-mode offsets; three-ray
  near-vehicle height max + train flag + fight-cam additive; boat-surface
  override; called from `cam_track_process` after mode processing.
- Implemented full `AvoidTheGeometry` geometry from explicit context: primary
  hit, secondary back-ray replacement under near clip, player-radius near-clip
  shrink, clear-geometry sphere push (depth/normal/deadzone), ped avoid-prob
  timer decay `(0.9^dt)` + direction selection, clear vector buffering, and
  rendered-camera clear-vector application in `camera_rig_process_frame`.
- Tests: force-behind recenter convergence, close-in zoom targets,
  `DoAverageOnVector`, special-height near ped/car/boat, back-hit + near clip,
  clear-geometry push/timer/direction, plus existing orbit/zoom/avoid tests.

### `Process_BehindCar` (`cam.vi`)
- Reference itself hardcodes `CA_MAX_DISTANCE=9.95`, `CA_MIN_DISTANCE=8.5`,
  `Alpha=25°` and target z offsets; kept those and added the missing faithful
  parts: full `RotCamIfInFrontCar` (moving-forward gate from actual move speed,
  Sparrow/Hunter speed heading + reduced beta speed/accel, direct-behind/front
  correctly using `Beta=TargetOrientation` / `TargetOrientation+PI`, transition
  beta, fixing-beta WellBuffer, finish threshold), direction/look-flag default
  behind behavior, and `AvoidTheGeometry` collision hook.
- Tests: direct-behind/direct-in-front sign poses, fixing-beta forward motion,
  Sparrow speed heading, explicit collision hit, existing min/max/alpha pose.

### `Process_Cam_On_A_String` (`cam.vi`)
- Implemented `Cam_On_A_String_Unobscured`, RC heli/plane extra horizontal
  distance, `WorkOutCamHeight` exact appearance-index alpha-offset tables for
  zoom 1/2/3 (car/bike/heli/plane/boat, RC extra offsets), heli alpha from
  forward speed, explicit heli vertical-line hit correction, firetruck gun
  alpha + tracking source nudge, suspension-high target gate, bike/heli vs car
  alpha WellBuffer rates.
- Implemented `RotCamIfInFrontCar`, `FixCamWhenObscuredByVehicle` explicit
  vehicle-height fixer, `AvoidTheGeometry` with clear/unclear entity-to-target
  branch, heli tilt (`TargetTilt`/`UpTarget`/overshoot/up rewrite) and car
  roll/DPad/left-stick/angle-diff logic with `Up` recomputation.
- Tests: heli fwd-speed alpha/offset/source height/tilt/up, heli vertical hit,
  RC extra distance/alpha offset, obscured height fixer formula, explicit
  collision/near clip, D-pad roll vs no-roll, existing car golden pose.

### `Process_1stPerson` / `Process_Sniper` (`cam.vi`)
- First-person ped now uses explicit ped head frame (`has_ped_head`,
  `ped_head_pos`, z+0.1), `ped_rotation_cur`, ducking back/right offsets
  (`0.5`, `0.18`) vs 0.3 back offset, reference look accumulation/clamps, 0.4
  forward clip probe offset, explicit three-LOS-fail collision probes with
  persistent failed latch and near clip 0.4, and ped rotation writeback output.
  Vehicle path adds boat z+0.5, bike driver neck z (`+0.15`) with move speed,
  upside-down look-through-world fixer (0.03 step / 0.5 cap, FIX_BUGS sign),
  seat forward/up orthonormalization.
- Sniper now uses explicit head frame, ducking back offset 0.8 (else 0.19),
  mouse-only vs pad look selection (same selection rule as reference sniper:
  mouse wins when nonzero), pad vertical sign, continuous zoom in/out
  (`FOV /= or *= (255*dt+10000)/10000`), mouse-wheel target ±10 hook,
  `TargetFOV` WellBuffer speed, mode clamp floors (camera 3, others 15), max
  DefaultFOV, motion-blur set (180/255/180/120 sniper), explicit LOS failure
  near clip 0.4 and camera-mode near-clip formula, rotation writeback output.
- Tests: explicit ped head/duck pose + rotation, first-person LOS clip, boat,
  bike neck, upside-down fixer, sniper head/duck/back offset, sniper
  mouse-only/pad sign, wheel target, continuous zoom step, clamp floors and
  camera near clip, sniper LOS clip.

### `camera.vi` / dispatch corrections
- Added per-track persistent fields for averaging, sniper target FOV, first
  person/sniper failed-test latches, obscured-vehicle height fixer, upside-down
  fixer; rig clear-geometry buffer amounts.
- `cam_track_process` calls special height routines and computes true
  beta/alpha with `CGeneral::GetATanOfXY`.
- `camera_rig_process_frame` resets near clip to `DEFAULT_NEAR` each frame like
  `Camera::Process`, applies clear-geometry vector to the rendered matrix
  source/front/up (track source remains clipped source), updates game camera
  pos from the shaken view matrix, and keeps shake/matrix/derived behavior.
- `cam_limit_radian_angle` now matches `CGeneral::LimitRadianAngle`: float
  clamp to [-25,25] then float PI loops. This changes boundary values (`PI`
  wraps to `-PI`, `3*PI` yields `+PI` due float rounding); updated the existing
  `camera.well_buffer` test expectations to reference float behavior.

### Deferred hooks / honest limits (H-9)
- **FreeCamera runtime:** existing `free_camera_update` / on-foot / vehicle
  wrappers remain the legacy damped orbit used by `play.vi` / `freeroam.vi` /
  slice tests; APIs preserved unchanged. Routing play/freeroam through
  `CameraRig`/`cam_track_process` needs entity/world/input integration in files
  owned by other agents (`play.vi`, `freeroam.vi`, `peds/*`, `vehicles/*`).
- **World queries:** collision/world code is not called from pure `cam.vi`;
  callers must fill explicit ray/vertical/clear-geometry fields. `FixCam...`
  uses supplied vehicle box max z rather than model lookup.
- **Near-ped scan:** context currently supplies one `near_ped` sample; caller
  may supply the highest candidate found via the full `m_nearPeds` scan
  (distance/speed-diff/zoom rules are implemented).
- **Ped skeleton/entity writes:** head/neck positions and rotation writeback
  are explicit inputs/outputs instead of `CPed` IK/clump/matrix/reference
  updates; `rwObject == nil` early return not modeled.
- **First-person bike wheelie camera (`Process_WheelCam`) and photo/camera
  modes:** dedicated mode paths remain deferred; mode dispatch keeps valid
  deterministic vectors for other modes.
- **Sniper zoom control mapping:** mouse-wheel bound detection from
  `ControlsManager` is replaced by explicit `sniper_mouse_wheel_bound` input;
  `TargetFOV` is per-track rather than a single static shared by all cams.
- **CamOnAString `AlphaDec`** is always 0 in reference (declared/reset only) and
  is omitted; `RC` model IDs map to explicit `is_rc_heli` / `is_rc_plane`
  flags; heli horizontal target shift maps `PLAYER_REMOTE` to
  `vehicle_is_remote`.
- **Fade/control/motion-blur side effects** are recorded on `CameraRig` fields
  / explicit outputs, not applied to host/renderer/pad.

### Alternatives considered (H-9)
- Keep old partial functions and add parallel `_ex` variants: **rejected** —
  duplicative state and old functions still exposed on `CamTrack`; instead
  preserved signatures and added explicit context fields with defaults.
- Pass engine entity structs / collision world into `cam.vi`: **rejected** for
  purity boundary and ownership; explicit context fields keep `cam.vi` pure
  and testable.
- Change `Every` mouse easing base to 0.92 as audit suggested: **rejected** —
  reference `Cam.cpp:1315` uses 0.97 for classic FollowPed; documented and
  locked both in tests.
- Rewrite `free_camera_update` to wrap `CameraRig` now: **deferred** — would
  break play/freeroam behavior/tests and needs files owned by other agents;
  preserved APIs and left a clear hook path.
- Update existing tests that codified old synthetic expectations: **selected
  where necessary** (FollowPed fresh source init in test, prev mouse clamp
  expectation was wrong sign, sniper near clip .05 was invented, limit-float
  boundary), with reference rationale in test names/note.

## M-1 — Frontend radio hover hitboxes

Status: **fixed** in `vine-city/revc/core/frontend.vi`; tests added.

- `MENUPAGE_SOUND_SETTINGS` radio previous/next hover now uses
  `frontend_stretch_x` (reference `StretchX`/`MENU_X_LEFT_ALIGNED`) with
  reference bounds 177..238 and 422..491, and `frontend_stretch_y`
  (`StretchY`/`MENU_Y`) with
  `MENURADIO_SELECTOR_START_Y - 13 = 272` to
  `MENURADIO_SELECTOR_START_Y + MENURADIO_SELECTOR_HEIGHT - 8 = 342`
  (`Frontend.cpp:3696-3704`, `Frontend.h`). Both imports use existing named
  menu constants; strict `>`/`<` matches `CheckHover`.
- Input coordinates `FrontendInput.mouse_x/y` are raw screen pixels (same as
  other hover/Slider checks in the port; reference `m_nMousePosX/Y` are raw
  pixels), so no extra normalization was applied.
- Tests (`frontend.radio_*`): 640x448 identity hitboxes; 1280x720 stretch
  values (x 354..476 / 844..982, y 437.14..549.64), both boxes hit, old
  640-coordinate boxes / side / top / bottom / between boxes / left edge miss,
  and strict boundary misses at 640.

## Verification

Build: `cargo build --release -p hivm` — succeeded (existing unrelated hivm
warnings only).

| Command | Result |
|---|---|
| `./target/release/hivm vine-city/experiments/revc-slice/tests_camera.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | `ALL_REVC_CAMERA_TESTS ok=true` |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_core_game_frontend.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | **293/293 checks `ok=true`**, `ALL_REVC_PARITY_CORE_GAME_FRONTEND_TESTS ok=true` |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_modules.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | `ALL_REVC_PARITY_MODULE_TESTS ok=true` |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_core.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | `ALL_REVC_CORE_TESTS ok=true` |
| `./target/release/hivm vine-city/experiments/revc-play/tests_play_input.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel --lib play_input=vine-city/experiments/revc-play/play_input.vi --lib spawn_presets=vine-city/experiments/revc-play/spawn_presets.vi --headless` | `ALL_REVC_PLAY_INPUT_TESTS ok=true` |
| Boundary audit `verify_freeroam.check_boundary` | 5/5 PASS (`no_raw_io_or_kernel`, `no_host_file_reads`, `no_shared_mutable_or_threads`, `no_placeholder_modules`, `revc_aligned_tree`) |

No play.vi or freeroam source files were modified; only owned files:
`core/cam.vi`, `core/camera.vi`, `core/frontend.vi`,
`experiments/revc-slice/tests_parity_core_game_frontend.vi`, and this note.
