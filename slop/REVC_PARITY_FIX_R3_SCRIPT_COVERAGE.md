# reVC parity fix R3 — remaining script coverage

## Scope and outcome

Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-r3-script-coverage`
Branch: `exp/revc-fix-r3-script-coverage` (based on `exp/revc-parity` @ `b7cc86c5`).

Task: implement the remaining deferred active reVC script commands from
`control/Script*.cpp` in pure Vine, update coverage metadata, add
reference-derived tests, keep the build/tests/purity green, and commit locally.

### Coverage before/after

`script_debug.vi` coverage metadata is the single source of truth. Each entry
packs `command id | (status << 16) | (group << 20)`.

| Metric | Before (R2) | After (R3) | Delta |
|---|---:|---:|---:|
| `HANDLED_ACTIVE` | 680 | **1016** | +336 |
| `DEFERRED_ACTIVE` | 344 | **8** | -336 |
| `INACTIVE_UNHANDLED` | 374 | 374 | 0 |
| `INACTIVE_COMPAT` | 59 | 59 | 0 |
| Total active (`handled + deferred`) | 1024 | 1024 | 0 |
| Total metadata entries | 1457 | 1457 | 0 |

The remaining 8 deferred active entries are `COMMAND_SPECIAL_0`..`_7`
(ids 178..185). Their reference handler body is only
`script_assert(0); return 0;` (debug-build invalid opcodes, no parameters
consumed). They are intentionally left as explicit deferred/unsupported
entries rather than replaced by a Vine no-op.

All other 336 previously-deferred active commands now have handlers in the
owned script files. Offline decoding of the workspace `main.scm` (var space
34336, object size 39244, code starts at 39652, main range ends at 204596,
97 mission ranges, file size 1269133) showed 284 of the 344 deferred commands
are referenced by shipped assets; the full decode of all 98 ranges succeeded
with comments stripped and PC metadata corrections:
`CHAR_FOLLOW_PATH` consumes 6 params, `ARE_MEASUREMENTS_IN_METRES` consumes 0,
`GET_CLOSEST_OBJECT_OF_TYPE` returns 0 without consuming params,
`LOAD_AND_LAUNCH_MISSION` / `..._EXCLUSIVE` return 0 without consuming params.

## Implementation summary

### Core (`script.vi`) and shared locate/area helpers (`script5.vi`)

- 88..95 var-to-var integer/float add forms (global/local combinations,
  two `read_var_ref` inputs, write back first var).
- 158 `CHAR_FOLLOW_PATH` (6 params, ground query for low z, walk/run move
  state, `OBJECTIVE_NONE`, follow-path fields/ped state).
- 194 `IS_POINT_ON_SCREEN` using the ported camera visibility math.
- 195/196 debug flag on/off.
- 215 `LAUNCH_MISSION` starts a child script with mission flags;
  216 `MISSION_HAS_FINISHED` processes mission cleanup when called from a
  mission script.
- 227..262 locate matrix: shared `script5_process_locate_actor` and
  `script5_process_locate_target` covering player/char any/on-foot/in-car,
  stopped variants, char/car/object target variants, 2D/3D box geometry,
  exact 6/8 (actor) and 5/6 (target) parameter counts, debug trailing param
  consumed, target world position in vehicle.
- 268 `GIVE_REMOTE_CONTROLLED_CAR_TO_PLAYER` allocates RCBANDIT through the
  runtime pool and enters explicit remote-mode state (planar z grounded);
  289 `IS_PLAYER_IN_ZONE` and 291 `HAS_CHAR_SPOTTED_PLAYER`.
- 508..519 locate-car target variants plus 1137..1142 locate-char-object
  variants via the shared target helper.

### Script2 (`script2.vi`, 300..499)

- 331/332 car generator create/switch (12 inputs + 1 output var; z+0.015,
  explicit `ScriptCarGenerator` slot state, switch uses remaining delay/off
  semantics, active count).
- 338/348 `SET_ZONE_CAR_INFO` / `SET_ZONE_PED_INFO` (label + 12 params,
  gang density accumulation through `zones_set_zone_*`).
- 340 `IS_CHAR_IN_ZONE` (peeked label consumed only when found, matches
  reference peculiar IP rule).
- 343..346,351,352 camera control/restore/fixed position/point at coord using
  the real `CameraRig` (`CAMCONTROL_SCRIPT`, fixed-mode source/up-offset).
- 361..363 fade colour/do fade/get fading using `CameraRig` fade state and
  mirrored frontend fade fields.
- 483..485 print-with-number big/regular/jump; 487/488 road on/off via
  `path_find_switch_roads_off_in_area` (bounds sorted like reference).
- 489..493 passenger counts, max passengers, car density multiplier, car
  heavy flag, clear char threat search; 496 max wanted level; 499
  `IS_CAR_IN_AIR_PROPER` (`collision_records == 0`).
- Updated mark-no-longer-needed / dont-remove handlers to call runtime
  entity cleanup and remove mission-cleanup entries with the right kind.

### Script3 (`script3.vi`, 500..799)

- 545 apply brakes pad flag; 554/555 ped-road switches; 556..560 look-at/stop
  looking (`look_flag`, target handle, 60000 timer); 565..567 gang ped/car/
  weapon tables.
- 572/573/662/755 special character/model request/loaded/unload using
  explicit runtime streaming state (`MODEL_STREAM_UNLOADED/LOADING/LOADED`),
  lower-cased labels, correct 1-based char / 0-based model indexing.
- 579 personality (`ped_stats`), 580 cutscene offset, 581 anim group.
- 591/592 `DRAW_CORONA` / `DRAW_LIGHT` append explicit
  `ScriptCoronaEvent` records consumed by renderer consumers.
- 657/658 char/player heed threats; 660 can-respray car (`fixed_colour`);
  681/682 only-damaged-by-player; 685..696 all player angled-area variants
  through `script5_process_player_angled_area` (fixed to use reference
  `general_get_radian_angle_between_points`, not raw `atan2`; exact 7/9
  input params, sorted 3D z/stopped/mode checks).
- 704/705 closest char/car node; 714..716 on-screen checks using camera
  visibility math; 723..726/731 boat goto/stop/cruise/player shooting in area;
  740..747 cutscene load/create object/anim/start/time/finished/clear/jumpcut
  using explicit `ScriptCutsceneState` and object pool deletion; 765
  `PRINT_WITH_2_NUMBERS_NOW`; 782..790 jump/taxi stats.

### Script4 (`script4.vi`, 800..999)

- 804 zone group, 810..812 attribution flags, 816..818 player never-tired /
  fast-reload / char bleeding, 860/861 save-menu / save-finished condition,
  867/869/870 ice-cream jingle (siren/alarm flag), zone/dynamic/action misc.
- 877 sky/object operations per reference where ported; 882/883/886/887/894
  pickup/object damage/visibility/random char helpers, 899 checks.
- 900 `PRINT_STRING_IN_STRING_NOW`; 906/907/909..914 sprite/rect/texture
  dictionary storage in `ScriptIntroRect` / loaded sprite state; particle
  effect, sphere marker, random car for car park, camera front/behind.
- 925 `HAS_IMPORT_GARAGE_SLOT_BEEN_FILLED`; 929 `ACTIVATE_SAVE_MENU`;
  965 `PRINT_WITH_2_NUMBERS_BIG`; 968 `CMakeObjectTargettable`; 979..986
  place-object/dynamic/visibility/world/save-object queries.

### Script6 (`script6.vi`, 1000..1199)

- 1002/1005/1009/1010/1032/1033/1041/1046/1047/1053/1059/1060/1064/1070/
  1071/1075/1076..1079/1086..1088/1093/1094/1104/1108/1117/1119/1120/
  1123..1126/1129/1131/1137..1142/1162/1163/1171/1180..1183/1185..1189/
  1198/1199 implemented.
- Highlights: zero-param `LOAD_AND_LAUNCH_MISSION` and
  `GET_CLOSEST_OBJECT_OF_TYPE` (no stream consumption, matching reference PC
  build); `LOAD_AND_LAUNCH_MISSION_INTERNAL` explicit launch request state;
  `SET_NEAR_CLIP`, car traction/avoid-level/random-route/tank flags,
  `ARE_MEASUREMENTS_IN_METRES` (false in this build, no params), threat bits
  per ped type, fastest-time/highest-score stats, credits start/stop/done,
  single particle event, `SET_PLAYER_HOOKER` timers, attach/detach char to
  car, debug camera getters, interpolation camera parameters,
  `GET_RANDOM_COP_IN_AREA` (model/type filters + last-random-ped exclusion),
  `SET_CHAR_OBJ_FLEE_CAR`, int-var set/equality commands, object path
  lifecycle in `Fluff.script_paths` (`INITIALISE/START/SPEED/POSITION/CLEAR`;
  no `spath*.dat` node loading), heli goto coords, particles, etc.

### Script7 (`script7.vi`, 1200..1399)

- 1209 closest straight road, 1212 cutscene loop anim, 1213 convoy,
  1214/1215 havoc reset/get, 1223 security camera, 1234 plane goto (plane
  orientation hook), 1235 nth closest car node, 1237 weaponshop corona event,
  1239..1242 freeze/drown/object collision/object-collision query, 1243
  remove RC mode, 1247 heli stabiliser, 1252 collision request event,
  1260 zone civilian car info, 1264..1266 waiting-for-world-collision
  predicates, 1268 attach char to object, 1273/1274 extra colours, 1276
  wheelie stats output+reset, 1278 burst tyre (bike index mapping/all-wheel
  shortcut), 1279 no-objective ped query, 1282 sprint objective, 1283 swat
  rope event, 1286 vehicle model components (`VehicleSharedState`), 1287 lift
  camera, 1288 close car doors, 1291 pop boot, 1293 leaving-to-die objective,
  1294 colliding entity, 1296 wander-path-clear geometric vehicle check,
  1301 exclusive no-op (reference), 1303/1304 property pickups, 1305 freeze
  car+dont-load, 1314 disable cutscene shadows, 1315 glass shattered query,
  1316/1317 cutscene object attach, 1323 answering mobile, 1329..1348 stats/
  object/ped/player flags, 1340 dont-fight, 1341 clear wait state, 1342 random
  car no-save query, 1345 hunter gun (150ms throttle + gun-flash event),
  1346 property owned, 1347/1348 blood-ring stats, 1349 huge-cutscene removal
  flags, 1352 ped-model-around-player query, 1355 cutscene vehicle attach,
  1356 mission text key, 1357 tonight event, 1358 clear last damage entity,
  1360 freeze object, 1361 Debbie Harry flag, 1366/1367 taxi shortcut state
  (via `GameLogic`), 1370 porn leaflet stat, 1373 fireproof player, 1379
  drive-by UZI grant, 1380 heli destroyed, 1381 no-sound explosion event,
  1382 object area visible, 1385 uncompressed anim label list, 1386
  cutscene-skipped condition, 1393 waitstate stuck, 1396 freeze car + mission
  collision wait.

### Script8 (`script8.vi`, 1400..1499)

- 1408 ice-cream purchase request (objective + distance < 20 + Mr Whoopee
  model, output result byte), 1412 clear purchase (de-register objective,
  mark attractor used), 1413 car fire button, 1414 attempted attractor,
  1415/1416 load-collision flags for car/char (mission wait-collision hook,
  clear waiting flag on disable), 1418 big gun flash event, 1419 bought
  ice-cream flag, 1423 random ice-cream customer query (7 params, type/
  category filtering, `last_random_ped_id` exclusion, mission ownership
  conversion + cleanup), 1426 gang attack player with cops, 1427 frightened
  in jacked car, 1432 dust effect for cutscene heli (ground/water clamp,
  effective radius formula, count clamped to 8, explicit `ScriptDustEvent`).

### Runtime state/integration (`script_runtime.vi`)

Added explicit owned state for the newly needed CPed/CVehicle/CObject/
CPlayerInfo/CStats/CCutsceneMgr/CCarGenerator/CCredits/CScrollBar/script
path/particle/corona/marker/collision requests, along with helper APIs for
mission cleanup, traffic/lane/plane/heli hooks, car generators, glass
shattered points, weapon/aim state, vehicle shared components, and camera/
fade/cutscene/path update tick. `ScriptRuntime` now embeds existing ported
`CameraRig`, `PathFindState`, `Cutscene` state, `BulletInfoStore`, `Fluff`,
`Credits`, and `VehicleSharedState`; the runtime tick updates camera fade,
cutscene timer, and Fluff script paths.

Existing blip APIs/fields (`ScriptBlip`, `script_runtime_alloc_blip`, etc.)
were left compatible for the sibling blip wiring work; only additive fields
were added.

## Alternatives considered / rejected or deferred

1. **Fake/no-op handlers for the 336 commands** — rejected by task rule and
   reference parity: commands that mutate world/entity state use real runtime
   transitions and explicit event/hook records; commands whose reference body
   is itself a no-param PC no-op (`LOAD_AND_LAUNCH_MISSION`,
   `GET_CLOSEST_OBJECT_OF_TYPE`, `LOAD_AND_LAUNCH_MISSION_EXCLUSIVE`) preserve
   that exact behavior and are tested for zero parameter consumption.
2. **Implementing `COMMAND_SPECIAL_0..7` as no-ops** — rejected: reference
   body is `script_assert(0)` with zero params. Leaving them as the only 8
   `DEFERRED_ACTIVE` entries is honest; tests assert their deferred status and
   `COMMAND_SPECIAL_0` still returns unsupported without advancing IP.
3. **Wiring goroutines/asset loaders/audio devices inside `revc`** — rejected
   by purity boundary; runtime keeps pure explicit state/event arrays for
   renderer/audio/consumer integration.
4. **Single monolithic handler table rewrite** — rejected: handlers stay in
   the existing Script/Script2..8 file split (matching reference families),
   minimizing collision with sibling agents and preserving dispatch wiring.
5. **Fixing double label-IP advance only in new handlers** — initially
   considered; instead removed every `s.ip += KEY_LENGTH_IN_SCRIPT` after
   `read_text_label_from_script` (helper already advances 8 bytes) across the
   owned script files, including pre-existing handlers. This was exposed by
   reference tests and fixed label+params misalignment for zone/pickup/cutscene/
   special-char commands.
6. **Using raw `atan2` for angled-area geometry** — rejected after spotting
   it rotated the second rectangle side parallel to the diagonal; switched to
   the ported `general_get_radian_angle_between_points` matching reference
   `CGeneral::GetRadianAngleBetweenPoints`.
7. **Referencing script labels by hard-coded offsets** — rejected; script
   labels use the existing 8-byte helper paths and runtime variables.
8. **Deriving `INACTIVE_UNHANDLED` statuses from comments** — deferred to
   existing R2 metadata; only active statuses changed from `DEFERRED_ACTIVE`
   to `HANDLED_ACTIVE` (336 entries), keeping inactive categories untouched.

## Known approximations / explicit blockers to full fidelity

These are real state transitions or explicit hooks, but ported subsystem
boundaries mean they are not pixel/audio/world-identical to reVC yet:

- **Special char/model streaming** (`LOAD_SPECIAL_CHARACTER`,
  `LOAD_SPECIAL_MODEL`, `HAS_SPECIAL_*`, `UNLOAD_SPECIAL_CHARACTER`): uses
  explicit stream state arrays (UNLOADED/LOADING/LOADED) and lower-cased name
  storage; actual streaming/asset loading is upstream caller/consumer work
  (explicit completion helper exists).
- **Cutscene manager** (`LOAD/START/CLEAR_CUTSCENE`, `SET_CUTSCENE_ANIM`,
  `CREATE_CUTSCENE_OBJECT`, etc.): explicit `ScriptCutsceneState` timer/flags
  and object pool handles; does not load cutscene IFPs/assets or drive a
  full cutscene camera. `CREATE_CUTSCENE_OBJECT` creates a hidden object
  handle; `CLEAR_CUTSCENE` deletes tracked objects and resets state.
- **Script object paths** (`INITIALISE_OBJECT_PATH`, etc.): uses
  `Fluff.script_paths` state (`speed`, `position`, object handles) but does
  not load `data/paths/spath*.dat` nodes yet; path update runs through
  existing `script_paths_update`.
- **Particles/coronas/markers/intro rects/audio/markers/gun flashes/dust/
  ropes/explosions-no-sound**: recorded as explicit runtime event arrays for
  downstream renderer/audio consumers; no screen/audio output inside pure
  `revc`.
- **Attractor/ice-cream** (`SET_CHAR_OBJ_BUY_ICE_CREAM`,
  `GET_RANDOM_ICE_CREAM_CUSTOMER_IN_AREA`, etc.): uses objective +
  Mr Whoopee model + distance <20 and has-used flag instead of the full
  `CPedAttractorManager` queue/2dfx pedestal system. Clear-purchase sets the
  used flag and clears the objective; tests cover this hook.
- **`IS_CHAR_WANDER_PATH_CLEAR`**: checks z band and nearby active vehicles
  in runtime; full `CWorld::IsWanderPathClear` ped/world-sector sampling is
  not available without world sector lists.
- **`CREATE_RANDOM_CHAR`**: spawns a real mission-owned civilian ped (output,
  cleanup, world position, ground query) but uses the `MI_MALE01` fallback
  instead of `CPopulation::ChooseCivilianOccupation(zone.pedGroup)` (population
  tables are ported separately but not embedded in `ScriptRuntime` yet).
- **`IS_POINT_OBSCURED_BY_A_MISSION_ENTITY`**: scans runtime mission-created
  peds/vehicles/objects in box; skips unported non-runtime world sector lists.
- **`IS_CHAR_OBJ_NO_OBJ`**: checks current `objective == OBJECTIVE_NONE`;
  runtime `ScriptPed` does not yet maintain a separate `m_prevObjective`
  field.
- **`SET_CHAR_SHUFFLE_INTO_DRIVERS_SEAT`**: updates driver handle and
  driving state; full `CPed::PedShuffle` seat/occupant swap animation/state is
  not ported.
- **`SET_CHAR_SUFFERS_CRITICAL_HITS`**: stores `suffers_critical_hits =
  (param == 0)` mirroring reference `bNoCriticalHits = (param == 0)` inverse
  naming; downstream combat damage application consumes the flag.
- **`IS_CHAR_DROWNING_IN_WATER` / car drowning**: uses runtime `is_drowning ||
  is_in_water` / vehicle `in_water` flags supplied by world/water systems.
- **`CHECK_FOR_PED_MODEL_AROUND_PLAYER` / `IS_POINT_ON_SCREEN` etc**: use
  runtime entity pools and `CameraRig` math; no world streaming sector lists.
- **`GET_DEBUG_CAMERA_*`**: reads `CameraRig.cams[2]` source/front fields
  exposed by the ported camera state.
- **`SET_CAR_MODEL_COMPONENTS`**: writes `ScriptRuntime.vehicle_shared`
  components-to-use via `VehicleSharedState`; model streaming/render consumer
  applies them later.
- **`SET_ZONE_*` / gang tables**: update `TheZones`/runtime gang arrays;
  population/traffic consumers read those arrays when wired.
- **Road switches / path nodes / node queries**: use the ported
  `PathFindState`; behavior depends on path data loaded by the experiment
  consumer.

## Tests added/updated

### `tests_parity_control_script_game.vi`

- Updated metadata assertions for 1016 handled / 8 deferred and added new
  handled examples; deferred example test now asserts all `SPECIAL_0..7`
  entries are the remaining 8 deferred commands.
- Added 49 reference-derived checks in three functions:
  - `test_r3_core_script2_script3` (17 checks): var adds, debug flags,
    follow-path, locate 2D/3D matrix, remote car hook, zone membership/
    car/ped/civilian car info, car generator create/switch, camera/fade,
    prints/passengers/misc, in-air collision record, brakes/look/gang/special
    stream/personality/offset, corona/light/loaded, angled area inside/outside,
    jump/taxi stats + boat commands, cutscene lifecycle.
  - `test_r3_script4_script6` (13 checks): zone group/camera zoom/relative
    object placement, random char+wait+dynamic flags, sprite/rect/particle/
    sphere events, random car for car park+camera front, prints+save menu,
    object damage/jingle, zero-param reference no-ops, launch/internal/flags/
    vehicle setters, threat bits/stats/object path lifecycle, particle/attach/
    clear path, detach/hooker/credits/interpolation/debug camera, random cop/
    flee/int-var set+compare.
  - `test_r3_script7_script8` (19 checks): RC cleanup/heli stabiliser/convoy/
    collision request/security/lift/loop/wait-state, stuck/clear wait/can
    fight/mobile/last-damage, attach char/freeze/object records/collision
    entity, extra colours/model components/wheelie stats/tyres, boot/doors/
    rope, objectives/no-obj/leaving/wander path, rope/stats/property,
    hunter gun throttle/explosion/heli crash, ped model/glass/anim/mission
    text/tonight event, plane/route/freeze/object area/extra, ice-cream buy/
    clear/attempted/bought/fire button, load-collision car/char + waiting
    queries, big gun flash/gang/frightened, dust effect, random ice-cream
    customer.

Total CSG output: **319 checks ok=true, 0 ok=false**.

### `tests_script.vi`

- Updated `real_smoke` expectation after implementing `DO_FADE` (362): real
  `main.scm` startup now executes **353 commands** past the old stop point,
  reaches `ip=44441`, stays active/running, and reports **no unsupported
  command** (`unsupported=0xFFFFFFFF`) instead of stopping at command 362.
- Updated unsupported-command probe from `362` (`DO_FADE`) to `178`
  (`COMMAND_SPECIAL_0`), which remains deliberately deferred: IP stays at the
  command offset and `last_unsupported=178` on both process ticks.

## Verification

Build:

```
cargo build --release --bin hivm
```
(completed successfully; existing `hivm` Rust dead-code warnings only)

Required test suites (headless with `--lib vine-city/revc --lib vine-city/librw
--lib hivm/hivm --lib vine-city/kernel --lib
provider=vine-city/experiments/librw-world/asset_source.vi --lib
backend_select=vine-city/experiments/revc-render-backend/select_vine.vi`):

| Suite | Result |
|---|---|
| `tests_parity_control_script_game.vi` | exit 0, `ALL_REVC_CSG_TESTS ok=true` (319 checks, 0 false; 49 new R3 checks) |
| `tests_script.vi` | exit 0, `ALL_REVC_SCRIPT_TESTS ok=true` (9 checks) |
| `tests_parity_control_traffic.vi` | exit 0, `ALL_REVC_PARITY_CONTROL_TRAFFIC_TESTS ok=true` (177 true checks, 0 false) |
| `tests_parity_modules.vi` | exit 0, `ALL_REVC_PARITY_MODULE_TESTS ok=true` (73 checks) |
| `tests_parity_core_systems.vi` | exit 0, `ALL_REVC_PARITY_CORE_SYSTEMS ok=true` (302 checks) |

Purity boundary (`verify.py::check_boundary` and
`verify_freeroam.py::check_boundary`): all 5 checks PASS on each:
- `boundary.revc_files_present` / `structure.revc_aligned_tree` (262 files)
- `boundary.no_raw_io_or_kernel_in_revc`
- `boundary.no_host_file_reads_in_revc`
- `boundary.no_shared_mutable_or_threads`
- `boundary.no_placeholder_modules`

## Next steps / open items

1. Port/embed population occupation selection in `ScriptRuntime` to replace
   the `CREATE_RANDOM_CHAR` `MI_MALE01` fallback with zone ped-group
   `ChooseCivilianOccupation`; add `m_prevObjective` tracking for
   `IS_CHAR_OBJ_NO_OBJ`.
2. Load `data/paths/spath*.dat` nodes into `Fluff.script_paths` so object
   path initialisation/update matches `CScriptPath::InitialiseOne` exactly.
3. Wire renderer/audio consumers to the new explicit event arrays (coronas/
   lights/particles/markers/intro rects/gun flashes/dust/ropes/no-sound
   explosions) and to special-char/model streaming state.
4. Full attractor queue/2dfx pedestal model for ice-cream purchases and
   full cutscene asset/camera manager if mission cutscene support is needed
   beyond the current explicit state/timer hooks.
5. Decide whether the 8 `SPECIAL_0..7` reference `script_assert(0)` opcodes
   should remain deferred forever or gain a debug-assert hook; they are unused
   in `main.scm` and currently deliberately deferred.
