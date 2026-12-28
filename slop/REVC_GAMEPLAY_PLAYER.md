# REVC_GAMEPLAY_PLAYER — playable slice uses faithful PlayerPed/weapon/IK runtime

Date: 2026-12-28
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-gameplay-player`
Branch: `exp/revc-gameplay-player` (based on `exp/revc-parity` @ `1f20b696`)
Related notes: `slop/REVC_PARITY_FIX_R3_PLAYER_WEAPON.md`,
`slop/REVC_PARITY_FIX_RUNTIME.md`, `slop/REVC_PARITY_FIX_R3_SCRIPT_BLIPS.md`,
`slop/REVC_PARITY_AUDIT_ROUND2_RESOLUTION.md`, `slop/REVC_FREEROAM_PLAYER.md`,
`slop/REVC_PLAY_HUD_ANIM.md`.

Scope: owned experiment files only —
`vine-city/experiments/revc-play/{play.vi,runtime_bridge.vi,play_input.vi,README.md,tests_play_input.vi}`,
`vine-city/experiments/revc-slice/{freeroam.vi,tests_runtime_integration.vi,verify_freeroam.py,README.md}`.
No `vine-city/revc/**` library file, no reference clone, no slice V0 file and no
main git state other than the copied note was changed. Reference `reVC` was read
read-only.

## 1. Summary

| Area | Status | Main changes |
|---|---|---|
| Play-loop migration | Done | `play.vi` and `freeroam.vi` no longer call legacy `player_update_on_foot`; both build explicit `PlayerControlContext` via `GameplayRuntime`, call `gameplay_process_control` / R3 `player_process_control` against `WeaponRuntime`/`WeaponHooks`/`PlayerHooks`, and consume `PlayerEvents` + animation/weapon hook events. |
| Gameplay target / shot events | Done for world/collision + vehicle + generic object targets | `GameplayRuntime` scans camera ray against `collision_world_line` and explicit oriented `GameplayTarget` boxes (`gameplay_target_vehicle` from handling dimensions, `gameplay_target_box` for object/ped targets), exposes `GameplayAim`/`GameplayShotOutcome`/`GameplayDamageEvent`, counts world/object/vehicle/ped hits and applies vehicle damage through `CVehicle::InflictDamage`. |
| IK look/gun rig pose | Wired | `PlayerAnimRuntime` owns a `PedIK`; `player_anim_runtime_set_look_ik`/`set_gun_ik` + `anim_runtime_apply_ik` solve look/gun targets per tick and write `PED_IK_POSE_LOOK`/`PED_IK_POSE_GUN` into the animation clump frame rotations before `player_anim_runtime_apply` uploads to the skinned rig. |
| Animation selection | Faithful selection + real clips where assets exist | `player_anim_runtime_update_gameplay` consumes R3 `player_anim_select` (`PlayerAnimSelection`): armed/unarmed/strafe player groups, fire/crouch-fire/reload/crouch-reload/melee/throw/detonate, jump/fall/land, crouch, and vehicle enter/exit/seated clips. Real `ped.ifp` clips used when group/block exists; deterministic fallback for absent weapon blocks. |
| Vehicle gameplay | Timed seats + drive-by + store/restore | Play uses 550 ms enter / 450 ms exit timed transitions (`player_begin_enter_vehicle`/`player_begin_exit_vehicle`), seat animation selection, Uzi drive-by store on enter and restore on exit, in-vehicle weapon timer/switch/drive-by fire; `freeroam.vi` keeps immediate enter/exit semantics to preserve its golden trajectory/hash. |
| Damage/death/respawn | Hooks wired + play respawn | `gameplay_inflict_damage`/`gameplay_respawn` wrap R3 player damage gates/armour/health/dying/death timestamps/respawn; `play.vi` applies fall damage + respawns after `PED_DEAD` timeout. |
| HUD/camera/CLI | Preserved | `play_render_frame`, camera runtimes, HUD/radar/GXT/script-blip wiring, `play_input` WASD/arrows/mouse/F/Enter/LMB/RMB/Shift/Space/Q/E/R controls and `run_play.py` CLI unchanged; only added `C` crouch toggle and drive-by LMB in vehicle. |
| Verification | Pass | `run_play.py` quick-launch OK; `tests_play_input` OK; `tests_runtime_integration` OK with new gameplay/IK/weapon/anim/target/vehicle/damage checks; slice golden `1848565296` unchanged; freeroam golden `850149922` preserved; `verify_freeroam.py` 79/79 PASS. |

## 2. Changes by file

### `experiments/revc-play/play_input.vi`

- Added `KEY_C = 67`, held `c`, one-shot `c_edge`, `PlayInput.crouch_edge()`;
  `ped_from_input` also sets legacy `PedInput.crouch = pin.c`. Existing key
  mappings were not changed.

### `experiments/revc-play/runtime_bridge.vi`

#### Faithful animation selection + IK (`PlayerAnimRuntime`)

- Kept legacy `player_anim_select` / `player_anim_runtime_update` /
  `player_anim_runtime_apply` APIs for existing tests and old callers.
- Added `player_anim_runtime_select(&pl, &db)` exposing R3
  `#revc::peds::player_ped::player_anim_select`.
- Added `player_anim_runtime_update_gameplay(&rt, &pl, &db, dt_s, time_ms)`:
  - Uses faithful `PlayerAnimSelection` fields (group/base/overlay/group/
    blend/armed/attacking) and records `last_selection_*`,
    `last_selection_count`.
  - Handles vehicle states: entering -> `ASSOCGRP_STD` `CAR_getin_LHS/RHS`,
    exiting -> `GETOUT_LHS/RHS`, seated -> `CAR_sit`/`CAR_sitp` (driver vs
    passenger via `vehicle_seat`).
  - Resolves weapon-action overlay groups against real loaded `AnimManager`
    associations. Retail `anim/ped.ifp` contains one 234-animation `ped` block
    and none of the separate `colt45`/`uzi`/`shotgun`/etc. weapon blocks, so
    for absent blocks: melee start (`blend >= 100`) falls back to real
    `unarmed` `ANIM_MELEE_ATTACK_START` (or `ANIM_STD_PUNCH`);
    airborne/throw/detonate map to real standard clips; gun fire maps to
    crouched `DUCK_WEAPON` or `RBLOCK_SHOOT`; reload has no real clip in
    `ped.ifp` (selection is still logged/hooked, no fabricated clip played).
    This distinction matters because `ANIM_MELEE_ATTACK_START` and
    `ANIM_WEAPON_RELOAD` share id 207 in `AnimationId.h`.
  - Revives one-shot/faded partial overlays when still selected and the
    association is no longer running.
- Added IK state to `PlayerAnimRuntime` (`PedIK` + target flags/counters):
  `player_anim_runtime_set_look_ik`, `player_anim_runtime_set_gun_ik`,
  `player_anim_runtime_clear_ik`.
  - `anim_runtime_apply_ik` solves look at `look_pos` via
    `ped_ik_look_at_position` + `ped_ik_apply_pose(PED_IK_POSE_LOOK)` and gun
    aim via `ped_ik_point_gun_at_position` + `ped_ik_apply_pose(PED_IK_POSE_GUN)`
    with `AIMS_WITH_ARM` from `WEAPONFLAG_CANAIM_WITHARM`, restores via
    `ped_ik_restore_look_at`/`ped_ik_restore_gun_posn` when targets clear, and
    skips IK while entering/exiting/seated. `ped_ik_apply_pose` is the same
    clump writer that `ped_apply_ik_pose` delegates to; see alternatives for
    why the CPed-bound `ped_update_look_ik`/`ped_update_gun_ik` wrappers were
    not called directly with `PlayerPed`.
  - Copies `PedIK` to a local before calls and snapshots scalar fields before
    helper calls to avoid Vine interaction-net alias cycles discovered in
    round 2.

#### `GameplayRuntime`

- Owns `WeaponRuntime`, `WeaponHooks`, `PlayerHooks`,
  `PlayerControlContext`, current `GameplayAim`, per-frame hit events and
  counters (`frames`, `aim_scans`, shots, world/vehicle/object/ped hits,
  vehicle damage applied/total, damage/death/respawn totals, drive-by ticks).
- `gameplay_clear_frame_logs` clears per-frame hook/event arrays to bound
  memory in interactive loops.
- `gameplay_target_box` / `gameplay_target_vehicle` + `gameplay_raycast_target`
  implement oriented-box ray tests; `gameplay_scan_aim` compares nearest target
  against `collision_world_line` (world blocks targets behind it), producing
  `GameplayAim`.
- `gameplay_begin_tick` fills every `PlayerControlContext` field from explicit
  input/camera/time/frame + current aim target, then
  `gameplay_process_control` calls R3 `player_process_control` with the owned
  weapon runtime/hook logs.
- `gameplay_apply_shot` resolves fired shots/melee against aimed target or
  world hit, records `GameplayDamageEvent`, bumps counters; uses weapon info
  damage when a target is hit even if collision world itself missed (the car is
  not part of `CollisionWorld`). `gameplay_apply_vehicle_damage` calls
  `vehicle_inflict_damage` with explicit `VehicleDamageContext` and updates
  car health/damage counters.
- Vehicle gameplay helpers:
  `gameplay_vehicle_enter_weapons` (drive-by SMG slot selection + stored
  weapon), `gameplay_vehicle_exit_weapons` (restore exact stored weapon),
  `gameplay_vehicle_weapon_update` (weapon timers while in vehicle),
  `gameplay_vehicle_weapon_switch` (R3 switch rules in vehicle),
  `gameplay_vehicle_fire` (vehicle shooter `WeaponFireCtx` through
  `weapon_runtime_fire`).
- Damage helpers: `gameplay_inflict_damage` (R3 armour/health/dying/death
  hooks + timestamps), `gameplay_respawn` (R3 reset hook).

### `experiments/revc-play/play.vi`

- Migrated loop to `GameplayRuntime` + `gameplay_process_control`; startup
  frame uses `player_anim_runtime_update_gameplay` + look IK.
- Quick-launch inventory keeps initial Colt45 selected, plus gives Shotgun
  (+20), Baseball Bat (0), Uzi (+50) so Q/E weapon switching, melee/crouch
  clips and drive-by store/restore are usable immediately.
- Per tick: builds camera/input/time context, scans aim/crosshair target
  against collision world + Infernus target box while RMB/LMB held, runs
  ProcessControl + WeaponRuntime, handles timed enter/exit completion
  (`vehicle_enter`/`vehicle_exit`/status/camera), applies vehicle damage for
  target hits, applies fall damage + respawn, runs in-vehicle weapon timers/
  switches/drive-by fire, updates vehicle physics/camera/streaming as before,
  sets look/gun IK targets and advances faithful animation selection, HUD/radar
  sync and `play_render_frame` unchanged.
- Preserved controls; added `C` crouch toggle. `play_ready` string gained
  `fire/driveby` and `C=crouch`; `run_play.py` CLI unchanged. Added
  `play_gameplay` diagnostic line before `play_end`.

### `experiments/revc-slice/freeroam.vi`

- Scripted 216-tick scenario migrated from `player_update_on_foot` to
  `GameplayRuntime`/`gameplay_process_control` with same scripted inputs and
  same immediate enter/exit tick semantics (`player_enter_vehicle_with_weapons`
  at 56 / `player_exit_vehicle_with_weapons` at 211) to preserve the golden
  trajectory.
- Animation update uses `player_anim_runtime_update_gameplay` + look/gun IK
  after camera update; added `freeroam_gameplay` diagnostic log line.
- Golden gameplay hash remains `850149922` (unchanged); rendered PPM poses
  intentionally reflect faithful 1-armed/idle selection + IK.

### `experiments/revc-slice/tests_runtime_integration.vi`

Added 18 gameplay-path checks (all passing) in `gameplay_tests`:
- settle via `gameplay_begin_tick`/`gameplay_process_control` (frames,
  grounded, empty hook log);
- world aim ray + blocked-by-world;
- fire via faithful runtime: `WeaponHooks.fired_shots`/particles,
  `PlayerHooks` PEH_FIRE/anim hook, selection `ANIM_WEAPON_FIRE` +
  `ASSOCGRP_COLT`, fallback real clip `RBLOCK_SHOOT`;
- crouch toggle/DUCK_WEAPON clip, crouch-fire `ANIM_WEAPON_CROUCHFIRE`
  selection/fallback;
- reload selection/hook (`ANIM_WEAPON_RELOAD`);
- bat melee selection group `ASSOCGRP_BASEBALLBAT`, fallback real `unarmed`
  attack clip;
- jump/fall/land selection + PEH_JUMP/PEH_LAND + JUMP_LAND clip;
- strafe `ASSOCGRP_PLAYERLEFT` group through ProcessControl/anim runtime;
- IK look pose changes rig head/torso frames and gun IK changes upper-arm/hand
  frames (both through `player_anim_runtime_update_gameplay`);
- vehicle target scan + shot outcome + `vehicle_inflict_damage` health drop;
- object target raycast + hit event;
- drive-by weapon store/restore + timed driver enter/exit seat transitions
  (`VEHICLE_ENTER/EXIT` hooks + `CAR_sit` animation selection);
- damage/armour/death/PED_DEAD/respawn hooks.
Existing animation/camera/vehicle/HUD/script-blip tests kept passing.

### `experiments/revc-slice/verify_freeroam.py` / READMEs

- Added `runtime.gameplay_process_control_ik_weapon_wired` verification check
  (source tokens on play/freeroam/bridge + `freeroam_gameplay` log markers).
- Documented gameplay/IK/drive-by/crouch behavior in play/slice READMEs.
- `GOLDEN_FREEROAM_HASH` remains `850149922`; only comment + new wiring check
  added.

## 3. Controls preserved / added

| Input | On foot | In Infernus |
|---|---|---|
| WASD / arrows | camera-relative move | throttle/brake/steer |
| Mouse move | orbit/aim camera | chase camera look |
| F / Enter | timed enter within 15 m | timed exit |
| LMB | fire / melee with current weapon (aim target if RMB held) | drive-by fire (weapon timers/switching active) |
| RMB | aim; target ray + crosshair + gun IK | camera aim/zoom |
| Shift | run/sprint (stamina) | — |
| Space | jump (land/fall animations, fall damage at high speed) | handbrake |
| Q / E | prev / next weapon (faithful slot rules) | prev / next drive-by weapon |
| R | reload | — |
| C | crouch toggle | — |
| Esc | quit | quit |

## 4. Verification (commands + exact results)

From worktree root with `export PATH="$HOME/.cargo/bin:$PATH"`:

- `cargo build --release --bin hivm`: passed.
- `tests_runtime_integration.vi` (kernel/provider/runtime_bridge libs,
  `--headless`): exit 0, all existing checks plus 18 new gameplay/IK checks
  `ok=true`, tail `ALL_REVC_RUNTIME_INTEGRATION ok=true`.
- `tests_play_input.vi`: exit 0, all checks `ok=true` including new
  `c_crouch_edge`, tail `ALL_REVC_PLAY_INPUT_TESTS ok=true`.
- Direct free-roam scenario (`freeroam.vi` with slice libs, `--headless`):
  exit 0, `freeroam_state car=(-1073.63928,-486.068359,10.6514645)
  speed=-0.187507898 gear=0 contacts=4 occupied=false hash=850149922`,
  `freeroam_runtime anim_loaded=true anim_updates=61 anim_switches=4
  anim_group=32 anim_id=3 camera_frames=216 camera_mode_switches=4
  camera_avoid_hits=36`,
  `freeroam_gameplay frames=216 aim_scans=25 shots=4 world_hits=4 hooks_p=0
  hooks_w=0 ik_look=61 ik_gun=25`, `ALL_REVC_FREEROAM ok=true`.
- `run_freeroam.py` unit/render suites in the worktree: all passed before the
  900 s shell timeout during the final long free-roam scenario replay
  (`tests_core/buffer/script/vehicle/collision/weapon/ped/hud/camera/assets/
  streaming/parity_modules/parity_animation/runtime_integration` all
  `ok=true`). The free-roam scenario was then re-run directly (above) and
  `verify_freeroam.py`: **79/79 PASS**, including
  `gameplay.golden_hash obs=850149922 exp=850149922`,
  `gameplay.shooting shots=4/4 weapon=17 model=4 dist=5.46481228`,
  `gameplay.enter_exit_vehicle enter=56 exit=211`, frames nonblank/distinct
  4/4, boundary 5/5 PASS, new
  `runtime.gameplay_process_control_ik_weapon_wired PASS`.
- `run.py` (V0 slice): exit 0, unit facet tests pass, `slice.state_hash
  hash=1848565296`, `slice.golden_hash obs=1848565296 exp=1848565296`,
  `verification.json ok=True (45/45)`. Slice untouched and golden unchanged.
- `python3 vine-city/experiments/revc-play/run_play.py --headless
  --max-presents 4 --quick-launch ocean-beach`: exit 0:
  - `play_city directives=71 ides=31 ipls=36 ide_files=31 ipl_files=36
    col_files=33 ide_models=4418 placements=9114 sectors=1755 col_models=4245`
  - `play_hud radar_tiles=64 count=64 weapon_icons=20 colt45_icon=true text=true`
  - `play_spawn preset=ocean-beach player=(485.0,-115.0,9.52950859)
    heading=0.0 car=(485.0,-110.0,9.52950859) car_heading=0.0 sectors=6
    col_active=122`
  - `play_first_frame pixels=58038 tris=43154 vis=84 status=0`
    (was 58026 before faithful 1-armed idle pose; intentional animation
    change, no pixel golden assertion)
  - `play_gameplay frames=4 aim_scans=0 shots=0 world_hits=0 vehicle_hits=0
    vehicle_damage=0.0 damage=0 deaths=0 respawns=0 vehicle_fire=0 ik_look=5
    ik_gun=0 sel_changes=2`
  - `play_end ticks=4 frames=4 pos=(485.0,-115.0,9.52950764)
    car=(485.0,-110.0,10.129509) in_vehicle=false key_events=0 mouse_events=0
    key_dropped=0 mouse_dropped=0 script_blips=0`
  - `ALL_REVC_PLAY ok=true`.

Tracked generated `out/` artifacts were restored before committing; only
source/tests/docs/note were committed.

## 5. Alternatives considered (selected / rejected / deferred)

| Topic | Option | Verdict / reason |
|---|---|---|
| Python/scripted play loop integration | Directly inline `PlayerControlContext`/`PlayerHooks`/`WeaponRuntime` into each experiment loop vs shared experiment `GameplayRuntime` adapter in `runtime_bridge.vi`. | **Selected adapter**: one pure explicit implementation for play + freeroam + integration tests; no duplicated target/damage/drive-by logic. Inlining was rejected for divergence risk. |
| Target/aim source | Camera ray + collision world + explicit `GameplayTarget` OBBs (selected) vs only collision world hits vs full entity pool/lock-on scan. | Selected explicit ray/OBB because play has one car and future experiment objects/peds can register boxes; full CPed/vehicle pool scan needs world entity registry/AI not in the playable slice and is deferred. Crosshair target only while RMB/LMB scan; no auto-lock espionage. |
| Shot target resolution | Reuse scanned aim target + world hit result in `gameplay_apply_shot` (selected) vs adding car/object colliders to `CollisionWorld` and re-tracing per weapon pellet. | Selected to avoid mutating world collision categories and to give explicit target identity; debt: shotgun pellets/aggregate target damage uses weapon info damage once, and projectiles/bullets do not yet resolve against targets. |
| Vehicle damage path | Direct `vehicle_inflict_damage` with explicit context (selected) vs `automobile_vehicle_damage_ex` damage-manager/door pipeline vs full vehicle combat. | Direct InflictDamage applies health/bullet/fireproof gates and yields deterministic counter/health; `automobile_vehicle_damage_ex` is collision-impulse oriented and doesn't map bullets cleanly; result flags (set_on_fire/exploded) are returned but not yet applied to Automobile fire/explosion state (debt). |
| IK adapter | Use `PedIK` solver (`ped_ik_look_at_position`/`ped_ik_point_gun_at_position`/`ped_ik_apply_pose`) on `PlayerAnimRuntime` (selected) vs constructing a synthetic `Ped` to call `ped_update_look_ik`/`ped_update_gun_ik`/`ped_apply_ik_pose` vs leaving IK un-wired. | Selected real underlying solver + clump writer; synthetic `Ped` would need ped type/CPed objective/state fields and a dummy pool entity just to reach the same functions, and leaving IK unwired failed the gameplay-rig goal. Skeleton basis (`mid_pos`, neck forward/up) is an explicit approximation because PlayerPed has no bone matrix graph; tests verify rig frame quats change. |
| Look IK head convention | Keep reference PedIK math/locals as ported (selected); observed local head quat can stay near ±90° while torso/head world composition matches. | Kept faithful port; test checks head non-identity + torso target change + gun arm/hand change like parity tests rather than assuming local head quat proportional to target yaw. |
| Animation clip fallback | Real clip if loaded association exists, else deterministic real-clip fallback map (selected) vs fabricating weapon clips vs only playing clips when exact weapon block exists. | Retail loose `anim/ped.ifp` only contains the `ped` block (234 anims) not colt45/uzi/etc blocks, so exact-weapon-only would leave armed fire/reload static; fabricated clips are non-assets. Selected real `RBLOCK_SHOOT`/`DUCK_WEAPON`/`unarmed` clips + faithful selection logging/hooks; reload has no real clip and only logs selection. Debt documented. |
| Legacy animation API | Replace `player_anim_runtime_update` signature with weapon db vs keep old API and add `player_anim_runtime_update_gameplay` (selected). | Kept old signature for existing runtime tests/consumers; play/freeroam use new faithful API. |
| Weapon clip ambiguity 207 | Check melee vs reload by group vs blend delta vs action. | Selected blend delta (`>=100`, melee uses reference 1000, reload 8) because weapon groups can be absent; avoids treating melee as reload. |
| Vehicle enter/exit transition | Timed `PED_ENTER_CAR/PED_EXIT_CAR` with seat animation in play vs immediate enter/exit everywhere. | **Selected timed in play** for seat transition/animation; **kept immediate in freeroam** to preserve deterministic golden hash `850149922`. Debt: no door open/close, no collision/locking, no seated player rendered inside car, exit transition hidden until complete. |
| Drive-by weapon store/restore | Give Uzi in quick-launch and store/select slot 5 on enter, restore stored weapon on exit + drive-by fire helper (selected) vs no drive-by / always use current weapon. | Selected to exercise R3 store/restore + `WeaponFireCtx` vehicle shooter; no drive-by animation/window/model and drive-by shots don't yet route `GameplayShotOutcome`/vehicle damage (only runtime fire/effects/counts) — debt. |
| Vehicle in-vehicle weapon updates | Advance `weapon_state_update` + ProcessWeaponSwitch manually in vehicle (selected) vs leaving weapon frozen while driving. | Selected so cooldowns/reload/switch work with `ProcessControl` early vehicle return; timers bounded. |
| Damage/death/respawn in play | Fall damage threshold `landed_speed > 0.7` + respawn 6 s after death timestamp; wrapper hooks exposed/tested. | Rejected full CPed damage/wanted/ragdoll pipeline as out of scope; heuristic fall damage is gameplay feel only, not reference formula; no NPC/vehicle-hit damage source wired in play yet (debt). Note `ProcessControl` PED_DIE->PED_DEAD is 4000 ms, play respawn adds delay to 6000 ms. |
| Per-frame hook memory | Clear hook/event arrays at start of each `gameplay_begin_tick` (selected) vs unbounded cumulative logs vs separate ring buffers. | Selected clear-per-tick with cumulative counters in `GameplayRuntime`; integration tests inspect events from the current tick, play/freeroam stay bounded. |
| Freeroam golden | Preserve hash with same scripted inputs/immediate transitions (selected) vs accept new hash/update `verify_freeroam.py`. | Preserved `850149922` exactly; verify updated only with comment + new gameplay wiring check, no golden change needed. |
| Slice V0 | Touch slice or shared renderer? | Untouched; `run.py` 45/45 and golden `1848565296` unchanged. |

## 6. Remaining honest debt

- `PlayerAnimRuntime` animation clip fallback is not a full `CAnimBlendAssociate`
  / entity animation callback graph: no weapon-block clips exist in loose
  `ped.ifp` (no reload clip), shot-triggered restart uses running/expiry check
  rather than exact animation callback frames, and root motion/translation
  blending of clips is still the prior AnimManager output.
- PedIK skeleton basis is explicit approximation (no live `PedModelInfo` bone
  transforms); `PlayerPed` still lacks `PedIK` fields/`ped_update_*_ik` CPed
  wrappers; IK apply is visual pose only (no crosshair/aim gating from IK
  convergence).
- target/aim scan is a single camera ray (no auto-aim, no target pools, no
  multiple vehicles/peds/objects beyond explicit `GameplayTarget` list);
  no target hit per-pellet/explosion/projectile; melee target hit uses 3 m
  heuristic rather than per-weapon reach; no bullet/rocket simulation routing
  to target/vehicle damage (only `WeaponRuntime` hook/effect bookkeeping for
  those fire types).
- Vehicle damage only applies `vehicle_inflict_damage` health/gates; result
  `set_on_fire`/`exploded`/`set_status` and Automobile damage manager/door
  parts/visual damage are not applied; drive-by fire does not apply target
  damage outcome and has no drive-by animation/weapon model.
- Timed vehicle transitions freeze player control and don't interpolate player
  position to the door; player is hidden in-vehicle (seat clip not rendered in
  car); exit animation not visible until `freeroam`/play path extended; no
  door animation/lock/collision.
- Player death/respawn has no full wanted/ambulance/health pickup/inventory
  rules; play respawn re-equips only Colt45; fall damage is a heuristic; no
  player damage from vehicles/NPCs/environment in play besides fall.
- IK targets / gameplay hook logs are explicit; audio/particles/objective
  events are captured in `WeaponHooks`/`PlayerHooks` arrays and counters but
  not routed to live audio/effects/renderer (still out of scope as before).
- Freeroam rendered frames/poses change due IK + faithful animation selection,
  but gameplay hash verified unchanged; no pixel hash golden exists.
- `run_freeroam.py` full wrapper exceeded 900 s shell timeout during final
  scenario replay; all suites passed individually and direct scenario +
  `verify_freeroam.py` 79/79 passed. Reproduce with a longer timeout or run
  scenario/verify directly.
