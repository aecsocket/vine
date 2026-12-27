# REVC_PARITY_VEHICLES — vehicles/ depth & breadth parity

Branch/worktree: `exp/revc-parity-vehicles`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-vehicles`) based
on `exp/revc-parity` @ `2ecfe38c` (includes collision/math/text parity ports).
Reference sources are read-only under
`vine-city/references/reVC/src/vehicles`; behavior is implemented in pure
Vine under `vine-city/revc/vehicles/` (no raw IO/host paths, no caps, no
mutable globals, no threads).  Cross-links: `slop/REVC_PARITY.md`,
`slop/REVC_PARITY_COLLISION_MATH_TEXT.md`.

## 1. Coverage / files ported

All requested reVC `vehicles/` basenames now exist in Vine, mirroring the
reference file names (`.h` + `.cpp` clusters per module):

| Vine file | reVC source(s) | Ported behavior |
|---|---|---|
| `vehicles/transmission.vi` (expanded) | `Transmission.cpp/.h` | Existing exact gear-ratio/drive-acceleration port retained; added gear accessor/count, max/cruise/reverse velocity getters, reset-gears, reverse helper. Handles out-of-range gear safely; C++ statics were already results/fields. |
| `vehicles/handling_mgr.vi` (expanded) | `HandlingMgr.cpp/.h`, `handling.cfg` | Full 106 main rows preserved + all 106 `HANDLING_*` id constants; added `BikeHandlingData`/`FlyingHandlingData`/`BoatHandlingData`, parsing of `!` (5 bike rows), `$` (10 flying rows), `%` (11 boat rows), `ConvertBikeDataToGameUnits` (sin/DEGTORAD), `GetHandlingId`, explicit `GetBike/Flying/Boat` pointer lookup/fallback (range/record-based), `HasRear/FrontWheelDrive` helpers, `NUMBIKEHANDLINGS/NUMFLYINGHANDLINGS/NUMBOATHANDLINGS`. Main-row conversion formulas untouched (tests unchanged). |
| `vehicles/vehicle.vi` (expanded) | `Vehicle.cpp/.h`, `Physical.cpp` subset, `AutoPilot.h` | Existing deterministic free-roam `Vehicle` record kept API/behavior-compatible; added full CVehicle base fields (colors/extras/alarms/route seed/passenger handles/counts/door locks/collision/fire/bomb/timers/horn/radio/proofs/vehicle_created_by/veh_type/status/flags), `AutoPilot` record/defaults, enums/constants (car nodes/door flags/locks/bombs/doors/panels/lights/pieces/wheel states/flight models/vehicle types/appearances), constructors `vehicle_new`/`vehicle_new_full`, status/model/pose helpers, type/law/siren/appearance predicates, apply move/turn/gravity/air-resistance force helpers, speed-at-point/effective mass, passenger/driver add/remove/update, lock/enter/exit/jump gates, `CanBeDeleted` handle-based ped info, component alarm/sphere/tyre-nearest helpers, `FlyingControl` Dodo/RCPLANE/plane/RCHELI/heli aerodynamic formulas, `ProcessWheel`/`ProcessBikeWheel`/`ProcessWheelRotation` (no globals; explicit state/inputs), `InflictDamage` core (weapon proof categories, health scaling, fire threshold, bomb arming, explosion), delayed explosion, base `BlowUpCar`, `ProcessControl` base reset/gravity/air. |
| `vehicles/automobile.vi` (expanded) | `Automobile.cpp/.h` subset | Existing free-roam physics/slice untouched. Added `Automobile` record (Vehicle + DamageManager + 6 Door + 20 car-node handles + 4 ColPoints + suspension ratios/timers/skidmark/wheel rotation/position/speed/state arrays + flags/bus timers/fire/ground/physical handles/geometry/bbox/rng), `automobile_new`/`automobile_new_geometry`, model-node table setter, `SetupSuspensionLines` exact geometry formulas, `ResetSuspension`, `ProcessControlInputs` (exit handbrake, steering smoothing, pedal direction/burnout, steer lock squared, comedy controls deterministic RNG, disabled controls, horn), `VehicleDamage` component routing/scaling/proofs/health/fire engine transitions, door open/close/state/ready/missing, component visibility/damage setters, `BurstTyre`, `Fix`, `SetupDamageAfterLoad`, `BlowUpCar` (damage manager/complete damage/flags/component requests), bus door timer + auto door anim, swinging door + bonnet rip, close all doors, boot pop variants, component world positions, `ProcessControl` integrating existing deterministic free-roam physics + wheel timers/contacts/spring ratios/wheel states/rotation/degrees + door process + fire/blow-up + `UpdateWheelColPoints` (ColPoint ground contact points), delayed explosion. |
| `vehicles/damage_manager.vi` | `DamageManager.cpp/.h` | Exact enums (`eEngineStatus`, `eDoorStatus`, `ePanelStatus`, `eWheelStatus`, `eLightStatus`, `tComponent`, `tComponentGroup`), `DamageManager` record, constructor/reset, all getters/setters, `ProgressDoor/Panel/Wheel/Engine`, `GetComponentGroup`, `ApplyDamage` (group multipliers `G_aComponentDamage`, windscreen 0.6x, >150 threshold, light/engine side effects), `FuckCarCompletely` (FIX_BUGS branch), packed 4-bit panels/2-bit lights. |
| `vehicles/door.vi` | `Door.cpp/.h` | `Door` fields/constructor/Init/Open/Process air-resistance swing (explicit vehicle matrix/velocity/angular inputs), angle closed/open helpers, ratio, fully-open (-0.5) and closed predicates; `TrainDoor` fields/constructor/Init/Open/closed/open translation helpers/predicates. |
| `vehicles/floater.vi` | `Floater.cpp/.h` | Explicit `Buoyancy` record + `WaterSurface` patches replacing `mod_Buoyancy`/`CWaterLevel`/vol-distribution globals. Exact model dim tweaks for Predator/Speeder/Reefer/Rio/Squalo/Tropic/Skimmer/Coastg/Dinghy/Marquis/Jetmax, 3x3 step/ratio setup, boat/non-boat volume distribution tables and multipliers, `SimpleSumBuoyancyData` accumulation, simple process, `ProcessBuoyancyBoat` grid damped impulse, `FindWaterLevel`/`Norm`, `CalcBuoyancyForce`. Scalar/Vector out-params returned as updated values (pure Vine). |
| `vehicles/bike.vi` | `Bike.cpp/.h` | `Bike` record with header fields, constructor defaults/animation type mapping (Harley/Vespa/Standard/Dirt), suspension lines/fork geometry, `ProcessControlInputs` (steer/lean/accel-brake/burnout/steer lock), `ProcessControl` two-wheel contact/spring/damper/traction (`ProcessBikeWheel`)/lean/steer matrix integration/ground clamp/fire/blow-up/wheel rotation, `ProcessBuoyancy`, `CalculateLeanMatrix`, `VehicleDamage`, `BlowUpCar`, `BurstTyre`, `ResetSuspension`, `Fix`, `RemoveRefsToVehicle`, bike door flag helpers, room-for-ped clearance query. |
| `vehicles/boat.vi` | `Boat.cpp/.h` | `Boat` record (wake trail/boom door/buoyancy volume/propeller/anchor/fire flags/state), constructor defaults + Marquis boom difference, `ProcessControlInputs` smoothing, `ApplyWaterResistance` exact local-space drag/turn force, `PruneWakeTrail`/`AddWakePoint` (reference point[0] quirk)/vertex wake query, `ProcessControl` collision damage/fire/buoyancy grid/aq plane/propeller thrust steering/suspension lateral/water resistance/turn damping/world bounds/splash impulse/anchor/orientation/Skimmer flying hook, `BlowUpCar`, `Teleport`. |
| `vehicles/plane.vi` | `Plane.cpp/.h` | `Plane` record + `PlaneNode`/`PlaneInterpolationLine`/`PlaneSystem` replacing all statics. Decoded `Buffer` path parser `plane_load_path` (counts/points/2D cumulative t/loop flag), `plane_system_init_planes` (ground z 14 clamp/flags, landing/takeoff transitions, jumbo TAXI/CRUISE keyframe table, path2/path3 durations), `plane_system_update` (jumbo clock keyframes + Dodo/Chopper position/speed formulas + mission temp timing preserving reference LastTimeNotInPlane ordering), `plane_new` constructor, path sampling/ProcessControl matrix/fwd/roll/up/z-height/speed/far-LOD for jumbo & Dodo/Chopper, hit countdown events/scorch/destroy at reference frames, `plane_test_rocket_collision`, mission flags/helpers. |
| `vehicles/heli.vi` | `Heli.cpp/.h` | `Heli` record exact constructor defaults + `HeliContext`/`HeliSystem` replacing `pHelis`/mission statics. `heli_process_control` Catalina target path tables, player hover/chase/fly-away/shot-down target/height/XY/Z acceleration, matrix/rotation, search-light history/interpolation/shooting timers/events, SWAT rope state events. `heli_send_down_swat` reference gates (model/random/distance/ground/rope), SWAT local positions exact, `heli_generate` random/Catalina spawn positions/ids/slot/lock, `heli_system_update` wanted-based random spawn/timer/script heli/fly-away/explosion stages/removal, rocket/bullet/sniper collision tests, Catalina helpers. |
| `vehicles/train.vi` | `Train.cpp/.h` | `Train` record + `TrainNode`/`TrainInterpolationLine`/`TrainSystem` replacing track/line/engine statics. `train_new` exact constructor (doors, mass, air resistance, track id, passengers, status, far-away FIX_BUGS), `train_read_track_file` decoded text parser with rail center shift/2D t/station keyframe generation, `train_system_init_tracks`, `train_system_update` exact El/Subway clock interpolation (including reference Subway total-duration quirk) + station announcements, `train_process_control` rear/front 20-unit path interpolation/matrix/speed/status/far-away/door timer state machine, `OpenTrainDoor`, passengers, hit test, wagon descriptor table (5 El + 8 Subway) + initial wagon creation. |
| `vehicles/cranes.vi` | `Cranes.cpp/.h` | `Crane`/`CraneEntity`/`CraneContext`/`CraneSystem` replacing `aCranes`/NumCranes/CarsCollectedMilitaryCrane statics and pointer fields with explicit handles/state. Init from crane entity models 674/681/682/683/668/842, Activate/Deactivate nearest within 10 units/ground z param, FindParameters/CalcHookCoordinates/SetHookMatrix hook state, GoTowardsTarget/HeightTarget incremental interpolation, RotateCarriedCarProperly, pickup type filters (crusher/military/default), military bit collection, target/carry queries, hook/entity rotation/idle oscillation, complete Update state machine (IDLE scan, GOING collect, ONLY_HEIGHT, LIFTING, ROTATING, DROPPING timers/reward/message events, carried vehicle pose), explicit scan-code vehicle list replacement, UpdateCranes camera radius filter preserving reference condition. |
| `vehicles/car_gen.vi` | `CarGen.cpp/.h` | `CarGenerator`/`CarGenSystem`/`CarGenContext`/model/obstacle/spawn-request records replacing `CarGeneratorArray` statics/pools/world pointers. Setup/SwitchOn/Off (FIX_BUGS guard)/CalcNextGen, blockage 3D overlap, range checks (near/far/force/blocking/boat visible removed/direction dot), internal processing (parked limit, zone model choice/color reset, streaming loaded, boat/car ground queries via explicit CollisionDB/World, spawn request with handle/colors/alarm/doorlock/boat/bike flags, uses decrement/timer), Process one-shot handle/status player takeover/missing pool reset, 4-phase system loop + train/cutscene skip + generate counter, create/init. |

Also added the missing Pad.cpp getters needed by vehicle control/physics in
`core/pad.vi`: `pad_get_car_gun_up_down/left_right`, `pad_get_look_left/right`,
`pad_get_exit_vehicle`, `pad_get_horn_just_down`, `pad_get_car_gun_fired/just_down`,
`pad_get_weapon_just_down` (all explicit mode/disable semantics).

## 2. Deferred hooks / documented partials

Dependencies outside `vehicles/` are still partial; the ports expose
explicit state, callbacks-as-data, handles, event arrays, or return records:

- **Render/RW/objects/particles/audio**: no `RwFrame`/`RpAtomic`/`CObject`/
  `CParticle`/coronas/audio engine objects are created. Car node handles are
  explicit `Array[I32]`; component visibility is `node_visible`; flying
  component spawns are recorded in `flying_components`/`spawned_components`
  event arrays; doors return audio hook codes (`+1` open/`-1` close) or push
  `audio_events`; train/heli shot/rope/explosion events are recorded;
  renderer/particle/splash/corona/UI hooks are deferred.
- **World/streaming/entities/models**: entity/world sector Add/Remove,
  streaming requests/loading, `CVehicleModelInfo` wheel/seat/light positions
  and color/component metadata are supplied via explicit geometry/bbox/model
  tables. Automobile wheel positions are derived from handling dimensions or
  provided through `automobile_new_geometry`; component world positions are
  computed deterministically from bbox geometry rather than RW frame LTMs.
- **Collision**: existing `CollisionDB`/`CollisionWorld` synthetic boxes and
  placed COL instances are used for ground/line queries; `automobile_update_wheel_col_points`
  fills the four `ColPoint` wheel contacts (point/normal/surfaceA/pieceA/depth).
  Full `CAutomobile::ProcessEntityCollision`/multi-model `ProcessColModels`
  wheel-line penetration resolution, `SetUpWheelColModel` RW spheres, and
  `TempColModels`-backed flying/rotor component collisions are deferred
  (existing sweep/substep footprint collision remains the drivable free-roam
  model). `CCollision` primitives and TempColModels themselves were verified in
  the collision/math/text parity pass.
- **Peds/animation/weapons**: occupant handles and passenger operations are
  implemented as stable integer handles; peds are not mutated on
  enter/exit/knock-off; animation blending, driver reactions, SWAT ped
  spawning, drive-by shooting, machine guns, attack bomb entry and
  `KnockOffRider`/`KnockPedOutCar` ped effects are deferred.
- **Vehicle process depth**: `CVehicle::InflictDamage` is the shared core
  returning a `VehicleDamageResult` (applied/fire/exploded/bomb) so
  Automobile can update DamageManager engine status/fire; proof/tyre-pop
  accuracy/delayed explosion/blow-up base are ported. General `CPhysical`
  collision record/response is only represented on the free-roam path
  (`vehicle_update_physics_*`) and not fully replaced by exact reVC spring/
  contact-record physics. Friction forces are folded into velocity/angular
  state (flat `Vehicle` record); full `ProcessCollision` world pair resolution
  is deferred.
- **Automobile**: ProcessControl uses the existing deterministic free-roam
  rigid-body physics step (kept behavior/hash-compatible) enriched with
  wheel/spring/door/damage/fire/ColPoint bookkeeping rather than a line-by-line
  re-implementation of all 5.9k Automobile.cpp render/audio/AI/special
  controls (firetruck/tank/hydraulic/drive-by/particles/corona/RW wheels).
  Bus/soft-top/doors/damage/engine-fire/blow-up/Fix/PopBoot/BurstTyre and
  geometry formulas are ported; airborne/flying modes are handled by
  `vehicle_flying_control` (Dodo/plane/heli paths) while Automobile special
  model-specific branches (Rhino tank/Firetruck/Voodoo hydraulics, Cheat
  locales) are deferred.
- **Bike**: two-wheel physics uses the shared `Vehicle` + `ProcessBikeWheel`
  and explicit contact/spring formulas; animation lean/assoc groups,
  wheelie/stoppie camera, rider lean animation, damage particles and
  `KnockOffRider` are deferred; `ProcessControl` simple AI movement is skipped
  (AI module not ported).
- **Boat**: water-level `normal` comes from flat/planar `WaterSurface`
  patches; no wave normal field deformation; particle/splash/audio/wake
  rendering, camera spray/waterdrops, Skimmer particle wake object, model-info
  bounding dims (provided via bbox) are deferred. Buoyancy grid impulse/turn
  force and propeller/water-resistance/drag formulas are ported.
- **Plane**: path files read via decoded `Buffer` (no FileMgr); streaming LOD
  swap/RW delete, particle explosions/debris, coronas/wing lights, banners/
  trails, temporary plane pool add/remove (UpdatePlanes returns spawn/remove
  requests and mission status stays owned in `PlaneSystem`) are deferred.
  Reference `LastTimeNotInPlane` ordering bug is preserved (spawn branch is
  effectively never entered on same-frame non-plane updates); documented in
  tests. `InitPlanes` reads all path points; `CPLANE_ROTORS` macro branch is
  not built (baseline lacks it).
- **Heli**: wind modifiers, `CWorld::TestSphereAgainstWorld` collision probes
  replaced by explicit `HeliContext` booleans; ropes/particles/audio/camera/
  renders/SWAT population/animation/wanted crime registration are deferred.
  ProcessControl formulas/state/search-light/shoot timers/events and fleet
  lifecycle are ported.
- **Train**: track files via decoded `Buffer`; ground-z correction of track
  nodes and station-coordinate world query are deferred (synthetic/decoded
  track data uses parsed points); RW node door translations skipped; audio
  one-shot/announcement calls become event counts; train collision only marks
  explicit candidate handles/positions; model/world Add/Remove deferred.
- **Cranes**: sector-list scans replaced by explicit vehicle table + scan
  code array; `CObject` hook/delete-car/world remove, replay, camera
  interpolation timer, garage messages (emitted as `event_messages` codes),
  save/load, and audio are deferred; hook/entity matrix updates and all state
  machine motions are pure state.
- **CarGen**: pool allocation/world add/streaming/visibility/audio/debug log
  are external: `DoInternalProcessing` returns a `CarGenSpawnRequest` with
  all constructor fields; model color resolution when colors are -1 and
  vehicle-pool handle allocation are caller/future work. Save/load functions
  from CarGen.cpp are deferred (explicit serializer not yet present).
- **HandlingMgr**: `ConvertDataToWorldUnits` and config-section/ID table extras
  beyond `handling.cfg` main+!+$+% rows are deferred; all 106 vehicle IDs and
  extension records/helpers are present.

## 3. Alternatives considered

| Option | Idea | Pros | Costs/risks | Verdict |
|---|---|---|---|---|
| A. Faithful per-basename pure-Vine modules with explicit state/context (selected) | Mirror each requested reVC vehicles file; replace globals/pointers with owned records, handles, explicit world/water/camera context and spawn/event outputs; preserve existing free-roam vehicle APIs/physics. | Reviewable parity; keeps all existing deterministic tests/hashes; no globals/IO; unblocks each gameplay subsystem individually. | Large surface; some depth is data/state + formulas with renderer/object/audio/particle hooks deferred; two representations (legacy Vehicle flat record and new records composed over it). | **Selected.** |
| B. Rewrite existing `Vehicle`/`Automobile` APIs into full composed Entity/Physical/Vehicle class records | Replace flat `Vehicle` fields with entity/physical composition and full multi-body physics from Automobile.cpp. | Cleaner long-term architecture and closer C++ member layout. | Breaks every existing test/experiment/golden hash that accesses `Vehicle` fields (`pos`, `heading`, `speed`, `wheel_*`, etc.), high regression risk; full 5.9k Automobile physics/render/audio port out of pass scope. | **Deferred**; compatibility kept, new `Automobile` wraps `Vehicle`. |
| C. Keep C++ global/static state (CarGeneratorArray, pHelis, PlaneSystem globals, mod_Buoyancy, cranes) | Transliterate globals/statics and pointers. | Fewer explicit arguments. | Violates pure Vine no-globals/linearity rules; non-deterministic/untestable; not allowed. | **Rejected**; converted to explicit owned state values. |
| D. Keep `CVehicle*`/pointer links and callbacks | Use raw pointer-like handles and indirect global lookup for vehicles/peds/objects. | Close source shape. | No raw pointers in Vine; creates aliasing/cycles; ownership unclear. | **Rejected**; use integer handles + explicit state tables + event return records. |
| E. Integrate exact `col_point`/`temp_col_models`/`ProcessColModels` into Automobile physics immediately | Replace existing swept line physics with full reVC multisurface wheel/contact collision. | Greater collision fidelity. | Changes existing deterministic free-roam trajectory/golden tests and requires full model-info/object/entity collision integration (partial deps); large risk. | **Deferred**; added ColPoint wheel contacts and kept legacy collision path, documented migration. |
| F. Build full event/callback bus for audio/render/particles/objects now | Emit generic callback interfaces for all deferred hooks. | Centralizes hooks. | No closure/virtual callback pattern in pure Vine; dependencies not yet ported; unnecessary abstraction. | **Deferred**; small typed event/request arrays/return fields per module. |
| G. Implement full Floater with mutable `Vec3&` out-params | Mirror C++ `CVector*`/float out params literally. | Signature closer literally. | Vine net cycles/vicious-circle on borrowing fields/values in same call; returned updated tuples/records are safe and deterministic. | **Rejected**; return updated values (`(pos, Vec3)` etc.) and pure state. |
| H. Read handling.cfg/flight.dat/tracks.dat inside revc library via host IO | Port `LoadFile`/FileMgr calls directly. | Simpler load call. | Violates pure library rules (no host paths/raw IO in revc); tests/experiments own decoding. | **Rejected**; decoded `Buffer` parsers. |
| I. Preserve reVC source bugs vs fix them | Either faithfully carry reference quirks or clean them up. | Faithfulness vs intuitive behavior. | Choosing wrong branch alters expected values. | **Selected faithful baseline with FIX_BUGS where prior branch uses it**; reference quirks explicitly preserved/tested where observable: CarGen `m_nUsesRemaining < ~0` fixed guard behavior as FIX_BUGS, Plane LastTimeNotInPlane ordering bug, Cranes UpdateCranes Y comparison condition, Boat wake comparison to point[0], Train Subway speed uses total_duration. |
| J. Skip extension handling sections `!/$/%` or leave them untyped | Keep only 106 main rows and reject unknown rows. | Less code. | Missing bike/flying/boat handling data blocks Bike/Boat/Plane/Heli fidelity; tests can't verify real config. | **Rejected**; parsed all 26 extension rows into explicit arrays/typed records. |
| K. Split physics into separate small test-only models instead of vehicle records | Implement simplified test-only functions separate from modules. | Faster. | Not faithful port, duplicates state, wouldn't satisfy gameplay parity goal. | **Rejected**; behaviors live on the mirrored records/functions and are exercised by tests. |

## 4. Tests / verification

New suite:
`vine-city/experiments/revc-slice/tests_parity_vehicles.vi`
**278 checks ok=true, 0 ok=false**; `ALL_REVC_PARITY_VEHICLE_TESTS ok=true`.

Coverage includes:
- Real `handling.cfg` parsing: 106 main + 5 bike + 10 flying + 11 boat rows,
  exact converted Bike/Maverick/Predator values, fallback pointer ranges,
  drive-wheel helpers, GetHandlingId, ConvertBikeDataToGameUnits.
- Vehicle: full constructor/status/pose/flags/door helpers, force/turn/speed/
  gravity/linear+quadratic air resistance, passengers/driver/deletion ped
  table, locks/enter/exit/jumps, upside-down/side/alarm/roof/taxi/limo, tyre
  nearest selection, bbox sphere touch, InflictDamage proofs/health/fire/bomb/
  explosion, tyre-pop accuracy, delayed explosion/blow-up base, FlyingControl
  heli+Dodo cap, ProcessWheel/ProcessBikeWheel/rotation, base ProcessControl,
  autopilot defaults, transmission helpers.
- DamageManager: defaults/reset, component group mapping for every group,
  ApplyDamage threshold/scaling/windscreen 0.6, door/boot/bonnet/wheel damage,
  progress caps, panel/light bit packing, engine clamp, FuckCarCompletely.
- Door/TrainDoor: init/angle closed/open helpers, open ratio/full/close,
  Process air resistance/bounce, TrainDoor open/closed/translation/full.
- Floater: patch water queries, PreCalcSetup non-boat/Predator/Rio dim
  tweaks, volume tables, SimpleSum first/blend/boat square volume, CalcForce,
  ProcessBuoyancy flat water/above-water, ProcessBuoyancyBoat grid.
- Automobile: constructor defaults/door layout/bus+van+rev+tailgate+no-door
  flags, suspension geometry formula, open/close/missing doors, control inputs
  steering/throttle/brake-at-rest-reverse/burnout/disabled, VehicleDamage
  bumper/door/health engine fire/proof guards, BurstTyre/blow-up/Fix/pop boot/
  close doors/swinging bonnet rip/bus auto door timer/anim, component world
  positions/open-top/visibility, wheel ColPoints, full settle/drive process
  with deterministic free-roam physics + explosion timer.
- Bike: constructor defaults/anim types/suspension lines, inputs steer+lean+
  gas/brake reverse, lean matrix, ground settle/drive with ProcessControl,
  flat-water buoyancy, VehicleDamage/fire, BlowUp, BurstTyre, ResetSuspension,
  Fix, RemoveRefs, door flags.
- Boat: constructor defaults/boom angles/Marquis boom, input smoothing/brake,
  wake add/shift/vertex/prune/expire, ApplyWaterResistance exact Y scale,
  ProcessControl in flat water with throttle/wake/volume, BlowUp, Teleport.
- Plane: constructor defaults, synthetic LoadPath loop/no-loop, InitPlanes
  ground flags/landing+takeoff/keyframes/durations, UpdatePlanes timing,
  ProcessControl jumbo matrix/speed/altitude and Dodo path, real `flight.dat`
  336-node parse, hit countdown frames 20/30/62, mission time flags, rocket
  collision mark, mission flags.
- Heli: constructor/system defaults, random/Catalina generate positions/slots/
  locks/ids, hover->chase transition/target_z/matrix, SWAT send gates/state/
  rope events/local positions, search-light interpolation/focused shooting
  events, rocket/bullet-threshold/sniper collisions, UpdateHelis wanted spawn/
  script spawn/fly-away/shot-down explosion removal, Catalina helpers,
  SWAT position table.
- Train: constructor/doors/status, synthetic track ReadAndInterpret center
  shift/keyframes/right-rail shift, InitTracks + station tables, UpdateTrains
  timing/EL+Subway speeds (including reference quirk), ProcessControl moving
  matrix/speed/status and full door open/half/full/closing/closed state
  machine, AddPassenger, TrainHitStuff, 13-wagon descriptor/creation.
- Cranes: entity init/top flags, FindParameters/CalcHook/GoTowardsTarget/
  GoTowardsHeightTarget incremental+done, height accessors normal/crusher,
  pickup filters (crusher/military/normal), military bits/all-collected,
  Activate nearest/far-noop/crusher+military Z, Deactivate, picked-up/carried/
  targeted queries, RotateCarriedCarProperly, CraneUpdate idle scan target ->
  only-height collect + flags, UpdateCranes top filter hook smoothing.
- CarGen: create/Setup, SwitchOn/Off guard/CalcNextGen, blockage hit/height
  miss, range far/moving away/toward/blocking/generate override/near+force/
  boat visible+occluded, spawn request car/boat/bike/zone model/alarm+lock/
  parked limit, Process one spawn/keep handle/missing reset/player takeover
  timer+60000/blocking, 4-phase system process order/counter/train+cutscene
  skip/init.

Regression commands run in worktree (after `cargo build --release --bin hivm`):
- `tests_parity_vehicles.vi`: **278/278 checks ok=true**
  (`ALL_REVC_PARITY_VEHICLE_TESTS ok=true`)
- `tests_vehicle.vi`: **pass** (`ALL_REVC_VEHICLE_TESTS ok=true`, unchanged
  deterministic physics values)
- `tests_parity_collision_math_text.vi`: **pass**
  (`ALL_REVC_PARITY_COLLISION_MATH_TEXT_TESTS ok=true`)
- `tests_parity_modules.vi`: **pass** (`ALL_REVC_PARITY_MODULE_TESTS ok=true`)
- `cargo build --release --bin hivm`: **pass** (release build completed).
- `python3 vine-city/experiments/revc-slice/run_freeroam.py`: **pass**
  (`rc=0`, all unit suites rc=0, `freeroam_verification.json ok=True (64/64)`),
  including `PASS gameplay.vehicle_drives`, `PASS gameplay.vehicle_ground_contact`,
  `PASS gameplay.enter_exit_vehicle`, `PASS gameplay.state_and_clock`, and
  `PASS gameplay.golden_hash :: obs=249653925 exp=249653925`. Free-roam
  deterministic behavior and existing vehicle physics/APIs were preserved.

## 5. Files added/touched

Added: `vine-city/revc/vehicles/{bike,boat,plane,heli,train,cranes,floater,car_gen,damage_manager,door}.vi`,
`vine-city/experiments/revc-slice/tests_parity_vehicles.vi`,
`slop/REVC_PARITY_VEHICLES.md`.

Modified: `vine-city/revc/vehicles/{vehicle,automobile,handling_mgr,transmission,vehicles}.vi`,
`vine-city/revc/core/pad.vi`, and the root-workspace note copy
`/var/home/boris/Projects/vine/slop/REVC_PARITY_VEHICLES.md`.
