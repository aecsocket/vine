# REVC_PARITY_FIX_R3_PLAYER_WEAPON — round-3 PlayerPed + weapon runtime parity

Date: 2026-12-27
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-r3-player-weapon`
Branch/base: `exp/revc-fix-r3-player-weapon` @ `exp/revc-parity` `b7cc86c5`
Reference: `vine-city/references/reVC` (`src/peds/PlayerPed.{h,cpp}`, `src/peds/Ped.{h,cpp}`, `src/peds/PedFight.cpp`, `src/peds/PedAI.cpp`, `src/weapons/Weapon.{h,cpp}`, `src/weapons/WeaponInfo.cpp`, `src/peds/Ped.h` animation helpers, `src/animation/AnimationId.h`, `src/animation/AnimManager.h`, `src/audio/soundlist.h`), read-only.

Scope implemented in pure Vine only under owned files:
`vine-city/revc/peds/player_ped.vi`, `revc/weapons/weapon.vi`,
`revc/weapons/weapon_info.vi`, `experiments/revc-slice/tests_ped.vi`,
`tests_weapon.vi`, `tests_parity_peds.vi`,
`tests_parity_weapons_objects.vi`.
No reference/control/renderer/vehicle/collision/core/play/freeroam/runtime_bridge
file was edited. Existing APIs/wrappers and defaults retained.

## 1. Summary

| Area | Status | Main changes |
|---|---|---|
| PlayerPed ProcessControl-equivalent update | Ported library path (additive) | `PlayerControlContext`, `PlayerHooks`, `PlayerAnimSelection`, `player_process_control` with explicit input/camera/target/collision/weapon-runtime/animation/hook context; `PlayerPed` extended with explicit ped state/action/anim/target/stamina/attack/vehicle/damage/objective fields. Legacy `player_update_on_foot` kept intact for play/freeroam/slice compatibility. |
| Animation/action feed | Ported library API | `ProcessAnimGroups` mapping + PC mouse strafe groups; `SetRealMoveAnim`/`SetAttack`-style base/overlay selection for armed/unarmed, fire, crouch fire, melee, reload/crouch reload, throw, detonate, jump/fall/land, duck; `PlayerAnimSelection` + change hooks exposed for runtime_bridge/play integration (not wired there by ownership). |
| Weapon runtime | Expanded | `CWeapon::Fire` READY/FIRING state gate, `CWeapon::Reload` semantics, melee `MELEE_MADECONTACT` transitions, `HasWeaponSlot`/slot type/owned helpers, per-slot timer/state-preserving exact switch, fast reload (reload/4) on runtime fire, detonator-grenade grants/selects detonator, rocket seek-target <=8 m gate, sniper gunshot event hook, `IsType2Handed`. |
| Player damage/respawn/vehicle/objective hooks | Ported library API | Player damage gates (`can_be_damaged`, fireproof vs fire, armour/health timestamps, PED_DIE -> PED_DEAD after 4000 ms), respawn reset, objective setters/hooks, vehicle passenger/driver seat + timed enter/exit transition states + drive-by weapon store/restore, audio/event/animation/objective/camera cue logs. |
| Tests | Added | 4 suites extended; see Verification counts. |

## 2. PlayerPed (`revc/peds/player_ped.vi`)

### 2.1 Extended state and context (`PlayerPed.h` fields)

Appended explicit fields to `PlayerPed` with compatibility defaults:
`handle`, `selected_slot` (m_nSelectedWepSlot), `ped_state`/`prev_ped_state`
(CPed `PedState`), `anim_group` (m_animGroup), `prev_anim_*`, `walk_angle`
(m_fWalkAngle), `stamina_progress` (m_fStaminaProgress), `attack_button_counter`
(m_fAttackButtonCounter), `have_target_selected` (m_bHaveTargetSelected),
`is_attacking` (bIsAttacking), `point_gun_at`/`has_lock_on_target`/
`target_*`, `crouch_when_shooting`/`duck_timer_ms`, `weapon_accuracy`
(m_wepAccuracy), `gun_spin_speed` (m_fGunSpinSpeed), `pad_down_pressed_ms`,
`speed_timer_ms`/`speed_timer_flag`, `can_be_damaged`, `fireproof`,
`last_armour_loss_time`/`last_health_loss_time`, `objective`/`prev_objective`,
`vehicle_seat`/`vehicle_target_handle`/`vehicle_transition_*`,
`stored_weapon` (m_storedWeapon), `dying`/`death_time_ms`, `mouse_3rd`/
`can_strafe_mouse`, `land_anim_ms`, `camera_weapon_mode`.
All existing field names/types and `player_new` defaults stay compatible.

New explicit hook/event records replace globals/pools/audio:
- `PlayerAudioHook { sound, arg, volume, pos }`,
  `PlayerEventHook { kind, handle, weapon_type, value, pos }`,
  `PlayerAnimHook { group, base_anim, overlay_anim, overlay_group, blend_delta, armed }`,
  `PlayerHooks { audio, events, anims, objectives, camera_modes }` with
  `player_hooks_*` push helpers.
- Event kinds `PEH_*`: weapon switch, reload start/done, fire, melee, jump,
  land, crouch toggle, vehicle enter/exit, death, respawn, target, camera mode,
  objective, anim change, aim.
- Constants `PED_STATE_ENTER_VEHICLE/EXIT_VEHICLE`,
  `PED_ACTION_ENTER_VEHICLE/EXIT_VEHICLE/DIE`, `PLAYER_SEAT_DRIVER/PASSENGER`,
  `PLAYER_STORED_WEAPON_NONE`, `PEH_CAMERA_MODE_*`.
- `PlayerEvents` also gained extended fields (`ped_state`, `anim_group`,
  weapon switch from/to, reload weapon, attack counter, target selected,
  objective, seat, transition complete flags, died/respawned, camera mode
  changed, exhausted); defaults preserve legacy tests.
- `PlayerControlContext` carries `PedInput`, camera heading/mode/pose/FOV/
  aspect/chair multipliers/3rd-person-mouse/1st-person-weapon/can-strafe flags,
  `time_ms`/`time_step`/`frame_counter`, weapon-held/just-down, target-just-down,
  duck-just-down, controls-disabled, frenzy/attached/allow-change/fast-reload/
  infinite-sprint flags, and explicit target handle/pos/seek-distance/can-point.

### 2.2 ProcessAnimGroups (`PlayerPed.cpp:1158`)

`player_anim_group_for` / `player_anim_group` / `player_process_anim_groups`
implement:
- PC-strafe branch: `|walk_angle| >= 50deg && using_3rd_person_mouse &&
  can_strafe_or_mouse_control`; inner <=130deg -> left/right groups, else back
  groups, with rocket/chainsaw-class variants.
- Classic branch: RocketLauncher -> `PLAYERROCKET`; BaseballBat/Machete ->
  `PLAYERBBBAT`; Chainsaw/FlameThrower/Minigun -> `PLAYERCHAINSAW`; excluded
  1-handed list -> `PLAYER1ARMED`; otherwise 2-handed `PLAYER2ARMED` else
  `PLAYER`. (`weapon_type_is_2handed` added in `weapon_info.vi`.)
- Updates `p.walk_angle`/mouse flags/`p.anim_group`, emits `PEH_ANIM_CHANGE`
  when group changes.

### 2.3 SetRealMoveAnim / weapon action animation selection

`player_anim_select` returns `PlayerAnimSelection`:
- base locomotion: walk/run/runfast/idle; `IDLE_TIRED` + `ASSOCGRP_STD` when
  standing with stamina < 0 and not aiming.
- overlays: reload (`ANIM_WEAPON_RELOAD`, crouched-shooting
  `ANIM_WEAPON_CROUCHRELOAD` when `WEAPONFLAG_RELOAD`); melee
  (`ANIM_MELEE_ATTACK_START`, blend 1000 like `SetAttack`); firearms
  (throw -> `ANIM_THROWABLE_START_THROW`, `WEAPONFLAG_ANIMDETONATE` ->
  `ANIM_STD_DETONATE`, crouched `CROUCHFIRE` -> `ANIM_WEAPON_CROUCHFIRE`,
  `USE_2ND` + target selected -> `ANIM_WEAPON_FIRE_2ND`, else
  `ANIM_WEAPON_FIRE`); jump launch/fall/landing (`ANIM_STD_JUMP_LAUNCH`,
  `ANIM_STD_FALL`, `ANIM_STD_JUMP_LAND` for 400 ms after landing);
  crouch (`DUCK_WEAPON` when crouch-shooting else `DUCK_DOWN`).
- overlay group uses the weapon row `anim_group` for weapon actions and
  `ASSOCGRP_STD` for standard affects/jump/land/crouch.
Consumers (including `runtime_bridge.vi`, owned by another workstream) can use
this library API instead of ad-hoc selection; explicit note below.

### 2.4 ProcessWeaponSwitch (`PlayerPed.cpp:714`)

`player_process_weapon_switch` implements FIX_BUGS flow:
- blocked by frenzy/attached/point-gun lock/`allow_weapon_change=false`/
  lock-on/detonator;
- right cycle blocked in M16 1st-person (incl. runabout), sniper (incl.
  runabout), rocket launcher (incl. runabout), camera; left cycle blocked in
  non-runabout M16/sniper/rocket/camera (reference quirk preserved); right
  scans upward then falls back to Unarmed slot; left scans downward to Unarmed;
- spent-ammo check (non-melee and not held Minigun): blocks in M16/sniper/
  rocket camera modes; detonator + DetonatorGrenade in projectile slot picks
  projectile slot else scans current-1..Unarmed keeping Melee slot or slots with
  ammo (and projectile detonator-grenade rule);
- only switches when ped state is not ATTACK/AIM_GUN/FIGHT; leaves
  `PED_SNIPER_MODE`, clears camera mode, `MakeChangesForNewWeapon`-style exact
  slot select and CANAIM target clear, emits `PEH_WEAPON_SWITCH`.

### 2.5 CPlayerPed::ProcessControl-equivalent update

`player_process_control(&p, &ctx, &cdb, &cw, &weapons, &rt, &whooks, &hooks)`
implements:
- vehicle timed transitions (`PED_ENTER_CAR`/`PED_EXIT_CAR`,
  `player_vehicle_transition_step`), in-vehicle pending event/no-op;
- death state (`PED_DIE` -> `PED_DEAD` after 4000 ms using `ctx.time_ms`);
- weapon timer update (`weapon_state_update`), objective change hooks;
- duck toggle (`DuckJustDown`, 60000 ms timer, ClearDuck on re-press/sprint/
  jump/exit) and `crouch_when_shooting`;
- aim state (`WEAPONFLAG_CANAIM`, sprint gate, accuracy 95 vs 100);
- explicit target/lock-on: range + CANAIM_WITHARM gate, `point_gun_at`,
  `has_lock_on_target`, `MODE_SYPHON` camera hook, `WeaponRuntime` crosshair
  show/clear, movement disabled for non-arm-aim targeting;
- TargetJustDown special camera weapon mode for rocket/sniper/laser/M4/Ruger/
  M60/camera -> `PED_SNIPER_MODE` + `PEH_CAMERA_MODE_*`; release restores state
  and clears mode;
- movement: camera-relative input, heading turn rate, walk angle, speeds/
  acceleration/air control, crouch/aim factors, sprint heavy-weapon gate;
- stamina: UseSprintEnergy drain + `stamina_progress >= 500 -> max_stamina +10
  (cap 1000)`, restore 0.3/1.0 scaled, explicit infinite-sprint;
- jump edge (non-heavy, not already jumping), gravity, wall sweep/sphere push,
  ground snap/landing, landing event/audio/animation timer;
- attack button counter accumulation/decay and `have_target_selected`;
- fire dispatch through faithful `weapon_runtime_fire` with `WeaponFireCtx`
  built from player/muzzle/camera/target/attack-counter/fast-reload; explicit
  punch-with-gun path via `weapon_melee`; emits `PEH_FIRE`/`PEH_MELEE`, player
  audio cues and reload start hooks; default action/reload/fire/melee/jump/
  fall/crouch/aim/attack ped state;
- minigun spin speed up/down with MINIGUN_ATTACK/MINIGUN_2/MINIGUN_3 cues;
  chainsaw idle cue;
- speed timer flag (500 ms stationary threshold);
- output events and hooks for all state/animation/audio/objective/vehicle
  changes.

New helpers: `player_muzzle_position` (uses parsed `WeaponInfo.fire_offset`
through the player body matrix, fallback to old torso muzzle when offset is
zero — see debt), `player_enter_vehicle_seat`,
`player_enter_vehicle_with_weapons` (drive-by slot-5 store/restore),
`player_exit_vehicle_with_weapons`, `player_begin_enter_vehicle`,
`player_begin_exit_vehicle`, `player_vehicle_transition_step`,
`player_set_objective`, `player_clear_objective`, `player_inflict_damage`,
`player_respawn`.

Legacy `player_update_on_foot`/`player_enter_vehicle`/`player_exit_vehicle`/
`player_take_damage` remain unchanged in behavior/defaults; extended fields
are updated where safe. Play/freeroam continue to call the legacy APIs so
their deterministic outputs are unchanged.

## 3. Weapon runtime (`revc/weapons/weapon.vi`, `weapon_info.vi`)

Reference-derived additions:
- `weapon_type_is_2handed` exact `CWeapon::IsType2Handed` predicate.
- `WeaponSlot` now stores per-slot `state`, `cooldown_ms`, `reload_ms`,
  `aiming`; `weapon_state_store_active`/`load_active` persist them.
- `weapon_state_select_slot_exact` implements `MakeChangesForNewWeapon` slot
  switch (restores per-slot timers/state, refills
  `clip = Min(total, ammo)` like `MakeChangesForNewWeapon`, clears aiming for
  CANAIM rows). Legacy `weapon_state_select_slot` still resets timers for
  compatibility and now stores that reset state.
- `weapon_state_has_slot` (`CPed::HasWeaponSlot`: owned && type != Unarmed),
  `weapon_state_slot_type`, `weapon_state_slot_owned`,
  `weapon_state_select_type_exact`.
- `weapon_state_reload_now` implements `CWeapon::Reload`
  (`total==0` no-op; `clip = Min(total, ammo)`, reserve remainder).
- `weapon_state_update`: `MELEE_MADECONTACT -> READY` (CWeapon::Update first
  case), reload completion calls `Reload()` then sets READY.
- `weapon_fire` and `weapon_runtime_fire` enforce `CWeapon::Fire` state gate
  (`state == READY || FIRING`).
- `fire_melee_common` sets `MELEE_MADECONTACT` on contact, `FIRING` on miss
  (reference `Fire`/`FireMelee` states), preserving firing-rate cooldown
  adaptation.
- `WeaponFireCtx.fast_reload` and `reload/4` handling in runtime consume/empty
  reload and delegated instant-hit path (`CPlayerPed` fast-reload quirk).
- `weapon_runtime_fire`:
  - sniper/`LASERSCOPE` runtime fire registers `WKH_REGISTER_EVENT
    EVENT_GUNSHOT` for ped shooters;
  - `ROCKETLAUNCHER` blocks non-player launch with seek target distance <=8 m
    (reference `CWeapon::Fire` condition);
  - `DETONATOR_GRENADE` grants/selects Detonator (`weapon_state_give` 1 +
    select, ready) after firing, matching reference Fire case;
  - state gate and fast reload above.
- Existing projectile/shot/bullet/explosion/effect runtime retained unchanged
  otherwise; hook events captured in explicit `WeaponHooks`.

## 4. Integration hook note (for round-3 script-blip/blip/render owner)

`play.vi`/`freeroam.vi`/`runtime_bridge.vi` were intentionally not edited.
Library exposure ready for caller adoption:
- `player_process_control` + `PlayerControlContext` + `PlayerHooks` can replace
  `player_update_on_foot` + ad-hoc state; caller must supply `WeaponRuntime`/
  `WeaponHooks`, camera mode/pose/target, time_ms and collision world.
- `player_anim_select` returns base group/anim + action overlay/group/blend and
  is change-hooked (`PlayerHooks.anims`); `runtime_bridge.player_anim_select`
  currently uses its own helper and can switch to
  `revc::peds::player_ped::player_anim_select` when owned work starts.
- `player_process_weapon_switch`, `player_process_anim_groups`,
  `player_muzzle_position`, vehicle seat/timed transition APIs and damage/
  respawn/objective APIs are exported for integration/tests.
- `WeaponRuntime` fast reload/special rules are already used when callers
  build `WeaponFireCtx`; legacy `player_update_on_foot` keeps legacy behavior.

## 5. Alternatives considered (including rejected/deferred)

| Option | Idea / how it works | Verdict / reason |
|---|---|---|
| Rewrite `player_update_on_foot` in place to full ProcessControl | One path for everyone, existing callers auto-upgrade. | **Rejected** — slice V0/freeroam golden and existing play/freeroam/legacy test expectations depend on current simplified movement/muzzle/weapon semantics; task says preserve APIs/defaults and avoid editing play/freeroam. Added additive faithful API instead. |
| Put extended state in `Ped` (`ped.vi`) instead of `PlayerPed` | Reuse full CPed struct. | **Rejected/deferred** — `PlayerPed` is the public play API; Ped is a separate full-CPed port with different ownership. Duplicating player fields was less invasive than merging two state models now. |
| Use global Pad/Camera/World/player pools inside ProcessControl | Closer line-by-line reference. | **Rejected** — library purity forbids globals/raw IO; explicit `PlayerControlContext`/target/world params/`PlayerHooks` preserve testability/multi-world. |
| Direct per-slot timers in legacy `weapon_state_select_slot` | More faithful switching everywhere. | **Deferred to new exact API** — legacy callers/tests expect switch to reset timers; kept wrapper compatibility, added `weapon_state_select_slot_exact` and stored slot state. |
| Full animation association callback graph in PlayerPed | Drive `AnimManager` clips and hand-bone fire offsets directly. | **Deferred** — PlayerPed has no clump/rig binding in this library; exposed selection feed + hooks. `fire_offset` is transformed through body matrix as documented approximation rather than hand bone. |
| Muzzle offset using old fixed torso offset only | Preserve old outputs. | **Rejected for ProcessControl** — new path uses parsed `WeaponInfo.fire_offset`; legacy path keeps old muzzle for golden/tests. Bone transform remains debt. |
| Unify `PlayerHooks` and `WeaponHooks` | One hook log. | **Deferred** — existing weapon tests/API use `WeaponHooks`; separate logs avoid breaking weapon hook contracts; both feed explicit events. |
| Immediate death vs PED_DIE delay | Change legacy `player_take_damage` to 4 s dying. | **Rejected** — existing tests/scripts expect immediate DEAD via legacy; new `player_inflict_damage` models PED_DIE/PED_DEAD delayed with explicit time. |
| Timed vehicle enter/exit as only path | Replace immediate hooks. | **Rejected** — legacy tests/freeroam expect immediate transitions; added timed begin/complete alongside immediate hooks. |
| Full entity target search / lock-on scan | Port `FindWeaponLockOnTarget`/pool scan. | **Deferred** — explicit target context used (handle/pos/seek distance/can-point); world/ped pool integration left to caller. |
| Full CPed::InflictDamage/ragdoll/death anims | Port damage reactions. | **Deferred** — only player gates/timestamps/death timer/respawn hooks ported; no ped pool/wanted/havoc/death animation. |
| Fast reload globally in `weapon_state_reload` | Simpler. | **Rejected** — reference only applies `/4` in `CWeapon::Fire` auto reload for fast-reload player; kept manual reload unchanged for compatibility. |
| Keep `weapon_state_update` state machine unchanged | Avoid behavioral risk. | **Rejected for specific reference fixes** — added MELEE_MADECONTACT->READY and Reload-completion READY; existing tests pass. |

## 6. Remaining honest debt (C-1 still not fully closed)

PlayerPed:
- Still a simplified standalone player state machine; no live `CPed`/`PedIK`/
  `CAnimBlendAssociation`/clump callback graph. Animation selection feeds are
  data/hook outputs only; play/freeroam/runtime_bridge not migrated here.
- Movement/collision remains legacy planar acceleration + capsule/wall/ground
  sweep; no ped-vs-ped/vehicle collision, steep slopes/ceilings/step-up,
  swimming/drowning, ragdoll/fall damage, physical surface, stairs/evasion.
- `PlayerControlZelda` exact `m_fMoveSpeed` blend, weapon smooth-spray aim
  rotation, `PlayerControl1stPersonRunAround`, `PlayIdleAnimations`,
  `RunningLand`, evasive dive, obstacle melee, and target IK reach/angle are
  not ported; target selection uses one explicit target, not entity pools/
  switch targets/multi-target priority.
- `Mat4` fire offset is body-matrix approximated (hand bone/`TransformToNode`
  absent); first-person/sniper camera FOV/recoil/shake/DoBulletImpact not
  modeled; M16/sniper special fire dispatch still uses runtime hitscan/bullet
  paths rather than reference camera line-of-sight plus impact routing.
- Crouch uses DuckJustDown/timer/crouch-when-shooting flags; no CPed::Duck
  association check, WAITSTATE duck, or `ANIM_STD_DUCK_LOW` selection.
- Stamina progression/max cap modeled; exhaustion camera/time-scale/
  `PlayerExhaustion`, adrenaline, fatigue stats and exact frame ordering are
  not.
- Damage only player gates/timestamps/death timer/respawn hooks; no full
  CPed::InflictDamage/wanted/havoc/media/death animations, hit reactions,
  knockback, fall/drown/fire damage, or ped/vehicle hitbox routing.
- Vehicle entry/exit adds seat/timed states/drive-by weapon store/restore; no
  door open/close animation/locking, carjack/steal, enter/exit collision,
  boat/bike differences, or vehicle weapon model refs.
- Player audio/particle/objective hooks are explicit cue logs; not connected to
  AudioManager/DMAudio, Renderer, Scripts, Wanted or game loop. No footsteps/
  breathing/pain phrases; objective is hook state only.
- Legacy parser/reload deviations remain: reload button on Select retained;
  legacy held crouch and fixed muzzle preserved in `player_update_on_foot`.

Weapon:
- Per-slot timers/state are stored/restored by exact switch; legacy switch
  still resets timers. `weapon_state_give` retains legacy merge/refill rules
  rather than full `CPed::GiveWeapon` model refcount/shutdown semantics.
- Cooldown timers remain a deterministic adaptation (`weapon_fire` blocks on
  `cooldown_ms`); reference `CWeapon::Fire` mostly sets `m_nTimer` while
  animation/player control gates cadence, and `m_eWeaponState`
  FIRING->READY can occur before timer expiry.
- Melee remains line+sphere world trace with firing-rate cooldown; missing
  ped/vehicle melee collision, chainsaw continuous/audio cadence, second-swing
  animations, kickground, glass/fight-defend/events, damage impulses.
- Projectile/area/sniper runtime existed before this branch and was extended
  only for fast reload/detonator-grenade/rocket seek/sniper event; missing
  full DoBulletImpact entity damage/audio/particles, vehicle occupant checks,
  water splash, camera photo ped snapshot flags, 1st-person M16 path,
  `FireFromCar`/drive-by, chain-gun/muzzle/shell timing and model removal on
  throwables.
- Weapon effects hooks use legacy `weapon.vi` audio/particle IDs (e.g.
  SOUND_WEAPON_SHOT_FIRED=100) while PlayerPed uses real `soundlist` IDs
  (55); both are explicit cue logs, not live audio, and IDs remain to
  reconcile with AudioManager wiring.
- Animation integration is selection feed only; no weapon model/animation
  associations, shell/fire shell timing, or hand-bone transforms.
- `WeaponSlot` state fields are not serialized (save layout not extended).

## 7. Verification

Commands run from worktree root with
`export PATH="$HOME/.cargo/bin:$PATH"`:

- `cargo build --release --bin hivm`: passed (existing hivm warnings only).
- `tests_ped.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless`:
  **123 checks ok=true, 0 ok=false**, `ALL_REVC_PED_TESTS ok=true`
  (existing 64 legacy checks + 59 new `pc.*` checks: anim groups incl. strafe
  left/right/back/rocket/chainsaw, crouch toggle/timer/off, jump launch/land/
  overlay expiry/heavy block, stamina max/infinite sprint, fire/runtime/anim/
  hooks/release, reload start/completion/crouch fire/crouch reload, bat melee
  + punch-with-gun, minigun spin/decay/chainsaw idle, switch next/prev with
  per-slot timer restore/camera locks/point-gun/spent fallback/detonator
  fallback, vehicle passenger/timed enter-exit/drive-by store restore, damage
  armor/health timestamps/fireproof/can-be-damaged/dying/dead 4s/respawn/
  objectives, lock-on/crosshair/range clear, sniper/rocket camera modes,
  muzzle offsets, deterministic repeat/no-NaN).
- `tests_weapon.vi`: **74 checks ok=true, 0 ok=false**,
  `ALL_REVC_WEAPON_TESTS ok=true` (existing 60 + 14 `ext.*`: 2-handed table,
  has-slot/slot type/owned/usable, reload_now zero/partial/cap, state gate,
  melee contact state/recovery, exact switch timer preserve vs legacy reset,
  type exact select).
- `tests_parity_peds.vi`: **390 checks ok=true, 0 ok=false**,
  `ALL_REVC_PARITY_PED_TESTS ok=true` (existing 381 + 9 new `pcped.*`).
- `tests_parity_weapons_objects.vi`: **239 checks ok=true, 0 ok=false**,
  `ALL_REVC_PARITY_WEAPONS_OBJECTS ok=true` (existing 233 + 6 new `rt.*`:
  state gate, fast reload quarter, rocket seek distance gate, detonator
  grenade selects detonator, sniper gunshot event hook, melee contact state).
- `tests_parity_modules.vi`: **73 ok=true, `ALL_REVC_PARITY_MODULE_TESTS ok=true`**.
- `tests_runtime_integration.vi` (with kernel/provider/runtime_bridge libs):
  `ALL_REVC_RUNTIME_INTEGRATION ok=true`.
- `python3 vine-city/experiments/revc-slice/run.py`:
  **45/45 PASS**, `slice.golden_hash obs=1848565296 exp=1848565296` unchanged.
- `python3 vine-city/experiments/revc-play/run_play.py --headless
  --max-presents 4 --quick-launch ocean-beach`: `ALL_REVC_PLAY ok=true`,
  `play_first_frame pixels=58026 tris=43154 vis=84 status=0`,
  `play_end ticks=4 frames=4 ... key_dropped=0 mouse_dropped=0`.
- Purity boundary (`verify.py::check_boundary`): 5/5 PASS
  (`revc_files_present count=262`, no raw IO/kernel, no host reads, no shared
  mutable/threads, no placeholders).
- `python3 vine-city/experiments/revc-slice/run_freeroam.py`: exit 0,
  **76/76 PASS** (`verify_freeroam.py` `ok=True (76/76)`), all suites green
  including `tests_ped`/`tests_weapon`/`tests_runtime_integration`;
  `gameplay.golden_hash obs=1392906524 exp=1392906524` unchanged;
  `gameplay.shooting shots=4/4`, `enter=56 exit=211`, frames nonblank/distinct
  4/4. Golden/README updated? No — golden unchanged, no golden update needed.

Commit: local commit on `exp/revc-fix-r3-player-weapon` (no push).
