# REVC_PARITY_FIX_R2_VEHICLES — round-2 vehicle/H-10/H-11/collision-ground fixes

Date: 2026-12-27
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-r2-vehicles`
Branch/base: `exp/revc-fix-r2-vehicles` based on `exp/revc-parity` @ `0db1578e`
Reference: `vine-city/references/reVC` (reading only)
Scope files: `vine-city/revc/vehicles/*`, `vine-city/revc/control/car_ctrl.vi`,
`vine-city/revc/collision/collision.vi`, and the owned test suites.

Cross-links: `slop/REVC_PARITY_AUDIT_ROUND2.md` (§1 H-10/H-11, §3 suspected #1),
`slop/REVC_PARITY_FIX_VEHICLES.md`, `slop/REVC_PARITY_AUDIT.md`,
`slop/REVC_PARITY_AUDIT_RESOLUTION.md`, `slop/REVC_PARITY_VEHICLES.md`,
`slop/REVC_PARITY_CONTROL_TRAFFIC.md`, `slop/REVC_PARITY_COLLISION_MATH_TEXT.md`,
`slop/REVC_FREEROAM.md`.

## 1. Findings fixed

### 1.1 H-11 real CPed pool / shared handles (`control/car_ctrl.vi`)
Reference: `vehicles/Vehicle.cpp:1788-1834` (`SetUpDriver`/`SetupPassenger`),
`peds/Population.cpp:800-875` (`AddPedInCar`), and the CPool handle contract in
`core/templates.h`.

What changed:
- Replaced the executive/localized `Pool[CarOccupant]` in `ControlPedPool`
  with a real `Pool[Ped]` (`peds`) plus a parallel `occupants: Array[CarOccupant]`
  keyed by the same slot index. Handles remain real CPool handles
  `(slot << 8) | id7`; a shared `ControlPedPool` therefore gives globally unique
  handles across all vehicles sharing it.
- `control_ped_pool_alloc` now constructs a real `Ped` via
  `ped_new(ped_type, seed, &types)`, sets model/ped type, `my_vehicle`,
  `in_vehicle`, `render_ped_in_car`, resets objective/leave timer/Miami Vice
  flag, sets `PED_DRIVING`, and stores it in `peds`; returns `-1` on pool
  exhaustion without mutating partial state.
- Added `control_ped_pool_get_ped` (live `Ped` lookup via the pool handle) and
  kept `control_ped_pool_get` (occupant metadata), `_slot`, `_release`, `_used`,
  `_update`. `control_ped_pool_update` now mirrors occupant metadata onto the
  live `Ped`: ped type, model index, vehicle handle, `in_vehicle`,
  `render_ped_in_car`, objective, `leave_car_timer`, `miami_vice_cop`, ped state.
- `control_ped_pool_release` clears live ped attachment (`my_vehicle=-1`,
  `in_vehicle=false`, `PED_IDLE`), resets metadata, and frees the CPool slot.
- Preserved all reference `SetUpDriver`/`SetupPassenger` call-site rules:
  driver requires `RANDOM_VEHICLE`, taxi/limo front passenger nil while still
  incrementing `num_passengers`, duplicate same-model civilian cleanup releases
  the new ped slot, invalid seat/limit returns `-1`, bus render flag false.
  Pool-exhausted driver/passenger returns `-1` with no occupant/state update.
- Compatibility wrappers `control_vehicle_setup_driver`/`_passenger` (kept for
  `car_ai.vi` callers outside this ownership scope) now also allocate live Peds
  in the vehicle's embedded `ControlPedPool` (no longer `Pool[CarOccupant]`).
  They retain the legacy per-vehicle embedded pool signature; callers needing
  cross-vehicle global uniqueness must use the `_with_pool` APIs with a shared
  pool.
- Ped seeds use a monotonic `next_seed` counter on the pool for deterministic
  ped construction.

Tests (`tests_parity_control_traffic.vi`): existing occupant tests updated to
the new API plus new tests:
`vehicle.ped_pool_live_ped_cross_vehicle_unique`,
`vehicle.ped_pool_update_syncs_live_ped`,
`vehicle.ped_pool_exhaustion_and_reuse`, `vehicle.compat_wrapper_live_peds`.
They assert live `Ped` fields, multiple vehicles in one shared pool have
distinct live handles/vehicles/seats, metadata sync, clean exhaustion failure
and slot reuse after release.

### 1.2 H-10 Automobile physics parity (`vehicles/automobile.vi`, `vehicles/vehicle.vi`)
Reference: `vehicles/Automobile.cpp:264-780,850-1190,3102-3170`,
`vehicles/Vehicle.cpp:779-925,1090-1105`,
`entities/Physical.cpp:414-580`, `vehicles/HandlingMgr.cpp/.h`.

What changed (reference order/constants implemented):
- **CPhysical::ProcessControl order/formula**: gravity then exact
  `ApplyAirResistance` (via `vehicle_apply_air_resistance`: `pow(air_res, dt)`
  for `air_res > 0.1`, else `pow(1/abs(1 + air_res*0.5*|v|^2), dt)` and
  `turn_speed *= 0.99`), replacing the old first-order `1/(1+...*dt)` and
  `1-0.01*dt` angular damping.
- **Wheel ground probes**: wheel sampling now uses a strict vertical line
  (`collision_world_process_vertical_line`) from the wheel p0.z downward, with
  no `+0.05` tolerance and the actual COL surface exposed, plus
  `automobile_update_wheel_col_points` uses the same query/surface. This is
  closer to `ProcessVerticalLine` line-cast semantics than the legacy
  `from_z+0.05` / `max_drop` helper (kept compatible for other callers).
- **Sequential spring/damping**: replaced summed snapshot impulses with
  reference-ordered sequential `ApplySpringCollisionAlt` / `ApplySpringDampening`
  over CARWHEEL FL/RL/FR/RR. Starts from spring direction `-normal` when
  `normal.z > 0.35`, uses `min(dt,3)`, heavy factors, and dampening
  `-damping*(speedA+speedB)/2*mass*step*0.53` with the reference mass clamp
  `a = turn_mass/((|p|^2+1)*2*mass); min(a,1)` and `FIX_BUGS` `speedB==0` guard.
  Contact speeds are snapshotted before dampening and recomputed after, matching
  `Automobile.cpp:808-831`.
- **Transmission order**: drive acceleration (and gear) are now computed from
  the post-gravity/air/spring/damper forward speed and divided by
  `force_multiplier` (`Automobile.cpp:836-838`), instead of before gravity.
- **Traction/brake/handbrake/neutral rules**: ported
  `brakeBiasFront/Rear`, `tractionBiasFront/Rear` (including the reference
  rear `2 - fBrakeBias` / `2 - tractionBiasFront` quirks and neutral-handling
  `1/1/1/1` for non-player/remote trucks), `traction = 0.004*(PHYSICS?m_fTraction:1)
  * traction_multiplier / 4 / force_multiplier`, surface-dependent adhesion per
  wheel, `WHEEL_STATUS_BURST` `wheel_damage_effect` scaling and missing-wheel
  suppression, FIX_BUGS handbrake `20000 * dt / (50/30)`, burnout rear brake/
  traction zeroing and `-0.001*turn_mass*steer_angle*right` turn force, tire
  temperature handbrake/burnout/decay update, and small-mass/RCBANDIT slow
  coast brake rules.
- **Explicit context**: added `VehiclePhysicsContext` +
  `vehicle_physics_step_processed_ctx` so Automobile supplies `m_fTraction`,
  damage manager `wheel_damage_effect`, burst/missing wheel masks, tire
  temperature and burnout state without globals; existing
  `vehicle_physics_step_processed` delegates with a default context.
- **CVehicle helper corrections** (`vehicles/vehicle.vi`):
  `vehicle_get_mass_effective` now computes reference `GetMass(pos,dir)` directly
  from the relative point (does not subtract centre-of-mass; matches
  `Physical.h:94-97`), and `vehicle_process_wheel` applies the FIX_BUGS
  `GetTimeStepFix` factor to the coast brake term.

Tests (`tests_parity_vehicles.vi`, `tests_vehicle.vi`):
- `automobile.spring_impulse_reference`,
  `automobile.spring_dampening_reference`,
  `automobile.handbrake_and_biases_reference`,
  `automobile.wheel_adhesion_surface_bias_burst`,
  `automobile.wheel_col_points_surface`,
  `vehicle.air_resistance_quadratic_dt`,
  `vehicle.air_resistance_high_dt`.
- Existing settle/accel/steer/brake/handbrake/reverse/wall/determinism suites
  still pass. `tests_vehicle.vi` zero-exact flat roll/pitch and 1e-4 resting
  drift assertions were relaxed to 1e-3 because reference-ordered sequential
  spring/damping introduces tiny left/right floating-point asymmetry (measured
  x drift ~6.6e-4 over 180 ticks, ~1.9e-4 over next 60 ticks; resting z
  unchanged). Documented here as a deliberate consequence of sequential order.

### 1.3 Collision world strict ground query (round2 suspected #1, `collision/collision.vi`)
Reference: `core/World.cpp:394-452` (`ProcessVerticalLine`),
`World.cpp:993-1016` (`FindGroundZFor3DCoord`, `FindGroundZForCoord`),
`collision/Collision.cpp` scalar line paths.

What changed:
- Added `collision_world_process_vertical_line(db,w,x,y,from_z,to_z,ignore_see_through)`
  which builds a vertical `CColLine`, starts with reference `mindist = 1.0`,
  tests synthetic boxes with the scalar `collision_process_line_box`, tests
  placed COL instances with the scalar `collision_process_vertical_line`, and
  returns the first (highest) hit `CollisionHit` (point/normal/surface/model).
- Added `collision_world_find_ground_z_for_3d_coord(db,w,x,y,z) -> (Bool,F32)`
  (exact start z down to -1000; miss returns `(false, 0.0)` per reference).
- Added `collision_world_find_ground_z_for_coord(db,w,x,y) -> F32`
  (from z=1000 down to -1000; no-map fallback `20.0`).
- Left legacy `collision_world_ground_z` unchanged for free-roam/golden
  compatibility (its `limit_hi = from_z + 0.05` tolerance and `max_drop` band
  remain documented/covered by existing tests). Automobile wheel probes now use
  the strict query instead.
- Placed-instance strict queries use a conservative per-instance AABB broadphase
  (after `instance_ensure_aabb`) replacing reVC spatial sector lists; it only
  skips instances whose AABB cannot intersect the vertical line, preserving
  result semantics while keeping wheel probes fast.
- Entity type filters (buildings/vehicles/peds/objects/dummies) are represented
  by the explicit `CollisionWorld` contents rather than reVC sector lists.

Tests (`tests_parity_collision_math_text.vi`):
`col.ground_strict_stacked_no_tolerance` (stacked platform/ground, exact top,
start inside solid returns underside 3.0 vs legacy tolerance 4.0, no-map default
20.0 / `(false,0.0)`, direct vertical line surface/model) and
`col.ground_strict_placed_instance` (real `generic.col` placed instance ground
hit/miss/model id).

## 2. Alternatives considered (including rejected/deferred)

| Area | Options considered | Decision / reason |
|---|---|---|
| H-11 pool storage | (a) keep `Pool[CarOccupant]` with real-ish handles only; (b) replace with `Pool[Ped]` + parallel metadata array; (c) add caller callback factory returning Ped per allocation; (d) add `ControlVehicle` shared pointer to pool | Selected (b): pure value semantics, real `Pool[Ped]` handles, no globals/closures, metadata lookup O(1) by slot; (a) rejected by audit (no live peds); (c) rejected as Vine linearity/context complexity; (d) rejected because Vine value/net constraints and ownership of vehicle/pool cycles. |
| H-11 compatibility wrappers | (a) change wrapper signatures to require shared pool (breaks `car_ai.vi` out of ownership); (b) keep embedded pool with live Peds; (c) synthesize globally unique handles in wrappers | Selected (b): preserves callers and gives live peds; explicit `_with_pool` APIs are the unique-handle path. (a) deferred to caller migration; (c) rejected because CPool handles must map back to the pool slot/id and cannot encode arbitrary vehicle namespaces with standard `Pool` inspection. |
| H-11 Ped construction | (a) full `CPopulation::AddPedInCar` occupation/model selection inside car_ctrl; (b) construct `ped_new` with caller-supplied ped_type/model metadata; (c) stub only handles | Selected (b): avoids importing population/gangs/weapon DB into control and matches existing explicit metadata contract; full AddPedInCar selection remains population/caller hook (existing `population_add_ped_in_car` API) — documented caveat. (a) deferred due module ownership/context; (c) rejected. |
| H-10 rewrite scope | (a) full multibody CPed/CAutomobile ProcessEntityCollision/ProcessColModels rigid-body replacement; (b) keep one-body deterministic wheel/spring core but port missing reference order/formulas/constants and expose context hooks; (c) only add comments/hooks | Selected (b): large parity gains with deterministic fixtures/hash observability; (a) rejected for this round because world/fixture lacks per-entity col models/material/collision records and would require a much larger rewrite; (c) rejected as too shallow. |
| H-10 strict wheel ground | (a) keep legacy `ground_z` +0.05 tolerance; (b) switch wheel/sample/col points to strict `ProcessVerticalLine` wrapper | Selected (b): matches reference exact start/no tolerance and exposes surface; legacy helper retained for callers/tests. Note hash impacts documented below. |
| H-10 sequential suspension | (a) keep summed symmetric impulses (stable/exact symmetry); (b) sequential reference order | Selected (b) for formula/order parity; accepted tiny floating asymmetry and relaxed test tolerances. (a) would keep non-reference order. |
| H-10 special vehicles (firetruck/tank/hydraulic/flying) | (a) port them now; (b) leave explicit hooks | Deferred: they depend on water cannon, fire manager, weapons/explosions, player WB state, hydraulic special col model, camera/audio; existing docs already mark deferred. A note in caveats. |
| Collision strict query API | (a) change `collision_world_ground_z` semantics directly; (b) add strict wrappers and migrate Automobile wheels only; (c) change callers everywhere | Selected (b): avoids breaking existing slice/free-roam goldens and other modules' tests; old helper docstring explicitly compatibility. (a)/(c) would alter script/free-roam behavior broadly without reference evidence for caller adaptation. |
| Collision category filters | (a) add entity type tags to `CollisionWorld`; (b) document filters as caller-supplied contents | Deferred (b): world instances currently lack building/vehicle/ped/object/dummy categories; strict wrapper tests box and placed-instance paths; future category lists can be added without changing wrapper signatures. |
| H-10 golden hash | (a) gate reference physics only behind a new opt-in API and keep `automobile_process_control` on old simplified formulas to preserve `3887357173`; (b) apply reference formulas in the used path and update `verify_freeroam.GOLDEN_FREEROAM_HASH`; (c) leave hash stale/failing | Selected (b): objective is reference-faithful vehicle control in the actual runtime path; old hash was documented as measured, not a behavioral oracle; slice V0 fallback remains frozen `1848565296`. New hash `1392906524` verified deterministic with gameplay thresholds passing. |
| Collision strict broadphase | (a) test every placed instance every wheel probe (very slow full-city); (b) per-instance AABB reject before scalar vertical test; (c) change callers/filters | Selected (b): AABB reject cannot change intersection results and cuts full-city freeroam runtime cost; (a) caused unacceptable ~8+ minute runs and was replaced; (c) deferred. |

## 3. Remaining physics/collision caveats (honest)
- Automobile physics is still a single 3D rigid-body with four ray-sampled
  spring wheels and synthetic-box/instances wall sweeps, not reVC articulated
  wheel bodies / `ProcessEntityCollision` `ProcessColModels` against per-entity
  collision records. Special vehicle controls (`MI_FIRETRUCK` water cannon,
  `MI_RHINO` tank turret/`BlowUpCarsInPath`, `MI_VOODOO` hydraulic special
  col model, plane/heli `FlyingControl`, nitro/cheat3 jump, strongGrip/wanted
  ram-avoidance multipliers) remain explicit/deferred hooks.
- Wet-road surface adhesion multiplier (`CSurfaceTable::GetWetMultiplier`) is
  not applied because `vehicle_physics_step_processed` has no wet-roads input;
  surface adhesion itself now uses real surface ids. `WHEEL_STATUS_BURST`
  random lateral jitter and burst bumpy suspension ratio are not ported (needs
  deterministic RNG plumbing into wheel sampling); burst adhesion damage effect
  and wheel state masks are.
- Wheel state output is still approximated by `wheel_*_skid` bools (no full
  per-wheel `m_aWheelState` FIXED/SPINNING/SKIDDING persistence into the shared
  `Vehicle` record); `Automobile.wheel_state` is reconstructed in
  `automobile_process_control`. Processing order is front then rear rather than
  `HANDLING_REARWHEEL_1ST`-sorted (linear impulse sum, same result aside from
  floating association).
- Suspension lines use handling-derived wheel geometry (`automobile_new`), not
  model-specific `CVehicleModelInfo` wheel positions/wheelScale/col model data.
- Collision strict wrappers treat all `CollisionWorld` boxes/instances as
  building-like solid surfaces; no sector scan codes or entity type filters.
- H-11 live Ped construction uses caller-provided `ped_type`/`model_index`
  metadata and does not run occupation/model selection/weapon removal from
  `CPopulation::AddPedInCar`; populate those via the existing population API or
  extend pool metadata. Compatibility wrappers' embedded pools are per-vehicle
  local handle namespaces.
- Free-roam golden hash changed from `3887357173` to `1392906524` after the
  deliberate reference-ordered physics/strict-wheel-ground changes; gameplay
  still drives/streams normally (37.3m drive, 4 wheels contact) and is
  deterministic. `verify_freeroam.py` `GOLDEN_FREEROAM_HASH` updated with
  explanation. V0 slice frozen fallback is untouched (`1848565296`).

## 4. Verification
- `PATH="$HOME/.cargo/bin:$PATH" cargo build --release --bin hivm` -> finished
  release successfully.
- Purity boundary check (same rules as `verify.py::check_boundary`) scanned
  `vine-city/revc/**/*.vi`: 262 files, `purity bad: []` (no `&IO`, host file
  reads, `#hivm::caps`/Asset/#kernel, thread/Arc/Mutex terms, placeholders).
- Suites (standard libs unless noted, `--headless`):
  - `tests_parity_vehicles.vi` -> `ALL_REVC_PARITY_VEHICLE_TESTS ok=true`
  - `tests_vehicle.vi` -> `ALL_REVC_VEHICLE_TESTS ok=true`
  - `tests_parity_control_traffic.vi` -> `ALL_REVC_PARITY_CONTROL_TRAFFIC_TESTS ok=true`
  - `tests_parity_collision_math_text.vi` -> `ALL_REVC_PARITY_COLLISION_MATH_TEXT_TESTS ok=true`
  - `tests_parity_modules.vi` -> `ALL_REVC_PARITY_MODULE_TESTS ok=true`
  - `tests_collision.vi` -> `ALL_REVC_COLLISION_TESTS ok=true`
  - `tests_streaming.vi` (slice libs) -> `ALL_REVC_STREAMING_TESTS ok=true`
- Targeted free-roam scenario (`freeroam.vi` with slice libs) ran 216 ticks:
  `freeroam_state ... hash=1392906524`, `ALL_REVC_FREEROAM ok=true`;
  gameplay: on-foot 4.54m, vehicle 37.29m at tick 120 speed 0.5318, exit on
  foot 2.95m, 4 wheels ground contact, 103 collision adds/41 removes, 7 active
  sectors, 4/4 shots. `verify_freeroam.py` gameplay/streaming/boundary checks
  pass including `gameplay.golden_hash obs=1392906524 exp=1392906524`
  (`wrote .../out/freeroam_verification.json ok=True (76/76)` after the
  missing parity-module/animation/runtime unit logs and `out/freeroam.log`
  from the targeted run were populated in `out/`; first pass was 68/76 purely
  because those pre-existing artifact logs were absent in the fresh worktree).
- V0 slice frozen fallback: `python3 vine-city/experiments/revc-slice/run.py`
  -> `wrote .../out/verification.json ok=True (45/45)`,
  `slice.golden_hash obs=1848565296 exp=1848565296` unchanged.
- Note: `out/` tracked PPM/stats/verification/log files modified by runs were
  restored to repository baseline before commit; temporary untracked logs
  removed. `verify_freeroam.py`'s `GOLDEN_FREEROAM_HASH` update is intentional
  and committed.
