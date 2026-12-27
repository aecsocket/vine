# reVC Parity Fix — Ped Threats, Wanted Reset, Ped Wander Path, PedIK Wiring

**Worktree:** `/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-peds-wanted`
**Branch:** `exp/revc-fix-peds-wanted` (based on `exp/revc-parity` @ `6e75a34e`)
**Date:** 2026-12-27
**Audit items:** H-7, M-5, M-6, L-4 (`slop/REVC_PARITY_AUDIT.md`)

All changes are pure Vine library code (explicit owned state/handles/context
only; no host IO, globals, or threads). Reference `vine-city/references/reVC`
was read-only.

---

## H-7 — Ped threat scan (`peds/ped_ai.vi`, `peds/ped.vi`)

**Fixed/findings:**
- `CPed::ScanForThreats` (Ped.cpp:843-998) ported with explicit inputs:
  - explosion → gunshot → dead-ped → nearby-ped scan → nearby-vehicle/driver
    scan ordering retained.
  - gunshot branch preserves the reference same-type/civilian condition,
    non-gang `PED_FLAG_GUN` special case, and gang/GANG5 shooter-type flag
    return.
  - dead-ped FIX_BUGS `!dead_ped_in_water` and 20m distance gate retained and
    does not suppress the nearby scan when the dead-ped condition fails.
  - nearby-ped scan uses the feared/threat ped's `ped_type` flag
    (`CPedType::GetFlag(threat->m_nPedType)`), not `ctx.shooter_ped_type`.
  - visible branch implements the reference `PED_ATTACK` +
    `m_pedInObjective == this` vs non-attack distance selection, including
    `weSawOurEnemy` / `closestEnemyDist` behaviour.
  - hidden branch implements the reference `!OurPedCanSeeThisOne` /
    `ProcessLineOfSight`-clear path (context `line_ok`), attack-target-self
    vs non-melee fallback, and `weMaySeeOurEnemy` gating.
  - `OurPedCanSeeThisOne` corrected to reference back-half-plane
    (`dot(dist, forward) < 0`) + 40m + LOS semantics instead of the previous
    ~57° angle cone.
  - frame phase uses `(frame_counter + (uint8)randomSeed + 16) & 4` (low byte
    mask fixed).
  - nearby vehicles/drivers: new `PedThreatVehicle` context and
    `PedThreatInput.nearby_vehicles` handle driver feared flag, living health,
    visibility (`driver_line_ok`), 20m vehicle range, max 6 entries, and
    nearest-driver selection. Returns the driver's ped-type flag.
  - nearby ped/vehicle selection returns 0 when no threat selected (FIX_BUGS
    semantics; no stale last-loop flag).
- `PedNearInfo` gained explicit `line_ok: Bool` (default `true` in
  `ped_near_info_from_ped`) so callers/world integration supply the LOS ray
  result without touching globals.
- `PedThreatInput` gained `self_handle` (default `-1`; models the `this`
  pointer for `m_pedInObjective == this`) and `nearby_vehicles`.
  Existing `ped_scan_for_threats(&ped, &ctx, &types)` signature preserved;
  `ped_threat_input_empty()` initialises the new fields, so existing callers
  and tests remain compatible. Updated the internal `PedThreatInput` literal
  in `ped_ai.vi`.

**Tests added (`tests_parity_peds.vi`):**
- `ai.threat_near_flag_from_threat_not_shooter` — feared GANG1 ped differs
  from the `shooter_ped_type` COP context; returned flag is GANG1.
- `ai.threat_attack_target_objective` — attacking ped targeting
  `self_handle` is selected; switching `self_handle` rejects it.
- `ai.threat_visible_hidden` — hidden behind non-attacker / LOS-blocked
  non-attacker ignored; hidden attacker targeting self selected via hidden
  branch.
- `ai.threat_vehicle_driver` — visible driver threat selected with driver
  type flag; hidden driver rejected.

**Alternatives considered / rejected / deferred:**
- *Add a `handle` field to `Ped`* — rejected to avoid widening every Ped
  construction; `self_handle` belongs to the explicit scan context.
- *Pass full `CVehicle`/ped objects into the scan* — rejected; peds/vehicles
  are owned externally and snapshots keep the module decoupled (matching
  `PedNearInfo`/`WantedPolicePed` style).
- *Precompute visibility bool per near ped instead of `line_ok`* — rejected
  because reference `OurPedCanSeeThisOne` combines angle/distance/LOS and the
  hidden branch distinguishes LOS-clear vs obstructed; `line_ok` preserves
  that distinction.
- *Deferred hook:* `CheckForGunShots`/`CheckForDeadPeds` event-list entity
  type filtering and world `ProcessLineOfSight` ray queries remain explicit
  context commitments (`gunshot_shooter`, `dead_ped`, `line_ok`,
  `nearby_vehicles` are supplied by world/event integration). Audio/crime
  reaction side effects stay outside `ScanForThreats` as before.

---

## M-5 — Wanted `ResetPolicePursuit` (`core/wanted.vi`)

**Fixed/findings:**
- Added explicit owned `WantedCopPool` wrapping `Pool[CopPed]` with handle
  helpers:
  - `wanted_cop_pool_new(size, initial)`
  - `wanted_cop_pool_alloc(&pool, cop) -> handle`
  - `wanted_cop_pool_slot/get/set(...)`
- Added `wanted_reset_police_pursuit_with_pool(&w, &pool, &pf, time_ms,
  los_clear, &rng)` implementing Wanted.cpp:457-481:
  - iterates `w.cops` handles, resolves each used cop in the pool;
  - clears `is_in_pursuit`, `ped.objective`, `ped.pg0.prev_objective`,
    `ped.pg1.last_ped_state`;
  - for `!ped_dying_or_dead`, calls reference `SetWanderPath(0..7)` through
    `ped_set_wander_path_with_paths` using the supplied owned `PathFindState`;
  - clears every `w.cops` slot to `-1` and `current_cops = 0`.
- Compatibility default kept: `wanted_reset_police_pursuit(&w)` still clears
  handles/count when no cop pool is supplied; `wanted_reset(&w)` still uses
  it. Also added `wanted_reset_with_pool` and `wanted_suspend_with_pool` so
  worlds with a pool can reset during reset/suspend without losing live cop
  cleanup.
- Updated header comment (no longer claims CCopPed is unported).

**Tests added (`tests_parity_peds.vi`, where ped/weapon assets are loaded):**
- `cops.wanted_reset_pursuit_clears_list`
- `cops.wanted_reset_pursuit_live_dying_dead` — live cop cleared and moved to
  `PED_WANDER_PATH`/`PEDMOVE_WALK` with a path node; dying (`PED_DIE`) and
  dead (`PED_DEAD`) cops have flags/objectives/last state cleared but keep
  their terminal state (no wander path). Existing
  `tests_parity_core_systems` `wanted.reset_pursuit` still covers the default
  pool-less wrapper.

**Alternatives considered / rejected / deferred:**
- *Store `Array[CopPed]` copies inside `Wanted`* — rejected: would duplicate
  live cop state and break handle identity; an explicit pool/context matches
  `Pool[T]` handle semantics and keeps `Wanted` independent.
- *Function pointers/callbacks for cop reset* — Vine here has no established
  first-class callback convention; explicit `WantedCopPool` + owned
  `PathFindState` is testable and dependency-clean.
- *Deferred hook:* reference `CGeneral::GetRandomNumberInRange(0.0f, 8.0f)`
  is represented by explicit `PedRng` passed to the reset API; actual
  world/spawn integration must inject its shared RNG and path store at call
  sites. Cop pool freeing/removal from world population remains external to
  `CWanted` (reference only nils its pointer list).

---

## M-6 — `ped_set_wander_path` (`peds/ped.vi`)

**Fixed/findings:**
- Implemented reference `CPed::SetWanderPath` (Ped.cpp:6028-6073) and
  `CPed::WanderPath` (Ped.cpp:6076-6188) with explicit path-find context:
  - `ped_set_wander_path_with_paths(&p, dest, &rng, &pf, time_ms, los_clear)`
    mirrors reference direction setup (including the incoming-dest vs
    randomized-local retry-termination quirk), calls
    `path_find_find_next_node_wandering` on `PATH_PED`, updates
    `next_path_node`/`path_dir` (`nextPathState`), retries direction
    increments with bounded guard, clears to idle on no nodes/failure, and
    sets `PED_WANDER_PATH`/`PEDMOVE_WALK`/`!is_running` on success.
  - `ped_wander_path_with_paths(&p, &rng, &pf, time_ms, frame_counter,
    los_clear, skater_node_ok)` mirrors reference `WanderPath`: idle fallback
    when no next node, wait-state move restore, width-aware seek position +
    `z+1`, `ped_seek` early return, random direction adjustment
    `(seed + 3*frame)%100`, 180°-turn rejection/retry/fallback, skater node
    validation (`p.stats_idx == PEDSTAT_SKATER` exposed to caller), traffic
    light / crosses-road / doubleback wait-state handling and next/last node
    updates.
  - Removed the no-op `p.pg1.wait_timer = p.pg1.wait_timer` assignment.
    Stay-in-place now calls `ped_set_idle` (which assigns the reference idle
    wait timer from time+RNG) and returns false.
- Preserved existing three-argument `ped_set_wander_path(&p, dest, &rng)` as
  a documented compatibility wrapper for callers that have no `PathFindState`;
  it still uses reference stay-in-place/idle and defers non-control starts.
  New integrated callers should use `ped_set_wander_path_with_paths`.

**Tests added (`tests_parity_peds.vi`):**
- `ped.set_wander_path_paths_node` — valid node selected from synthetic ped
  path graph (node 0→1 east; `path_dir == 2`, state/move flags set).
- `ped.set_wander_path_paths_fallback_dir` — dest 0 random path falls back to
  selected edge direction (`next_dir` 2, node 1).
- `ped.set_wander_path_stay_in_place` — returns false, idle/still, wait timer
  re-randomised in `time+2000..4000` (not the previous value).
- `ped.set_wander_path_no_nodes` — empty path store clears to idle/false.
- `ped.wander_path_next_and_traffic_light` — continuation selects node 2,
  updates `path_dir` from edge direction, sets `WAITSTATE_TRAFFIC_LIGHTS`,
  `wait_timer == time+500`, move STILL.
- `ped.wander_path_doubleback_wait` — dead-end/self selection restores
  previous node, sets `WAITSTATE_DOUBLEBACK`, `wait_timer == time+3500`,
  heading_rate 0.
- Existing `ped.set_wander_path` / `ped.player_no_wander` / `ped.set_idle`
  checks still pass.

**Alternatives considered / rejected / deferred:**
- *Require a path store by changing existing `ped_set_wander_path` signature*
  — rejected to preserve the many existing peds/AI callers; explicit new API
  plus legacy wrapper keeps compatibility.
- *Add a global `ThePaths` or store it inside each Ped* — rejected (no
  globals; shared world path store should be owned by the world integration).
- *Return fake/self node as success always* — we guarded empty stores to
  fail cleanly; note path_find itself preserves the reference quirk where a
  non-empty graph with no valid link can return the current node and trigger
  doubleback handling.
- *Deferred hooks:* `Say(SOUND_PED_WAIT_DOUBLEBACK)` audio queue is not
  forced here (documented; caller can queue via `ped_chat::ped_say` once it
  has camera/audio context). `CPopulation::IsSkateable` is supplied as
  `skater_node_ok` per call; `CWorld::GetIsLineOfSightClear` is supplied as
  explicit `los_clear` by the world integration.

---

## L-4 — PedIK wiring/stale comment (`peds/ped_ik.vi`, `peds/ped.vi`)

**Fixed/findings:**
- Replaced stale “animation/clump layer is not ported yet” header with
  accurate description of solver outputs + `ped_ik_apply_pose` frame output
  consumer.
- Added explicit rig/frame pose API:
  - `PedIK` now also stores derived pose-application state: spine-derived
    `torso_gun_axis`, final `upper_arm_roll`/`hand_roll`, and
    `forearm_overwritten` flag.
  - `ped_ik_apply_pose(&ik, &clump, mode)` supports:
    - `PED_IK_POSE_LOOK`: head frame `Z pitch replace` + `X yaw preconcat`,
      torso `X yaw replace` + `Z pitch preconcat` when torso allowed, and
      head `FRAME_IGNORE_ROTATION` sync.
    - `PED_IK_POSE_RESTORE_LOOK`: reference restore order (head `X yaw
      replace` + `Z pitch preconcat`), torso restore when allowed.
    - `PED_IK_POSE_GUN`: torso postconcat on current animated `out_rot` using
      stored spine axis; when `AIMS_WITH_ARM`, upper-arm replace/postconcat
      chain, conditional forearm overwrite (matching reference max-status
      branch), and hand `X roll preconcat` on current frame rotation.
    - `PED_IK_POSE_TORSO`: RotateTorso-only frame write.
  - Uses `AnimBlendClumpData` frames found by `PED_*` node → bone tag
    (`anim_blend_clump_find_bone`), writing `out_rot` with the reference
    `RtQuatRotate` degree conversion (`3.14159`) and combine orders.
  - Added `ped_apply_ik_pose(&p, &clump, mode)` wrapper in `ped.vi` that also
    records `p.pg0.dont_accept_ik_look_ats = true` on applied writes.
  - Updated `ped_ik_rotate_torso` doc/hook; facing output is now produced by
    `ped_ik_apply_pose` rather than storing solver fields with no consumer.
- Fixed an aliasing bug exercised by repeated gun-pose solves: copy
  `torso_orient.pitch` to a local before calling `ped_ik_move_limb` on
  `ik.torso_orient` (avoids passing the same field as both borrow and value).

**Tests added (`tests_parity_peds.vi`):**
- `ik.look_target_changes_rig_pose` — creates a skinned clump
  (`BONE_SPINE1`/`BONE_HEAD`/arms), solves look-at for two targets through
  `ped_move_head_to_look`, applies via `ped_apply_ik_pose`; asserts head/torso
  frame `out_rot` change and `dont_accept_ik_look_ats`.
- `ik.gun_target_changes_arm_pose` — converges `PointGunAtPosition` for two
  targets with `AIMS_WITH_ARM`, applies `PED_IK_POSE_GUN`, asserts upper-arm
  frame quaternion changes with target and hand rotation is applied.

**Alternatives considered / rejected / deferred:**
- *Have the solver directly take clump/frame pointers* — rejected so solver
  APIs and tests remain pure/decoupled; output consumer applies orientations
  explicitly to clump frames (matching existing animation explicit-clump
  pattern).
- *Apply directly to `librw::scene::HAnimRig` matrices* — rejected for this
  fix because available `HAnimRig` isn't writable pose state and the animation
  frame update path is `AnimBlendClumpData.frames[].out_rot`; clump frame
  quirks map directly to reference `hanimFrame->q` writes.
- *Store quaternion results only in `PedIK`* — rejected: would leave fields
  unread by pose path; `ped_ik_apply_pose` is now the consumer.
- *Deferred hooks:* full renderer skinning consumption of frame `out_rot`
  remains where the existing animation/renderer pipeline consumes frame data;
  `ped.vi` does not own a Clump, so callers must pass their owned clump to
  `ped_apply_ik_pose`.

---

## Verification

Build (private worktree target):
```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm   # rc=0 (existing warning-only output)
cargo test -q -p hivm -p ivm --release # 30 passed, 0 failed
```

Suites (run with `--lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless`):
| Suite | Result | Checks |
| --- | --- | --- |
| `tests_parity_peds.vi` | `ALL_REVC_PARITY_PED_TESTS ok=true` | 363 ok / 0 false (baseline 348) |
| `tests_ped.vi` | `ALL_REVC_PED_TESTS ok=true` | 55 ok / 0 false |
| `tests_parity_core_systems.vi` | `ALL_REVC_PARITY_CORE_SYSTEMS ok=true` | 302 ok / 0 false |
| `tests_parity_modules.vi` | `ALL_REVC_PARITY_MODULE_TESTS ok=true` | 73 ok / 0 false |

New check lines passed:
```text
PEDS ik.look_target_changes_rig_pose ok=true
PEDS ik.gun_target_changes_arm_pose ok=true
PEDS ped.set_wander_path_paths_node ok=true
PEDS ped.set_wander_path_paths_fallback_dir ok=true
PEDS ped.set_wander_path_stay_in_place ok=true
PEDS ped.set_wander_path_no_nodes ok=true
PEDS ped.wander_path_next_and_traffic_light ok=true
PEDS ped.wander_path_doubleback_wait ok=true
PEDS ai.threat_near_flag_from_threat_not_shooter ok=true
PEDS ai.threat_attack_target_objective ok=true
PEDS ai.threat_visible_hidden ok=true
PEDS ai.threat_vehicle_driver ok=true
PEDS cops.wanted_reset_pursuit_clears_list ok=true
PEDS cops.wanted_reset_pursuit_live_dying_dead ok=true
```

Boundary check: `git diff --check` clean; grep of the four edited library
files confirms no `&IO`, `IO`, `Buffer::from_file`, host asset access,
global mutable state, or thread usage; only comments mention globals/IO.
