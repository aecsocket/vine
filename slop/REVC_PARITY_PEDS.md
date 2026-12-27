# REVC_PARITY_PEDS — faithful reVC `peds/` port

Branch/worktree: `exp/revc-parity-peds` @
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-peds`
Base: `exp/revc-parity` @ `b2b1c6a0`.

Reference snapshot (read-only): `vine-city/references/reVC/src/peds/` and
`vine-city/references/gtavc/data/`.  Cross-links:
`slop/REVC_PARITY.md` (overall parity plan/status), `slop/REVC_PARITY.md`
peds row (this note expands the peds slice).

## 1. Scope and outcome

Goal: port the reVC `peds/` subsystem breadth faithfully to pure Vine,
mirroring reVC directory/basename layout, with no raw `&IO`/host paths/
caps/shared globals/threads and no stubs or fake behavior.  Side effects
owned by subsystems that do not exist yet (animation, audio playback,
vehicle autopilot/physics, phone/path-finder, streaming, renderer/camera)
are surfaced as explicit snapshot/context records, handle arrays, sound/
animation ids, flags, or returned decisions, and documented at each hook.

Ported / expanded files under `vine-city/revc/peds/`:

- `ped_type.vi` (new, 414 lines)
- `gangs.vi` (new, 221 lines)
- `ped_ik.vi` (new, 460 lines)
- `ped_routes.vi` (new, 160 lines)
- `ped_placement.vi` (new, 127 lines)
- `ped_chat.vi` (new, 261 lines)
- `ped.vi` (expanded from input/constants-only stub, 2293 lines)
- `ped_ai.vi` (new, 2008 lines)
- `ped_fight.vi` (new, 1433 lines)
- `ped_attractor.vi` (new, 1046 lines)
- `cop_ped.vi` (new, 1179 lines)
- `civilian_ped.vi` (new, 923 lines)
- `emergency_ped.vi` (new, 587 lines)
- `population.vi` (new, 1196 lines)
- `peds.vi` (umbrella updated to declare all peds modules)

`player_ped.vi` was left untouched; existing `tests_ped.vi` /
`tests_weapon.vi` continue to pass.

New tests: `vine-city/experiments/revc-slice/tests_parity_peds.vi`
(348 checks, all `ok=true`).

Reference note: the requested list mentions `PedAI.h`/`PedFight.h`, but
those headers do not exist in the reVC snapshot; their enums/structs live
in `Ped.h`.  `PedDebug.cpp` was not in the requested breadth list and is
still unported.

## 2. Per-file coverage and deferred integration hooks

| Vine module | reVC reference | Faithful covered | Deferred hooks / explicit seams (no fake side effects) |
|---|---|---|---|
| `ped_type.vi` | `PedType.cpp/.h`, `PED.DAT`, `PEDSTATS.DAT` | Exact `ePedType`/flags/stats enums and stat flag bits; `CPedType`/`CPedStats` records and tables; `PED.DAT` parser (type rows + following `Threat`/`Avoid` rows, scaled unknown floats, flag name lookup); `PEDSTATS.DAT` row parser and name lookup; threat/avoid set/add/remove queries. | Hostile/odd `m_name[8]='R'` uninitialized-byte write in C++ ctor intentionally not reproduced (names zeroed strings); unknown names return `NUM_PEDTYPES`/0 instead of `Error()`. |
| `gangs.vi` | `Gangs.cpp/.h` | `GangInfo`/`GangDB` replacing `CGangs::Gang[]`/`GangAttackWithCops[]`; `Initialise` ped/vehicle/weapon setup and override reset; override/model choice with seeded RNG; loaded-model query; attack-with-cops set/get restricted to GANG1..9. | Save/load deferred until serializer exists; standalone `ModelIndices.cpp` not ported, exact constants embedded from reference. |
| `ped_ik.vi` | `PedIK.cpp/.h` | `LimbOrientation`, all six exact `LimbMovementInfo` tables, `PedIK` flags; `MoveLimb` yaw/pitch step/clamp/status exact; torso rotate flag; `RestoreGunPosn`; `LookInDirection`; `LookAtPosition`; `PointGunDirectionUsingArm`; `PointGunInDirection`; `PointGunAtPosition` with shotgun z branch; `RestoreLookAt`; world/local yaw+pitch extraction; `LimitRadianAngle` quirk (`[-25,25]` clamp then wrap). | Clump/RW quaternion writes are not applied to RW frames yet; computed orientations and flags are stored in `PedIK` for the animation integration layer. |
| `ped_routes.vi` | `PedRoutes.cpp/.h` | 200-node `RouteStore` replacing `gaRoutes[]`; init, route lookup/start, add point, `FIX_BUGS` remove/compaction; `SetFollowRoute`, `GetNextPointOnRoute` stop/backward/go-to-start, `HaveReachedNextPointOnRoute`. | Path-finder node generation/selection remains with caller/CPathFind integration. |
| `ped_placement.vi` | `PedPlacement.cpp/.h` | `FindZCoorForPed` via explicit `CollisionDB`/`CollisionWorld` ground queries with `FEET_OFFSET`; `PlacePedOnGround`; `IsPositionClearOfCars` sphere check; explicit `World` sector-ref obstacle queries (`FindObjectsKindaColliding` equivalent) and clear-for-ped variants. | Car-only entity filtering using entity bounds/model metadata deferred until Entity carries model bounds; world variant honours radius/total. |
| `ped_chat.vi` | `PedChat.cpp`, `CPed::WillChat` (Ped.cpp) | Exact 56-entry `CommentWaitTime` table (relative sound ids 0..55); `ServiceTalkingWhenDead`; `ServiceTalking` queue/death/fire/german/random-delay/player-sex logic returning played sound id; `Say` camera height/speed gates and priority override; `WillChat` rules (path-crossing input, tarmac, self, ped type, criminal, cop, player, gang mismatch). | Audio playback (`DMAudio.PlayOneShot`) is returned as sound id; `ThePaths.TestCrossesRoad` is supplied as explicit `path_crosses_road` bool; handles replace pointer comparisons. |
| `ped.vi` | `Ped.cpp/.h`, `General.h` | Large `CPed` record (`Ped`), nested `PedGroup_g0/g1/g2`; constructor defaults, deterministic `PedRng` LCG replacing `CGeneral::myrand`, `PedConfig`; `PedNearInfo` snapshot; position/heading/forward/right/up/matrix/model/collision; type/state predicates and `SetPedState`/`SetMoveState`/`SetStoredState`/`SetWanderPath`/`SetIdle`/`RestorePreviousState`; weapon state wrappers, slots/ammo/delayed request/clear; look/aim flags/timers/turn body/IK head update; seek/flee/chat/clear/teleport; die/dead; model/stats application; velocity/position/orientation/force/gravity hooks. | Anim/blend application, ragdoll, full collision/vehicle surface physics, world-sector ped store, first-person camera leg, and full path selection remain integration hooks; state/objective/animation ids and sound ids are explicit. |
| `ped_ai.vi` | `PedAI.cpp`, `PedFight.cpp` event/investigate helpers, `Ped.cpp` wait/fall/getup | Objective timer/stored/force-stored rules; `SetObjective` base/entity/route/pos/attractor overloads with exact temporary/same-target/boat/vehicle/formation handling; clear/restore/leader clear; formation position and `UpdateFromLeader` decisions; threat input/scan/delayed response/validity and see checks; attack/point-gun reactions and gang inform filter; investigate event setup/tick/clear; wait/duck/fall/getup; `ProcessObjective` decision loop for wait/kill/flee/goto/guard/enter/leave/aim/route/formation/goto-area/mug/etc. | Snapshot records replace entity pointers/globals (`ObjectiveTarget`, `PedThreatInput`, `PedNearInfo`); vehicle/attractor/path/phone/animation side effects are explicit flags/fields/hooks documented in code. |
| `ped_fight.vi` | `PedFight.cpp`, `fistfite.dat` | Exact 32-entry static fight move defaults; `fistfite.dat` parser (times /30, radii, reach, hit level, anim name, damage, flags); `FightTarget` snapshot; 10-sphere upright hit model; `ChooseAttackAI`/`ChooseAttackPlayer` decisions; start attack with/without move table; end fight; defend/stagger/high-low-ground reactions; strike/hit resolution with hit spheres/reach/combo; damage/armor/proofs/drowning/only-player/headshot linger/bleed/in-vehicle kill; point-blank detection; `SetAttack` gun/melee selection; `FightWithVictim` timing/combo/strike loop. | Animation callbacks/ids, particle/blood/glass visuals, sound playback, and exact skinned hit-sphere transforms deferred; sound ids/flags/status returned and hit spheres use upright local frame; die animation selection remains AnimManager hook. |
| `ped_attractor.vi` | `PedAttractor.cpp/.h` | `PedEffect`/matrix transform helpers; `VehicleToEffect` exact 4 ice-cream effects and quadrant chooser; manager typed handle lists/stable handles/effect ids; register/sync/arrival/departure/deregister queue state machine; per-type caps/constants/time/heading/pos/free-slot queries; shelter displacement generation; approachability math; ATM/PIZZA money effects; ice-cream van effect removal. | Line-of-sight and wander-path clearance supplied as explicit booleans by caller (collision/path integration); world 2d-effect scan is caller-supplied candidates. |
| `cop_ped.vi` | `CopPed.cpp/.h` | `CopPed` composing `Ped`; street/FBI/SWAT/heli-SWAT/army/Miami Vice constructors (models/armour/skills/accuracy/delayed weapons); delayed weapon streaming request; `WantedForCops`/`CopPlayerCtx`/`CopAIContext`; pursuit set/clear with swap slots and cop caps; arrest set/enter-car gate/face suspect; crime scan; `CopAI` wanted/disabled/zone/weapon/pursuit/eviction decisions; `ProcessControl`; heli-SWAT abseil; stinger deploy decision. | Vehicle autopilot/handbrake/status, car-crime event list, camera/LOS checks, sound playback, and full police pool/eviction application remain caller hooks (explicit eviction handle/status fields). |
| `civilian_ped.vi` | `CivilianPed.cpp/.h` | `CivilianPed` composing `Ped`; constructor wish-list/fallback/attractor flag; wish-list/attractor predicates; `RunToReportCrime`; `CivilianAI` gun/dead-ped/explosion threat decision tree using stats/fear/temper/player-wanted/phone/gang rules; vacant car stealing scan/action; nearby attractor candidate selection/cycle/registration; `ProcessControl` state dispatch and UNKNOWN infection handle list; distinct `Ped` helper for reporting. | `ScanForInterestingStuff`, phone mesh `FacePhone`/`MakePhonecall`, world vehicle/attractor scans remain deferred hooks with explicit snapshots/returned handles. |
| `emergency_ped.vi` | `EmergencyPed.cpp/.h` | `EmergencyPed` composing `Ped`; medic/fireman constructor/mode; `InRange`; `FireContext`+`FiremanAI` seek/determine/reach/extinguish/wander state machine; `MedicAccidentCtx`/`MedicContext`+`MedicAI` threat handling, ambulance arrival/leave, determine/start CPR/face-to-patient/perform/stop/stand-still/stop state machine including revive effects. | FireManager/AccidentManager/vehicle autopilot/siren/audio callbacks replaced by explicit context snapshots, sound ids, and request flags. |
| `population.vi` | `Population.cpp/.h`, `PEDGRP.DAT` | `PedModelMetaDB`; `Population` counters/caps/reset/totals/creation distance multiplier; `PEDGRP.DAT` parser via `ModelInfoStore`; male/female/sunbather/jeer/solicit/security predicates; civilian/next/police/gang occupation, gang size, couple occupations; `AddToPopulation` decision thresholds/weather/frenzy/interior/exterior caps/forced-cop/gang/security/couple/mall kinds; `AddPed` variants (civilian/armed/cop/gang/emergency/fireman/criminal/prostitute); `AddPedInCar` special vehicles/taxi/gang/Miami Vice indices/carsCanDrive loop; dead-ped-in-front-of-car gates; gang circle/formation/kind math/countdown. | Path coordinate generation, ground/obstacle/camera validation, streaming model-load checks, and actual `World::Add`/placement are caller integration steps; `AddPed` constructs the matching record and returns it. |

## 3. Alternatives considered (including rejected / deferred)

1. **Single flat `Ped` record vs nested subsystem groups.**
   - Initial flat `Ped` with 258 fields failed compilation with Vine
     `search limit reached when finding impl of trait Fork[Ped]/Drop[Ped]`.
     A synthetic 200-field record also hit the limit while 160 fields passed;
     nested records (e.g. two 80-field child records plus parent fields)
     compiled.
   - Considered (a) raising the compiler trait-solver search limit in
     `vine/src`; (b) splitting accessors into separate getter/setter methods
     everywhere; (c) grouping fields into nested child records.
   - Chose (c): fields grouped into `PedGroup_g0`, `PedGroup_g1`,
     `PedGroup_g2` inside `Ped`, keeping logical subsystem grouping while
     reducing derivation depth.  Field access across peds modules was
     mechanically rewritten (`p.field` -> `p.pgN.field`).  Option (a) was
     rejected as modifying core compiler behavior outside the task; option
     (b) would have obscured record compatibility and required rewriting
     tests/APIs more invasively.

2. **Global reVC state vs explicit records/stores.**
   - ReVC globals (`ms_apPedType`, `ms_apPedStats`, `CGangs::Gang[]`,
     `gaRoutes[]`, `CPedAttractorManager` vectors, `CPopulation` statics,
     `CWanted`, `myrand`, `CTimer`/`TheCamera`/`CWorld` reads) cannot be
     shared mutable Vine globals under pure-library rules.
   - Considered module-level static emulation, hidden handle registries, and
     explicit owned stores/context records.  Chose explicit stores passed by
     reference (`PedTypeTable`, `PedStatsTable`, `GangDB`, `RouteStore`,
     `PedAttractorManager`, `Population`, `PedModelMetaDB`,
     `WantedForCops`) and explicit deterministic RNG state (`PedRng`).
   - Cost: more caller plumbing; benefit: pure, testable, no hidden state or
     cross-instance coupling.

3. **Entity/vehicle/world pointers vs explicit handle snapshots.**
   - Considered porting/stubbing full `CPool`/entity/vehicle/path/phone
     interfaces first, or storing raw handles and querying stores in peds.
   - Chose explicit value snapshots (`PedNearInfo`, `ObjectiveTarget`,
     `FightTarget`, `CopAIContext`, `CopPlayerCtx`, `MedicContext`,
     `FireContext`, `AttractorCandidate`, `VacantCarInfo`) + explicit handle
     filters/returns.  This keeps each peds module pure and lets tests drive
     exact decision trees; integration cost is documented at every seam.
   - Rejected fake "all entities visible/always clear" defaults inside
     library logic; caller supplies line-of-sight/path/ground flags.

4. **Same-call same-record borrows in Vine (interaction-net cycles).**
   - Discovered that passing `&record` while also reading `record.field` as
     another argument in the same call (e.g.
     `ped_set_heading(&p, p.pg1.rotation_cur)` or
     `ped_request_delayed_weapon` + `p.pg2.delayed_weapon`) can create a
     runtime `the net created a vicious circle` failure, not a compile error.
   - Considered fixing compiler borrow lowering vs local snapshot values
     before calls.  Chose local snapshots in peds call sites and tests
     (including `ped_calculate_new_orientation`, delayed weapon request,
     route/objective calls, attractor/civilian/cop helpers, population
     occupation calls); verified with full runtime suite without cycle errors.

5. **`CopPed` construction via local `Ped` then wrapper.**
   - Original draft created `let p = ped_new(...); let c = cop_ped_shell(p);`
     then mutated `p` (model/weapons/armour/skills).  At runtime the copied
     shell retained defaults, visible as failing constructor checks.
   - Considered wrapping only at the end or mutating `c.ped` through the
     shell reference.  Chose constructing the shell first and mutating
     `c.ped` in place; all constructor/delayed-weapon tests pass.

6. **Attractor queue copies vs mutable stored attractor references.**
   - `attractor_get` returns an `Attractor` value copy; queue mutations on
     the copy (`a.waiting.push_back`, erase approaching/waiting) did not
     persist in the manager, so arrival/departure/money checks failed.
   - Considered making `Attractor` queues shared handles vs mutating through
     `mgr.attractors.at(handle).assume()` reference.  Chose the latter
     (`let &a = ...at(...).assume()`) for `register_ped_id`,
     `broadcast_arrival`, `broadcast_departure`, and `deregister_ped`;
     reads/queries remain value copies.  Verified full queue flow and ATM/
     pizza money effects.

7. **Animation/audio/path/vehicle integration behavior.**
   - Considered silent no-ops, fake animation ids/positions, or returning
     partial status.  Rejected no-ops/fakes: modules store/return exact
     animation/sound offsets, flags, queue states, and request handles where
     the external layer is missing, while preserving reference decision
     branches.  Consequence: `PedIK` stores `LimbOrientation` values instead
     of writing RW quaternions; `FightStrike` uses upright local hit spheres;
     `ProcessObjective` leaves vehicle/path/phone physics to caller hooks.

8. **Resource loading in library vs tests.**
   - Pure-library peds modules parse caller-supplied `Buffer` + length; they
     never call host `Buffer::from_file`.  `tests_parity_peds.vi` loads
     `ped.dat`, `pedstats.dat`, `weapon.dat`, and `fistfite.dat` in main and
     passes buffers, matching the project layering rule.

## 4. Verification

Run in `/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-peds`
with built `target/release/hivm` (no hivm source changes required):

```
./target/release/hivm vine-city/experiments/revc-slice/tests_parity_peds.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
```
Result: `ALL_REVC_PARITY_PED_TESTS ok=true` (348 checks all `ok=true`).
Loaded assets in test: `ped.dat` 2066 bytes, `pedstats.dat` 3279 bytes,
`weapon.dat` 6908 bytes (37 weapons), `fistfite.dat` 1998 bytes.

Regression checks:

```
./target/release/hivm vine-city/experiments/revc-slice/tests_ped.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# ALL_REVC_PED_TESTS ok=true

./target/release/hivm vine-city/experiments/revc-slice/tests_weapon.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# ALL_REVC_WEAPON_TESTS ok=true

./target/release/hivm vine-city/experiments/revc-slice/tests_parity_modules.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# ALL_REVC_PARITY_MODULE_TESTS ok=true
```

Test coverage spans: ped type/stats DAT parsing and relationship table;
gang init/override/loaded checks; IK tables/limb/look/gun solvers; route
store/add/remove/follow/stop/turn; placement ground/car/world obstacle
checks; chat wait table/queue/camera-speed gates/WillChat; CPed ctor RNG,
state/stored/restore/wander/idle, weapons/delayed, look/aim/turn, seek/
flee/chat/clear/teleport, near-ped cap/lookup, model/stats, gravity/force/
velocity/position, die/dead; PedAI objectives/entity/route/pos/attractor,
wait/duck/fall/getup, reactions/gang inform/threat scan/investigate/
ProcessObjective/formation/leader; fight moves parse, hit spheres, AI/player
attack choice, attack/end/defend, strike/damage/armor/proofs/drowning/
only-player/headshot/bleed/in-vehicle, point blank, SetAttack, FightWithVictim;
attractor transforms/ice-cream effects/approachability/queue/money; cop
constructors/delayed weapons/wanted/pursuit/clear/AI process/crime scan/
arrest/heli-SWAT/stinger; civilian ctor wishlist/report crime/AI threats/
process infection/vacant car steal/attractor use; emergency fireman/medic
full CPR revive cycle; population meta/counters/PEDGRP/occupations/couple/
spawn decisions/caps/cop/gang/security/mall/AddPed variants/AddPedInCar
variants/dead ped gates/placement/countdown.

## 5. Open questions / next experiments

- Wire PedIK/Fight animation hooks to the future AnimManager/RW frame
  application layer; validate quaternion sign/axis conventions against
  `PedIK.cpp` once animation exists.
- Replace upright hit-sphere frame with PedModelInfo col-node transforms
  once model info stores carry skeleton/col bounds; verify hit distances.
- Connect `ProcessObjective`/`CivilianAI`/`CopAI`/`EmergencyPed`/`Population`
  to vehicle/path/phone/attractor/world stores as those subsystems land,
  keeping explicit snapshots as adapter boundary.
- Add standalone `ModelIndices.cpp` port and `PedDebug.cpp` only if needed
  for full parity/developer tooling.
