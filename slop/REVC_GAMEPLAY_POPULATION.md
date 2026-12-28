# reVC Gameplay Population & World Simulation

Topic: Goal #1 gameplay completion — active `CPopulation` runtime, ped/vehicle
population lifecycle, traffic generation, and explicit world simulation for the
Vine City reVC slice.

Branch: `exp/revc-gameplay-population` (based on `exp/revc-parity` @ `1f20b696`).

## Scope / files

- `vine-city/revc/peds/population.vi` — runtime config/state, budgets, rejection
  accounting, streamed-sector gating, despawn policy, simulation counters.
- `vine-city/revc/control/car_ctrl.vi` — `GenerateOneRandomCar` policy/geometry
  request port, shared ped-pool occupant hooks, ground-aware car-on-rails
  update wrapper, FIX_BUGS curve/route advance fix.
- `vine-city/revc/control/car_ai.vi` — shared-pool police/ambulance/firetruck
  occupant setup helpers.
- `vine-city/experiments/revc-play/world_sim.vi` — explicit simulation adapter
  owning active ped/vehicle pools and stepping population, AI, vehicles,
  collision/ground, traffic lights, traffic/parked spawning, and deterministic
  snapshots.
- `vine-city/experiments/revc-slice/tests_population_runtime.vi` — runtime
  tests with real VC data tables and synthetic road/ground fixtures.

Untouched by design: `play.vi`, `freeroam.vi`, `runtime_bridge.vi`,
`control/script*`, `game_logic*`, `core/frontend*`, `renderer/*`, `audio/*`,
`save/*`, and `vine-city/references/` (read-only).

## Architecture

### Pure library policy (`peds/population.vi`)

`PopulationRuntimeConfig` captures tunable gameplay knobs (density, traffic/ped
levels, cheats, spawn intervals, budgets/pool sizes, despawn distances,
streamed-sector requirement, passenger/dead-ped probabilities).
`PopulationRuntime` holds the mutable runtime state:

- run/tick timestamps, active ped/vehicle/occupant counters, per-type counts;
- spawn/remove totals, attempt counters, rejection counters, slot-recycle
  counters;
- streamed-sector id list and per-tick policy helpers.

New library entry points added (all pure, no IO/globals/threads):

- `population_runtime_*` lifecycle/config/query/update helpers:
  `population_runtime_new/config_default/config_copy`, `population_runtime_reset`,
  `population_runtime_apply_config`, `population_runtime_tick_begin`,
  `population_runtime_set_streamed_sectors`,
  `population_runtime_point_in_streamed_sector`,
  `population_runtime_ped_budget_available`,
  `population_runtime_vehicle_budget_available`,
  `population_runtime_can_attempt_ped/vehicle`,
  `population_runtime_should_remove_ped/vehicle`,
  `population_runtime_count_ped/vehicle_added/removed`,
  `population_runtime_record_rejection`,
  `population_runtime_set_traffic_level/set_ped_level/set_cheats`,
  `population_runtime_set_give_peds_weapons/set_all_random_peds_type`,
  `population_runtime_set_ped_recycle/set_vehicle_recycle`.
- `population_add_to_population_decision` now uses
  `PopulationPlayerCtx.player_vehicle_speed_2d` (matching
  `CPopulation::PedCreationDistMultiplier`) and includes zone/gang/cop/emergency
  model selection policy.
- `population_add_ped` places added peds at the requested position/orientation
  via `population_place_added_ped`.

### Traffic request boundary (`control/car_ctrl.vi`)

`CarTrafficSpawnRequest` / `CarTrafficSpawnContext` / `CarTrafficModelInfo`
formalize the `CCarCtrl::GenerateOneRandomCar` policy without creating world
objects inside the policy function:

- caps/budget class selection (random/cop/emergency/boat/rating/gang/cop
  wanted condition), model selection, camera/player-relative angle & preferred
  distance, spawn-rate nibble, water/boat checks, lane/road geometry, curve
  position/time, vertical ground probes, speed-direction gate, on/off-screen
  distance gates, collision clearance, mad-driver/caddy/siren status, and
  returned spawn geometry/autopilot state.
- `car_ctrl_pick_next_node_randomly` is used in the `positionBetweenNodes >=
  0.5` FIX_BUGS branch exactly like `CarCtrl.cpp:482-500`: the route state
  advances and the curve is rebuilt from the old next link (`cur->next`
  segment) and newly chosen link. Without this the generated curve used the
  wrong pair of links/time fraction (observed spawn positions 108/152 instead
  of 110/112 in the synthetic fixture). Reference:
  `vine-city/references/reVC/src/control/CarCtrl.cpp:442-500`,
  `PathFind.cpp:1472-1520`, `Curves.cpp:17-55`.

Documented request-port simplifications:

- `>= 0.5` branch reference uses `pVehicle->GetForward()`/`GetRight()` from
  curve geometry and then `m_nTimeEnteredCurve` bookkeeping; our request
  returns equivalent geometry/autopilot fields for the world adapter to build
  `Automobile` + `ControlVehicle`.
- Dead-ped accident hook after spawn (`PROBABILITY_OF_DEAD_PED_ACCIDENT`) is
  represented as a config flag/stat in the adapter rather than mutating
  population during request policy (deferred debt).
- Emergency vehicle service call spawn (`GenerateOneEmergencyServicesCar`) is
  not yet issued from traffic request; car generator parked spawns are wired.
- Local police speed helper duplicates `FindPoliceCarSpeedForWantedLevel`
  constant table because `car_ai` imports `car_ctrl` (avoid import cycle);
  reference constants match `CarAI.cpp`.
- `FindObjectsKindaColliding` is modeled by explicit neighbor arrays
  (`CarTrafficSpawnContext.vehicles`) plus `CarTrafficModelInfo.col_radius`.

### World simulation adapter (`experiments/revc-play/world_sim.vi`)

`WorldSim` owns:

- `PopulationRuntime` + shared `ControlPedPool` for all on-foot and in-vehicle
  peds, with per-slot `WorldSimPedAux` role/AI side state;
- custom vehicle slot pool (`WorldSimVehicleSlot`) holding `Automobile` +
  `ControlVehicle` (created from request or car generator), with handle
  generation (slot << 8 | id), source, status, and occupant links;
- `CarCtrlState`, `CarGenSystem`, `WantedForCops`, `PedRng`, `GeneralRand`,
  zone/wanted/model state, and per-tick `WorldSimStats`.

`world_sim_update` order:

1. tick bookkeeping + population runtime config/streamed sector sync;
2. `ws_step_peds`: populate near-ped views, run generic objective processing +
   role AI (`cop_ped_process_control`, `civilian_process_control`,
   `emergency_process_control` / `emergency_fireman_ai`), state movement and
   ground/wall checks, matrix placement, extended-range timers;
3. `ws_step_vehicles`: build `CarCtrlWorld`, run `car_ai_update_car_ai`,
   rails steering (`car_ctrl_update_car_on_rails_with_ground`) or physics
   steering (`car_ctrl_steer_ai_car_with_physics`), sync
   Automobile/ControlVehicle, `automobile_process_control_ctx`, ground probes,
   slot writeback, on-screen state;
4. `ws_step_occupants`: leave-car/flee objectives, passenger timers, detach to
   shared ped pool via ground placement, status transition;
5. `ws_step_despawn`: population runtime far/offscreen/dead/wrecked decisions
   with creation-distance multiplier for in-vehicle player;
6. population/traffic/parked spawn:
   - peds: `population_add_to_population_decision` -> path distance segment ->
     synthetic/real path ground clearance/head-room/streamed checks ->
     `ws_spawn_one_ped` (add to shared pool, wander path setup);
   - traffic: `ws_step_spawn_traffic` builds loaded bitsets/model infos/zone
     and request context, calls car_ctrl request, streamed/collision gates,
     adds vehicle + occupants;
   - car generators: `CarGenContext` from slots/models -> parked request into
     same vehicle pool with source parked;
7. `ws_refresh_stats`: fresh `WorldSimStats` snapshot (snapshot fields are
   copied from current state/counters; see Vine lazy mutation caveat below).

Deterministic snapshots: `world_sim_ped_snapshots`,
`world_sim_vehicle_snapshots`, `world_sim_snapshot_hash` (FNV over peds,
vehicles, positions, states, handle/ids) for tests/determinism checks.

## Reference mismatch fixes (with citations)

1. **Curve/route branch for `positionBetweenNodes >= 0.5`**
   (`control/car_ctrl.vi` request): reference `CarCtrl.cpp:442-500` invokes
   `PickNextNodeRandomly` before building the current/next segment curve.
   Our prior code used the pre-advance link pair but the post-advance time
   fraction, producing incorrect geometry. Fixed and covered by the traffic
   spawn geometry test.
2. **`PedCreationDistMultiplier` speed input**
   (`peds/population.vi` `population_add_to_population_decision`):
   `PopulationPlayerCtx.player_vehicle_speed_2d` now feeds
   `ped_creation_dist_multiplier` (reference `Population.cpp` /
   `PedCreationDistMultiplier`). Existing callers default it to `0.0` for
   backwards compatibility.
3. **Initial added ped placement** (`peds/population.vi`):
   `population_add_ped` now calls `population_place_added_ped` so spawned peds
   start at the requested world pos/heading instead of origin.
3b. **Traffic path-closeness gate** (`control/car_ctrl.vi`
   `car_traffic_path_close`): reference `CarCtrl.cpp:331` calls
   `CPathFind::TestCoorsCloseness` (`PathFind.cpp:1760-1780`). The current
   ported full `path_find_do_path_search` blocked indefinitely in the
   synthetic 13-node row fixture when called from inside request generation;
   the adapter uses nearest static-node 2D distance in the same path group
   against the `150 * GenerationDistMultiplier` threshold as a bounded
   stand-in. Revisit once the synthetic graph/path-search scratch-state issue
   is fixed; this is a known approximation, not claimed exact path-length
   parity.
4. **Car generator / shared-pool occupant helpers**
   (`control/car_ctrl.vi`, `control/car_ai.vi`): added pool-aware occupant
   helpers and ground-aware rails update wrapper preserving old wrapper API for
   existing tests/callers (`CarCtrl.cpp` / `CarAI.cpp` occupant setup).

## Vine runtime/laziness findings and workarounds

While wiring the adapter we found several interaction between mutable struct
fields, Option payloads, and lazy field projections in Vine that are easy to
trip in world-state code:

- **Ground probe extraction must be forced before storing/overwriting.**
  `match collision_world_ground_z(...) { Some(gz) => ... gz + 0.7 }` stored
  lazily into a matrix slot that is then overwritten can alias the temporary
  Option/struct cell and hang when the field is later demanded. We force the
  computed scalar through a conditional branch before calling
  `ws_place_ped`, and recompute ground Z from a constant vertical probe each
  tick instead of relying on an unforced old matrix projection.
- **Avoid assigning a field read from the same root record back through a
  nested chain**; for RNG state use `ws_rand_fresh(seed)` fresh local
  `GeneralRand` values seeded deterministically from the configured seed and
  frame/subsystem offset instead of mutating `sim.traffic_rand.seed` in place.
  This keeps traffic/passenger selection deterministic and avoids cyclic
  projections/root corruption through `WorldSim`; `sim.traffic_rand` remains
  the immutable configured seed source. `ped_rng` still updates through
  references and did not exhibit the same issue in these tests.
- **Slot/array writebacks**: vehicle slot mutations in `ws_alloc_vehicle_slot`,
  `ws_free_vehicle_slot`, `ws_add_vehicle_from_request`, `ws_step_vehicles`,
  `ws_step_occupants`, `ws_step_despawn` copy-mutate-write back the slot.
- **Large struct stats**: `ws_refresh_stats` builds a fresh `WorldSimStats`
  literal and assigns once, rather than mutating individual fields through
  nested references. Vehicle rejection counters live in a small
  `WorldSim.vehicle_reject_counts` array (updated copy-add-writeback in
  `ws_note_vehicle_reject`); `WorldSimStats` copies them out together with
  existing `PopulationRuntime` counters. Fields with no dedicated reference
  counter in this milestone (`cop_vehicles_spawned`, `cops_spawned`,
  `vehicles_emergency`, last-kind fields) are intentionally left at zero/
  derived from active counts rather than adding more aliased scalar fields.

These are runtime-language constraints to revisit when the adapter is wired
into `freeroam`/`play`; if the lazy projection bug is fixed in the Vine
compiler/runtime, the explicit forcing/fresh-copy patterns can be simplified.

## Alternatives considered / deferred / rejected

- **A. Put all population state directly in the existing `CPopulation`-style
  module with world globals**: rejected; violates pure library/purity boundary
  and makes deterministic testing hard. Chosen explicit `PopulationRuntime` +
  `WorldSim` context ownership.
- **B. Spawn vehicles/peds by calling world mutation from inside car_ctrl/request
  policy**: rejected; would couple policy to pools/collision and make
  `GenerateOneRandomCar` untestable. Chosen request/context port.
- **C. Use one global/static RNG state**: rejected (pure library, no globals,
  determinism). Chosen `PedRng`/`GeneralRand` fields in `WorldSim` with
  explicit copy-in/copy-out for traffic RNG.
- **D. Store active vehicles in `Array[Option[Automobile]]` only**: partially
  used via slots; chosen unified `ControlVehicle` + `Automobile` slot so both
  rails AI and physics/occupant systems see consistent state.
- **E. Implement full traffic emergency service spawning + dead-ped accident
  immediately**: deferred; documented as config hooks/debt above because the
  core population/traffic budget loop and tests are the current milestone.
- **F. Replace synthetic path/ground tests with loading real world collision
  IPL/path files**: deferred for this test; synthetic 3-row road grid + ground
  box exercises real population/path/traffic policy with real VC data tables
  cheaply and deterministically. Real-map integration belongs to freeroam
  wiring.
- **G. Mutate `sim.stats` fields incrementally**: rejected after observing
  lazy field aliasing hangs in multi-subsystem worlds; replaced with fresh
  snapshot construction + runtime counters.
- **H. Keep a throwaway copy of `CarCtrlState` per request**: tried briefly
  while diagnosing a request-path hang; the hang was actually the full path
  search in `TestCoorsCloseness`, not persistent `CarCtrlState` mutation.
  Rejected in favor of passing `&sim.car_ctrl` directly so reference creation
  timers and rating request counters persist across ticks.
- **I. Replace `TestCoorsCloseness` with full path search**: rejected for this
  milestone because the synthetic grid fixture hangs in the ported search
  path; nearest-node bounded check chosen and documented as an approximation.
- **J. Track all `WorldSimStats` detail counters as new `PopulationRuntime`
  scalars**: tried and reverted; redundant with existing runtime totals and
  more surface for nested-record mutation/laziness bugs. Stats derive from
  existing counters plus a small adapter rejection array; a few fields stay
  zero/deferred.

## Tests

`vine-city/experiments/revc-slice/tests_population_runtime.vi` exercises:

1. runtime config/counters/budgets/streamed-sector/despawn policy/reset;
2. ped population decision/budget/AI wander/subpath movement/ground placement;
3. far despawn + pool slot recycle + handle generation;
4. traffic request -> streamed check -> shared-pool vehicle spawn ->
   driver occupants -> rail AI movement -> deterministic snapshots/clearance;
5. streamed-sector rejection, traffic level 0 disable, green-lights cheat vs
   traffic-light cycle, ped light, and world_sim cheat/level/type setters;
6. wanted level -> on-foot cop pursuit + cop vehicle/model spawn response
   (fixture raises `wanted.max_cops` headroom so on-foot cops do not saturate
   the budget before traffic is enabled);
7. fresh-world deterministic snapshot hash;
8. car generator parked spawn + clear cleanup;
9. gang group/threshold model selection through world simulation.

Run command:

```
./target/release/hivm vine-city/experiments/revc-slice/tests_population_runtime.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib world_sim=vine-city/experiments/revc-play/world_sim.vi --headless
```

## Verification results

Recorded on branch `exp/revc-gameplay-population`:

- `./target/release/hivm vine-city/experiments/revc-slice/tests_population_runtime.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib world_sim=vine-city/experiments/revc-play/world_sim.vi --headless`:
  all 9 sections ok, `ALL_REVC_POPULATION_RUNTIME_TESTS ok=true`.
- Required parity suites (each `--lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless`):
  `tests_parity_peds` ok, `tests_parity_control_traffic` ok,
  `tests_parity_vehicles` ok, `tests_parity_core_systems` ok,
  `tests_parity_modules` ok.
- `cargo build --release --bin hivm` succeeds (existing warnings only).
- Pure-library scan on owned `revc/` files: no `&IO`, `Buffer::from_file`,
  `std::thread`, or thread-spawn calls; only comments mention globals/threads.
- `play.vi`, `freeroam.vi`, and `runtime_bridge.vi` were not touched, so the
  freeroam golden hash path was not modified or rerun here.

## Open questions / next work

- Wire `WorldSim`/`PopulationRuntime` into the freeroam/play runtime path
  (without editing play/freeroam in this branch): streaming sector updates,
  player vehicle/ped context, collision/ground callbacks, pad/input controls,
  rendering entity export.
- Complete emergency service traffic spawns, dead-ped accident hook,
  ambient gunfire config hooks, and full `PedInvestigation`/threat scan inputs
  from real world entities.
- Replace synthetic path/ground fixture with real VC map path/collision data in
  integration tests, and verify freeroam golden unchanged or intentionally
  updated.
