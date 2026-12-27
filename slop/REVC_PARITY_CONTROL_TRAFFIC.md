# REVC_PARITY_CONTROL_TRAFFIC — path finding, traffic control, car AI, and control helpers

Branch/worktree: `exp/revc-parity-control-traffic`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-control-traffic`)
based on `exp/revc-parity` @ `2ecfe38c` (includes collision/math/text parity
ports). References read-only under `vine-city/references/reVC/src/control` and
`vine-city/references/gtavc`; pure `vine-city/revc` library code (no raw
`&IO`, no host paths/file reads, no caps/globals/threads).

## 1. Coverage / ports added

New files mirroring reVC `src/control` basenames; `control/control.vi` declares
all of them alongside existing `script.vi`.

### 1.1 `control/path_find.vi` (`PathFind.cpp/.h` + shared `General.h` helpers)

- Exact constants/config capacities: `NUM_PATHNODES=9650`,
  `NUM_CARPATHLINKS=3500`, `NUM_MAPOBJECTS=1250`,
  `NUM_PATHCONNECTIONS=20400`, `PATHNODESIZE=4500`, `LANE_WIDTH=5.0`,
  `WIDTH_TO_PED_NODE_WIDTH`, `MAX_DIST=INT16_MAX-1`, node/path/switch/route
  enums, temp/detached capacities.
- Explicit records replacing C++ globals/pointers: `PathNode` (int16-quantised
  x/y/z/width/group/flags; bitfields as explicit fields), `CarPathLink`
  (signed 3-bit lanes, uint8 direction, traffic-light/bridge flags),
  `PathInfoForObject`, `TempNode`, `TempNodeExternal`, `MapObject`,
  `PathFindState` owning fixed-capacity arrays + loader tables, `PathFind`
  prev/next pointer encoding in the reference search/path index space
  (`search 0..511`, `path 512+`, `-1` nil).
- `CGeneral.h` helpers with explicit `GeneralRand { seed }` replacing the
  global `myrand_seed`: exact 32-bit LCG (`seed*1103515245+12345`,
  `>>16 & 0x7FFF`), seed/range/true-false, `GetATanOfXY`, `LimitAngle`,
  `LimitRadianAngle` (clamp ±25 + wrap), `GetRadianAngleBetweenPoints`,
  `GetAngleBetweenPoints`, `GetNodeHeadingFromVector`.
- Path data loading: `path_find_parse_paths_ipl` scans decoded IPL `Buffer`
  directly (no host IO/String lines) with `LoadScene` path-section semantics:
  headers `type,id`, 12 lines per group, `type 0` ped / `1` car / `2` water
  car, detached `id=-1` vs model tile `id`, 12-field defaults, `spawnRate*15`
  clamp 15, width scaling, flags (`disabled&1`, `roadBlock&2`, `between&4`),
  `StoreNodeInfo*` (int16 intermediate truncation/division by 16),
  `StoreDetachedNodeInfo*`, `SwapConnectionsToBeRightWayRound` at node 11.
  Real `paths.ipl`: 23,484 node lines parsed; 817 detached car groups, 1,140
  detached ped groups.
- Preparation: `path_find_prepare_path_data` / per-type prep:
  map-object transforms (`CalcNodeCoors`), detached nodes, external node
  merging/collapse/lane mismatch swap, external↔internal links with reference
  `m_connections[j] |= 0x8000` crossing bug preserved, internal segment
  links, car path links with dedup by `(dirX,dirY,x,y)`, lane propagation
  (12 passes, fallback 0), dead-end pruning, isolated ped removal, flood-fill
  groups (`int8` group wrap + `INT8_MIN` check). Real `paths.ipl` result:
  `nodes=9642 car=3351 ped=6291 connections=20350 car_path_links=3445
  groups=10,32`.
- Queries/flags: `CalcRoadDensity`, `TestForPedTrafficLight`,
  `TestCrossesRoad`, `RemoveBadStartNode`, `SetLinksBridgeLights`,
  `SwitchOffNodeAndNeighbours`, `SwitchRoadsOffInArea`,
  `SwitchPedRoadsOffInArea`, `SwitchRoadsInAngledArea` (reference inverted
  `type!=0` selection preserved), `Mark/PedMarkRoadsBetweenLevels*`,
  `FindNodeClosestToCoors` (+FavourDirection, Pair, Nth),
  `FindNodeCoorsForScript`, car placement orientations,
  `GenerateCarCreationCoors`, `FindNextNodeWandering` (explicit LOS bool),
  `DoPathSearch` (Dijkstra bucket linked list + traceback + distance reset),
  `TestCoorsCloseness`, `Save`/`Load` disabled/between-bitsets,
  `TakeWidthIntoAccountForWandering/ForCoors`, `GetNode/GetIndex` encoding,
  `ConnectedNode`/crosses/traffic-light flag helpers.
- Deferred (documented in file): `CPedPath::CalcPedRoute` 40x40 grid
  (`AddBlockade*` needs entity collision bounding boxes/world sector walk),
  `GeneratePedCreationCoors` (camera sphere visibility / ground query),
  `DisplayPathData` (renderer line output), map object registration from
  treadables beyond explicit `ModelObject` records, mobile-only unused
  `ComputeRoute/RecordNodes*/Arrange*/RegisterMarker/Shutdown`.

### 1.2 `control/curves.vi` (`Curves.cpp/.h`)

Exact scalar `CalcSpeedScaleFactor` (dot > 0.9 branch with signed line offset)
and `CalcCurvePoint` including FIX_BUGS boundary comparisons (`between <= coef`
/ `coef <= between`), `3.1415f` cosine constant, `(timeOnCurve*0.001f)`
direction division; returns `(pos, dir)` instead of out-pointers.

### 1.3 `control/auto_pilot.vi` (`AutoPilot.cpp/.h`)

Exact mission/temp-action/driving-style enums; full `AutoPilot` record with
flags explicit and `m_pTargetCar` explicit vehicle handle (-1 nil), path node
array as `Array[I32]` indices (`NUM_PATH_NODES_IN_AUTOPILOT=8`), constructor
defaults with explicit initial timer (`time_to_start_mission/anti_reverse`),
`GetCruiseSpeed`, `ModifySpeed` (current/next link/lane geometry, curve scale,
int32 curve-time truncation, FIX_BUGS `uint32` cast entered-curve), and
`RemoveOnePathNode`. Deferred: `COMPATIBLE_SAVES` Save/Load (`SaveBuf` codec).

### 1.4 `control/traffic_lights.vi` (`TrafficLights.cpp/.h`)

- Exact timing/cycles with explicit `time_ms/wind/green_lights_cheat`:
  `LightForPeds` (12000/15384/16384), `LightForCars1`
  (5000/6000), `LightForCars2` (6000/11000/12000), visual wind blink
  (`0x400`), wind >1.1 / cheat overrides.
- `FindTrafficLightType` (`General::GetATanOfXY` degree quadrants),
  `DoesLineSegmentIntersect`, `is_traffic_light_model` with explicit
  `TrafficLightModelIds` records replacing `MI_*` globals.
- `ScanForLightsOnMap` over explicit `TrafficLightRef` list + `PathFindState`:
  car link traffic-light type/direction assignment with reference
  `numLinks` tie rule, ped crossing-connection traffic-light flag within
  distance/15/50 rules.
- `ShouldCarStopForLight` (next/current `±8` and physics-only previous `±6`
  link checks, direction/route-node condition, type1/2 red/yellow rules),
  `ShouldCarStopForBridge` (GTA_BRIDGE flag logic).
- `DisplayActualLight` split into pure `traffic_lights_compute_display`
  returning colour/position(s)/id for standard, vertical, Miami and
  two-vertical model variants from 2d-effect positions + matrix. Renderer
  registration hooks (coronas, additive shadows, point lights, bright lights,
  camera dot) deferred (no renderer subsystems wired yet).

### 1.5 `control/bridge.vi` (`Bridge.cpp/.h`)

Explicit `BridgeState` (handles + current/default z positions), `BridgeModelIds`,
`BridgeBuildingRef`; `FindBridgeEntities` reverse-pool scan, `Init` default
heights + bridge path-light rectangle, `Update` full GTA_BRIDGE state/timer
cycle (`LOCKED`, `MOVING_DOWN`, `IS_DOWN`, `ABOUT_TO_MOVE_UP`, `MOVING_UP`,
`IS_UP`, uint16 elapsed wrap, lifted/road/weight z updates, path link lights
on transitions), `ShouldLightsBeFlashing`, `ThisIsABridgeObjectMovingUp`.
Reference VC baseline leaves GTA_BRIDGE undefined; the logic is present as
explicit opt-in behavior through flags/state rather than compiled out.

### 1.6 `control/name_grid.vi` (`NameGrid.cpp/.h`)

Exact `CPlayerName`/`CRow`/`CGrid` record layout and implemented reference
methods (`ProcessAny{Left,Right,Up,Down}JustDown`, `Process` call order
controller→display→name display arg `2*unk_4c`). Reference file is largely
`// TODO`; storage/letter helpers, `SetLetter`, `DisplayName` string view,
controller edge latching, inferred cross-append/`AllDoneMakePlayerName`, and
pure `DisplayGrid` no-op are implemented explicitly and documented as inferred
where the reference has TODO bodies. Display/renderer output deferred.

### 1.7 `control/power_points.vi` (`PowerPoints.cpp/.h`)

Exact cut-beta enum values and API with explicit `PowerPoint(s)` state.
Reference bodies are intentionally empty (`// Some cut beta feature`); methods
faithfully remain no-ops (`GenerateNewOne` returns -1, Save writes nothing,
Load ignores, count stays 0). No unreversed logic invented.

### 1.8 `control/car_ctrl.vi` (`CarCtrl.cpp/.h`)

- Explicit `CarCtrlState` replacing all static globals (counters, density
  multiplier, countdown/max cars, last-created times, Miami Vice cycle,
  flattened per-rating car/freq/loaded arrays, 2-entry interesting-car handles
  + times). `Init`/`ReInit`, `AddToCarArray`, `Add/RemoveFromLoadedVehicleArray`
  (cumulative frequencies), `ChooseCarModel`, `ChooseCarModelToLoad`,
  `ChooseBoatModel`, `ChooseCarRating`, `ChooseBoatRating`, `ChooseModel`
  (zone thresholds, cops/gang/rating fallback with loaded predicate),
  `ChoosePoliceCarModel` (Miami Vice/SWAT/FBI/Army + loaded bits), constants
  `GAME_SPEED_TO_*`, `TIME_COPS_WAIT_TO_EXIT_AFTER_STOPPING`, classes,
  `DEFAULT_MAX_NUMBER_OF_CARS=12` (from `core/IniFile.h`), model-id records
  replacing `MI_*` globals.
- Counters/interest list: `UpdateCarCount`, `RegisterVehicleOfInterest`,
  `IsThisVehicleInteresting`, `RemoveFromInterestingVehicleList`,
  `ClearInterestingVehicleList`, `GenerateRandomCars` countdown/emergency
  trigger policy, `EmergencyDue`, bridge area/object model helpers,
  speed-multiplier-with-nodes, `LimitRadianAngle`.
- `ControlVehicle` record (explicit vehicle handle, status/created_by/geometry
  bbox/radius, appearance/veh_type, flags, occupant records with objective/
  timers/Miami Vice flag, steered outputs, heli/plane state, autopilot,
  collision handle) + constructors/occupant setup/UsesSiren/upside-down/
  collided lookup. `CarNeighbor`/`CarPedNeighbor`/`CarObjectNeighbor` explicit
  scan views replace CWorld sector lists; `CarCtrlWorld` holds explicit
  time/wind/traffic-light/player/vehicle/neighbor state.
- Road system/path nodes: `JoinCarWithRoadSystem` (+ Goback route),
  `JoinCarWithRoadSystemGotoCoors` (DoPathSearch/RemoveBadStartNode),
  `FindLinksToGoWithTheseNodes` (`CCollision::DistToLine` from collision
  module), `FindPathDirection`, `PickNextNodeRandomly` (3-stage retry exactly),
  `PickNextNodeToChaseCar` (FIX_PATHFIND_BUG z arg), `PickNextNodeToFollowPath`,
  `PickNextNodeAccordingStrategy`, lane switching/curve timing, `SwitchVehicle
  ToRealPhysics`.
- Traffic/avoidance: `FindMaximumSpeedForThisCarInTraffic`,
  `SlowCarOnRailsDownForTrafficAndLights`, `SlowCarDownForCarsSectorList`
  (explicit array), `SlowCarDownForOtherCar`, `TestCollisionBetween2MovingRects`
  (exact 4-corner width/length proximity math including reference corner x/y
  expressions), `SlowCarDownForPedsSectorList` traffic slow-down/WAIT portion,
  `ScanForPedDanger`; `FindAngleToWeaveThroughTraffic` + WeaveForCar/Ped/Object
  with explicit obstacles and model-id coefficients.
- Steering: `SteerAICarWithPhysics` all temp actions, `OnlyMission` mission
  dispatch, `FollowPath` (path selection/lane/curve/traffic-light/bridge/
  speed style/steering/handbrake), `HeadingForTarget`, `TryingToBlockTarget`
  (+ Stop), `BlockingPlayerForwardAndBack`, `BoatHeadingForTarget`,
  `AttackingPlayer`, `HeliTowardsTargetCoors`, `PlaneTowardsTargetCoors`,
  `FindSpeedMultiplier`, `FindMaxSteerAngle`, `GetPositionAlongCurrentCurve`,
  `DragCarToPoint` geometry with caller-supplied ahead/behind ground heights.
- `UpdateCarOnRails`: WAIT temp action, traffic/light slowdown, strategy node
  pick, STATUS_PHYSICS early return, curve point + random vehicle offset,
  move speed / drag.
- Deferred: full `GenerateOneRandomCar` vehicle construction (needs streaming/
  model/pool/ped/colour/audio/collision), `GenerateOneEmergencyServicesCar`,
  `PossiblyRemoveVehicle`/`RemoveDistantCars`/`RemoveCarsIfThePoolGetsFull`
  (pool/cull/garage/roadblock hooks), ped evasive/flee/look reactions inside
  `SlowCarDownForPedsSectorList` (traffic slow/WAIT ported), collision-poly
  vertical ground query inside `DragCarToPoint` (heights explicit; caller can
  query collision world), trailer/actual siren/car-horn audio, `DragCarToPoint`
  stored-poly invalidation.

### 1.9 `control/car_ai.vi` (`CarAI.cpp/.h`)

- `FindSwitchDistanceClose/FarNormal/Far`; `BackToCruisingIfNoWantedLevel`;
  `CarHasReasonToStop`; `GetCarToGoToCoors`/`GetCarToParkAtCoors`.
- `UpdateCarAI`: status gating, all missions (RAM/BLOCK player far/close/
  handbrake, GOTOCOORDS(*) / straight / accurate / straight accurate,
  EMERGENCYVEHICLE_STOP accident/fire resume + counters, RAM/BLOCK car,
  ATTACKPLAYER, SLOWLY_DRIVE_TOWARDS_PLAYER_1/2, BLOCKPLAYER_FORWARDANDBACK,
  default law-enforcer pursuit/exit), FIX_BUGS time-blocked increments,
  anti-reverse/temp-action logic, 30s random-seed reverse switch,
  bike-law-enforcer mission switch, upside-down WAIT, chase intercept WAIT,
  kill-objective WAIT, siren horn random, cruise speed multiplier smoothing,
  boat/car mismatch WAIT.
- Occupants: `AddPoliceCarOccupants` (FBI/enforcer/police/rhino/barracks/
  predator/vicechee including Miami Vice cycle/timestamps/counters),
  `AddAmbulanceOccupants`, `AddFiretruckOccupants`,
  `TellOccupantsToLeaveCar`, `TellOccupantsToFleeCar` (driver + passenger
  random 200..400 delays, player-driver exception), `TellCarToRam/BlockOtherCar`.
- Police helpers: `FindPoliceCarMissionForWantedLevel`,
  `FindPoliceBoatMissionForWantedLevel`, `FindPoliceCarSpeedForWantedLevel`
  (explicit `max_velocity` handling field), `MellowOutChaseSpeed` (wanted 1/2
  vehicle/on-foot thresholds + slow-player cap), `MellowOutChaseSpeedBoat`,
  `MakeWayForCarWithSiren` over explicit vehicle store (swerves/waits).
- Deferred/simplified: audio cues (`Say`/`PlayCarHorn`), ped pool/objective
  side effects beyond objective/timer fields, accident/fire random lookup
  (explicit world found flags), Miami Vice required flag supplied via world/
  wanted state, `Are*Required` wanted logic external, full pool reference
  registration for target car handle.

## 2. PreparePathData implementation notes (faithfulness/performance)

The faithful reference `PreparePathData` has three O(N²)/O(E·T) scalar scan
loops that are prohibitively slow in interpreted HIVM on real `paths.ipl`
(23,484 lines, 9,642 nodes, 3,445 links). We kept **identical observable
semantics** while replacing those internal scans with indexed structures:

1. **External-node nearest scan**: reference scans all temp nodes 0..len-1
   for each external while shrinking `nearestDist` from 1.0. Replaced with a
   1.0-unit cell spatial hash (`Map[I32, I32]` bucket heads + linked temp
   indices) checking 3×3 neighboring cells, selecting minimum
   `max(|dx|,|dy|)` strictly `<1` with earliest temp-list index tie-break.
   Reference behavior: a candidate only updates when both `|dx|` and `|dy|`
   are `< nearestDist`, then sets `nearestDist=max(|dx|,|dy|)`; ties never
   update, so result is unique minimum max-distance, earliest index. Verified
   output counts/connections unchanged on 100/300/full `paths.ipl` except
   intentional speed.
2. **Internal↔TempList connection scan**: reference scans all temp entries
   ascending for each internal node. Replaced by per-node adjacency lists built
   by descending prepend (preserving ascending temp-entry order). Each node
   still processes link entries in the same order with the same
   `link1`-then-`link2` side selection, connection indices, distance bytes,
   crossing-flag bug (`connections[j] |= 0x8000`) and car-link dedup order.
3. **Car path link dedup scan**: reference scans all existing links for each
   new link (`(dirX,dirY,x,y)` first match). Replaced by a fixed 4096-bucket
   hash table (`Array[I32]` heads + next chain) comparing exact fields and
   returning the first-created match; creation order/index identical.
4. **Dead-end pruning**: reference repeats full-array passes until fixpoint;
   replaced by an exact monotone work-queue pruning (2-core) — same final
   `bDeadEnd` set. (Lane propagation 12-pass cap kept literal.)

Real `paths.ipl` prepare now completes in ~24–25s headless (down from
>300s with naive scans) so the real-asset parity suite is practical.

## 3. Alternatives considered

| Option | Idea / how it works | Attractive | Costs/risks/failure modes | Verdict |
|---|---|---|---|---|
| A. Explicit-state faithful ports per reVC basename (selected) | Mirror every requested file; wrap C++ globals/pointers into owned state/handles/refs; scalar formulas/order; tests per subsystem. | Reviewable file-by-file, keeps pure Vine rules, preserves algorithms/semantics, real pure-library data tests against retail `paths.ipl`. | Large mechanical surface; some reVC subsystems (renderer/audio/ped population/streaming pools) absent so boundary hooks deferred; careful type/literal work in Vine. | **Selected**. |
| B. Thin stubs/re-exports until game integration | Add file names with placeholder APIs, port only what current free-roam uses. | Fast to add files; low risk to existing tests. | Fails "real logic not stubs" and route/AI testability; hides semantic gaps. | **Rejected**. |
| C. Literal C++ class/pointer/global transliteration | Emulate vtables/raw pointers/global statics (`ThePaths`, `CCarCtrl::`, `CGeneral::`). | Closest textual match. | Violates Vine purity/no shared mutable globals; unsafe ownership; not idiomatic/compilable linearly. | **Rejected**. |
| D. Scalar reference-order PreparePathData with no indexing | Keep O(N²/O(E·T)) loops exactly as written. | Most literal algorithm. | Full `paths.ipl` prepare >5 min in HIVM; real-asset tests impractical. | **Rejected** for internal data structures; semantics preserved via indexed equivalents (documented §2). |
| E. Dedicated `control/general.vi` for `General.h` | New file mirroring shared random/angle helpers. | Clearer source ownership. | Outside requested basenames; another module to declare/import; helpers only used by control initially. | **Deferred/rejected**; placed in `path_find.vi` and re-used by CarCtrl/CarAI/Curves consumers. |
| F. Put all of CarCtrl into CarAI or one aggregate file | Reduce cross-module plumbing/types. | Fewer files/imports. | Violates requested basenames/reviewability; mirrors reference split better. | **Rejected**; kept `car_ctrl.vi`/`car_ai.vi` split with CarAI importing CarCtrl (no cycle). |
| G. Skip `paths.ipl` real load in tests | Only synthetic graph tests. | Much faster suite. | Misses parser/seed-data capacity bugs (`NUM_PATHNODES=9650` vs actual 9642, `NUM_PATHCONNECTIONS=20400` vs 20350, `NUM_CARPATHLINKS=3500` vs 3445), fails requested real-data verification. | **Rejected**; real parse+prepare included (~38s suite). |
| H. Bridge compile-time flag emulation vs always-on logic | `#ifdef GTA_BRIDGE` undefined in VC baseline yields no-op Bridge. | Mirrors baseline compile. | Would leave Bridge logic untestable/no-op; task asks bridge states/timers/cycles. | **Selected** full logic behind explicit state/flags; baseline callers with no model flags see no-op. |
| I. Invent NameGrid/PowerPoints TODO behavior vs faithful no-op | Fill unreversed TODO methods with guessed UI logic. | More "complete" APIs. | Unfaithful guesses; PowerPoints explicitly cut beta. | PowerPoints **faithful no-op**; NameGrid present methods exact + inferred minimal helpers clearly documented. |
| J. Callback/closure world interface vs explicit neighbor arrays | Pass entity/world callbacks to CarCtrl/AI. | Flexible. | Vine callbacks/stateful closures + concurrency/aliasing complexity; not needed for pure tests. | **Rejected**; explicit `CarCtrlWorld`/neighbor view arrays. |

## 4. Verification

Commands run in worktree (after `cargo build --release --bin hivm`):

| Command | Result |
|---|---|
| `target/release/hivm vine-city/experiments/revc-slice/tests_parity_control_traffic.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | **166/166 `PARITY_CT` checks ok=true**, `ALL_REVC_PARITY_CONTROL_TRAFFIC_TESTS ok=true`, ~38s (includes real `paths.ipl` parse/prepare/route) |
| `tests_script.vi` (existing) | `ALL_REVC_SCRIPT_TESTS ok=true` |
| `tests_parity_modules.vi` (existing) | `ALL_REVC_PARITY_MODULE_TESTS ok=true` |
| `tests_parity_collision_math_text.vi` (existing) | `ALL_REVC_PARITY_COLLISION_MATH_TEXT_TESTS ok=true` |
| `cargo build --release --bin hivm` | ok (warnings only) |
| purity regex scan of `vine-city/revc/**/*.vi` (`&IO`/`from_file`/caps/`Asset`/thread/spawn/placeholder) | clean |

New test suite covers: curve speed-scale/curve points; General rand/angles;
AutoPilot defaults/ModifySpeed/remove-node; synthetic PathFind closest/
favour-direction/route/same/disconnected/flags/switching/width/save-load/
density/orientations/car-creation; real `paths.ipl` parse/prepare exact counts,
Ocean Beach node/route/favour/pair/link/density; traffic-light cycles/wind/
cheat/visual/type/line/scan car+ped/should-stop-light/bridge/display colours;
Bridge init/find/locked/moving-down/is-down/about/moving-up/is-up/query; NameGrid
defaults/cursor/letters/controller edges/cross append/display; PowerPoints
enum/no-op; CarCtrl state/arrays/ratings/choose models/police model/counts/
interesting-list/generate countdown/emergency/vehicle occupants/road join/
steer missions+temp actions/avoidance/slowdown/weaving/rails/drag/heli/plane/
node pick; CarAI switch distances/tell ram+block/occupants/leave+flee/police
mission+speed/mellow chase/open water/multiplier/GOTOCOORDS parking/emergency
resume/abandoned/ramplayer chase/back-to-cruising/helpers/make-way.

## 5. Caveats / next steps

- Wire real `PathFind` + `CarCtrl`/`CarAI` into the free-roam/traffic entity
  pools once `vehicles/CarGen.cpp`, pedestrian population, model wrapping and
  streaming pools land; current traffic scans use explicit neighbor arrays.
- Port `CPedPath::CalcPedRoute`, `GeneratePedCreationCoors`, renderer light/
  shadow/corona registration for `DisplayActualLight`, `DisplayPathData`, and
  `AutoPilot` compatible saves when their dependent subsystems exist.
- `CarCtrl::GenerateOneRandomCar` / emergency-services vehicle creation need
  full vehicle/pool/ped/colour/audio/ground-collision integration; policy
  helpers/countdown/model selection are tested now.
- Add more oracle trajectories (fixed-step `UpdateCarOnRails`,
  `UpdateCarAI`, traffic light stop gates) once real entity/pool wiring is
  available; consider adding this suite to `run_freeroam.py` when suite time
  budget permits (~38s real-asset test).
