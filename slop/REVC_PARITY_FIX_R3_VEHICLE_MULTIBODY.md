# REVC_PARITY_FIX_R3_VEHICLE_MULTIBODY — round-3 H-10 vehicle/contact/special-control fidelity

Date: 2026-12-27
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-r3-vehicle-multibody`
Branch/base: `exp/revc-fix-r3-vehicle-multibody` based on `exp/revc-parity` @ `b7cc86c5`
Reference: `vine-city/references/reVC` (reading only)
Scope files changed:

- `vine-city/revc/collision/collision.vi`
- `vine-city/revc/vehicles/vehicle.vi`
- `vine-city/revc/vehicles/automobile.vi`
- `vine-city/revc/control/car_ctrl.vi`
- `vine-city/experiments/revc-slice/tests_parity_vehicles.vi`
- `vine-city/experiments/revc-slice/tests_parity_control_traffic.vi`
- `vine-city/experiments/revc-slice/tests_parity_collision_math_text.vi`
- `vine-city/experiments/revc-slice/verify_freeroam.py` (deliberate golden hash update only)

Cross-links: `slop/REVC_PARITY_AUDIT_ROUND2_RESOLUTION.md`,
`slop/REVC_PARITY_AUDIT_ROUND2.md` (H-10/H-11/§3), `slop/REVC_PARITY_FIX_R2_VEHICLES.md`,
`slop/REVC_PARITY_FIX_VEHICLES.md`, `slop/REVC_PARITY_CONTROL_TRAFFIC.md`,
`slop/REVC_PARITY_COLLISION_MATH_TEXT.md`, `slop/REVC_FREEROAM_VEHICLE.md`.

## 1. What was ported / fixed

### 1.1 Collision world explicit categories / filters and col-model contact query (`collision/collision.vi`)

Reference: `core/World.cpp` entity list/sector type filters (buildings/vehicles/peds/objects/dummies),
`collision/Collision.cpp::ProcessColModels` line/sphere transform/mindist semantics,
`Automobile.cpp:3028-3093` (`ProcessEntityCollision` passes `m_aWheelColPoints` and
`m_aSuspensionSpringRatio` as persistent line output/distance arrays).

What changed:

- Added `CollisionFilter` + `collision_filter_all/none/include/exclude/with/allows`
  and explicit category constants `COLLISION_CATEGORY_WORLD/VEHICLE/PED/OBJECT/DUMMY/ALL`
  with `collision_category_for_entity_type` mapping reVC `eEntityType`.
- Added optional `category: N32` to `BoxCollider`/`WorldInstance` (default `WORLD`
  for existing `collision_world_add_box`/`add_instance` callers so existing free-roam/slice
  contracts are unchanged). Added `collision_world_add_box_filtered` and
  `collision_world_add_instance_filtered`.
- Added category-filtered query variants without changing old signatures:
  `collision_world_ground_z_filtered`, `collision_world_process_vertical_line_filtered`,
  `collision_world_find_ground_z_for_3d_coord_filtered`,
  `collision_world_find_ground_z_for_coord_filtered`,
  `collision_world_line_filtered`, `collision_world_sphere_filtered`.
  Old helpers wrap with `collision_filter_all` (all existing callers/tests keep semantics).
- Added `collision_process_col_models_with_lines(...init line points/distances...)`:
  the exact scalar `ProcessColModels` port now accepts caller-persisted line
  `ColPoint`s and `mindist` values, matching reVC where `CAutomobile::ProcessEntityCollision`
  passes `m_aWheelColPoints`/`m_aSuspensionSpringRatio` so successive entities only
  override a wheel hit with a closer one. Old `collision_process_col_models` is a
  wrapper preserving previous API.
- Added `collision_world_process_col_model(&db,&w,&matrix_a,&model_a,&filter)`
  returning `ColModelWorldResult { sphere_points, line_points, line_dists, line_hit }`.
  It tests model A's lines/spheres against filtered synthetic boxes and placed COL
  instances (spheres/boxes/triangles using the scalar `ProcessLine*`/`ProcessSphere*`
  routines and per-instance local-space transforms), with AABB broadphase rejection.
- Tests (`tests_parity_collision_math_text.vi`):
  `col.filtered_ground_line_sphere_categories`,
  `col.filtered_vertical_line_categories`,
  `col.filtered_instance_category_query` cover include/exclude/world/vehicle/ped
  filters on boxes, placed instances, line/sphere/vertical/ground queries and
  no-map ground fallback.

### 1.2 Automobile `ProcessEntityCollision` / `ProcessColModels` contact path

Reference: `Automobile.cpp:3028-3100`, `Automobile.h` fields
`m_aGroundPhysical/m_aGroundOffset/m_aCollisionRecords/m_nSurfaceTouched/m_pCurGroundEntity`,
`Physical.cpp:263-283` (`AddCollisionRecord` dedupe/cap), `Automobile.cpp:4870-4905`
(`SetUpWheelColModel` wheel spheres geometry subset).

What changed in `vehicles/automobile.vi`:

- Added `automobile_build_col_model(&a) -> CColModel` constructing deterministic car
  collision geometry: local bbox bounding box/sphere, four suspension lines from
  `wheel_local_positions + suspension_upper_limit` down by `suspension_line_length`
  (hydraulic-aware), four wheel spheres (`radius = wheel_scale*0.5`, surface
  `SURFACE_WHEELBASE`, wheel piece ids), plus a fallback body sphere. Model-info
  clump/COL geometry remains an explicit caller hook (`automobile_new_geometry`).
- Added `VehicleCollisionEntity` explicit input (`handle`, `entity_type`, `model_id`,
  `transform`, `CColModel`, `position`, `infinite_mass`) and
  `automobile_process_entity_collision`:
  - sets `vehicle_col_processed` when status != `STATUS_SIMPLE`;
  - disables suspension lines for shifted/skip-line/ped entities and for `MI_DODO`
    (`model_id == 0xFFFFFFFE`) vs vehicles (reference condition);
  - calls persistent-line `ProcessColModels`, writes `suspension_spring_ratio` and
    `wheel_col_points` from returned line distances/points;
  - counts wheel collisions (`ratio < 1 && ratio < prev`), records
    `ground_physical`/`ground_offset` for vehicle/object contacts, updates
    `surface_touched` and `cur_ground_entity` for buildings;
  - records deduped collision handles (max 6) and sets `has_contacted`,
    `has_hit_wall` for building or infinite-mass object sphere contacts, and alarm
    timers for vehicle-vehicle records.
- Added `automobile_process_world_col_collision(...filter)` using the new filtered
  col-model world query and the same suspension ratio/wheel-point/contact updates.
- Added flying component detail records: `FlyingComponent` + `Automobile.flying_component_records`
  and `automobile_spawn_flying_component_record` implementing the reference
  `SpawnFlyingComponent` physics fields (model id selection including windscreen
  `MI_CAR_BONNET`, mass 10, turn mass 25, air resistance 0.97, elasticity 0.1,
  buoyancy `mass*GRAVITY/0.75`, velocity 1.5 upward/0.25 downward + 0.75 xy scaling,
  angular velocity x2, component push vector/up translation, `ApplyMoveForce(dist)`
  velocity add, wheel group overrides turn mass 5 / turn speed x 0.5 / air res 0.99,
  temp-object lifetime 20000 / 10000 / 4000ms, 40 temp object cap, wrecked camera push
  hook). Existing `flying_components` group-id array is preserved and set-damage /
  blow-up / swinging bonnet paths also append records.
- Fixed `automobile_vehicle_damage` component damage multiplier (removed erroneous
  `*12` before `CDamageManager::ApplyDamage`, which already applies
  `G_aComponentDamage`; reference `VehicleDamage` passes `impulse*impulseMult`
  directly), and added `automobile_vehicle_damage_ex` with explicit player vehicle/ped
  handles: player-vehicle damage `/1.5` branch, `MI_SECURICA` (`158`) x7 vs player ped,
  RC Goblin/Raider x30 retained, plus existing 250 fire/engine/fire-timer behavior.
  Old `automobile_vehicle_damage` delegates with `-1,-1` for compatibility.

### 1.3 Automobile wheel/contact physics residuals

Reference: `Automobile.cpp:700-1200, 3407-3696`; `Vehicle.cpp:779-1100`;
`SurfaceTable.cpp:99-145`.

What changed in `vehicles/automobile.vi` and `vehicles/vehicle.vi`:

- **Wet-road adhesion:** added `VehiclePhysicsContext.wet_roads` (0..1) and apply
  `surface_get_wet_multiplier(surface, wet_roads)` per wheel only for `STATUS_PLAYER`
  (`Automobile.cpp:955,998,1101,1146`), matching `CSurfaceTable::GetWetMultiplier`.
- **Wet/sand slowdown:** `automobile_sand_effect` now takes explicit `wet_roads`,
  uses reference PLAYER branch (`slowdown *= 1.2 - wet_roads` when `wet > 0.2`,
  model exclusions `MI_RCBANDIT`/`MI_RHINO`) and PHYSICS branch (full `velocity`
  slowdown `* (1 - wet_roads)`, exclusions `MI_RCBANDIT/MI_SANDKING/MI_BFINJECT`).
- **Burst/missing/sand wheel ratio adjustment:** in `vehicle_physics_step_processed_ctx`
  ratios are post-processed in CARWHEEL order FL/RL/FR/RR:
  missing -> 1.0; burst -> deterministic explicit RNG check against range
  `(uint16)(40*fwdSpeed)+98` adding `0.3*(lineLen-springLen)/springLen` clamped;
  sand surface (except Rhino) -> `fwdSpeed *= 0.7` sequentially and
  `f += 0.35*f*(lineLen-springLen)/springLen` with
  `f = max(1 - fwdSpeed/0.3 - 0.7*wet, 0.4)`; contact/compression derived from
  resulting ratios.
- **Burst tyre lateral jitter:** `VehiclePhysicsContext` has explicit
  `burst_rand_fl/rl/fr/rr` in `[0,1)`; `process_wheel` adds
  `Min(contact_fwd, 0.3) * ((rand*2-1)*0.13)` when burst and lateral contact speed
  nonzero (`Vehicle.cpp:823-824`). Added `vehicle_process_wheel_ctx` and
  `vehicle_process_bike_wheel_ctx` with explicit burst random; old
  `vehicle_process_wheel`/`_bike_wheel` wrappers pass centered 0.5 preserving old
  behavior for existing callers, and their placeholder burst branches now apply the
  reference `0.3/0.13` (car) and `0.12/0.05` (bike) constants.
- **Exact per-wheel `tWheelState`:** `Vehicle` now persists
  `wheel_fl_state/fr/rl/rr` (`WHEEL_STATE_NORMAL/SPINNING/SKIDDING/FIXED`).
  Automobile `process_wheel` implements exact state transitions
  (`FIXED` when brake > adhesion and `|contactFwd| > 0.005`,
  `SPINNING` when driving & `contactFwd < 0.2` over adhesion, else `SKIDDING`),
  and returns state in `WheelResponse`; `Automobile.wheel_state` mirrors persisted
  `Vehicle` states in CARWHEEL order; reverse gas clears rear spinning state
  (`Automobile.cpp:1360-1363`). `wheel_*_skid` remains `state != NORMAL` for API
  compatibility.
- **Suspension anti-dive separate turn force:** `process_wheel` now implements
  `fSuspensionAntidiveMultiplier > 0` braking/driving separate `turnDirection`
  (`total - antidive*fwd*wheelFwd` / `0.5*...`) and uses `GetMass(turnDirection)` for
  turn impulse exactly like `CVehicle::ProcessWheel` (`Vehicle.cpp:888-926`).
- **Strong grip / cheat3 / center-of-mass contexts:** `VehiclePhysicsContext` and
  new `AutomobileControlContext` carry explicit `strong_grip1`, `strong_grip2`,
  `cheat3`, `car_has_nitro`, `wb_state_playing`, wet/random fields. Physics step
  passes `gripCheat` to transmission, applies `cheat3` x4 traction,
  non-player-vehicle strong-grip traction/accel multipliers (+1.2/+1.4 and
  +1.3/+1.4), and `process_control_ctx` sets `CentreOfMass.z` for
  strongGrip/cheat3, non-player stabiliser (`centre.z - 0.2*dimension.z`), or
  handling centre.
- **Special jump (cheat3/taxi nitro):** `process_control_ctx` implements the
  reference default special switch for non-firetruck/rhino/voodoo models when
  `cheat3 || car_has_nitro`: PLAYER, speedSq > 0.2^2, `suspensionSpringRatio[0] < 1`
  and `HornJustDown` -> `velocity.z += 0.4`, turn force
  `up * turnMass * 0.01` at forward vector (`Automobile.cpp:646-697`);
  `special_jump_triggered` flags the event (particle/audio hooks caller side).
- **Hydraulic / firetruck / tank / blow-up path / buoyancy / hover / road placement / RC bandit:**
  added explicit pure APIs in `automobile.vi`:
  - `automobile_firetruck_control` (player cannon angle update/clamp, random z
    jitter, matrix cannon position/direction, `water_cannons_update_one` hook;
    AI `STATUS_PHYSICS` furthest-fire targeting via `CFireManager` port, angle delta
    `dt*0.01`, wrap, up/down sine, spray cadence `((time>>10)&3)`), using existing
    `renderer/water_cannon.vi` and `core/fire.vi` ports.
  - `automobile_tank_control` (turret rotation `-Pad.CarGunLR*0.00015*dt`, wrap
    `0..2pi`, shot cooldown 800ms via `TankControlState`, turret base/end local
    offsets `(0,-1.394,2.296)/(0,1.813,2.979)`, rotated end/base, 60-unit ray,
    `collision_world_line_filtered` clamp `point2 = hit - 0.04*(hit-point1)`,
    recoil speed `-0.06*dir`, `z += 0.05`, particle counts/distances, gunflash
    lifespan/hook flags, explosion request).
  - `automobile_blow_up_cars_in_path_candidates` using collision records
    (speed > 0.1, tank_detonate_cars, vehicle, not Rhino, not scorched).
  - `automobile_hydraulic_control` (normal/extended line geometry, wheel radius
    `0.5*wheel_scale`, special col min z/sphere radius, `HYDRAULIC_UPPER_EXT=-0.16`
    / `LOWER_EXT=+0.16`, init/audio 20-state, horn toggle normal/extended,
    car-gun up/down/left/right per-wheel suspension changes, maxDelta/limitDiff
    audio ratio, `setPrevRatio` wheel-radius rescale, non-player reset).
  - `automobile_process_buoyancy` (existing `floater` `buoyancy_process`, exact
    water resistance `pow(1-0.05*impulseRatio, dt)`, real-heli/Seaspar water hit
    branches, move/turn impulse application, in-water/drowning conditions with
    spring-ratio==1 check, velocity z clamp `-0.1`, ped drowning damage flags,
    splash/wheel-splash flags; static raindrop/circle particle timers omitted hooks).
  - `automobile_do_hover_suspension_ratios` (hover water compression/ratio, wheel
    colpoint point/normal/surface water).
  - `automobile_place_on_road_properly` (front/rear strict vertical ground query
    with `map_object_height_*` fallback, reference right/forward/up derivation and
    midpoint/height placement).
  - `automobile_rcbandit_check_hit_wheels` with explicit `RcBanditWheelNeighbor`
    array (10-unit xy check, model 171 skip, scan-code update even on far,
    wheel-sphere vs car bbox when neighbor `springRatioPrev<1` or `STATUS_SIMPLE`).

### 1.4 `CPopulation::AddPedInCar` occupation selection hook (`control/car_ctrl.vi`)

Reference: `peds/Population.cpp:800-910`.

Added explicit occupancy metadata hook:

- `ControlPedOccupation` + `control_ped_occupation_select(...)` porting the
  model/livery switch head exactly: Firetruck -> `PEDTYPE_FIREMAN` model 0,
  Ambulan -> `PEDTYPE_EMERGENCY` model 0, Police/Predator -> `PEDTYPE_COP` /
  `COP_STREET`, Enforcer -> `COP_SWAT`, Rhino/Barracks -> `COP_ARMY`,
  FBIRanch -> `COP_FBI`, Taxi driver -> `PEDTYPE_CIVMALE` / `MI_TAXI_D (28)`,
  Vicechee law enforcer -> `PEDTYPE_COP` / `COP_MIAMIVICE (5)` with
  `miami_vice_index = 2*cycle` driver / `2*cycle+1` passenger.
- `control_ped_pool_apply_occupation` sets pool driver/passenger metadata when
  resolved; `control_vehicle_setup_driver/passenger_with_pool_occupation` use it
  before existing pool setup. Gang/civilian zone occupation selection remains the
  existing population module hook (`resolved=false` leaves explicit metadata).

### 1.5 Tests added / updated

- `tests_parity_vehicles.vi` (new checks):
  `automobile.col_model_build_geometry`,
  `automobile.process_entity_collision_ground_lines`,
  `automobile.process_entity_collision_ped_no_lines`,
  `automobile.process_entity_collision_dodo_vehicle_no_lines`,
  `automobile.process_entity_collision_wall_infinite_mass`,
  `automobile.world_col_collision_world_filter`,
  `automobile.world_col_collision_vehicle_filter_excludes_world`,
  `collision.filtered_queries_categories`,
  `collision.wet_multiplier_surface`,
  `automobile.wet_road_adhesion_context`,
  `automobile.burst_ratio_and_lateral_jitter_context`,
  `automobile.wheel_state_persisted_mapping`,
  `automobile.spawn_flying_component_record`,
  `automobile.firetruck_player_cannon`,
  `automobile.firetruck_ai_target_and_spray`,
  `automobile.tank_control_shot_recoil_los`,
  `automobile.tank_control_cooldown`,
  `automobile.tank_blow_up_cars_in_path_candidates`,
  `automobile.hydraulic_init_special_col`,
  `automobile.hydraulic_horn_extended`,
  `automobile.hydraulic_horn_toggle_off`,
  `automobile.hydraulic_nonplayer_reset`,
  `automobile.process_buoyancy_applied`,
  `automobile.process_buoyancy_dry`,
  `automobile.do_hover_suspension_ratios`,
  `automobile.place_on_road_properly`,
  `automobile.rcbandit_check_hit_wheels`.
- `tests_parity_control_traffic.vi`:
  `vehicle.occupation_select_special_vehicles`,
  `vehicle.occupation_pool_driver_passenger_applied`,
  `vehicle.occupation_unresolved_keeps_explicit_metadata`.
- `tests_parity_collision_math_text.vi`:
  `col.filtered_ground_line_sphere_categories`,
  `col.filtered_vertical_line_categories`,
  `col.filtered_instance_category_query`.
- Existing `tests_vehicle.vi`, `tests_collision.vi`, `tests_parity_modules.vi`,
  `tests_streaming.vi` pass unchanged.

## 2. Alternatives considered (including rejected / deferred)

| Area | Options considered | Decision / reason |
|---|---|---|
| Collision filters | (a) Add global/static category lists; (b) add field to world instances/boxes with filtered APIs and default WORLD category; (c) require callers to maintain separate worlds | Selected (b): explicit pure context, existing `add_*`/`*` query APIs keep compatibility by defaulting/wrapping `filter_all`, callers needing vehicle/ped/object filtering use filtered add/query. (a) rejected (globals); (c) rejected (would force breaking existing world users/tests/streaming). |
| ProcessColModels line persistence | (a) Re-init line points/distances to 1.0 per entity (old behavior); (b) add `collision_process_col_models_with_lines` accepting caller arrays and wrap old API | Selected (b): matches `Automobile.cpp` passing `m_aWheelColPoints`/`m_aSuspensionSpringRatio` across multiple entities; old API preserved for existing callers/tests. |
| Automobile collision geometry | (a) Require full model-info clump/COL instance; (b) build deterministic bbox/suspension lines/wheel spheres/body sphere fallback from existing geometry; (c) skip collision model until streaming model info exists | Selected (b): gives executable contact path and tests now; real model clump/COL remains explicit geometry hook. (a) deferred because model-info/COL binding not in this module; (c) rejected as no progress on H-10 contact debt. |
| ProcessEntityCollision result application | (a) Fully replace default swept-wall + ray wheel solver with world rigid-body contact solver; (b) expose explicit ProcessEntityCollision/world col-model contact APIs that update suspension ratios/wheel points/records/hit flags and keep default physics deterministic; (c) mutate default path immediately | Selected (b): preserves slice/free-roam determinism where intended and exposes correct contact data/records; (a)/(c) would require full CPhysical sector broadphase and per-entity rigid body response for all entities, deferred as documented integration hook. |
| Flying components | (a) Spawn real `CObject`/RW clumps; (b) record all physics/model/lifetime/velocity fields in `FlyingComponent` records + retain group-id array | Selected (b): pure library has no object pool/renderer ownership; records are inspectable and exact physics formulas are ported. (a) deferred to object/render subsystem. |
| Special controls | (a) Auto-dispatch firetruck/tank/hydraulic every `automobile_process_control` call by adding all subsystem dependencies/globals; (b) explicit pure APIs taking WaterCannons/FireManager/Pad/state/world and returning audio/particle/explosion hooks; integrate cheat3/nitro jump in process control; (c) leave all special controls deferred | Selected (b): preserves determinism/context purity, ports all formulas/constants/order and hooks; caller dispatch by model id remains explicit. (a) rejected (needs global water/fire/WB state and mutates unrelated subsystems); (c) rejected (objective requires special control progress). |
| Wet roads / burst RNG / strong grip | (a) Read weather/RNG/cheat globals; (b) extend explicit contexts with deterministic values and default neutral values | Selected (b): pure library/deterministic tests; default freeroam uses dry/no-cheat values except wheel anti-dive/state fidelity changes. |
| Golden hash | (a) Keep old physics only behind opt-in to preserve `1392906524`; (b) apply remaining reference anti-dive/exact wheel state changes in the actual path and update `verify_freeroam.py` with comment; (c) leave hash stale/failing | Selected (b): task asks to continue closing H-10 faithfully; scenario still drives 37.3m with 4 wheel contacts and is deterministic. `verify_freeroam.py` updated from `1392906524 -> 850149922` deliberately, documented in file comment and here. V0 slice fallback unchanged `1848565296`. |

## 3. Remaining hooks / honest debt

- `automobile_process_control`/`_ctx` still uses the single 3D rigid body with
  four handling-derived ray/vertical-line wheel probes and swept footprint wall
  probes. The new `ProcessEntityCollision`/world col-model contact path is explicit
  and updates suspension ratios/wheel colpoints/ground physical/collision records,
  but is not yet the default broadphase/impulse solver inside the freeroam tick.
  Per-entity collider impulses for non-wall dynamic vehicles/objects still need
  caller/`CPhysical` collision pair processing.
- Automobile col model geometry uses deterministic bbox/wheel spheres/body sphere,
  not `CVehicleModelInfo` clump wheel nodes/COL spheres/boxes/triangles; model-info
  `SetUpWheelColModel` exact shape remains a caller geometry hook.
- Hydraulic suspension geometry is stored on `Automobile` and consumed by
  `automobile_build_col_model`/hydraulic state, but the default sampled-wheel step
  still computes wheel geometry from `HandlingData`; callers using hydraulic visual
  col model need the explicit col-model path or a future ctx override for per-wheel
  upper/line lengths.
- Firetruck/Tank/Hydraulic special controls are explicit APIs (water cannon update,
  fire targeting, turret/ray/recoil, hydraulic state machine) and are not
  automatically called inside `automobile_process_control`. Cheat3/taxi nitro
  special jump, wet-road adhesion/sand, strong-grip multipliers, center-of-mass
  adjustment and exact per-wheel state persistence are integrated in process control
  contexts. Tank explosion/particle/gunflash/audio events and firetruck AI audio are
  returned as result data rather than spawning `CExplosion`/`CParticle`/audio; water
  cannon fire extinguish/ped push remains existing renderer/water_cannon caller hook.
- `automobile_process_buoyancy` uses the existing Floater port and returns
  drowning/splash/wheel-splash flags; splash particles, water circles/raindrops
  static timers, water audio and ped drowning damage application are explicit
  caller hooks. `automobile_do_hover_suspension_ratios` still requires caller to
  call it when `hover_cheat` active (water surface not added to process_control ctx).
- Per-wheel state persistence is now exact, but off-ground wheel rotation/speed
  bookkeeping still keeps the simplified `wheel_speed` decay when `wheel_timer == 0`
  rather than reference PreRender per-wheel `ProcessWheelRotation` updates.
  `m_aSuspensionSpringRatio` in our sampled-wheel path stores the normalized contact
  ratio across ticks (existing API/tests rely on `<1` after process) rather than
  resetting to `1.0` at end of ProcessControl; the explicit ProcessEntityCollision
  path uses the reference line-distance semantics.
- `automobile_vehicle_damage_ex` still omits: standing-ped anim-delta impulse
  adjustment, building-normal early out (`dot(damageNormal, up) > 0.6`), driver
  "crash" Say, light-break audio, collision particle hooks, wanted/havoc/media stats.
  Property/flying component collision record `ProcessColModels` against parent car is
  a deferred caller/object hook.
- `CPopulation::AddPedInCar` occupation selection covers special service/livery/taxi
  branches; gang/civilian zone occupation + `carsCanDrive` loop remains in the
  existing `peds/population.vi` port/caller hook (`resolution=false`). Ped creation
  weapon removal/anim setup is still existing `ControlPedPool` metadata contract.
- Collision world has no sector lists/scan-code optimization; category tags are
  per-box/per-instance with conservative AABB broadphase in filtered col-model query.
  Existing default `add_*` tags are `COLLISION_CATEGORY_WORLD`, so callers creating
  vehicle/ped/object geometry must use the filtered add APIs when filtering.

## 4. Verification

Build:
- `PATH="$HOME/.cargo/bin:$PATH" cargo build --release --bin hivm` -> Finished release
  (no errors).

Unit suites (all `--lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless`,
streaming with slice libs):
- `tests_parity_vehicles.vi` -> `ALL_REVC_PARITY_VEHICLE_TESTS ok=true`
- `tests_vehicle.vi` -> `ALL_REVC_VEHICLE_TESTS ok=true`
- `tests_parity_control_traffic.vi` -> `ALL_REVC_PARITY_CONTROL_TRAFFIC_TESTS ok=true`
- `tests_parity_collision_math_text.vi` -> `ALL_REVC_PARITY_COLLISION_MATH_TEXT_TESTS ok=true`
- `tests_collision.vi` -> `ALL_REVC_COLLISION_TESTS ok=true`
- `tests_streaming.vi` (+ slice libs) -> `ALL_REVC_STREAMING_TESTS ok=true`
- `tests_parity_modules.vi` -> `ALL_REVC_PARITY_MODULE_TESTS ok=true`
- `tests_parity_animation.vi` / `tests_runtime_integration.vi` (+ slice libs) also
  `ok=true` for freeroam verification log completeness.

Purity boundary (same rules as `verify_freeroam.py::check_boundary` over
`vine-city/revc/**/*.vi`): 262 files, `bad_io=[] bad_file=[] bad_caps=[] bad_conc=[]`.

Freeroam / slice:
- Targeted `freeroam.vi` with slice libs ran 216 ticks:
  `ALL_REVC_FREEROAM ok=true`, `freeroam_state car=... speed=-0.187507898 gear=0
  contacts=4 ... hash=850149922`, streaming sectors active=7/col=103 adds/41 removes;
  drive still 37.289m at tick 120 speed 0.5318, 4 wheels contact.
- `verify_freeroam.py` -> `wrote .../out/freeroam_verification.json ok=True (76/76)`
  after copying targeted freeroam log into `out/` (out tracked artifacts restored to
  baseline before commit as in round 2).
- **Intentional golden hash update:** freeroam golden changed
  `1392906524 -> 850149922` because remaining reference wheel anti-dive turn force
  and exact persisted per-wheel state/ratio paths changed the driven trajectory.
  `verify_freeroam.py` updated with explicit round-3 comment; gameplay checks still
  pass (`vehicle_drives` 37.289m, contact 4, state/clock, frames distinct 4/4).
- V0 slice frozen fallback: `python3 vine-city/experiments/revc-slice/run.py`
  -> `wrote .../out/verification.json ok=True (45/45)`,
  `slice.golden_hash obs=1848565296 exp=1848565296` unchanged.
- Headless Ocean Beach quick-launch (`run_play.py --headless --max-presents 1
  --quick-launch ocean-beach`): rc=0, `play_hud radar_tiles=64 ... colt45_icon=true`,
  `play_first_frame pixels=58026 tris=43154 vis=84 status=0`,
  `ALL_REVC_PLAY ok=true`.

Commit: local commit on `exp/revc-fix-r3-vehicle-multibody` (no push).
