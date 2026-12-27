# REVC_PARITY_AUDIT_ROUND2 — static verification of merged parity fixes + follow-up audit

Date: 2026-12-27
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-audit-round2`
Branch/base: `exp/revc-audit-round2` @ `0db1578e`
Reference: `vine-city/references/reVC` (reading only)

## 0. Scope, method and limits

Read-only static audit. **No source files were modified, and no builds/tests were
run** (the target directory may not exist and the task explicitly asked for
static comparison and existing test-source inspection only). All test claims
below are from reading the test sources, not from executing them.

Checks performed:

- Re-read `slop/REVC_PARITY_AUDIT.md`, `REVC_PARITY_AUDIT_RESOLUTION.md` and all
  seven `REVC_PARITY_FIX_*.md` notes, then compared each of the 29 audit items
  against merged code and existing tests.
- Static parsers compared script command sets/active-vs-commented labels, and
  the 136-entry `MODELINDICES` table against `ModelIndices.h`.
- Targeted line-by-line comparison of scripts, HUD/radar, objects/particles,
  audio manager, collision primitives/world queries, save layout/framing,
  modelinfo, peds/cop/civilian/emergency/ped_fight, car_ai/car_ctrl and
  renderer/FX modules (`coronas`, `shadows`, `special_fx`, `water_cannon`,
  `skidmarks`, `glass`, `clouds`).

The note separates **confirmed mismatches** from **explicit/deferred hooks**
(documented rigid-body physics, explicit world/asset callbacks, caller-side
clump/font rendering, wet-road reflections, host IO) and from unverified
coverage gaps.

---

## 1. Round-1 findings verification

### 1.1 Summary

| Verdict | Count |
|---|---:|
| Fixed | **17** |
| Partial (cited symptom fixed, reference parity still incomplete) | **12** |
| Still wrong / not fixed | **0** |
| Not verifiable statically | **0** |
| **Total** | **29** |

**Resolution-note overclaim (honest assessment):** the resolution table labels
every item “Fixed” (some with qualifiers in the same cell). Judged against the
reference and the audit items' own expected behavior, that is an overclaim for
12 items: **C-1, C-3, C-4, H-1, H-2, H-9, H-10, H-11, M-4, M-5, M-6, L-4**.
Several resolution notes themselves disclose the remaining debt (e.g. C-1
“remaining library subsets”, C-4/H-2/H-9 explicit deferred hooks, H-10
“physics core still documented deterministic rigid-body”, H-11 “metadata”,
L-4 open in runtime); the summary table should have said Partial for those
rather than Fixed. C-3 and C-4 did receive major authentic work and wiring,
but still do not meet full reference HUD/radar behavior.

### 1.2 Per-finding verdicts

| Finding | Verdict | Verification / remaining evidence |
|---|---|---|
| C-1 unwired runtime | **Partial** | `play.vi` / `freeroam.vi` now use `PlayerAnimRuntime`, `CameraRig`, `automobile_process_control` and remove the static frame-0 pose; however both still call the simplified `player_update_on_foot` subset (`experiments/revc-play/play.vi:714`, `experiments/revc-slice/freeroam.vi:787,803`), `weapon_state` subset, no full `CPlayerPed::ProcessControl`, only loose `ped.ifp`, partial camera world hooks, no ped population/traffic/script runtime and custom vehicle physics. Resolution note explicitly lists these remaining subsets. |
| C-2 script arity/IP/label | **Fixed** | All six cited handlers now match reference consumption/order: `script8.vi:89-103,150-164,408-416`; `script3.vi:557-569,591-640`; invented `GET_RANDOM_CHAR_IN_AREA` removed. Existing tests cover IP deltas/sentinels. |
| C-3 invented HUD | **Partial** | Energy bars removed; fallback weapon icon removed (real optional per-weapon TXD icon); health/armour flash/fade/ammo/crosshair decision implemented and wired via `hud_draw_ex` (`play.vi:415`, `freeroam.vi:417`). Remaining HUD gaps include wanted-star min-level flash/second-color/frame gating (`hud.vi:1116-1147` vs `Hud.cpp:644-660`) and deferred help/zone/big-message/counters (documented). |
| C-4 invented radar | **Partial** | Real 64-tile `DrawMap`/clip/transform/disc/north/centre/four-pass blip pipeline ported and tiles loaded (`radar.vi`, `play.vi`/`freeroam.vi` via `hud_draw_ex`). Still no named official radar icon sprite atlas (`radar.vi` accepts caller `icon` only), `RadarState.blips` intentionally empty (`runtime_bridge.vi:776-780,835`), no script-blip -> `RadarBlip` bridge, `DrawRadarMask`/legend/stadium/contact-mission gating and menu-map transforms deferred (documented in `REVC_PARITY_FIX_HUD.md:273-278`). Also `draw_radar_ex` lacks a menu-map-active gate for centre/north (`radar.vi:1014-1041` vs `Radar.cpp:548-568`). |
| H-1 Script8 semantics | **Partial (minor residual)** | Wanted flash/hurricanes/ducking/degrees/center-size rect/object scaling/moving list/shortcut/announcement/tick are present and tested. One residual mismatch: `GET_PROGRESS_PERCENTAGE` adds `denom <= 0 -> 0.0` (`script8.vi:169-181`) whereas reference only guards `TotalProgressInGame == 0` and divides otherwise (`Stats.cpp:406-411`). |
| H-2 Script2/3/4/6/7 stubs | **Partial** | Cited handlers were replaced and tests expanded, but a static active-command scan still shows broad debt: ~421 active reference command cases have no active Vine handler, and ~79 Vine-handled command names are not active in reference (comment blocks/`//case`/wrong Script group). Newly found concrete instances are in §2. |
| H-3 garage door predicate | **Fixed** | `garages.vi:981-985` matches exact 2..26 except 1/8/17; table tests exist. |
| H-4 garage audio | **Fixed** | Named `GS_*`/`GARAGE_*` constants, crusher/after-dropoff even-frame early skip; tests `tests_parity_audio.vi:1137-1320`. |
| H-5 CarGen timer/status | **Fixed** | `car_gen_switch_on` sets `timer=now+4`; spawned status `STATUS_ABANDONED`; boat `extended_range` policy only; tests updated (`car_gen.vi:215-224,406,412`). |
| H-6 Floater 3x3 tables | **Fixed** | Exact 9-entry tables for all 5 models (`floater.vi:39-56`) and `ix + 3*iy` indexing (`:503-504`); tests cover all 45 entries (`tests_parity_vehicles.vi:1070-1105`). |
| H-7 ped threat scan | **Fixed (within explicit hooks)** | Target-type flag, nearby vehicle/driver scan, objective self, visible/hidden LOS hook and frame phase implemented (`ped_ai.vi:883-1046`); tests `tests_parity_peds.vi:1645-1752`. Vehicle radius uses 2D distance on supplied vehicle position via explicit `CarNeighbor` context, not full sector scan. |
| H-8 camera constants/input | **Fixed** | 0.92 mouse easing, classic 0.97, mouse-only selection, pad vertical sign, controls-disabled path (`cam.vi:1038,1097-1105,1201`); tests `tests_parity_core_game_frontend.vi:2921-3030`. |
| H-9 camera processors | **Partial** | FollowPed/BehindCar/CamOnAString/1stPerson/sniper substantially improved with explicit ray/sphere/vehicle/skeleton hooks. Dedicated processors still deferred: `MODE_AIMING`, `MODE_ROCKETLAUNCHER`, `MODE_WHEELCAM`, `MODE_FIGHT_CAM`, `MODE_SYPHON`, `MODE_PLAYER_FALLEN_WATER`, `MODE_MODELVIEW`, `MODE_DEBUG`, `MODE_FLYBY` (`cam.vi:1972-1978`); `camera_rig_avoid_the_geometry_with_hit` omits sphere/penetration push-out (`cam.vi:2106-2110`); world/collision queries remain external. |
| H-10 Automobile control/physics | **Partial** | Fabricated steering lock removed; `ProcessControlInputs` ported and processed pedals/status switch present (`automobile.vi:1570-1641,2313-2540`). Physics core remains the custom rigid-body wheel/spring approximation (`automobile.vi:904+`), not exact `CAutomobile::ProcessControl`/multibody/collision/damage/special vehicle behavior (explicitly deferred in fix note). |
| H-11 CarCtrl driver/passenger handles | **Partial** | Pool-backed `ControlPedPool`/occupant metadata and seat setup exist (`car_ctrl.vi:290-362,528+`), but entries are `Pool[CarOccupant]`, not real `CPed` entities; `ControlVehicle` has its own embedded pool (`:366,427`) so handles are local to a vehicle and can collide across vehicles; no ped population/objectives attached. |
| H-12 tests locking HUD inventions | **Fixed** | Rewritten tests assert no energy bars/fallback icon/invented crosshair/disc grid (`tests_hud.vi:832,845,860,1111`), plus `tests_hud_assets.vi`. |
| H-13 vehicle test expectations | **Fixed** | Floater/CarGen expectations updated (`tests_parity_vehicles.vi:1070-1105,2998-3159`). |
| M-1 frontend radio hitboxes | **Fixed** | Uses `frontend_stretch_x/y` and named constants (`frontend.vi:1423-1441`); tests exist. |
| M-2 MBlur masks | **Fixed** | Per-axis scaling/raw thresholds (`m_blur.vi:160-230`); tests at 640x480/1280x720/800x600. |
| M-3 rocket seek pitch | **Fixed** | Full 3D target direction with reference literal quirk and 3D velocity (`projectile_info.vi:178-195`); tests elevated/below/moving target. |
| M-4 water splash particles | **Partial** | Separate ped/car loops with exact counts/parameters (`particle_object.vi:763-880`), but deterministic `j` ordering differs from reference unrolled order: reference emits `(+,+)`, `(+,-)`, `(-,+)`, `(-,-)` each angle (`ParticleObject.cpp:672-707,782-817`); Vine `j` mask emits `(+,+)`, `(-,+)`, `(+,-)`, `(-,-)` (`particle_object.vi:778-781,831-834`), changing RNG-to-position assignment and event order. Tests only check counts/indices/draw counts. Adjacent `POBJECT_WATER_FOUNTAIN_VERT` still wrong (§2 N-9). |
| M-5 wanted cop reset | **Partial** | `wanted_reset_police_pursuit_with_pool` exists and is called by `wanted_reset_with_pool` / `wanted_suspend_with_pool` (`wanted.vi:486-518,539-548,590-603`), with cop state/wander cleanup and tests. Default `wanted_reset_police_pursuit`, `wanted_reset`, `wanted_suspend` remain pool-less (`:523-536,579-587`), and no non-test caller outside `wanted.vi` uses the pool variants. |
| M-6 ped wander path | **Partial** | Reference path-aware `ped_set_wander_path_with_paths`/`ped_wander_path_with_paths` implemented (`ped.vi:1674-1878`) and tested (`tests_parity_peds.vi:1131-1178`). All gameplay callers still call pathless wrappers (`ped_ai.vi:589,1681,1684,2072,2102`; `civilian_ped.vi:492,848`; `cop_ped.vi:902`; `emergency_ped.vi:176,444,580`; `ped_attractor.vi:712,723,733,744,787`; `ped.vi:1901,1912,2330`), so no integrated node selection is used. |
| M-7 Floater turn force | **Fixed** | Rotational-local speed + turn-force equivalent via result/apply API (`floater.vi:455-547`); `boat.vi:427-436` writes angular velocity; tests spinning/off-center. Legacy wrapper documented. |
| M-8 script test expectations | **Fixed** | Tests assert scaled rotation velocity and center/size rect true/false/boundary (`tests_parity_control_script_game.vi:2006-2105`). |
| L-1 plane bothOnGround | **Fixed** | Exact current/next node check + landing event hook (`plane.vi:590-606`); transition tests. |
| L-2 bike room-to-leave | **Fixed** | Exact geometry/LOS/sphere/vertical checks (`bike.vi:1083-1216`); tests. Shared collision store does not filter by collision categories. |
| L-3 NameGrid inferred behavior | **Fixed (with caveat)** | Inferred helpers isolated as `namegrid_ext_*`/`row_ext_*`/`player_name_ext_*` with compatibility aliases; `grid_process` still calls extensions (`name_grid.vi:217-222`), so behavior is compatibility-preserved rather than reference no-op, but inference is clearly isolated. |
| L-4 PedIK wiring | **Partial** | `ped_ik_apply_pose` now writes rig rotations (`ped_ik.vi:329+`), `ped_move_head_to_look`/`ped_apply_ik_pose` (`ped.vi:2062-2112`) tested. However no non-test caller invokes `ped_move_head_to_look` or `ped_apply_ik_pose` (grep finds only definitions/tests), so play/freeroam/ped runtime still never applies IK outputs to rendered animation. |

---

## 2. New confirmed mismatches (follow-up audit)

Severity is relative to full reVC parity. Items marked “related” are new
instances/detail within an area that was previously only partially fixed.

### N-1 (High, systemic; related H-2) — active script command coverage and inactive-handler dispatch still diverge

**Locations:** `vine-city/revc/control/script2.vi:97-104,289-303`, `script3.vi:838-842`, `script6.vi:485-510,599-616,687-715`; all `script*.vi` handler dispatch.

**Reference:** `control/Script.cpp`, `Script2.cpp`–`Script8.cpp` active `case` sets.

**Evidence:**
- Active reference commands with **no active Vine handler** include, as checked examples: `COMMAND_GET_NUMBER_OF_SEATS_IN_MODEL` (`Script6.cpp:1461-1465`), `COMMAND_SET_ENTER_CAR_RANGE_MULTIPLIER` (`:1499-1502`), `COMMAND_SET_CHAR_CEASE_ATTACK_TIMER` (`:1507-1514`), `COMMAND_GET_REMOTE_CONTROLLED_CAR` (`:1515-1525`), `COMMAND_CAN_CHAR_SEE_DEAD_CHAR` (`:1484-1498`) and `COMMAND_IS_CAR_DROWNING_IN_WATER` (`Script7.cpp:823-829`); these names exist only in the enum/import list (`script_commands.vi`, `script.vi:1087-1094,1250`), not in a `command ==` branch. A static active-case comparison found roughly **421** such active reference commands overall.
- Conversely Vine executes commands that reference comments out or otherwise does not actively implement, e.g.:
  - `HAS_CHAR_GOT_WEAPON` (`script6.vi:485` vs `Script6.cpp:1583` `//case`), `HAS_CHAR_BEEN_DAMAGED_BY_CAR` / `HAS_CAR_BEEN_DAMAGED_BY_CHAR` / `HAS_CAR_BEEN_DAMAGED_BY_CAR` (`script6.vi:599-606` vs `Script7.cpp:817-819`), `GET_MAX_WANTED_LEVEL` (`script6.vi:704-706` vs `Script7.cpp:718`), `GET_RADIO_CHANNEL` (`script6.vi:707-709` vs `Script7.cpp:820`), `DISPLAY_TEXT_WITH_3_NUMBERS` (`script6.vi:710-716` vs `Script7.cpp:821`);
  - `LOCATE_SNIPER_BULLET_2D/3D` (`script6.vi:698-703` vs `Script6.cpp:1455-1460` block comment), `SET_CAR_HANDBRAKE_TURN_RIGHT/STOP` (`script6.vi:687-697` vs `Script6.cpp:1427-1446` block comment);
  - `ADD_BLIP_FOR_OBJECT_OLD` / `CHANGE_CAR_LOCK` (`script2.vi:289-303,97-104` vs `Script2.cpp:345-356,48-57` block comments), `SET_ALL_TAXI_LIGHTS` / `ACTIVATE_GARAGE` / `DEACTIVATE_GARAGE` / `IS_CAR_ARMED_WITH_*` (`script3.vi` group vs commented/non-active reference cases), `SET_SWAT_REQUIRED`/`SET_FBI_REQUIRED`/`SET_ARMY_REQUIRED` (`script3.vi:838-842` discards params vs `Script3.cpp:1535-1548` block comment);
  - `ADD_AMMO_TO_PLAYER` (`script.vi:2558-2563` vs `Script.cpp:3009-3016` block comment; only `ADD_AMMO_TO_CHAR` is active at `Script.cpp:3017-3024`).

**Impact:** script dispatch does not reflect the real VC script command surface; scripts either hit missing handlers (no-op or wrong result) or run invented handlers with wrong arity/arguments (e.g. `SET_SWAT_REQUIRED` consumes 1 param as expected but ignores it). `GET_RADIO_CHANNEL`/`DISPLAY_TEXT_WITH_3_NUMBERS` likely have different active semantics if they were moved to another script range in the original game; Vine's placement in Script6's handler group is not reference dispatch.

**Suggested fix/test:** generate active command metadata from reference (stripping comments) and drive dispatch/tests from it; remove/disable non-active handlers unless deliberately kept as documented compatibility; add a test asserting every active reference command either has a handler or an explicit documented deferred status, and assert all handler groups match reference script ranges.

### N-2 (High; related H-2/C-4) — Script2 blip/restart setup drops CRadar defaults and ground-z behavior

**Locations:** `vine-city/revc/control/script2.vi:140-149,308-353`; `revc/control/script_runtime.vi:484-513`.

**Reference:** `control/Script2.cpp:369-378,395-413,621-681`; `core/Radar.cpp:1154-1177,1189-1211`.

**Evidence:**
- **Restarts:** `ADD_HOSPITAL_RESTART` / `ADD_POLICE_RESTART` in Vine pass parsed z directly (`script2.vi:140-149`). Reference checks `if (pos.z <= MAP_Z_LOW_LIMIT) pos.z = CWorld::FindGroundZForCoord(pos.x, pos.y)` before adding (`Script2.cpp:395-413`). Low-altitude script restarts therefore retain `z <= -100` and are not grounded.
- **Entity blips:** reference `SetEntityBlip` always sets `m_nColor = RADAR_TRACE_YELLOW` (=4), `m_bDim = true`, `m_wScale = 1`; Script2 then sets scale 3 (`Radar.cpp:1189-1211`, `Script2.cpp:621-655`). Vine's `ADD_BLIP_FOR_CAR/CHAR/OBJECT` writes `blip_type`, `entity_handle`, `display`, `scale=3` only (`script2.vi:308-322`), leaving `ScriptBlip` default `colour: 0` (red) and `brightness: 0`; the reference color argument is ignored by `SetEntityBlip` rather than used.
- **Coord/contact blips:** reference `SetCoordBlip` always sets `m_nColor = RADAR_TRACE_MAGENTA` (=5), `m_bDim=true`, `m_wScale=1` (then scale 3), and for `ADD_BLIP_FOR_COORD_OLD`/`CONTACT_POINT`/`COORD` grounds `z <= -100` with `FindGroundZForCoord` (`Radar.cpp:1154-1177`, `Script2.cpp:369-378,657-681`). Vine assigns `colour = 2` for contact (`script2.vi:333`), uses script-provided colour for old coord (`:348`), and performs no z grounding or `brightness/dim` initialization (`:324-352`). (No `ScriptBlip` -> `RadarBlip` conversion exists in runtime anyway; C-4 residual.)

**Impact:** even once script blips are bridged to radar, their default color/brightness/grounding and old-coord semantics differ from reference, and low-z restart/blips are placed at invalid elevations.

**Suggested fix/test:** port `SetCoordBlip`/`SetEntityBlip` defaults into script blip creation (or better call shared radar creation logic), apply `MAP_Z_LOW_LIMIT` ground query for all four map point commands and both restart commands, and add tests asserting color/dim/scale/z for each command including `z=-200`.

### N-3 (Medium; related H-2) — Script3 model streaming handlers are no-ops / always succeed

**Locations:** `vine-city/revc/control/script3.vi:363-375`.

**Reference:** `control/Script3.cpp:756-782`.

**Evidence:** `REQUEST_MODEL` collects one parameter and discards it; `HAS_MODEL_LOADED` collects one parameter and unconditionally returns true; `MARK_MODEL_AS_NO_LONGER_NEEDED` discards its parameter. Reference resolves negative script object indices through `UsedObjectArray[-model].index`, then calls `CStreaming::RequestModel`, checks `CStreaming::HasModelLoaded(model)`, and calls `CStreaming::SetMissionDoesntRequireModel(model)`. Even the existing script runtime has a model availability table (`script_runtime.vi:591-593` for `IS_MODEL_AVAILABLE`), yet these three commands ignore it.

**Impact:** scripts proceed as if models are always loaded, never request/release streaming models, and fail negative object-index mapping.

**Suggested fix/test:** resolve negative indices against script object models, wire request/release/has-loaded to ported streaming state or an explicit request table, and test unloaded/loading/loaded states plus negative object index.

### N-4 (Medium; related H-2) — script query/state stubs still return constants and ignore coordinates

**Locations:** `script6.vi:501-511`, `script3.vi:475-501,859-867`.

**Reference:** `Script6.cpp:1593-1617`; `Script3.cpp:624-635,1302-1326,1663-1671`.

**Evidence:**
- `GET_POSITION_OF_ANALOGUE_STICKS`: Vine writes four zeros (`script6.vi:501-505`); reference reads `CPad::GetPad(ScriptParams[0])` `NewState.LeftStickX/Y`, `RightStickX/Y` and writes four outputs (`Script6.cpp:1593-1602`). No pad snapshot is passed/used.
- `IS_CAR_ON_FIRE`: Vine checks `v.on_fire or v.health < 250.0` (`script6.vi:506-511`); reference also checks `pVehicle->m_pCarFire` and, for cars, `Damage.GetEngineStatus() >= ENGINE_STATUS_ON_FIRE` (`Script6.cpp:1604-1617`). `ScriptVehicle` has only `on_fire` and no engine status, so engine-fire state is lost.
- `GET_GROUND_Z_FOR_3D_COORD`: Vine writes runtime constant `rt.ground_z` (`script3.vi:859-862`); reference calls `CWorld::FindGroundZFor3DCoord(pos.x, pos.y, pos.z, &success)` at the queried coordinate (`Script3.cpp:1663-1671`). Per-coordinate `FindGroundZForCoord` is also omitted by `SET_CHAR_OBJ_RUN_TO_COORD` (`script3.vi:492-501` assigns `z = rt.ground_z` vs `Script3.cpp:624-635`) and `SET_CHAR_OBJ_GOTO_AREA_ANY_MEANS` (`script3.vi:475-491` assigns `objective_pos.z = mut_ped.pos.z` rather than ground z in `Script3.cpp:1302-1326`). `START_SCRIPT_FIRE` (`script3.vi:863-867`) likewise uses `rt.ground_z` instead of `FindGroundZForCoord` (`Script3.cpp:1672-1678`).
- `SET_CHAR_OBJ_GOTO_AREA_ANY_MEANS` also does not set the objective radius (reference computes `radius = Max(pos.x - infX, pos.y - infY)` and passes it to `SetObjective`); `SET_CHAR_OBJ_RUN_TO_COORD` sets objective type `OBJECTIVE_RUN_TO_AREA` which matches the reference's quirky use, so only the z/grounding is wrong there.

**Impact:** script queries return wrong values or globally-constant ground heights; analog-stick scripts always see centered sticks; engine fire isn't recognized.

**Suggested fix/test:** add pad input snapshot to script runtime, port vehicle engine fire status, route ground queries through a per-coordinate world/script ground provider, and test analog stick values, engine-fire status, multiple ground heights and area radius.

### N-5 (Medium; related H-2) — `ADD_AMMO_TO_CHAR/PLAYER` skips missing slots, caps and weapon-state transition

**Locations:** `vine-city/revc/control/script.vi:2558-2578`.

**Reference:** `control/Script.cpp:3017-3024`, `peds/Ped.cpp:4693-4710`.

**Evidence:** Vine searches `weapon_slots` for an exact weapon type and only increments `weapon_ammo` when found (`script.vi:2568-2574`); it does not add a slot when absent, apply the `Min(99999, ...)` cap, or transition a weapon from `OUT_OF_AMMO` to `READY`. Reference `GrantAmmo` obtains `CWeaponInfo::GetWeaponInfo(weaponType)->m_nWeaponSlot` (returns if `-1`), adds ammo to `GetWeapon(slot).m_nAmmoTotal`, clamps to 99999, and updates `m_eWeaponState` when total becomes >0 (`Ped.cpp:4693-4710`). Also Vine's `ADD_AMMO_TO_PLAYER` path is inactive in reference (`Script.cpp:3009-3016`), see N-1.

**Impact:** scripts granting ammo before acquiring the weapon (or over the cap) behave differently; out-of-ammo state isn't restored.

**Suggested fix/test:** implement `GrantAmmo` semantics in `script_runtime` (`weapon_slots`/`weapon_ammo`/state), clamp at 99999, and test absent slot, cap and out-of-ammo restoration.

### N-6 (Medium) — PedFight `SetAttack` misses reload/partial-attack branches, `FightStrike` objective filter is empty, and `InflictDamage` exposes ignored argument / omits player gates

**Locations:** `vine-city/revc/peds/ped_fight.vi:780-783,1076-1194,1242-1320`.

**Reference:** `peds/PedFight.cpp:268-315,2085,2661-2675,3063-3076,3129-3168`.

**Evidence:**
1. `ped_fight_strike` has an empty `if p.ped_in_objective >= 0 and !ped_is_player(&p) and victim_handle != p.ped_in_objective { ... }` block at `ped_fight.vi:780-783`. Reference `FightStrike` only scans/attacks when `(m_pedInObjective != FindPlayerPed() || nearPed == FindPlayerPed())` (`PedFight.cpp:2085`), i.e. a non-player ped whose objective is the player must not hit other nearby peds; Vine's empty block filters nothing.
2. `ped_set_attack` (`ped_fight.vi:1242+`) starts with timer/wait/ducking guard then proceeds directly to weapon categories; reference first checks `curWeapon->IsFlagSet(WEAPONFLAG_RELOAD)` plus reload associations and returns while adjusting `bIsAttacking` (`PedFight.cpp:268-276`), and has a separate `WEAPONFLAG_PARTIALATTACK` moving/player branch (`:300-315`). Neither is present in Vine. (Missing animation associations for reload are acceptable as explicit anim hook only if the state gate is preserved; currently there is no gate at all.)
3. `ped_inflict_damage` ignores `damaged_by_is_player_self` (`ped_fight.vi:1192`), and omits the reference player-specific early returns: `m_bCanBeDamaged` (`PedFight.cpp:2665-2666`), GANG7 damagedBy immunity (`:2668-2669`), player fireproof vs flamethrower/molotov (`:2671-2672`), `AnnoyPlayerPed` (`:2674`), plus havoc increment (`:2661-2662,3129,3168`), player last-armour/last-health-loss timestamps (`:3063-3064,3076-3077`). The signature's own comment (`ped_fight.vi:1074-1075`) claims `damaged_by_is_player_self` replaces a FindPlayer check, but the value is discarded.

**Impact:** ped combat can attack while reloading, treats objective-player ped strikes incorrectly, and player damage/damage timestamps/havoc invulnerability checks are missing in the library path.

**Suggested fix/test:** implement the reload/partialattack branches using explicit reload state, enforce the objective filter in `ped_fight_strike`/`ped_fight_with_victim`, and implement/check player invulnerability/fireproof/havoc/timestamp state in `ped_inflict_damage` (or pass a documented player-state struct). Add focused tests for reload, moving partial attack, objective-player victim filtering and player-safe hits.

### N-7 (Medium) — SpecialFX 3D marker arrow replacement picks the wrong marker slot

**Locations:** `vine-city/revc/renderer/special_fx.vi:516-526`.

**Reference:** `renderer/SpecialFX.cpp:826-836`.

**Evidence:** When no slot is found by identifier/invalid-type, Vine scans arrow markers matching `dist < m.camera_range` with condition `(mut_slot < 0 or m.camera_range > best_range)`. `best_range` is initialized to `-1.0` and **never updated**, and there is no `break`; once `mut_slot` is set, every later marker with `camera_range > -1` overwrites it. Reference initializes `pMarker = nil` and **breaks on the first matching arrow** (`SpecialFX.cpp:828-831`); its extra `> pMarker->camera_range` clause is unreachable before the break. Vine therefore recycles the last matching arrow marker rather than the first, diverging from slot allocation/order.

**Impact:** with multiple far arrow markers, the wrong marker is invalidated/reused; subtle gameplay/mission marker ordering mismatch. Existing test uses only one arrow marker.

**Suggested fix/test:** break on first match (or track actual `best_range` consistently) and add a test with two eligible arrow markers in different slots asserting reference first-slot selection.

### N-8 (Medium) — AudioManager static-sample path leaves active flags set instead of clearing and retrying

**Locations:** `vine-city/revc/audio/audio_manager.vi:666-746`.

**Reference:** `audio/AudioManager.cpp:1151-1154,1228-1231`.

**Evidence:** Vine sets `sample.is_being_played = true` and `active.is_being_played = true` before checking `if !sample.is_static` (`audio_manager.vi:667-670`). When `sample.is_static` is true, it merely does `j += 1` (`:744-746`) and leaves both flags true. Reference sets the same true flags first, but after the `if (!sample.m_bStatic) { ... break; }` block explicitly sets `sample.m_bIsBeingPlayed = FALSE` and `m_asActiveSamples[j].m_bIsBeingPlayed = FALSE` (`AudioManager.cpp:1228-1231`) and continues the j loop. Thus reference static samples are not retained as active playback candidates in the same way; Vine keeps them marked played, skips the later stop/allocate logic, and can keep/update a static channel forever.

**Impact:** static samples (e.g. UI/static one-shots queued with `is_static=true`, see `audio_manager.vi:1397`) have different channel lifetime/retrigger behavior and can occupy active channels. Existing tests only use static entries to exercise priority insertion, not processing.

**Suggested fix/test:** mirror the post-static clear exactly (set both flags false, continue search) and add a processing test asserting static sample flags/channel state after `audio_manager_process_active_queues`.

### N-9 (Medium/Low; new fountain mismatch, plus M-4 detail) — `POBJECT_WATER_FOUNTAIN_VERT` uses degrees instead of particle table indices; splash loop order differs from reference

**Locations:** `vine-city/revc/objects/particle_object.vi:740-763` (fountain), `:770-821` (ped), `:822-875` (car).

**Reference:** `objects/ParticleObject.cpp:939-975` (fountain), `:656-758` (ped), `:763-855` (car); `renderer/Particle.h:53-57`; `renderer/Particle.cpp:321-327`.

**Evidence:**
- Reference `CParticle::Cos(angle)`/`Sin(angle)` are direct table lookups: `m_CosTable[value]` / `m_SinTable[value]`, where table index `i` corresponds to angle `DEGTORAD(i * 360 / SIN_COS_TABLE_SIZE)` (`Particle.h:56-57`, `Particle.cpp:321-327`). `POBJECT_WATER_FOUNTAIN_VERT` passes integer `angle = 180 * i` (`ParticleObject.cpp:944-949`), so for `i=1` it uses table index 180 (about 63.28°), not `cos(180°)=-1`. Vine calls `cos_f32(180.0 * i)` / `sin_f32(180.0 * i)` (`particle_object.vi:743-745`), i.e. raw degrees, producing `(-1, 0)` for `i=1` instead of table values. (`POBJECT_PED_WATER_SPLASH` correctly uses helper `cp_particle_cos/sin` with table-index semantics at `:301-308`, but fountain does not.)
- Ped/car splash loops use `sx = (j&1)? -fc : fc`, `sy = (j&2)? -fs : fs` (`:778-781,831-834`), yielding loop order `(+,+), (-,+), (+,-), (-,-)`. Reference explicitly emits `(+,+)`, `(+,-)`, `(-,+)`, `(-,-)` per angle (`ParticleObject.cpp:672-707,782-817`). Because each position draws RNG size/velocity values, the RNG draw sequence is assigned to different positions and event order differs.
- `POBJECT_FIRE_HYDRANT` uses raw degrees too (`particle_object.vi:704-705`), but only `i=0`, so current outputs coincide (`cos0=1`, `sin0=0`); latent issue if range changes.

**Impact:** fountain `i=1` spawn positions/velocities are rotated/mirrored incorrectly; ped/car splash stream/order differs despite correct counts, affecting deterministic RNG/tests and visual placement.

**Suggested fix/test:** use `cp_particle_cos(ang)`/`cp_particle_sin(ang)` with integer index for fountain and hydrant, reorder the inner 4 positions to reference unrolled order `(+,+)`, `(+,-)`, `(-,+)`, `(-,-)`, and add tests asserting `i=1` fountain `fcos/fsin` and per-event positions/order (not just counts).

### N-10 (Low/Medium) — Skidmarks registration omits replay-playback suppression

**Locations:** `vine-city/revc/renderer/skidmarks.vi:113-207` (no replay input/check).

**Reference:** `renderer/Skidmarks.cpp:175-181` (`if (CReplay::IsPlayingBack()) return;` at start of `RegisterOne`).

**Evidence:** Reference `RegisterOne` returns immediately during replay playback so no skidmark chains/state are created or advanced. Vine's `skidmarks_register_one`/`_flags` has no replay flag parameter or check and always mutates chains. The port has `replay_is_playing_back` (`control/replay.vi:495`), and module docs say timer/ID/position inputs replace globals, but do not mention replay as an explicit hook; either add `is_replay_playing` input or a documented caller gate. Existing tests do not cover playback.

**Impact:** replay playback would record/advance skidmarks in Vine, diverging from reference state/render output.

**Suggested fix/test:** add explicit `replay_playing` input to registration (or a `Skidmarks` flag checked by callers) and test that registration is a no-op while true.

---

## 3. Suspected / needs verification (not counted as confirmed new mismatches)

1. **Collision world ground query contract (`collision_world_ground_z`)** —
   `vine-city/revc/collision/collision.vi:939-1046` implements an explicit
   synthetic-box query with `limit_hi = from_z + 0.05`, `limit_lo = from_z -
   max_drop`, takes the highest hit in the band, and handles synthetic boxes
   separately. Reference `CWorld::FindGroundZFor3DCoord` starts a vertical line
   at exact `z` down to `-1000`, ignores `limit_hi` tolerance, and
   `FindGroundZForCoord` returns `20.0` when no map is below (`World.cpp:993-1016`).
   `CWorld::ProcessVerticalLine` uses `mindist = 1.0f` and first hit from the
   top (`World.cpp:394-452`). The scalar collision primitives (`TestSphereBox`,
   `TestLineBox`, `TestVerticalLineBox`, `TestLineTriangle`, `TestLineSphere`,
   `ProcessLineBox`, `ProcessLineSphere`, `ProcessColModels` scalar paths)
   matched reference in sampled comparisons. The world query difference is
   likely an explicit free-roam API adaptation; if scripts/gameplay rely on
   exact find-ground behavior, add a strict reference query wrapper and test
   multiple stacked surfaces/overshoot.
2. **Collision category filters / world iteration order** — Vine
   `collision_world_line`/`sphere`/`ground_z` iterate synthetic boxes then
   all instances without reVC sector lists or entity type filters
   (`buildings/vehicles/peds/objects/dummies`), and `collision_process_col_models`
   returns arrays rather than filling reVC globals. Explicit context design, not
   counted as a mismatch; verify when world integration makes filters matter.
3. **Save byte layout** — static inspection found `save_simple_vars_serialize`
   matches reference field sizes/offsets (`pad_mode` int16 at +100, weather
   int16s at +136/140/144, bools as 1 byte in aligned slots, int32 extra colour
   at +176/+180, 10 radio int32s at +188..+224, total `0xE4`);
   `GenericGameStorage` framing/checksum/padding, `PCSave` slot header/empty
   marker/check logic match in reviewed paths (`GenericGameStorage.cpp:128-280,
   432-680`; `PCSave.cpp:42-173`). Full per-block serializers
   (ped/vehicle/object/script/radar/etc.), memory-card payload details and
   `FixSave` were not byte-for-byte audited; do not mark them verified.
4. **Audio manager/radio** — `ComputeVolume`, `ComputePan`, front/rear,
   Doppler, random displacement and clamp formulas matched sampled reference
   paths (`audio_manager.vi` vs `AudioManager.cpp`). Static queue handling is
   the confirmed N-8 mismatch. Radio/music manager, engine logic and audio
   callback integration were only spot-checked; do not infer full audio parity.
5. **ModelInfo** — `MODELINDICES` 136 entries matched exactly by parser, and
   `VehicleModelInfo` max-passenger/choose-component/color-rule paths matched
   sampled reference code; remaining `base/simple/clump/ped/time/mlo/two_d`
   modelinfo modules were only spot-checked. Explicit RW clump/atomic hooks are
   not counted.
6. **Renderer/FX modules** — `clouds.vi` tables/formulas and gradient/horizon
   quad math matched reference (`Clouds.cpp`); `coronas.vi` flare tables/update
   rules matched sampled reference; `water_cannon.vi` lifetime/gravity/input
   ring/bounds matched, with fire-extinguish/ped push documented hooks;
   `glass.vi` pane update/generation math matched sampled reference (particles/
   sound are explicit hooks); `shadows.vi` pool/update/fade and marker/
   `special_fx.vi` core math matched except N-7. Documented deferred hooks
   (clump mesh/font draw, corona registration, wet-road reflections, sprite
   passes, shadow polygon casting) are not reported as new mismatches.
7. **Ped classes (`cop_ped`, `civilian_ped`, `emergency_ped`)** — constructors,
   pursuit/arrest/crime scan, civilian threat/attractor/vacant-car paths and
   fireman/medic state machines matched sampled reference logic; no new
   confirmed mismatch found in those sampled paths. They still use explicit
   context structs/callbacks rather than live global CPeds (documented).
8. **CarAI / CarCtrl / RoadBlocks** — sampled CarAI numbering/mission branches,
   `MakeWayForCarWithSiren`, `MellowOutChaseSpeed`, occupant setup/leave paths
   matched reference behavior; CarCtrl/RoadBlocks large portions were not
   exhaustively line-audited and contain documented deferred vehicle construction/
   collision ground queries. No new confirmed mismatch in the sampled paths.
9. **Wanted star / radar details** — wanted-star residual in C-3 is confirmed
   (`hud.vi:1116-1147` lacks reference `WANTED_COLOR_FLASH`/`m_nMinWantedLevel`
   `FRAMECOUNTER & 4` flash and `lastWantedLevelChange+2000` gating from
   `Hud.cpp:644-660`; HudState/HudExtraState carry no min-wanted/last-change
   data). Radar blip default scale (`radar.vi:534` = 5) matches reference
   waypoint-like default only (`Radar.cpp:1512`); reference `SetCoordBlip`/
   `SetEntityBlip` explicitly set scale 1 (`:1174,1207`), and script2 overrides
   to 3. Because play/freeroam blips are intentionally empty, this is a
   latent API default rather than currently observed runtime output; listed
   here rather than as a new confirmed runtime mismatch.
10. **`GET_PROGRESS_PERCENTAGE` denominator guard** — confirmed residual under
    H-1 (`script8.vi:170-178` vs `Stats.cpp:406-411`); only affects
    non-nasty `total_progress_in_game` in `(0,1)` weird state.

---

## 4. Coverage note

**Audited in depth (static):**
- All 29 round-1 findings vs merged code and tests.
- Script command active-set/arity scan, Script2/3/6/8 sampled handlers,
  Script4/5/7 ranges spot-checked.
- HUD/radar core pipeline, particle_object splash/fountain, SpecialFX marker
  logic, Skidmarks, AudioManager active queue/static path, save simple-vars
  layout & framing, ModelIndices table, collision scalar primitives/collision
  world API, PedFight core, CarAI core, selected renderer FX modules.

**Lightly sampled / not exhaustive (follow-up candidates):**
- All ~421 unhandled active script commands and all remaining handler bodies
  (only sampled; likely more constant/stub handlers beyond N-1..N-5).
- Full save block serializers, `PC_Save` FixSave, memory-card payload/format.
- Full audio logic (`AudioLogic.cpp` ~9k lines, audio collisions/radio engine),
  music manager state machine beyond smoke checks.
- Full renderer pixel/state parity (clumps/atomics, sprites, shadows casting,
  water level/waves, particles physics, weather/cloud sprite passes).
- Full vehicle dynamics/collision/special vehicles and ped population/AI
  integration; likely more mismatches in un-sampled `car_ctrl`/`road_blocks`.
- Existing tests were not executed; all test verdicts above are source
  inspection only. No build artifacts/tests were generated and no reference or
  project source files were changed.
