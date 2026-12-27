# REVC_PARITY_FIX_R2_PEDS_AUDIO — round-2 ped/audio parity fixes

Date: 2026-12-27
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-r2-peds-audio`
Branch/base: `exp/revc-fix-r2-peds-audio` @ `0db1578e`
Audit source: `slop/REVC_PARITY_AUDIT_ROUND2.md` (N-6, N-8, M-5/M-6/L-4 residuals)
Related notes: `slop/REVC_PARITY_FIX_PEDS_WANTED.md`,
`slop/REVC_PARITY_FIX_AUDIO_OBJECTS.md`, `slop/REVC_PARITY_PEDS.md`,
`slop/REVC_PARITY_AUDIO.md`.

All edits are pure Vine library/test code. Reference `vine-city/references/reVC`
was read-only. Public compatibility wrappers retained; new explicit context
APIs carry player/path/IK/reload state without globals or host IO.

---

## 1. N-6 — PedFight (`peds/ped_fight.vi`)

### 1.1 FightStrike objective-player filter (`PedFight.cpp:2085`)
- Added `PedFightContext(player_handle)` and
  `ped_fight_strike_with_context(...)` implementing the exact reference
  predicate `(m_pedInObjective != FindPlayerPed() || nearPed == FindPlayerPed())`
  using explicit handles. A non-player ped whose `ped_in_objective` is the
  supplied player handle no longer hits other nearby peds; the player victim
  is still allowed.
- Added `ped_fight_with_victim_with_context(...)` using the same explicit
  player handle through the strike path.
- Preserved existing `ped_fight_strike` / `ped_fight_with_victim` signatures as
  compatibility wrappers. They infer the player handle only when the victim is
  the player (documented limitation when a legacy caller needs to filter a
  non-player victim against an objective that is the player).
- Tests: `fight.strike_objective_player_filter`,
  `fight.with_victim_objective_player_filter` (blocked non-player victim +
  allowed player victim; with-victim path blocked).

### 1.2 SetAttack reload / partial-attack branches (`PedFight.cpp:268-315`)
- Added `PedSetAttackContext` with explicit `reload_anim_active`,
  `crouch_reload_anim_active`, `have_target_selected` (player
  `m_bHaveTargetSelected`) and `player_move_speed` (`m_fMoveSpeed`), plus
  `ped_set_attack_context_new()` defaults and
  `ped_set_attack_with_context(...)`.
- `ped_set_attack_with_context` now follows reference order:
  1. timer/wait/ducking early return;
  2. `WEAPONFLAG_RELOAD` + reload/crouch-reload association gate:
     non-player, non-`PED_ATTACK`, or player `have_target_selected` sets
     `is_attacking=false`, otherwise `is_attacking=true`, returns;
  3. unarmed/fightmode/brassknuckle branch;
  4. separate `WEAPONFLAG_PARTIALATTACK` moving/player branch
     (`IsPlayer() && move_speed >= 1.0 || move_state == WALK || RUN`) entering
     `PED_ATTACK` with `is_attacking=false` and `current_anim=20` hook;
  5. existing seek/aim/fire logic.
- Existing `ped_set_attack` remains a compatibility wrapper: it seeds
  `reload_anim_active` from `weapon_state_is_reloading(&p.pg2.weapons)` (the
  library's closest owned association analogue) and zero player move speed.
  Animation associations (`GetReloadAnim`/`GetCrouchReloadAnim`) and player
  target-selection remain explicit animation/player context inputs.
- Tests: `fight.set_attack_reload_blocks_nonplayer`,
  `fight.set_attack_reload_player_target_selected`,
  `fight.set_attack_partial_moving`,
  `fight.set_attack_partial_player_speed`.

### 1.3 InflictDamage player gates / havoc / timestamps
  (`PedFight.cpp:2661-2675,3063-3077,3129-3168`)
- Added `PedDamageContext` and `ped_damage_context_new()` (compatibility
  defaults: `can_be_damaged=true`, `fireproof=false`,
  `damaged_by_ped_type=-1`, handles `-1`, zero havoc/media/timestamps).
- Added `ped_inflict_damage_with_context(...)`; existing
  `ped_inflict_damage` calls it with a default context.
- Implemented reference ordering and behavior:
  - top-of-function havoc `+1` when `damaged_by_is_player_self` (attacker is
    `FindPlayerPed()`), attacker is not the victim, and `damage > 3.0`;
  - player victim gates before dying check: `can_be_damaged`,
    non-null attacker ped `PEDTYPE_GANG7`, and fireproof vs
    `WEAPONTYPE_FLAMETHROWER`/`WEAPONTYPE_MOLOTOV`;
  - `AnnoyPlayerPed(false)` temper bump for the player victim (temper < 52);
  - `time_last_armour_loss` on any non-drowning armour hit and
    `time_last_health_loss` whenever health impact is nonzero;
  - foot and in-vehicle death paths add `+10` havoc and `+5` media attention
    when `damaged_by_is_player` (reference player/player-vehicle kill check).
- Updated internal `ped_fight_hit_ped` call to pass player-self attribution,
  victim handle and attacker ped type through the context.
- Tests: `fight.damage_player_armour_timestamp`,
  `fight.damage_player_health_timestamp`, `fight.damage_player_gates`,
  `fight.damage_havoc_increment`.

### 1.4 Alternatives / deferred hooks
- Considered adding `can_be_damaged`/`fireproof` fields directly to `Ped` —
  rejected; these are player-info/script flags and `ped_inflict_damage` has
  many non-player callers; explicit context avoids widening every Ped copy and
  matches existing `PedThreatInput`/`PlayerProcessor` style.
- Considered using global player/vehicle state — rejected by library purity and
  multi-world design.
- Remaining hook: death animation selection/darkel kill registration/vehicle
  exit reactions remain deferred from the existing simplified in-vehicle death
  path; context exposes `media_attention` for caller/world registration.
- `damaged_by_is_player_self` self-attribution fallback treats a player victim
  as `damagedBy == this` when handles are absent and self flag is true
  (single-player reference default); explicit handles override this.

---

## 2. N-8 — AudioManager static-sample processing (`audio/audio_manager.vi`)

- Mirrored `AudioManager.cpp:1151-1154,1228-1231` exactly in
  `audio_manager_process_active_queues`: when a requested sample matches an
  active channel, flags are set true, and `sample.is_static` is true, both
  `sample.is_being_played` and `active.is_being_played` are cleared to false
  before continuing the active-channel `j` scan. Previously Vine only advanced
  `j`, leaving both flags true and preserving a stale static active channel.
- Subsequent reference stop/allocate stages now run on the cleared flags: the
  stale active channel is stopped/cleared, and a static sample with a valid used
  entity may be freshly allocated in the same `ProcessActiveQueues` pass (same
  as reference).
- Test (`tests_parity_audio.vi`): `queue.static_matched_clears_flags` sets up a
  matching active entry with `sample_index != NO_SAMPLE`, a requested static
  sample with `volume_change=+77`/unused entity so reallocation is skipped, and
  asserts requested/active flags false, `volume_change == -1`, active
  `sample_index == NO_SAMPLE`, `entity_index == AEHANDLE_NONE`, and channel
  stopped. Existing non-static `queue.3d_active`/`queue.3d_pan` checks remain
  green.
- Audio spot-check (no additional confirmed mismatch fixed): re-walked
  `ProcessActiveQueues` loop order, initial `i < active_samples` flag clear,
  loop-count sample-finished skip, static clear/continue, stop-inactive loop,
  free-channel allocation, `channel_offset` wrap and `USE_TIME_SCALE` freq
  pass against `AudioManager.cpp`; formulas matched apart from the fixed
  static branch. No broad rewrite attempted.

---

## 3. M-5 — Wanted cop reset default pool awareness (`core/wanted.vi`)

- Extended `Wanted` with optional attached reset context fields:
  `cop_reset_pool: Option[&WantedCopPool]`,
  `cop_reset_paths: Option[&PathFindState]`, `cop_reset_rng`,
  `cop_reset_time_ms`, `cop_reset_los_clear` (defaults `None()`, rng seed 1,
  time 0, los true). Borrowed references keep caller-owned world pool/path
  state shared instead of value-copying pools (a value copy did not propagate
  cop updates back to the world pool).
- Added `wanted_attach_cop_reset_context(&w, &pool, &pf, time_ms, los_clear,
  &rng)`; re-call to refresh time/RNG/LOS state.
- Default `wanted_reset_police_pursuit(&w)` now: if a context is attached, runs
  `wanted_reset_police_pursuit_with_pool` (clears pursuit/objectives/last
  state, picks wander path 0..7 for live cops via PathFind, then clears
  handles/count); otherwise keeps the documented handle-only compatibility
  behavior.
- `wanted_reset(&w)` and `wanted_suspend(&w, &stats, &timer)` route through the
  default reset, so both become pool-aware when context is attached and remain
  compatible otherwise. Existing `wanted_reset_with_pool` /
  `wanted_suspend_with_pool` direct APIs remain.
- Non-test callers: grep found no non-test reset/suspend call sites outside
  `wanted.vi` itself; internal reset/suspend now route through the pool-aware
  default and world integration should attach its owned pool/path context at
  setup.
- Tests (`tests_parity_peds.vi`):
  `cops.wanted_default_reset_uses_attached_pool` and
  `cops.wanted_default_suspend_uses_attached_pool` (live cop in external pool
  cleared to `PED_WANDER_PATH` with selected node; handles/count cleared).
  Existing `_with_pool` live/dying/dead and core pool-less tests remain green.
- Alternatives: considered embedding an owned `WantedCopPool` in `Wanted`;
  rejected because value-copy semantics isolated the pool copy from external
  world handles (verified by failing test before switching to references).
  Considered changing default function signatures to require a context —
  rejected to preserve compatibility; attachment keeps old callers compiling.
- Caveat: attached context holds references to caller-owned pool/path store;
  the world must keep those objects alive for the `Wanted` lifetime (normal
  world ownership). Cop pool freeing/world population removal remains external.

---

## 4. M-6 — Ped wander path integration across gameplay callers

- Added `PedWanderContext` in `peds/ped.vi` holding a borrowed
  `&PathFindState`, `time_ms`, `los_clear`, `frame_counter`,
  `skater_node_ok`, plus `ped_wander_context_new(...)`,
  `ped_wander_set_path(...)` (dispatches
  `ped_set_wander_path_with_paths` when `Some`, else documented pathless
  fallback), and `ped_wander_next_path(...)`.
- `ped.vi` internal callers:
  - added `ped_restore_previous_state_with_context`; both restore wander
    branches dispatch through `ped_wander_set_path`; legacy
    `ped_restore_previous_state` passes `None()`;
  - added `ped_clear_chat_with_context`; its restore + ice-cream wander use
    context; legacy wrapper passes `None()`.
- `ped_ai.vi` gameplay callers:
  - `ped_clear_leader_with_context`; legacy wrapper `None()`;
  - `ped_update_from_leader_with_context`;
  - `ped_process_objective_with_context` -> core `ped_process_objective_with_runtime`;
    all `WAIT_ON_FOOT_FOR_COP`, `MUG_CHAR`, completion random-char wanders and
    all restore-state calls in `ProcessObjective` use the supplied wander
    context. Legacy `ped_process_objective` passes `None()`.
- `civilian_ped.vi`: `CivilianAIContext` gained `wander:
  Option[PedWanderContext]` (default `None`); explosion-event wander, MUG
  wander and all three `civilian_process_control` restore calls dispatch with
  `&ctx.wander`.
- `cop_ped.vi`: `CopAIContext` gained `wander: Option[PedWanderContext]`
  (default `None`); `ped_set_wander_path_random_local` takes context and
  dispatches; cop AI random-wander and all `cop_ped_process_control` restores
  use `&ai.wander`.
- `emergency_ped.vi`: `FireContext` and `MedicContext` gained `wander:
  Option[PedWanderContext]` (default `None`); fireman STOP wander, medic STOP
  wander and both medic map/entry wanders dispatch through `&ctx.wander`
  (`FireContext` built in `emergency_process_control` also carries default
  `None`).
- `ped_attractor.vi`: added `_with_wander` variants for
  `ped_attractor_broadcast_departure`, `ped_attractor_deregister_ped`,
  `ped_attractor_manager_deregister_ped`,
  `ped_attractor_manager_broadcast_departure`; all five internal departure
  wanders dispatch through `ped_wander_set_path`; legacy signatures pass
  `None()` and route to variants.
- Tests (`tests_parity_peds.vi`, real `make_ped_path_pf()` graph):
  `ped.restore_previous_state_with_paths`,
  `ped.process_objective_with_paths_wander`,
  `ped.clear_leader_with_paths_wander`,
  `emergency.fireman_wander_with_paths`,
  `attractor.departure_wander_with_paths` assert `PED_WANDER_PATH` plus
  selected `next_path_node >= 0`.
- Alternatives: considered putting `PathFindState` on every `Ped` or a global
  `ThePaths` — rejected (duplication/no globals); explicit optional context in
  existing AI/attractor context structs keeps pathless worlds working while
  letting integrated worlds pass the real store. Legacy wrappers remain
  documented pathless fallbacks; remaining pathless restore calls outside the
  audited sites (`ped_clear_flee`, `ped_clear_investigate_event`, some
  `ped_fight` end-fight calls) are left on compatibility wrappers and are
  follow-up candidates if those paths need node selection.

---

## 5. L-4 — PedIK runtime consumers

- Added `PedIKFrame(neck_at, neck_up, mid_pos)` + `ped_ik_frame_new(...)` and
  runtime consumer steps in `peds/ped.vi`:
  - `ped_update_look_ik(&p, &clump, &frame, time_ms)` runs
    `ped_move_head_to_look` (reference `MoveHeadToLook`) and applies
    `ped_apply_ik_pose` (`PED_IK_POSE_LOOK` / `PED_IK_POSE_RESTORE_LOOK`);
  - `ped_update_gun_ik(&p, &clump, &frame, time_ms)` runs
    `ped_ik_point_gun_at_position`/`ped_ik_point_gun_in_direction` (reference
    `AimGun`) and applies `PED_IK_POSE_GUN`, updating
    `can_point_gun_at_target`.
- Added `ped_process_objective_with_runtime(..., &wander_ctx, &ik_ctx,
  &clump)` in `peds/ped_ai.vi`: after objective look/aim updates, if an IK
  frame context is supplied, invokes look and/or gun IK consumers based on the
  ped's look/pointing/aiming state. Existing `ped_process_objective_with_context`
  passes no IK context; both look and gun consumer functions have non-test
  call sites in this runtime path.
- Tests: `ik.runtime_process_objective_consumers` drives 15
  `ProcessObjective(AIM_GUN_AT)` ticks with a skinned clump + `PedIKFrame` and
  asserts head + right upper-arm frame rotations changed and
  `dont_accept_ik_look_ats` set; also calls `ped_update_look_ik` /
  `ped_update_gun_ik` directly. Existing `ik.look_target_changes_rig_pose` /
  `ik.gun_target_changes_arm_pose` remain.
- Alternatives: considered storing the clump reference inside `PedIKFrame` —
  rejected after a runtime cycle/copy issue; clump is passed alongside the
  context explicitly. Considered applying IK directly inside
  `ped_move_head_to_look`/`ped_set_point_gun_at` without clump — not possible
  without introducing a clump global; runtime bridge/renderer still owns the
  clump and can call the explicit consumer step each tick (file ownership
  excludes runtime_bridge). Stale docs in `ped_ik.vi` already describe the
  pose writer; this change adds the previously missing non-test consumers.

---

## 6. Verification

Build:
```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
```
Result: rc=0 (existing hivm warnings only).

Suites (`--lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless`):
| Suite | Result | Checks |
| --- | --- | --- |
| `tests_parity_peds.vi` | `ALL_REVC_PARITY_PED_TESTS ok=true` | 381 ok / 0 false |
| `tests_ped.vi` | `ALL_REVC_PED_TESTS ok=true` | 55 ok / 0 false |
| `tests_parity_core_systems.vi` | `ALL_REVC_PARITY_CORE_SYSTEMS ok=true` | 302 ok / 0 false |
| `tests_parity_audio.vi` | `ALL_REVC_PARITY_AUDIO_TESTS ok=true` | 158 ok / 0 false |
| `tests_parity_modules.vi` | `ALL_REVC_PARITY_MODULE_TESTS ok=true` | 73 ok / 0 false |

New checks all pass:
```text
PEDS ik.runtime_process_objective_consumers ok=true
PEDS ped.restore_previous_state_with_paths ok=true
PEDS ped.process_objective_with_paths_wander ok=true
PEDS ped.clear_leader_with_paths_wander ok=true
PEDS fight.strike_objective_player_filter ok=true
PEDS fight.with_victim_objective_player_filter ok=true
PEDS fight.set_attack_reload_blocks_nonplayer ok=true
PEDS fight.set_attack_reload_player_target_selected ok=true
PEDS fight.set_attack_partial_moving ok=true
PEDS fight.set_attack_partial_player_speed ok=true
PEDS fight.damage_player_armour_timestamp ok=true
PEDS fight.damage_player_health_timestamp ok=true
PEDS fight.damage_player_gates ok=true
PEDS fight.damage_havoc_increment ok=true
PEDS attractor.departure_wander_with_paths ok=true
PEDS cops.wanted_default_reset_uses_attached_pool ok=true
PEDS cops.wanted_default_suspend_uses_attached_pool ok=true
PEDS emergency.fireman_wander_with_paths ok=true
PARITY_AUDIO queue.static_matched_clears_flags ok=true
```

Purity boundary (`verify.py::check_boundary`):
- `boundary.revc_files_present` PASS (count=262)
- `boundary.no_raw_io_or_kernel_in_revc` PASS
- `boundary.no_host_file_reads_in_revc` PASS
- `boundary.no_shared_mutable_or_threads` PASS
- `boundary.no_placeholder_modules` PASS
`git diff --check`: clean.
