# REVC_PARITY_FIX_RUNTIME — C-1 runtime integration in playable loops

Branch/worktree: `exp/revc-fix-runtime` @
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-runtime`
(base `exp/revc-parity` @ `6e75a34e`).
Related notes: `slop/REVC_PARITY_AUDIT.md` (C-1), `slop/REVC_PLAY_HUD_ANIM.md`,
`slop/REVC_PARITY_ANIMATION.md`, `slop/REVC_FREEROAM*.md`.

Scope: only experiment integration + new adapter/test/verification files were
changed. No library file under `vine-city/revc/**` was modified; the adapter
consumes existing base `6e75a34e` APIs. `slice.vi` only received explicit
compatibility comments; its frozen V0 behavior is unchanged.

## 1. What was wired (C-1)

New pure experiment adapter
`vine-city/experiments/revc-play/runtime_bridge.vi` provides:

- **`PlayerAnimRuntime`** owns a real ported `revc::animation::AnimManager`,
  a template `AnimBlendClumpData`, and an active `AnimBlendClumpData` bridged
  from the librw player `HAnimRig` via
  `anim_blend_clump_init_from_hanim_rig`. It loads `anim/ped.ifp` through
  `anim_manager_load_anim_files_with_rig` (real `LoadAnimFiles` +
  `CreateAnimAssocGroups`), selects the base group/clip from `PlayerPed`
  armed/action/move state (`player2armed` armed walk/run/runfast/idle,
  `player` unarmed walk/run/runfast/idle), adds standard-group partial
  overlays for jump/fall/crouch/melee/unarmed fire (`JUMP_LAUNCH`, `FALL`,
  `DUCK_LOW`, `PUNCH`), and advances through
  `anim_manager_blend_animation` + `rp_anim_blend_clump_update_animations`
  every tick. The clump frame outputs (`out_rot` quaternion + `out_pos`) are
  copied into a one-frame librw `Animation` and applied with
  `scene_set_rig_animation`; no experiment loop calls `rig_pose_from_ifp` or
  samples a static frame-0 clip anymore.
- **`PlayerCameraRuntime`** owns a real ported `CameraRig` / `CamTrack` and
  calls `camera_rig_process_frame` -> `cam_track_process` mode processors each
  tick with explicit `CamInput` (target forward/right/up, vehicle dimensions,
  mouse/pad look, aiming/moving flags, seat vectors). External `CAM_MODE_*`
  maps to ported track modes: on-foot/aim -> `MODE_FOLLOWPED` (ped zoom 1 in
  aim, 2 on foot; aim keeps follow-ped because `MODE_AIMING` has no processor
  in the reference/port), vehicle -> `MODE_CAM_ON_A_STRING`, fixed ->
  `MODE_FIXED`. Explicit collision-world context is applied with
  `collision_world_line` + ported
  `camera_rig_avoid_the_geometry_with_hit` (ray from target anchor to camera
  source with 0.3 m margin). Play uses the mouse-capable follow-ped processor;
  deterministic freeroam uses classic follow-ped (`use_mouse_3rd_person=false`).
  `player_camera_render` converts the rig's view position/forward/up/FOV into
  the librw render camera.
- `play.vi` and `freeroam.vi` now:
  - own `PlayerAnimRuntime`, step/apply it on foot each tick, and render the
    resulting skinned pose (removed the `PlayAnimClips` /
    `load_play_anim_clips` / static frame-0 pose path and the freeroam
    `ifp_idle`/`ifp_armed` frame-0 capture pose);
  - own `PlayerCameraRuntime` and drive on-foot/aim/vehicle modes through
    `player_camera_update_foot` / `player_camera_update_vehicle` instead of
    `free_camera_*`; camera view heading for player aiming/movement comes from
    the ported camera forward vector;
  - own `Automobile` via `automobile_new` and step
    `automobile_process_control` (player-controlled while in vehicle, parked
    branch otherwise) instead of calling `vehicle_update_physics` directly;
  - freeroam stats JSON/log now report runtime counters
    (`runtime_anim_loaded/updates/switches/group/id`,
    `runtime_camera_frames/avoid_hits`).
- `slice.vi` keeps its frozen V0 deterministic oracle (golden hash
  `1848565296`). It has no `PlayerPed` or player pose at all; comments now
  state explicitly that `chase_camera` and `vehicle_update_slice_pad` are
  isolated V0 compatibility paths, while play/freeroam use the ported runtime.
- `run_play.py` and `run_freeroam.py` pass the new
  `--lib runtime_bridge=vine-city/experiments/revc-play/runtime_bridge.vi`
  module; `run_freeroam.py` adds `tests_runtime_integration.vi`.
  `verify_freeroam.py` adds runtime-wiring checks (no static frame-0 pose,
  ported adapters referenced, legacy `free_camera_*` absent from play/freeroam,
  slice fallback documented, runtime stats/log markers present).

## 2. Remaining legacy paths / gaps (honest C-1 status)

- **Player ped/weapon runtime**: `play.vi`/`freeroam.vi` still call the
  existing `player_update_on_foot` subset (`revc/peds/player_ped.vi`) and
  `weapon_state_*` runtime; that module is still a simplified PlayerPed/
  PlayerEvents/CWeapon integration path rather than full
  `CPlayerPed::ProcessControl`. This task consumed its APIs and did not edit
  the library (parallel ped/cam/vehicle branches are fixing those modules).
- **Animation coverage**: only the loose `anim/ped.ifp` block is loaded.
  Weapon-specific blocks (`colt45` fire/reload, etc.) are not present in the
  loose asset set, so armed fire/aim keeps the armed locomotion pose and
  reload has no weapon-specific partial clip. Movement speed is still driven
  by `PlayerPed` physics, not by animation-derived velocity; no ragdoll/
  swim/climb clips. PedIK orientation outputs are not applied to animation
  frames (L-4 still open in library).
- **Camera coverage**: the underlying ported processors are still partial
  (audit H-9): follow-ped omits full height/world collision probes (we supply
  an explicit ray avoid hook), behind-car/cam-on-string have simplified
  collision/obscured behavior, first-person uses fixed head offsets, and
  `MODE_AIMING`/sniper/vehicle-behind-boat dedicated processors are not
  complete. Play binds no look-behind/left/right keys, so those ported hooks
  are not invoked. The render bridge uses near 0.5/far 1000 rather than
  `near_clip_z`. `free_camera_*` remains exported in `revc/core/cam.vi` for
  compatibility and existing `tests_camera.vi`; no play/freeroam path calls it.
- **Vehicle coverage**: `automobile_process_control` still delegates its
  physics core to the existing free-roam rigid-body
  `vehicle_update_physics_inputs` (with its speed-sensitive steering lock,
  audit H-10), and `automobile_process_control_inputs` followed by raw-pad
  re-derivation in `automobile.vi` means interactive play has the base
  branch's double steering smoothing. Full reference `Automobile.cpp` status
  switch/wheel/suspension/damage collision hooks and driver/passenger setup
  (H-11) are still library work. Freeroam's scripted straight-line pad avoids
  steering differences and preserves the golden hash; slice retains
  `vehicle_update_slice_pad` as the frozen V0 fallback.
- **HUD/radar/script modules**: not touched (other branches own C-3/C-4,
  C-2/H-1/H-2). HUD state still reads the same PlayerPed/weapon fields.

## 3. Alternatives considered

| Option | Idea / how it works | Verdict |
|---|---|---|
| A. AnimManager/clump adapter into librw rig (selected) | Load ped.ifp through ported AnimManager, drive real association blend/update, copy clump frame outputs into one-frame librw HAnim animation each tick. | **Selected** — uses ported runtime as source of truth while keeping existing librw scene/rig skinning and deterministic slice. |
| B. Keep per-clip `rig_pose_from_ifp` selection in play/freeroam | Reuse `PlayAnimClips`/IFP sampling table from previous fix. | **Rejected** — still a parallel stand-in that bypasses AnimManager/associations; fails C-1 static-frame0/spirit and cannot blend partials. |
| C. Use AnimManager only to select clips, still sample IFP via `rig_pose_from_ifp` | Smaller adapter. | **Rejected** — leaves ported frame-update/blend outputs unused and splits source of truth; selected A gives real pose outputs. |
| D. Full entity/clump animation callback graph in PlayerPed | Bind animation manager to all peds/entities and apply clump callbacks through scene plugins. | **Deferred** — needs library-level PlayerPed/entity/bridge work outside experiment scope; A is compatible migration target. |
| E. Camera: keep `free_camera_*`, add ported processors only in tests | Minimal change. | **Rejected** — leaves C-1 camera bypass; selected CameraRig runtime. |
| F. Camera: route on-foot/aim/vehicle through CameraRig, classic follow in freeroam / mouse in play (selected) | `PlayerCameraRuntime` with `use_mouse` flag and explicit CamInput; aim uses follow-ped + ped zoom 1; vehicle uses cam-on-a-string; world avoid via ported explicit-hit helper. | **Selected** — preserves quick-launch/freeroam determinism while exercising ported mode dispatch; avoids `MODE_AIMING` no-op and keeps legacy API exported. |
| G. Camera: use `MODE_AIMING`/dedicated aim processor | Map aim to `MODE_AIMING`. | **Rejected** — dispatch is commented/no-op in reference/port; camera would stop updating. |
| H. Camera: pre-pass avoid via `CamInput.has_avoid_hit` vs post-process ray clamp | Supply predicted hit before processor. | **Rejected** for now — source is computed inside processor; post-process uses ported `camera_rig_avoid_the_geometry_with_hit` and updates active source/view. Revisit when cam branch exposes a world hook in processor. |
| I. Camera: replace slice `chase_camera` too | Use CameraRig in V0 slice. | **Rejected** — slice has no PlayerPed/aim state and golden V0 hash/render contract is frozen; comments now explain isolated fallback. |
| J. Vehicle: keep `vehicle_update_physics` in play/freeroam | Least risk to hash. | **Rejected as primary** — C-1 asks for ported Automobile path; instead switched to `automobile_process_control` and verified freeroam golden hash unchanged. Kept slice kinematic fallback. |
| K. Vehicle: isolate Automobile behind flag in freeroam if hash changes | Fallback toggle if steering/input differences drift golden hash. | **Deferred/not needed** — actual run preserved `249653925`; option remains if later vehicle-branch changes affect deterministic script. |
| L. Vehicle: edit `automobile.vi` to remove double smoothing | Call ProcessControlInputs only once. | **Rejected in this task** — library owned by parallel vehicle branch; documented expected integration change. |
| M. Tests: pixel/frame hash only | Assert rendered frames differ. | **Rejected** — pixels are coarse; added state/pose/camera/vehicle integration test plus source/stat verification checks. |

## 4. Expected APIs/conflicts with parallel fix branches

- **Cam branch (H-8/H-9)**: adapter imports `CameraRig`, `CamTrack`, `CamInput`,
  `camera_rig_process_frame`, `camera_rig_avoid_the_geometry_with_hit`,
  `cam_track_process` via `camera_rig_process_frame`, and `CAM_MODE_*` /
  `MODE_*` constants. It supplies mouse and pad look mutually exclusively
  (pad look zeroed while mouse delta is non-zero), so it works whether the H-8
  mouse-only/pad-sign/0.92-return fix is present or not. If H-9 changes
  `camera_rig_process_frame` signature or adds an internal world/avoid hook,
  update `runtime_bridge.vi` calls; if it adds `MODE_AIMING` processing,
  switch aim mapping from `MODE_FOLLOWPED` + ped zoom 1 to that mode.
- **Ped branch (ped/ped_ai/ped_ik/player_ped)**: adapter relies on public
  `PlayerPed` fields `pos/heading/action/move_state/aiming/move_speed/weapon`,
  and `player_update_on_foot`/`player_enter_vehicle`/`player_exit_vehicle`
  signatures; it reads `WeaponState.weapon_type` only to pick
  unarmed/armed group. If PlayerPed adds its own animation callback/state or
  changes `PED_ACTION_*`/`PEDMOVE_*` semantics, adjust `player_anim_select`
  and `runtime_bridge` update calls.
- **Vehicle branch (automobile/vehicle)**: adapter calls
  `automobile_new(&HandlingData, model_id, pos, heading, created_by)` and
  `automobile_process_control(&Automobile, &HandlingData, &Pad, &CollisionDB,
  &CollisionWorld, time_step, player_controlled, is_player_vehicle,
  progress_100)` and accesses `.vehicle.*`, `.wheels_on_ground`. If H-10/H-11
  change those signatures/fields or status semantics, update `runtime_bridge`
  usage in play/freeroam and `tests_runtime_integration`.
- **HUD/radar/script branches**: no adapter dependencies; play/freeroam HUD
  state still reads `pl.health/armor/weapon.*` and HUD draw APIs.

## 5. Tests and verification evidence

Build:

- `cargo build --release --bin hivm` — ok (existing warnings only).
- New integration test:
  `./target/release/hivm vine-city/experiments/revc-slice/tests_runtime_integration.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel --lib provider=vine-city/experiments/librw-world/asset_source.vi --lib runtime_bridge=vine-city/experiments/revc-play/runtime_bridge.vi --headless`
  — **18/18 checks ok**, `ALL_REVC_RUNTIME_INTEGRATION ok=true`
  (anim manager loaded 24-frame rig/234 animations/61 groups; armed idle
  phase advances; walk/sprint/aim/crouch partial/melee/jump-fall selection;
  skinned walk pose delta ~0.61; camera follow-ped/mouse, aim zoom, world
  avoidance hit and vehicle cam-on-a-string frames; Automobile ProcessControl
  drive + deterministic repeat + parked branch).
- `tests_play_input.vi ...` — `ALL_REVC_PLAY_INPUT_TESTS ok=true`.
- `tests_parity_modules.vi ...` — `ALL_REVC_PARITY_MODULE_TESTS ok=true`.
- `python3 vine-city/experiments/revc-play/run_play.py --headless
  --max-presents 4 --quick-launch ocean-beach` — exit 0,
  `play_city directives=71 ides=31 ipls=36 ... placements=9114`,
  `play_spawn preset=ocean-beach player=(485.0,-115.0,9.52950859) heading=0.0
  car=(485.0,-110.0,9.52950859) car_heading=0.0 sectors=6 col_active=122`,
  `play_first_frame pixels=57938 tris=43220 vis=84 status=0`,
  `play_end ticks=4 frames=4 ... key_dropped=0 mouse_dropped=0`,
  `ALL_REVC_PLAY ok=true`.  (First-frame pixels intentionally differ from the
  pre-fix 69797 because the ported camera rig FOV/orbit and animated armed
  idle now drive the opening frame; quick-launch coords/collision/status are
  unchanged.)
- `python3 vine-city/experiments/revc-slice/run.py` — exit 0,
  **45/45 checks PASS**, `slice.golden_hash obs=1848565296 exp=1848565296`
  (unchanged; slice only got comments).
- Direct deterministic freeroam scenario run — exit 0, stats:
  `state_hash=249653925` (**golden unchanged**),
  `runtime_anim_loaded=true runtime_anim_updates=61 runtime_anim_switches=4
  runtime_anim_base_group=33 runtime_anim_base_id=3`,
  `runtime_camera_frames=216 runtime_camera_avoid_hits=0`,
  `shots=4/4 enter_tick=56 exit_tick=211 vehicle_contacts=4`.
- `python3 vine-city/experiments/revc-slice/run_freeroam.py` — exit 0;
  `verify_freeroam.py` **74/74 checks PASS** (including new
  `runtime.no_static_frame0_pose`,
  `runtime.ported_anim_camera_vehicle_wired`,
  `runtime.legacy_camera_bypassed_in_play_freeroam`,
  `runtime.slice_v0_fallback_documented`,
  `runtime.freeroam_anim_camera_stats` with
  `anim_loaded=True anim_updates=61 anim_switches=4 camera_frames=216
  avoid_hits=0`, and `runtime.freeroam_runtime_log_marker`), all 14 unit
  suites green including `tests_runtime_integration`, and
  `gameplay.golden_hash obs=249653925 exp=249653925` unchanged. Rendered
  freeroam frames remain nonblank/distinct (non-background pixels changed as
  expected from the ported camera/animation runtime).


## Post-merge fix: player vehicle STATUS handoff

After merging the H-10 Automobile control/status fix, `automobile_process_control`
correctly gates player inputs on `STATUS_PLAYER`/`STATUS_PLAYER_REMOTE`. The
runtime enter/exit paths still only called the legacy `vehicle_enter`/`exit`
helpers (which toggle `occupied` and leave `STATUS_SIMPLE`), so the player car
would not accept inputs while occupied. Fixed `play.vi`/`freeroam.vi` to set
`STATUS_PLAYER` after entry and `STATUS_ABANDONED` after exit (matching
`Ped.cpp` vehicle enter/exit reference behavior), and updated
`tests_runtime_integration.vi` to construct a `STATUS_PLAYER` test car.
Verified `ALL_REVC_RUNTIME_INTEGRATION ok=true`.
