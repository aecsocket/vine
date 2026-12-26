# REVC_FREEROAM_PLAYER — on-foot player locomotion/actions + shooting

Workstream: free-roam on-foot player (`revc/peds/ped.vi`, `revc/weapons/weapon.vi`) for the
reVC Vine port. Owned files:

- `vine-city/revc/weapons/weapon.vi` — real `weapon.dat` parser, weapon inventory,
  hitscan/melee firing, deterministic spread, ammo/reload/cooldown.
- `vine-city/revc/peds/ped.vi` — `PedInput`, `PlayerPed`, `PlayerEvents`,
  camera-relative on-foot locomotion (walk/run/sprint/crouch/jump/aim),
  collision, shooting/melee integration, vehicle enter/exit hooks.
- `vine-city/experiments/revc-slice/tests_weapon.vi`
- `vine-city/experiments/revc-slice/tests_ped.vi`
- this note.

Status: **implemented and passing** against synthetic collision worlds
(see Verification). All library code is pure: no `&IO`, no host paths, no
`Buffer::from_file` in `revc/`; tests load `data/weapon.dat` via
`Buffer::from_file`. No host RNG, no globals/threads; fixed-step explicit state.

## Source mapping

Read-only references used:

- `reVC/src/weapons/WeaponType.h` — `eWeaponType` (0..36 order), weapon slots
  0..9, fire types, weapon states.
- `reVC/src/weapons/WeaponInfo.h/.cpp` and
  `gtavc/data/weapon.dat` — 26 columns: name, fire type, range, firing rate,
  reload, ammo (`m_nAmountofAmmunition`), damage, speed, radius, lifespan,
  spread, fire offset xyz, anim name, anim loop start/end/frame fire, anim2
  loop start/end/frame fire, anim breakout, model id, model2 id, flags
  (hex), weapon slot. Anim times stored in seconds (raw/30). Preserved both
  raw frames and converted seconds for diagnostics. `CWeaponInfo::
  LoadWeaponData` firing-rate override reproduced with F32 arithmetic:
  if `animLoopEndRaw < 98 && type != FLAMETHROWER && !IsShotgun(type)` then
  `firing_rate = trunc((anim_loop_end - anim_loop_start) * 900)`; this yields
  Colt45=210, Python=629, Uzi=59, m4=89, Sniper=89, Chainsaw=899, etc.
  Shotguns keep 250. `anim_to_play` mapped to `AssocGroupId` names from
  `AnimManager.cpp` (`colt45`=14, `shotgun`=15, `uzi`=18, `rifle`=19,
  `baseball`=10, `knife`=9, `unarmed`=7, `man`=0, ...).
- `reVC/src/weapons/Weapon.h/.cpp` — `CWeapon` state (`m_nAmmoInClip`,
  `m_nAmmoTotal`, `m_nTimer`, `m_eWeaponState`), `Reload`, `Fire`,
  `FireInstantHit`, `FireShotgun` pellet fan (Shotgun/Spas12 3 pellets/9deg,
  Spas12 6deg, Stubby 5 pellets/18deg); `IsShotgun`.
- `reVC/src/peds/PlayerPed.h/.cpp`, `Ped.h/.cpp` — movement states/speeds,
  `PlayerControlZelda` camera-relative input (`PAD_MOVE_TO_GAME_WORLD_MOVE`),
  `CalculateNewVelocity` heading rate 15 deg/frame, sprint stamina 150,
  `SetJump`/`FinishLaunchCB` (`ApplyMoveForce(0,0,8.5)` on 70 kg mass),
  `Physical.h` `GRAVITY 0.008`, `FEET_OFFSET` context, `DuckJustDown`,
  `GetSprint`, `GetWeapon`, `GetTarget`, `CycleWeapon*JustDown`.
- `reVC/src/core/Pad.h/.cpp` — default mode-0 controller mapping and
  stick/dpad blend (`GetPedWalkLeftRight/UpDown`, `JumpJustDown`,
  `GetSprint`, `GetTarget`, `GetWeapon`, `CycleWeapon*JustDown`,
  `ExitVehicleJustDown`).

## API summary

### `#revc::weapons::weapon`

Types:

- `WeaponInfo` (all parsed columns + `weapon_type`, `anim_group`,
  `model_id`/icon via `weapon_info_icon_id`).
- `WeaponDB { entries }`, `WeaponSlot { weapon_type, clip_ammo,
  reserve_ammo, owned }`.
- `WeaponState { current_slot, weapon_type, clip_ammo, reserve_ammo,
  cooldown_ms, reload_ms, state, aiming, rng_seed, shot_counter,
  melee_cooldown_ms, slots }`.
- `ShotResult { fired, hit, hit_point, normal, distance, surface, model,
  fired_weapon, ammo_after, reserve_after, cooldown_ms, damage, melee,
  reload_started, hit_count, pellet_count }`.

Constants: all 37 `WEAPONTYPE_*` in `WeaponType.h` order, aliases
`WEAPONTYPE_PISTOL=COLT45`, `WEAPONTYPE_SMG=MICRO_UZI=UZI`,
`WEAPONTYPE_AK47=M4`; `WEAPONSLOT_*`, `WEAPON_FIRE_*`, `WEAPONSTATE_*`,
`WEAPONFLAG_*`, `ASSOCGRP_*`.

Parser/DB:

- `weapon_db_parse(&buf, len) -> WeaponDB` (stops at `ENDWEAPONDATA`, skips
  comments/blank lines, 37 rows in retail `weapon.dat`).
- `weapon_db_count`, `weapon_db_get`, `weapon_db_find_index`,
  `weapon_db_find(type) -> Option[WeaponInfo]`,
  `weapon_db_find_name(name) -> I32`, `weapon_db_find_by_name`,
  `weapon_db_info(type)` (fallback Unarmed like reVC),
  `weapon_type_from_name`, `weapon_type_is_shotgun`,
  `weapon_info_is_flag_set`, `weapon_info_is_melee`, `weapon_info_icon_id`.

State:

- `weapon_state_new()` (slot0 Unarmed owned, 10 slots).
- `weapon_state_give(&w,type,ammo,&db) -> slot` (reVC slot replacement /
  same-weapon ammo add / mergeable slots 4,5,6).
- `weapon_state_equip(&w,type,ammo,&db) -> Bool` (give + select).
- `weapon_state_select_slot`, `weapon_state_select_type`,
  `weapon_state_cycle_next`, `weapon_state_cycle_prev`,
  `weapon_state_set_ammo`, `weapon_state_ammo_total`,
  `weapon_state_set_aiming`, `weapon_state_set_seed`,
  `weapon_state_is_reloading`.
- `weapon_state_reload(&w,&db) -> Bool`, `weapon_state_update(&w,dt_ms,&db)
  -> reload_completed`.
- `weapon_fire(&w,&db,&collision_db,&collision_world,origin,aim_dir) ->
  ShotResult` (MELEE or INSTANT_HIT).
- `weapon_melee(...) -> ShotResult` (current melee weapon, or Unarmed punch
  fallback when holding a gun; separate `melee_cooldown_ms`, gun untouched).
- `weapon_state_current_info`, `weapon_state_is_type_melee`,
  `shot_result_none`.

### `#revc::peds::ped`

- `PedInput { move_x, move_y, run, sprint, jump, crouch, aim, fire, reload,
  next_weapon, prev_weapon, melee, enter_exit }`, `ped_input_default()`.
- `ped_input_from_pad(&pad) -> PedInput`.
- `PlayerPed { pos (feet), heading, velocity, health, armor, on_ground,
  crouched, state, action, move_state, stamina, max_stamina, in_vehicle,
  vehicle_handle, weapon, aiming, fire_cooldown_ms, melee_cooldown_ms,
  hit_flash, last_damage, move_speed, ... edge/pending flags }`.
- `PlayerEvents { shot, fired, hit, hit_point, normal, surface, model,
  damage, fired_weapon, ammo_after, reserve_after, jumped, landed,
  landed_speed, melee, melee_hit, reload_started, reload_completed,
  weapon_switched, weapon_type, crouched_changed, aiming, entered_vehicle,
  exited_vehicle, hit_wall, action }`.
- `player_new(spawn_pos, heading, &weapons)`, `player_set_pos`,
  `player_forward`, `player_enter_vehicle(&p,handle) -> Bool`,
  `player_exit_vehicle(&p,pos,heading) -> Bool`,
  `player_take_damage`/`player_apply_damage` (armor then health, hit_flash,
  dead state), `player_update_on_foot(&p,&input,camera_heading,&collision_db,
  &collision_world,&weapons,time_step) -> PlayerEvents`.
- `player_events_empty()`.

Constants for state/action/move: `PED_STATE_*`, `PED_ACTION_*`, `PEDMOVE_*`,
speeds/turn/jump/collision constants.

## Mapping / equations

### Units & time base

`time_step` matches reVC `CTimer::ms_fTimeStep` and the vehicle/collision
workstreams: 1.0 = one 50 Hz game frame (20 ms); 50/30 at 30 Hz. Player
velocities are GTA game units per frame (`pos += velocity * time_step`).
Weapon timers are milliseconds; `player_update_on_foot` passes
`dt_ms = time_step * 20.0` to `weapon_state_update` and advances
cooldowns/reload before actions. Relative timers (remaining ms) are stored
instead of reVC absolute `m_nTimer`, so state is deterministic and independent
of a global clock.

### Heading/camera convention

Heading 0 faces +Y; forward = `(-sin(h), cos(h), 0)`, right =
`(cos(h), sin(h), 0)` — same as `math::vec3_heading`, `mat4_set_rotate_z`, and
`vehicle.forward`. `camera_heading` passed to `player_update_on_foot` uses the
same convention as entity heading: the camera's look direction. Note reVC's
`TheCamera.Orientation` is `atan2(forward.x, forward.y) = -heading`; camera
integration must pass the camera **heading** (or negate Orientation), not the
raw reVC Orientation value.

Camera-relative input: normalize `(move_x, move_y)` to unit direction, scale
strength `min(magnitude,1)`; world direction =
`right * norm_x + forward * norm_y`. Forward with camera_heading h moves along
`(-sin h, cos h)`. Heading target for moving = `atan2(-dir.x, dir.y)`; for
aiming = camera_heading. Smooth turn clamps to `0.2617994 rad * time_step`
(15 deg/frame, `Ped.cpp m_headingRate`).

### Movement speeds / acceleration

- Walk 0.10, run 0.17, sprint 0.22 game units/frame (matching reVC animation
  velocity constants ~0.10/0.17/0.22 from `CalculateNewVelocity`).
- Crouch x0.5; aiming x0.35 of walk (`WALK_SPEED * AIM_SPEED_FACTOR`) and
  faces camera; sprint requires not crouched, on ground, stamina > -150.
- Planar velocity is accelerated toward desired velocity by
  `MOVE_ACCEL 0.02 * dt` (0.03 decel to zero; x0.25 air control), giving a
  smooth ~0.4-0.6 s ramp to terminal speeds. Not instant velocity.
- Stamina: sprint drains `time_step` (UseSprintEnergy), restore
  `restore * time_step * 0.5` where restore=0.3 running, 1.0 otherwise,
  clamped to [-150, 150].
- `move_state`: `PEDMOVE_STILL` idle, `WALK`, `RUN`, `SPRINT`; `action`:
  idle/walk/run/sprint/crouch/aim/fire/melee/jump/fall/reload/in_vehicle/dead.

### Jump / gravity / ground

- Jump impulse `JUMP_SPEED = JUMP_FORCE / PED_MASS = 8.5 / 70 = 0.12142857`
  per frame (reVC `ApplyMoveForce(0,0,8.5)` with 70 kg ped mass); on rising
  frames gravity subtracts `0.008 * time_step`, fall speed clamped to 1.5.
- Jump edge is latched from `PedInput.jump` rising edge; held jump does not
  re-jump. Crouch cancels on jump/sprint/air.
- Ground probe: `collision_world_ground_z(x,y, from_z = new_z + 0.2,
  max_drop = 0.2 + snap_down)`; snap_down=0.2 while grounded (20 cm step
  up/down tolerance), 0.02 while airborne (so rising jumps are not snapped
  back and landing occurs when the next step reaches the ground). Landing
  sets `pos.z = gz`, `velocity.z = 0`, `on_ground = true`, emits
  `landed=true` and `landed_speed=-vz_before`. Walking off a ledge sets
  `on_ground=false` and starts gravity.

### Wall collision

- Player represented as an upright capsule/sphere radius `0.4`, center
  `pos.z + 0.9` standing / `+0.5` crouched (feet `pos`).
- Horizontal move uses `collision_world_line` from old center along motion
  direction with probe length `step_len + radius + 0.005 + 0.001` so small
  steps that stay on the safe side of the wall still detect a wall within the
  capsule radius. The collision normal is oriented outward against motion
  (robust to either sign from the V0 synthetic stub), the desired position is
  projected onto the safe half-space `dot(pos - hit.point, n) >= radius +
  0.005` (preserves tangential sliding), and velocity into the wall is
  removed. Then `collision_world_sphere` iterated up to 3 times pushes out
  remaining horizontal overlaps; mostly-vertical normals (`|n.z| > 0.7`) are
  ignored because grounding is handled by `ground_z`. `events.hit_wall` is
  set when a wall line/sphere contact occurs.
- Grounding/step-up uses only `collision_world_ground_z`; ceilings/slopes and
  capsule shape deformation are deferred.

### Weapon state / firing equations

- Inventory is reVC's 10 slots. `WeaponSlot` holds `(type, clip_ammo,
  reserve_ammo, owned)`; `WeaponState` mirrors the active slot into
  `weapon_type/clip_ammo/reserve_ammo` and keeps `slots` authoritative.
- Ammo interpretation: `clip_ammo + reserve_ammo` equals reVC's
  `m_nAmmoInClip`+unloaded rounds. `weapon_state_give(type, ammo)` treats
  `ammo` as total rounds: `clip=min(total, capacity)`, `reserve=total-clip`.
  Firing subtracts 1 from clip only (total drops 1); reload moves
  `min(capacity-clip, reserve)` into clip. This is algebraically equivalent
  to reVC decrementing both `m_nAmmoInClip` and `m_nAmmoTotal` and refilling
  from `m_nAmmoTotal`, while exposing a conventional reserve field for HUD.
- Firing blocked when `reload_ms > 0` or `cooldown_ms > 0` or clip==0
  (unless reserve>0 starts a reload and returns `fired=false,
  reload_started=true`). INSTANT_HIT consumes 1 round, sets
  `cooldown_ms = firing_rate` (ms), traces from `origin` along normalized
  `aim_dir` to `origin + dir * range`, returns first box hit point/normal/
  surface/model/distance and `damage = info.damage` (miss: hit_point=trace
  end, normal 0, damage 0).
- Shotgun rows fan `3` pellets over 9 deg (Spas12 3 over 6 deg, Stubby 5 over
  18 deg) around aim yaw using fixed deterministic offsets (no RNG); each
  pellet traces independently, `damage = info.damage * hit_count`,
  `hit_count`/`pellet_count` reported. Representative hit fields are the
  nearest hit. (All retail instant-hit rows have spread column -1.0, so
  ordinary hitscan is exact zero-spread; positive spread rows use a small
  deterministic LCG `rng_seed` in `WeaponState`.)
- After a shot, if clip hits 0 and reserve > 0 and reload>0, state becomes
  RELOADING and `reload_ms = info.reload` (auto-reload, matching reVC
  last-round behavior); if both empty, state OUT_OF_AMMO. `weapon_state_update`
  decrements cooldown/reload and completes reload (returns true on completion).
- Melee: no ammo consumption, cooldown = info.firing_rate (Unarmed 250 ms,
  Bat 450, Knife/others 250; fallback 250), range = info.range (Unarmed 2.4,
  Bat 2.0, Knife 1.8), damage = info.damage (Unarmed 8, Bat 21). Trace is
  line first (`collision_world_line`), then sphere fallback at range end for
  glancing contacts (requires non-ground wall-ish normal and point distinct
  from probe center to avoid false ground hits). Explicit `weapon_melee`
  while holding a non-melee gun punches with parsed Unarmed row and separate
  `melee_cooldown_ms` so the gun's clip/cooldown are untouched.
- Deferred fire types: PROJECTILE/AREA_EFFECT/CAMERA return `fired=false`,
  consume no ammo/cooldown.

### Player action flow (`player_update_on_foot`)

1. If `in_vehicle`: consume pending `entered_vehicle` once, return no-op
   events (no movement/weapon/timers). (The hook itself sets state, action,
   velocity zero, pending flag.)
2. Consume `exited_vehicle` pending flag; if dead return dead event; if
   time_step<=0 return.
3. `dt_ms = time_step*20`; weapon cooldown/reload update, mirror
   `fire_cooldown_ms`/`melee_cooldown_ms`, decay `hit_flash`.
4. Edge-detect jump/reload/next/prev (melee uses held/cooldown; weapon melee
   cooldown gates). `next_weapon`/`prev_weapon` call cycle functions.
   `reload` calls `weapon_state_reload`.
5. `aiming = input.aim && (info.flags & CANAIM)!=0`; unarmed/no-CANAIM
   weapons do not aim.
6. Crouch held when on ground and not sprint/jump; clears on sprint/air.
7. Heading/target speed/velocity smoothing/stamina; jump edge sets vertical
   impulse.
8. Gravity -> horizontal wall sweep/projection + sphere push -> ground_z
   snap/landing -> update `pos`, `move_speed`.
9. Aim/fire/melee: aim heading = camera_heading when aiming else p.heading;
   muzzle = `pos + aim_dir*0.25 + (0,0,1.35 standing / 0.85 crouched)`.
   `input.fire` fires current weapon (melee weapons melee via weapon_fire);
   `input.melee && !input.fire` calls `weapon_melee` (explicit punch/melee).
   Copy ShotResult into PlayerEvents.
10. Derive action/move_state (fire/melee/reload override sample; jump/fall
    when airborne; crouch/aim/walk/run/sprint/idle on ground), latch edges.

### Pad mapping (`ped_input_from_pad`)

Mode 0/reVC default controller layout; respects
`pad_are_player_controls_disabled` -> neutral input. Stick/dpad combine as
`CPad::GetPedWalkLeftRight/UpDown` (modes 0/2 blend analog stick with half
dpad; 1/3 stick only), normalized `raw / 128` clamped [-1,1] (covers PC
temp pads ±128 and PS2 ±32767).

- move_x/move_y: left stick/dpad, +x right, +y forward (dpad_up positive).
- run: true automatically when stick magnitude > 0.5 (walk at half/less).
- sprint: Cross (mode 0/1/3) / Circle (mode 2) — `CPad::GetSprint`.
- jump: Square just-down (`CPad::JumpJustDown`).
- crouch: LeftShock held (reVC `DuckJustDown` toggles; held here).
- aim: `CPad::GetTarget` (RightShoulder1 mode 0/1/2, LeftShoulder1 mode 3).
- fire: Circle (mode 0/1), Cross (mode 2), RightShoulder1 (mode 3) —
  `CPad::GetWeapon`.
- melee: same trigger as fire (reVC unarmed/melee uses attack button);
  PlayerPed prioritizes `fire` when both set.
- reload: Select just-down (deviation: VC auto-reloads, no dedicated button).
- next/prev weapon: RightShoulder2 / LeftShoulder2 just-down
  (`CycleWeaponRightJustDown`/`LeftJustDown`).
- enter_exit: Triangle just-down (`ExitVehicleJustDown`); on-foot handler
  ignores `enter_exit` because vehicle lookup/enter is via explicit hooks.

### Vehicle hooks/events

`player_enter_vehicle(&p, handle)` sets `in_vehicle=true`, handle, state/action
in-vehicle, zeroes velocity/move_speed, clears crouch/aim/on_ground and sets a
pending `entered_vehicle` flag; returns false if already in vehicle/dead.
`player_exit_vehicle(&p, pos, heading)` sets in_vehicle=false, handle=-1,
places pos/heading, zeroes velocity/stance, sets state on-foot/action idle and
pending `exited_vehicle` flag; returns false if not in vehicle. The next
`player_update_on_foot` consumes the pending flag into `PlayerEvents`; while
in vehicle it otherwise does no work (so `entered_vehicle` appears once on the
first post-enter update and subsequent updates are true no-ops). After exit,
`exited_vehicle` is reported on the first on-foot update, which also resumes
normal locomotion/ground snap on that frame.

## Alternatives considered (and rejected/deferred)

- **Weapon parser**: custom byte scanner vs `#librw::gta::text` helpers.
  Selected `buffer_lines` + `fields_of_line` + local `parse_f32/i32`/hex
  helper, matching existing handling.cfg parser; rejected hand-rolled scanner
  to avoid duplicate whitespace logic. Kept all 26 columns rather than only
  gameplay subset so future HUD/anim code can use model/anim ids.
- **Parser error behavior**: reVC `FindWeaponType` silently maps unknown names
  to Unarmed and overwrites row 0. We preserve reVC mapping for
  `weapon_type_from_name`, but `weapon_db_parse_row` stores the file row's
  parsed type; tests verify all 37 rows. Malformed/short rows are skipped
  (defensive, not in retail data). Rejected throwing/error returns because
  parser API returns `WeaponDB` value and mirrors existing handling parser.
- **Ammo model**: direct reVC `m_nAmmoTotal` (including clip) with a derived
  reserve getter vs explicit `clip_ammo`/`reserve_ammo` fields. Selected
  explicit fields because requested `WeaponState` includes both and reload/
  ammo-after tests are clearer; exact equivalence documented above. Rejected
  storing only total because HUD/reload semantics need clip vs reserve.
- **Timers**: absolute millisecond deadlines like reVC `m_nTimer` vs relative
  remaining cooldown/reload ms. Selected relative timers + `weapon_state_update
  (dt_ms)` because library is pure/no global clock; rejected absolute because
  caller clock injection would bloat API and tests. Trade-off: caller must
  advance state each frame (player does; tests call update explicitly).
- **Spread/RNG**: host RNG (forbidden), per-shot hash, or explicit LCG state.
  Selected zero spread for retail instant-hit rows (spread column -1) and a
  small 16-bit LCG (`rng_seed` in WeaponState, explicit setter) for positive
  spread values; shotgun fan uses fixed angular offsets (no RNG). Rejected
  deterministic counter-seeded hash because it cannot be reseeded/tested
  explicitly and reVC's own aim inaccuracy depends on player movement/stats
  not in V0 scope. Note aim-inaccuracy accumulation (`m_fAttackButtonCounter`)
  and player accuracy model are deferred; hitscan is exact when aiming.
- **Shotgun pellets**: single ray vs reVC 3/5 pellet deterministic fan.
  Selected pellet fan with aggregate damage and hit_count because it matches
  shotgun behavior and is deterministic; rejected random pellet cone due
  determinism requirement; rejected single-ray as less faithful. Known
  simplification: fan is horizontal-only (no vertical pellet spread) and
  damage is `damage * hit_count` (reVC applies damage per pellet hit).
- **Projectile/area/camera fire types**: approximating as instant hitscan vs
  full projectile/area simulation vs no-op stub. Selected no-op with no ammo
  consumed and explicit documentation; rejected hitscan approximation because
  wrong damage/pickup/splash semantics; rejected projectile simulation as out
  of scope for this pass (deferred). Tests assert they do not fire/consume.
- **Melee collision**: line only vs line + sphere fallback. Selected line
  first then sphere fallback for glancing contacts, rejecting pure line
  because fists/bat have finite radius; filtered sphere fallback to avoid
  ground-plane false positives (observed in the V0 synthetic collision stub,
  where capsule z clamp reported ground contact at probe height). New real
  collision capsule handles this cleanly; filter remains harmless.
- **Player position**: feet at `pos.z` vs reVC entity center offset by
  `FEET_OFFSET 1.04`. Selected feet-at-ground position because collision
  `ground_z` returns box/solid top and HUD/camera can place feet naturally;
  rejected center position because every ground/step check would need offset
  bookkeeping. Collision probes offset center by 0.9 standing / 0.5 crouched
  and muzzle by 1.35 / 0.85.
- **Time base/speeds**: world units/sec vs reVC game units per 50 Hz frame.
  Selected game units per frame with `time_step` in CTimer units, matching
  `vehicle.vi` and collision; rejected seconds-based speeds because it would
  require multiplying all reVC bullet/vehicle/collision rates and diverge from
  reference formulas. Trade-off: `player_update` called at 30 Hz with
  time_step=50/30 scales velocities/gravity correctly; timers use
  `time_step*20` ms.
- **Movement acceleration**: instant velocity vs reVC dimensionless
  `m_fMoveSpeed` blend ramp (0.07*timeStep) vs physical planar acceleration.
  Selected physical planar acceleration 0.02/frame^2 / decel 0.03 and air
  control 0.25 because the port tracks physical game-unit velocity directly;
  rejected instant snapping (feels/reads wrong in tests), rejected exact
  m_fMoveSpeed because that depends on animation blend state not ported.
- **Heading/camera sign**: matching reVC camera Orientation (`-heading`) vs
  entity heading convention. Selected entity heading convention for both
  player.hading and `camera_heading` to align with math/vehicle/collision and
  avoid sign confusion in tests; documented that camera module must convert.
  Rejected raw Orientation because it would make "forward" flip depending on
  caller.
- **Aiming**: full movement lock (reVC target lock for most weapons) vs slow
  movement/facing camera. Selected slowdown x0.35 + facing camera (and
  CANAIM flag gate) because task says "locks movement/slow"; rejected hard
  lock for all guns to keep free-roam playable and because no target lock-on
  implementation exists in V0; heavy-weapon/sniper lock deferred. Also
  omitted `WEAPONFLAG_CANAIM_WITHARM` arm aiming (no IK/anim; only CANAIM
  gates).
- **Crouch**: held-to-crouch vs timed toggle (reVC SetDuck 60000ms) or
  edge-toggled. Selected held because `PedInput.crouch` is a level and keeps
  PlayerPed state purely a function of current input/state; rejected implicit
  60 s timer/global. Pad helper maps LeftShock held; sprint/jump/air clear.
- **Jump timing**: reVC `SetJump` starts a jump-launch animation callback that
  applies force later; selected immediate impulse on edge. Rejected animation
  delay because no animation/callback system in V0; note pending.
- **Collision**: ground only / line sweep only / sphere only / hybrid.
  Selected hybrid: `ground_z` for feet, extended line projection for walls
  (prevents tunneling and small-step creep), sphere push fallback for
  overlaps/corners. Rejected ground-only (no walls), sphere-only (tunneling
  at speed), raw line stop (old-position clamp allowed creeping to wall face
  when steps were smaller than radius; fixed with plane projection onto
  `radius + margin` safe half-space). Slopes, ceilings, stepping onto ledges
  >0.2, ped-vs-ped/vehicle push, fall damage, ragdoll, swimming/climbing are
  deferred.
- **Vehicle enter/exit events**: callbacks / return events directly from hooks
  vs pending flags consumed by update. Selected pending flags because hooks
  have no `PlayerEvents` return and requirement says in-vehicle on-foot update
  is a no-op; first update after transition still reports the event without
  locomotion. Rejected hook-side mutation of last event (shared mutable state)
  and rejected doing full physics on enter/exit transition frame.
- **Damage/health**: fields only vs helper. Added `player_take_damage` /
  `player_apply_damage` (armor absorbs first, health clamps 0, hit_flash 200ms,
  dead state) for HUD integration; rejected full reVC damage/ragdoll/fall
  damage because out of scope.
- **Melee cooldown source**: reVC melee uses reload timer (100ms) for
  `WEAPONSTATE_FIRING` gating while actual cadence comes from animation
  windows; selected parsed `firing_rate` (250-900ms) for melee cooldown so
  punch/bat cadence is sensible without animation timing; rejected 100ms
  reload timer (too fast/duplicate swings every 100ms). Shotgun keeps parsed
  `firing_rate` 250 and reload 450; shotguns also use 1-shell clip from data.

## Verification

Commands (run from worktree root after collision/hud modules compile):

```
./target/release/hivm vine-city/experiments/revc-slice/tests_weapon.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless

./target/release/hivm vine-city/experiments/revc-slice/tests_ped.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
```

Expected tails: `ALL_REVC_WEAPON_TESTS ok=true`, `ALL_REVC_PED_TESTS ok=true`.

`tests_weapon.vi` covers: parsing real `data/weapon.dat` (37 rows, all enum
types, name lookup, Colt45 30 range/210 rate/450 reload/17 ammo/25 damage/274
model/0x680C0 flags/slot3/CANAIM+CANAIM_WITHARM, Shotgun 40/250/450/1/80/277/
0x20040/slot4/CANAIM no WITHARM, Uzi rate truncation 59, melee rows, Python/
Ruger/m4/Sniper/Rocket/FlameThrower/Camera fields, aliases); synthetic
ground/wall box hit point/normal-axis/surface/model/damage/ammo; cooldown
blocks immediate/partial then expires; explicit and automatic reload timing
(449ms pending, 450ms complete), full-clip/empty/out-of-ammo behavior; shotgun
3-pellet 240 aggregate and 1-shell auto reload; bat/unarmed melee hit/cooldown/
miss/out-of-range, punch-with-gun leaves pistol untouched, bat fire trigger;
give/equip/select/cycle next/prev skip empty, switch preserves ammo, give merge
refill; deferred fire types no-op; determinism of repeated pistol/shotgun and
seed setter; no NaN.

`tests_ped.vi` covers: pad mapping mode0 (stick, dpad blend, analog half
deflection, edge clearing, disabled controls); spawn invariants/ground settle;
camera-relative forward/strafe and camera heading; walk/run/sprint distances
and final speed/move_state/action/stamina drain; crouch enter/stand and slower
distance; unarmed aim not aimable, pistol aim slows/facing camera/backpedal;
jump launch velocity, gravity reduction, apex/landing speed/ground snap/edge
hold; wall collision stop at radius (~2.595 for wall y=3) and move away;
ground fall from z=0.8 landing; armor/health damage/death; shooting wall event
hit point y=5/muzzle z=1.35/surface/damage/ammo/cooldown/action, cooldown hold
block, fire after cooldown, aim-fire, reload start/complete events, weapon
cycle events, shotgun event; bat fire and explicit melee, unarmed punch,
punch-with-gun, melee miss and cooldown expiry; vehicle enter/exit hooks,
pending events once, in-vehicle no-op; deterministic 90-frame scenario repeat
(walk/jump/run+fire:crouch) and no NaN invariants.

### Development-time collision stub note (resolved)

While the collision workstream was landing its real `collision.vi`, early
local verification used a temporary copy of the V0 synthetic-box stub (the
collision file was never edited by this workstream). Observed stub quirks:
line hit normal pointed inward (helped us make wall projection orient the
normal against motion), and the old sphere capsule z clamp reported ground
contacts at probe height (helped us ignore vertical sphere normals / filter
melee sphere fallback). Both workarounds remain harmless with the real
collision module. `tests_weapon.vi` initially accepted either normal sign
while the stub was in place; it now asserts the contract's outward normal
`(0,-1,0)` for the wall-front hit (wall at y=5, ray +Y), and passes against
the landed real `collision.vi`.

Final status: **both suites pass against the worktree's current
`revc/collision/collision.vi`, `revc/renderer/hud.vi`, and all merged modules** (run at end of
workstream):

- `tests_weapon.vi`: exit 0, 60 `ok=true` checks, tail
  `ALL_REVC_WEAPON_TESTS ok=true`.
- `tests_ped.vi`: exit 0, 55 `ok=true` checks, tail
  `ALL_REVC_PED_TESTS ok=true`.
- Notable measured values from final runs: jump apex 0.86142838, landing
  speed 0.11857146, wall stop y=2.59500003 for wall front y=3 (radius 0.4 +
  margin 0.005), pistol hit point (0,5,1.35), shotgun 3-pellet damage 240,
  deterministic repeat fires 3/3 hits 3/3 jumps 1/1 lands 1/1 final y
  5.59499979.

## Limitations / deferred

- Projectile weapons (Grenade, Molotov, TearGas, Rocket, RocketLauncher,
  Detonator variants), FlameThrower AREA_EFFECT, Camera; Minigun spin and
  Chainsaw continuous logic; no explosions/splash/area effects.
- Weapon models/animation playback (`m_animGroup` mapped/stored, not played),
  fire offset columns stored but muzzle uses fixed player height forward
  offset, aim-inaccuracy/attack-button-counter/duck-accuracy mechanics,
  lock-on targets and sniper/first-person camera modes.
- Driver/drive-by shooting (`FireFromCar`) and vehicle weapon storage; in
  vehicle on-foot update is no-op.
- Player animation state machine/reload/landing anims, weapon switching
  timers (switch is immediate), stamina max progression (`m_fStaminaProgress`)
  and exhaustion idle/camera effect (stamina min gate only).
- Ragdoll/fall damage/hit reactions/ped hitboxes or target peds; shots only
  raycast collision world solids (synthetic boxes or placed COL), no entity
  hit detection/health application to other peds/vehicles.
- Ped-vs-ped/vehicle collision response, moving platforms/slopes/ceilings,
  step up >0.2, swimming/climbing/carjacking, NPC AI.
- Host input/mouse/gamepad events and key bindings beyond `Pad` mapping;
  reload control is a documented deviation (Select).

## Follow-up: player pose (screenshot review)

Player.dff bind pose is a flat Y-up T-pose; rendering it without an animation
made the player look tiny/squat. Added `librw/animation/ifp.vi` IFP reader +
`scene::rig_pose_from_ifp`, and `freeroam.vi` now applies real `ped.ifp`
`IDLE_stance` / `IDLE_armed` poses with a `+1.014735` feet-to-ground lift.
Posed skinned bbox: `0.643 x 0.388 x 1.835`, feet z `-1.014735` -> standing
1.835 m tall. Checked by `tests_assets.vi` and new screenshots. See
`slop/REVC_FREEROAM.md` for alternatives (static rotation/T-pose, hard-coded
bones rejected; locomotion blend graph deferred).
