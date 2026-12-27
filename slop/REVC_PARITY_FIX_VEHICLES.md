# REVC_PARITY_FIX_VEHICLES — vehicle/control-vehicle parity fixes

Branch/worktree: `exp/revc-fix-vehicles`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-vehicles`) based on
`exp/revc-parity` @ `6e75a34e`.  Reference sources are read-only under
`vine-city/references/reVC/src`; all fixes are pure Vine under
`vine-city/revc/vehicles/*`, `vine-city/revc/control/car_ctrl.vi` plus tests.

Cross-links: `slop/REVC_PARITY_AUDIT.md` (H-5, H-6, M-7, L-1, L-2, H-10,
H-11, H-13), `slop/REVC_PARITY_VEHICLES.md`,
`slop/REVC_PARITY_CONTROL_TRAFFIC.md`, `slop/REVC_FREEROAM_VEHICLE.md`.

## Finding-by-finding fixes

### 1. H-5 CarGen SwitchOn timer + spawned status
- `vehicles/car_gen.vi`:
  - `car_gen_switch_on(&sys, &g, now_ms)` now sets `timer = car_gen_calc_next_gen(now_ms)`
    (`now_ms + 4`, `CarGen.cpp:39-49`) instead of leaving `timer` unchanged.
    `car_gen_switch_on_at` retained as an identical compatibility alias.
  - `DoInternalProcessing` emits `status: CAR_GEN_STATUS_ABANDONED` (4, matching
    `STATUS_ABANDONED`; `CarGen.cpp:129`), not `CAR_GEN_STATUS_SIMPLE`.
  - Boat policy verified against `CarGen.cpp:92-135`: only boat models set
    `extended_range=true` and use the `z <= -100` `FindGroundZForCoord` path;
    non-boat ground failure returns `None`; bikes/cars are static/engine/lights
    off and `extended_range=false`.
- Tests: `car_gen.switch_on`, `car_gen.switch_on_sets_calc_next_gen`,
  `car_gen.switch_on_at_alias`, spawn car/boat/bike checks now assert
  `CAR_GEN_STATUS_ABANDONED` and boat-only extended range.

### 2. H-6 Floater 9-entry 3x3 volume tables
- `vehicles/floater.vi`: restored exact 9-entry tables from `Floater.cpp:12-41`
  (default/cat/sail/dinghy/speed).  `buoyancy_process_boat_turning` indexes
  `table_i = ix + 3*iy` (reference `i = ix; i += 3;`) so every x column has 3
  distinct y-dependent multipliers.
- Added `floater_volume_multiplier_cell(model, ix, iy)` -> flat `ix + 3*iy`.
  `floater_volume_multiplier(model, i)` now means reference flat index `i`.
- Tests: all 45 table entries checked (5 models x 9 values), cell-index checks,
  and a grid impulse test matching independent reference formula
  `sum(m_i^4)*10/18 = 2.3384583` (boat volume path squares `fThisVolume`).

### 3. M-7 Floater buoyancy rotational speed + ApplyTurnForce
- `vehicles/floater.vi`: new `BuoyancyBoatResult` and
  `buoyancy_process_boat_turning(...)` with explicit vehicle
  `move_speed`, `turn_speed` (angular velocity), local `centre_of_mass`, and
  `turn_mass`.  Per submerged cell:
  - `speed = move_speed + cross(turn_speed, Multiply3x3(matrix, local_r))`
    (`CPhysical::GetSpeed`, `Floater.cpp:111`).
  - When `!no_turn_force`, computes
    `force = finalImpulse * waterNormal`,
    `worldPoint = Multiply3x3(matrix, waterLevel)`,
    `torque = cross(worldPoint - Multiply3x3(matrix, centre_of_mass), force)`,
    accumulates `turn_impulse`, and updates `turn_speed += torque / turn_mass`
    sequentially so later cells observe the updated turn speed exactly like
    `CVehicle::ApplyTurnForce` (`Floater.cpp:115-116`).
- `vehicles/boat.vi` now calls `buoyancy_process_boat_turning` with
  `b.vehicle.angular_velocity`, `centre_of_mass`, `turn_mass` and writes back
  `bres.turn_speed` (while retaining reference `bSeparateTurnForce` 0.4 impulse
  path when `has_hit_wall`).
- Compatibility: original `buoyancy_process_boat(...) -> (Bool, Vec3, Vec3)`
  kept as a no-rotational-state wrapper (explicitly forces no turn force and
  documents that callers needing parity use `_turning`).
- Tests: spinning/off-center boat asserts nonzero torque, exact
  `turn_speed = initial + turn_impulse/turn_mass`, and that
  `no_turn_force=true` suppresses torque while rotational local speed still
  changes damping.

### 4. L-1 Plane bothOnGround + landing/audio hook
- `vehicles/plane.vi`:
  - Jumbo rear path sampling now saves the advanced `p.cur_path_node` from the
    reference loop (`m_nCurPathNode`), rather than discarding it.
  - `both_on_ground` is computed once from exact current/next track node
    (`nodes[cur].on_ground && nodes[next].on_ground`, next wraps to 0 only at
    array end; `Plane.cpp:324-325`), stored on `Plane.both_on_ground`, and used
    for the `right.z += 3*roll.z` branch.
  - Reference landing crossing
    (`PlanePathPosition[plane_id] >= LandingPoint && OldPlanePathPosition <
    LandingPoint`) emits `PLANE_AUDIO_ON_GROUND` into `Plane.landing_events`
    (deferred audio one-shot hook).
- Tests: synthetic path checks transitions node0/1 ground -> true, 1/2 air ->
  false, 2/3 air -> false, 3/wrap0 ground -> true, and one-shot landing audio
  event across `LandingPoint=1200`.

### 5. L-2 Bike IsRoomForPedToLeaveCar exact geometry/collision
- `vehicles/bike.vi`:
  - Added explicit occupant geometry fields (`front_seat_pos`, `back_seat_pos`,
    `door_anim_offset`, `kick_anim_offset`, `seat_offset_distance`, initialized
    from handling/model-derived defaults) + `bike_set_occupant_geometry`.
  - Ported `CBike::GetCorrectedWorldDoorPosition` (`Bike.cpp:2908-2921`) and
    `CPed::GetPositionToOpenCarDoor` bike branch including left/right anim-offset
    x flip, seat offset, `OnSide*max(bboxMax.z-bboxMax.x,0)` correction and
    windscreen kick offset.
  - Ported `CBike::IsRoomForPedToLeaveCar` (`Bike.cpp:2492-2538`):
    front/back seat selection, left-seat x mirror, optional door-offset RF/RR x
    mirror, `up.z<0` +0.5 seat/door shift, `dist` captured before `doorPos.z +=
    0.5`, ped exit point extension `(len+0.6)/len`, LOS line,
    sphere(0.6) at door, upward `z=1000` low-ceiling check and downward
    `z=-1000` grounded check with `upperZ < groundZ` failure.
  - `bike_is_room_for_ped_to_leave_car_ex(...)` is the primary exact API;
    legacy geometry-arg `bike_is_room_for_ped_to_leave_car(...)` delegates to it.
- Tests: RF/LF/RR door position formula, clear left/right/back, no-ground failure,
  LOS wall obstruction, door-sphere obstruction, low ceiling, RF offset mirroring,
  tilted `onSide*diff` corrected door position, upside-down grounded case, compat
  wrapper.

### 6. H-10 Automobile control inputs + physics + status switch
- `vehicles/automobile.vi`:
  - Split physics into `vehicle_physics_step_processed` consuming already
    processed `gas_pedal`/`brake_pedal`/`handbrake_on`/`steer_angle`.
  - Removed fabricated speed-sensitive steering lock
    `1/(1+0.35*speed_ratio)` from both `vehicle_update_physics_inputs` and the
    CAutomobile path.  Steering angle is reference
    `DEGTORAD(steering_lock)*sign(input)*input^2`; ProcessControlInputs retains
    `0.2*time_step` smoothing, Dodo reverse *0.3, burnout, comedy controls,
    disabled-controls brake/handbrake/0.28 speed clamp.
  - `automobile_process_control` now implements the reference status switch:
    `STATUS_PLAYER_REMOTE` (remote blow-up hooks then falls through to PLAYER),
    `STATUS_PLAYER` (ProcessControlInputs + sand slowdown + stored processed
    pedals to physics), `STATUS_SIMPLE` (skips gravity/air, 4 wheels ground,
    simple gear via `CalculateGearForSimpleCar`, radius-0.35 normal wheel
    rotation, early return), `STATUS_PHYSICS` (keeps AI-set pedals, carjack
    brake, sand slowdown), `STATUS_ABANDONED` (0.2/0 brake at rest +0.1 speed
    threshold, handbrake off/steer/gas 0), `STATUS_WRECKED` (brake 0.05,
    handbrake on, steer/gas 0), `STATUS_PLAYER_DISABLED` (low-speed full
    brake/handbrake, steer/gas 0), and `STATUS_PLAYER_PLAYBACKFROMBUFFER`
    (reference default pass-through using stored pedals).  Raw pad gas/brake/
    steer are no longer re-derived from the pad inside ProcessControl.
  - Added remote control flags `disable_remote_detonation` and
    `disable_remote_detonation_on_contact`.
  - `automobile_update_physics` compatibility wrapper promotes default
    `STATUS_SIMPLE` to `STATUS_PLAYER` before processing so existing
    convenience callers keep player driving semantics.
  - Legacy `vehicle_update_physics_inputs` / `vehicle_update_physics` retained
    for deterministic slice/freeroam hashes; inputs preprocessing math matches
    previous behavior except the removed fabricated speed lock (pad has zero
    steering in the golden freeroam/play scenario).
- Deferred hooks (explicitly documented in code): CCarAI::UpdateCarAI /
  UpdateCarOnRails / SteerAICarWithPhysics (control-module calls), ped
  arrested/exit-driver state check in PLAYER_DISABLED, remote RC bandit wheel
  contact check, wet-road sand multiplier (no weather in signature), horn
  timers, ActivateBomb, firetruck/tank/hydraulic special controls, audio/
  particle/wheel visual hooks.
- Tests: no speed sensitivity steering equality at rest vs high speed,
  reference smoothing/steer-angle sequence, all status branches (SIMPLE,
  ABANDONED at rest/moving, WRECKED, PLAYER_DISABLED rest/moving, PLAYER_REMOTE
  fallthrough, PHYSICS/PBACK stored pedals with zero pad), and processed-pedal
  burnout assertion catching pad re-derivation.

### 7. H-11 CarCtrl driver/passenger real ped pool attachment
- `control/car_ctrl.vi`:
  - Extended `CarOccupant` with attachment state: `vehicle_handle`, `seat`
    (-1 driver / >=0 passenger), `in_vehicle`, `ped_state`,
    `ped_type`, `model_index`, `render_ped_in_car`.
  - Added explicit `ControlPedPool` backed by core `Pool[CarOccupant]` with
    `control_ped_pool_new`, `_alloc`, `_get`, `_slot`, `_release`, `_update`,
    `_used`; handles are real `CPool` handles `(slot<<8)|id7`.
  - Added `control_vehicle_setup_driver_with_pool` and
    `control_vehicle_setup_passenger_with_pool` matching `Vehicle.cpp:1788-1834`:
    driver returns existing / requires `RANDOM_VEHICLE` / sets seat -1,
    in_vehicle, PED_DRIVING, bus render false; passenger returns existing,
    taxi/limo front seat remains nil while incrementing `num_passengers`,
    allocates via pool, duplicate civilian same-model cleanup releases new slot,
    bus render false, `num_passengers` increment preserved.
  - Compatibility `control_vehicle_setup_driver/passenger` wrappers use a
    per-vehicle embedded `occupant_pool` (real CPool handles, no `handle*100+...`
    arithmetic) for existing CarAI callers; shared `ControlPedPool` is the
    recommended API.
- Tests in `tests_parity_control_traffic.vi`: real handle identity/immediacy,
  distinct driver/passenger handles, pool slot/used count, occupant
  vehicle/seat/in_vehicle/PED_DRIVING state, repeated setup returns same handle
  with no pool leak, non-RANDOM driver -1, taxi front nil + counter, duplicate
  civilian same-model cleanup/release, release then reallocation, bus render
  flag.

### 8. H-13 tests
- Updated `tests_parity_vehicles.vi`: 9-entry Floater tables, CarGen timer/
  status/boat extended range, Plane transitions, Automobile status/steering,
  Bike room checks; updated `tests_parity_control_traffic.vi` for new ped pool
  API.  Existing tests kept meaningful (no weakened assertions).

## Alternatives considered

| Option | Idea | Outcome |
|---|---|---|
| CarGen timer | Add mutable `now_ms` field to `CarGenSystem` vs pass explicit `now_ms` to `switch_on`. | **Selected explicit `now_ms`** (matches `CalcNextGen` global timer injection) + alias `switch_on_at`. Embedding mutable timer risked divergence from reference CTimer and hidden external updates. |
| CarGen status | Keep `CAR_GEN_STATUS_SIMPLE` numeric alias. | **Rejected**: audit-confirmed mismatch; added `CAR_GEN_STATUS_ABANDONED=4` and left old constant only for existing symbol compatibility. |
| Floater table API | Keep 3-column functions + separate 9-entry cell function; or change existing `floater_volume_multiplier` to flat index. | **Selected flat index matching reference** plus cell helper; tests updated to all nine entries. |
| Floater turn force | Mutate `&Vehicle` inside Floater (close to C++); have floater return only linear impulse and let caller apply torque. | **Rejected direct Vehicle dependency** (keeps Floater standalone/pure explicit state); **selected `BuoyancyBoatResult`** returning impulse + torque + updated turn speed with sequential per-cell update. Legacy tuple wrapper retained for compatibility. |
| Plane landing/audio | Add sound subsystem call vs typed `landing_events`. | **Selected event array hook** (audio subsystem owned elsewhere/deferred). |
| Bike room geometry | Use new function only and delete old 7-arg API vs keep both. | **Selected keep both**: `_ex` primary exact API; legacy geometry-arg wrapper delegates to exact implementation. |
| Automobile physics split | Rewrite existing rigid-body physics to exact reVC multibody / wheel/suspension loop now; or keep legacy wrapper and add processed-status path. | **Selected split**: `vehicle_physics_step_processed` shared by reference status control; legacy `vehicle_update_physics_inputs`/`vehicle_update_physics` kept for deterministic slice/freeroam golden hashes. Full `CAutomobile::ProcessEntityCollision`/`ProcessColModels` remains deferred per existing vehicle parity note. |
| Automobile inputs | Make `automobile_process_control` keep taking raw pad gas/brake after ProcessControlInputs vs consume stored pedals. | **Rejected bypass**: now consumes processed fields, catching burnout/brake-at-rest differences. |
| CarCtrl ped pool | New fields on `ControlVehicle` only; return synthetic CPool-like IDs from `v.handle`; or explicit `ControlPedPool` + embedded fallback. | **Selected explicit `ControlPedPool`** (shared unique handles) with per-vehicle embedded pool compatibility wrapper. Avoided nested `&v`/`&v.occupant_pool` borrow cycle by inlining legacy wrapper allocation. Real ped entity creation/population remains caller hook via pool metadata fields (`driver_ped_type/model`, `passenger_ped_type/model`). |

## Deferred hooks / caveats
- Ped pool stores attachment records, not full `Ped`/`CPopulation` entities (no
  ped CPool/AddPedInCar implementation in peds yet); callers can mirror
  `ControlPedPool` allocations into the ped module. Pool metadata supplies
  spawn type/model; occupancy/seat/vehicle ownership/state is registered.
- Automobile control still uses the documented deterministic rigid-body physics
  core (no full spring/contact cold-model loop), while control/input/status
  behavior now follows reference formulas. Control-module AI/rail hooks and
  special vehicle controls remain deferred.
- Floater legacy `buoyancy_process_boat` wrapper does not carry rotational state
  (use `buoyancy_process_boat_turning` for turn force).
- Bike room collision queries use shared `CollisionWorld` without building/
  vehicle/ped entity filter categories; explicit geometry replaces model/anim
  globals.
- Plane landing audio is an event hook; no audio engine call.
- `tests_vehicle.vi` deterministic physics log trajectory differs from the
  pre-fix baseline where the mixed-steer scenario visited higher speeds because
  the fabricated speed-sensitive steering lock was removed; no hardcoded golden
  position exists in that suite (it asserts invariants/self-determinism), and
  `ALL_REVC_VEHICLE_TESTS ok=true`.  The freeroam golden hash scenario uses
  zero steering, so `vehicle_update_physics` external behavior is expected
  unchanged; full freeroam hash was not re-run in this worktree.

## Verification
- `cargo build --release --bin hivm` -> exit 0 (Finished release).
- Purity boundary check (same rules as `verify.py::check_boundary`) over
  `vine-city/revc/**/*.vi` -> `purity bad: []` (no `&IO`, host file reads,
  caps/kernel, forbidden thread/asset terms).
- Suites (standard libs, `--headless`):
  - `tests_parity_vehicles.vi` -> `ALL_REVC_PARITY_VEHICLE_TESTS ok=true` (307
    `ok=true` lines, 0 failures)
  - `tests_parity_control_traffic.vi` -> `ALL_REVC_PARITY_CONTROL_TRAFFIC_TESTS ok=true`
    (173 `ok=true` lines, 0 failures)
  - `tests_vehicle.vi` -> `ALL_REVC_VEHICLE_TESTS ok=true` (64 `ok=true`)
  - `tests_parity_modules.vi` -> `ALL_REVC_PARITY_MODULE_TESTS ok=true` (73
    `ok=true`)

## Files changed
- `vine-city/revc/vehicles/car_gen.vi`
- `vine-city/revc/vehicles/floater.vi`
- `vine-city/revc/vehicles/boat.vi`
- `vine-city/revc/vehicles/plane.vi`
- `vine-city/revc/vehicles/bike.vi`
- `vine-city/revc/vehicles/automobile.vi`
- `vine-city/revc/control/car_ctrl.vi`
- `vine-city/experiments/revc-slice/tests_parity_vehicles.vi`
- `vine-city/experiments/revc-slice/tests_parity_control_traffic.vi`
- `slop/REVC_PARITY_FIX_VEHICLES.md`
