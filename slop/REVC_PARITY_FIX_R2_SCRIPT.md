# REVC_PARITY_FIX_R2_SCRIPT — round-2 script/control parity fixes

Date: 2026-12-27
Branch: `exp/revc-fix-r2-script`
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-r2-script`
Base: `exp/revc-parity` @ `0db1578e`

Reference: `vine-city/references/reVC` (`src/control/Script*.cpp`,
`src/control/Script.h`, `src/core/Stats.cpp`, `src/core/Radar.cpp`,
`src/vehicles/DamageManager.h`, `src/peds/Ped.cpp`, `src/peds/PedAI.cpp`,
`src/weapons/WeaponInfo.cpp`, `data/weapon.dat`), read only.

Scope implemented in pure Vine only under the owned files:
`vine-city/revc/control/script*.vi`, `control/control_defs.vi`, and
`vine-city/experiments/revc-slice/tests_parity_control_script_game.vi`.
No other modules or files were modified in the worktree.

## Summary

| Finding | Status | Main changes |
|---|---|---|
| H-1 residual (`GET_PROGRESS_PERCENTAGE`) | Fixed | Removed `denom <= 0 -> 0.0` guard; `Stats.cpp:406-411` only guards `TotalProgressInGame == 0` then divides and clamps at 100. Script8 now calls the shared runtime helper. |
| N-2 script blips/restarts | Fixed | Shared `SetEntityBlip`/`SetCoordBlip` defaults (yellow=4 / magenta=5, dim=1, initial scale 1 then 3 for non-old commands, radius 1, sprite 0); color args ignored as reference; `MAP_Z_LOW_LIMIT` per-coordinate ground query for both restarts, override restart, all coord/contact/old/sprite map blips. |
| N-3 model streaming | Fixed | `REQUEST_MODEL` / `HAS_MODEL_LOADED` / `MARK_MODEL_AS_NO_LONGER_NEEDED` resolve negative script indices via explicit `used_object_indices` (`UsedObjectArray`) and drive explicit `model_stream_state` unloaded/loading/loaded with request/complete/has/release APIs. |
| N-4 query/state stubs | Fixed | Analog sticks from explicit per-pad snapshot; `IS_CAR_ON_FIRE` checks `on_fire`, car `engine_status >= ENGINE_STATUS_ON_FIRE`, and health < 250; per-coordinate ground provider drives `GET_GROUND_Z_FOR_3D_COORD`, `SET_CHAR_OBJ_RUN_TO_COORD`, `SET_CHAR_OBJ_GOTO_AREA_ANY_MEANS` (also computes `Max(x-infX, y-infY)` radius), `START_SCRIPT_FIRE`, pickups, object/restart/blip grounding. Concrete missing active handlers implemented (see N-1/N-4). |
| N-5 ammo | Fixed | `ADD_AMMO_TO_CHAR` uses `GrantAmmo` semantics in runtime: weapon.dat slot map (out-of-range -> -1 returns), adds absent slot, clamps 99999, transitions `OUT_OF_AMMO -> READY` when total > 0. Inactive `ADD_AMMO_TO_PLAYER` removed/unsupported. |
| N-1 coverage/dispatch | Partial (systematic coverage + cited cases fixed; 344 active commands remain deferred) | Offline-generated 1457-command active coverage table in `script_debug.vi` with statuses/groups; test loops full table; all cited inactive handlers removed; file-level handler groups reconciled to reference Script ranges; concrete missing examples implemented. Remaining active debt documented below. |

## H-1 residual — `GET_PROGRESS_PERCENTAGE`

Reference `core/Stats.cpp:406-411`:

```
float percentCompleted = (TotalProgressInGame == 0.f ? 0.f :
    100.0f * ProgressMade / (CGame::nastyGame ? TotalProgressInGame : TotalProgressInGame - 1.0f));
return Min(percentCompleted, 100.0f);
```

- `script_runtime_stats_get_percentage_progress` now only guards
  `total_progress_in_game == 0.0`; otherwise divides directly by `nasty ?
  total : total - 1` and clamps `> 100` to 100.
- `script8.vi` handler calls that runtime helper instead of duplicating the
  formula with the extra guard.
- Regression `r2.h1.progress_no_denom_guard` uses `total=0.5, progress=1.0,
  nasty=false` -> `-200.0` (the old guard returned `0.0`);
  `r2.h1.progress_zero_total` preserves the only reference zero guard.

Alternatives considered:
- Keep duplicated formula in `script8.vi`: rejected to avoid drift from the
  runtime Stats helper used by other systems.
- Clamp negative percentages to zero: rejected; reference `Min` only clamps
  the upper bound, so `-200` is the faithful result for this weird state.
- Guard division by zero in non-nasty `total == 1`: removed per audit; IEEE
  division yields `+inf`, which clamps to 100 through the `> 100` test.

## N-2 — Script2 blips/restarts

Reference evidence: `Script2.cpp:369-378,395-413,621-681`,
`Radar.cpp:1154-1177,1189-1211`.

Implemented in `script_runtime.vi` + `control_defs.vi` + `script2.vi` /
`script3.vi` / `script7.vi`:

- Added `RADAR_TRACE_*` and `MAP_Z_LOW_LIMIT` constants to `control_defs.vi`.
- Added shared helpers:
  - `script_blip_apply_entity_defaults`: `blip_type`, `entity_handle`,
    `colour = yellow (4)`, `brightness = 1` (represents reference `m_bDim =
    true`), `scale = 1`, `display`, `short_range = false`, `radius = 1.0`,
    `sprite = 0`. Ignores the script color argument.
  - `script_blip_apply_coord_defaults`: same defaults but `colour = magenta
    (5)`, `entity_handle = 0`, and position; ignores color argument.
  - `script_blip_change_brightness`: stores `m_bDim` semantics
    `bright != 1` (so `DIM_BLIP(...,1)` clears dim, other args set dim).
- `ADD_BLIP_FOR_CAR/CHAR/OBJECT`: entity defaults then `scale = 3`.
- `ADD_BLIP_FOR_CAR_OLD/CHAR_OLD`: entity defaults, display from param 2,
  scale remains 1, color arg ignored. Inactive `ADD_BLIP_FOR_OBJECT_OLD`
  handler removed.
- `ADD_BLIP_FOR_CONTACT_POINT`/`ADD_BLIP_FOR_COORD`: ground if `z <= -100`
  with per-coordinate `FindGroundZForCoord`, coord defaults with display both,
  scale 3, color always magenta. Old coord: ground if low-z, coord defaults,
  display param 4, scale 1; color arg ignored.
- Sprite blips in `script3.vi` (`ADD_SPRITE_BLIP_FOR_CONTACT_POINT/COORD`)
  and `script7.vi` (`ADD_SHORT_RANGE_SPRITE_BLIP_FOR_*`) now use the same
  coord defaults; short-range flag set where reference does; no invented
  scale 3; ground via provider.
- `ADD_HOSPITAL_RESTART`, `ADD_POLICE_RESTART`, `OVERRIDE_NEXT_RESTART`:
  ground via provider when `pos.z <= MAP_Z_LOW_LIMIT`.

Alternatives considered:
- Build a `RadarBlip` bridge directly in control: rejected because
  `renderer/radar.vi` is outside file ownership and runtime has no full
  radar trace pool; shared `ScriptBlip` creation helpers preserve the
  reference defaults ready for a caller bridge.
- Use a single scalar `rt.ground_z` for all commands: rejected; couldn't
  represent multiple coordinate heights or 3D `z` bounds; legacy fallback
  kept only when no explicit provider patches are configured for existing
  tests/callers.
- Reinterpret `brightness` as raw script arg: rejected; reference
  `m_bDim` is boolean-derived (`bright != 1`) and default `true`, so helpers
  and `DIM_BLIP` now model that explicitly.

Tests `r2.n2.*` cover both restart ground heights (including negative height
and `z <= -100` boundary), coord/old/contact/entity defaults, ignored color
args, `z=-200`, unchanged high-z, `DIM_BLIP` semantics, per-coordinate
ground provider (2D/3D bounds and fallback), and legacy flat fallback.

## N-3 — Model streaming handlers

Reference `Script3.cpp:756-782` resolves negative model ids through
`CTheScripts::UsedObjectArray[-model].index`, calls `CStreaming::RequestModel`,
`HasModelLoaded`, and `SetMissionDoesntRequireModel`.

Implemented in `script_runtime.vi` + `script3.vi`:

- Explicit runtime state:
  - `used_object_indices: Array[N32]` (default size 220, like
    `MAX_NUM_USED_OBJECTS`) and `script_runtime_set_used_object_index`.
  - `model_stream_state: Array[N32]` size 6500 with
    `MODEL_STREAM_UNLOADED(0)` / `LOADING(1)` / `LOADED(2)`.
- Explicit API:
  - `script_runtime_resolve_script_model(script_model I32) -> I32`
    (`>=0` identity; negative indexes `used_object_indices[-model]`, missing
    -> 0 like reference initialized array).
  - `script_runtime_request_model`: unloaded -> loading; loading/loaded kept.
  - `script_runtime_complete_model_load`: simulates streamer loading ->
    loaded.
  - `script_runtime_has_model_loaded`: state == loaded.
  - `script_runtime_mark_model_as_no_longer_needed`: releases to unloaded.
  - `script_runtime_model_stream_state` / `set_model_stream_state`.
- Handlers `REQUEST_MODEL`, `HAS_MODEL_LOADED`,
  `MARK_MODEL_AS_NO_LONGER_NEEDED` collect one param, use resolved script
  model helpers, and no longer no-op/unconditionally true.
- Negative model resolution also applied to `CREATE_OBJECT`,
  `CREATE_OBJECT_NO_OFFSET`, and `CREATE_PICKUP` where reference does so.

Alternatives considered:
- Wire to `core/streaming.vi`: rejected as a different system (world sector
  streaming / `CityStreamer`), not `CStreaming` per-model load states; also
  outside owned files.
- Auto-resolve model names from `ScriptHeader.used_objects` through
  `ModelInfoStore`: attractive, but runtime model info tables are sparse and
  not guaranteed populated with every `default.ide` model name; explicit
  `used_object_indices` mirrors `UsedObjectArray` and lets callers populate
  indices. Noted as future loader hook.
- Reuse `model_availability` (default all true): rejected; that table models
  `IS_MODEL_AVAILABLE` presence, and defaulting loaded would make
  `HAS_MODEL_LOADED` always true again.

Tests `r2.n3.*` cover negative index mapping, loading -> not loaded ->
complete -> loaded, idempotent request on loaded, release -> unloaded,
positive model path, and explicit state API.

## N-4 — Query/state stubs and concrete handlers

Implemented in `script_runtime.vi`, `script3.vi`, `script6.vi`,
`script7.vi`, `script8.vi`:

- **Analog sticks**: `ScriptPadSticks` (`left_stick_x/y`,
  `right_stick_x/y`), runtime array of 2 pads, get/set helpers.
  `GET_POSITION_OF_ANALOGUE_STICKS` reads pad index param and writes four
  values (not zero constants).
- **Engine/car fire**: `ScriptVehicle.engine_status` explicit field
  (default 0). `IS_CAR_ON_FIRE` checks `on_fire`, `(is_car &&
  engine_status >= ENGINE_STATUS_ON_FIRE)`, and health < 250.
- **Ground provider**: explicit per-coordinate `GroundPatch` rectangles
  (`min_x/min_y/max_x/max_y/z`), multiple patches/stacks supported:
  - `FindGroundZForCoord`: highest matching patch; if provider configured
    but no match returns reference fallback 20.0; legacy `rt.ground_z` only
    when no explicit provider exists.
  - `FindGroundZFor3DCoord`: highest matching patch `<= z`; returns 0.0 if
    none.
  - `GET_GROUND_Z_FOR_3D_COORD` queries by coordinate and z;
    `SET_CHAR_OBJ_RUN_TO_COORD` queries at target x/y;
    `SET_CHAR_OBJ_GOTO_AREA_ANY_MEANS` normalizes bounds, centers x/y,
    queries ground at center, and sets `objective_radius = Max(cx - infX,
    cy - infY)`; `START_SCRIPT_FIRE` uses coordinate query when low-z.
  - Also applied to `SET_CHAR_OBJ_GOTO_COORD_ON_FOOT`, pickups, object
    creation, remote controlled model creation, and blips/restarts.
- **Missing active handlers**:
  - `GET_NUMBER_OF_SEATS_IN_MODEL`: uses explicit `ScriptRuntime.model_infos`
    `ModelInfoStore` + `VehicleModelInfo` `num_doors` via
    `vehicle_model_info_get_max_passengers` (+1), with helper
    `script_runtime_add_vehicle_model_with_doors`.
  - `SET_ENTER_CAR_RANGE_MULTIPLIER` / `SET_THREAT_REACTION_RANGE_MULTIPLIER`:
    store explicit runtime multipliers (C++ float -> integer truncation).
  - `SET_CHAR_CEASE_ATTACK_TIMER`: stores `ScriptPed.cease_attack_timer`.
  - `GET_REMOTE_CONTROLLED_CAR`: returns valid player
    `remote_vehicle_handle` or -1.
  - `CAN_CHAR_SEE_DEAD_CHAR`: scans active script peds for dead matching
    `ped_type` and explicit `script_runtime_ped_can_see_ped` geometry
    (front dot, <40m, target visible).
  - `IS_CHAR_DROWNING_IN_WATER` active handler (`ScriptPed.is_drowning` or
    existing `is_in_water` for API compatibility); `IS_CAR_DROWNING_IN_WATER`
    implemented as task-requested compatibility using `in_water` (reference
    actually comments this case out; see N-1 note).
  - Related active fixes: `HAS_PAD_IN_HANDS`, `IS_JAPANESE_GAME` (uses
    explicit `japanese_game`), `IS_AUSTRALIAN_GAME` returns false,
    `HAS_CHAR_BEEN_DAMAGED_BY_CHAR` implements last damage entity/vehicle
    check instead of always false.

Alternatives considered:
- Callback/function-pointer ground provider: Vine pure state design favors
  owned data; explicit patch list is deterministic/testable and supports
  multiple heights/stacked surfaces. A future world integration can populate
  patches from collision/store and call the same queries.
- Use `automobile.vi` `DamageManager` directly on ScriptVehicle: rejected
  because `ScriptVehicle` is a separate script pool record; explicit
  `engine_status` mirrors the source field and avoids cross-module mutable
  coupling.
- Single scalar pad snapshot fields for pad 0 only: rejected because
  `CPad::GetPad(ScriptParams[0])` takes a pad index; array of 2 matches
  explicit pad indexing. Rejected adding globals.
- `IS_CAR_DROWNING_IN_WATER` active-only handling: task explicitly listed
  it; kept as documented inactive reference compatibility while also
  implementing the truly active `IS_CHAR_DROWNING_IN_WATER`.

Tests `r2.n4.*` / `r2.n1.*` cover stick values for pad 1 and default pad 0,
engine-status fire/off/health/only-car, multiple ground heights and 3D
bounds, fire/objective ground, reversed area radius 15, 2D fallback,
seat special cases, multipliers/cease timer, remote car, see-dead cases
(front/behind/far/type/alive/hidden), and drowning.

## N-5 — Ammo

Reference `Script.cpp:3017-3024` (`ADD_AMMO_TO_CHAR` only),
`Ped.cpp:4693-4710` (`GrantAmmo`), `weapon.dat` slide slot values.

Implemented:
- `script_weapon_slot_for_type` in `script_runtime.vi`: canonical weapon.dat
  slot map (unarmed 0; melee 1..11 ->1; projectile 12..16 ->2; handguns
  17..18 ->3; shotguns 19..21 ->4; SMGs 22..25 ->5; rifles 26..27 ->6;
  sniper 28..29 ->8; heavy/launcher 30..33,35 ->7; detonator 34 ->9;
  camera 36 ->9; out-of-range -> -1).
- `ScriptPed.weapon_state` array initialized `WEAPONSTATE_READY`.
- `script_runtime_grant_ammo(&rt, ped, weapon_type, ammo)`:
  - resolves slot (-1 returns false),
  - adds absent slot's weapon type at that slot,
  - accumulates ammo, clamps `0..99999` (reference `Min(99999, ...)`),
  - if state == `WEAPONSTATE_OUT_OF_AMMO` and total > 0 -> `WEAPONSTATE_READY`.
- `script.vi` `ADD_AMMO_TO_CHAR` calls helper; removed inactive
  `ADD_AMMO_TO_PLAYER` handler (now unsupported).

Alternatives considered:
- Pass `WeaponDB` to the script handler: not available in `ScriptRuntime`
  and default tests create empty DBs (`empty_weapon_db`); static canonical
  weapon.dat map matches the runtime's weapon type ids without adding a
  loader dependency. `WeaponDB` can later replace the helper if loaded data
  is always present.
- Keep searching `weapon_slots` for matching type: rejected; missed absent
  slot/cap/state transition and diverged `GrantAmmo`.

Tests `r2.n5.*` cover absent slot creation, accumulation, cap 99999, M4 to
different slot, 0-ammo out-of-ammo stays, positive ammo restores READY,
invalid type returns false, inactive `ADD_AMMO_TO_PLAYER` unsupported, and
slot mapping values.

## N-1 — Active command coverage metadata, dispatch cleanup, missing examples

### Coverage table

Offline Python analysis (temporary script, not committed/build-time
generation) stripped C comments and evaluated baseline PC preprocessor
configuration (`GTA_PC`, `GTA_MOBILE`, `FIX_BUGS`, `MORE_LANGUAGES`,
`SUPPORT_JAPANESE_SCRIPT`, `SUPPORT_MOBILE_SCRIPT`, `SUPPORT_GINPUT_SCRIPT`,
`MISSION_REPLAY`; `GTA_SCRIPT_COLLECTIVE` disabled), collecting active
top-level `case COMMAND_*` sets from `Script.cpp` + `Script2..4/6..8.cpp`
(`Script5.cpp` contains helper switches only; one dead helper-only command,
`LOCATE_SNIPER_BULLET_3D`, excluded because its top-level call is commented).

Resulting static table in `script_debug.vi` (owned `script*.vi` module, no
`control.vi` edit needed):
- All 1457 command ids 0..1456 have one packed entry:
  command bits 0..15, status bits 16..17, group bits 20..23.
- Statuses:
  - `SCRIPT_COVERAGE_HANDLED_ACTIVE = 0` (680)
  - `SCRIPT_COVERAGE_DEFERRED_ACTIVE = 1` (344)
  - `SCRIPT_COVERAGE_INACTIVE_UNHANDLED = 2` (374)
  - `SCRIPT_COVERAGE_INACTIVE_COMPAT = 3` (59)
- Active reference total: 1024 = 680 handled + 344 deferred.
- Group mapping matches reference numeric handler ranges:
  Script.cpp core 0..299, Script2 300..499, Script3 500..799, Script4
  800..999, Script6 1000..1199, Script7 1200..1399, Script8 1400..1499.
- Test `r2.n1.coverage_table_consistent` loops every entry, verifies
  command id, status lookup, group lookup/range boundaries, counts, and
  status count helpers. `r2.n1.implemented_examples_handled`,
  `r2.n1.deferred_examples_documented`, `r2.n1.inactive_compat_explicit`,
  and `r2.n1.cited_inactive_removed` verify representative statuses and
  dispatch of all cited inactive commands (run and assert
  `last_unsupported == command`).

### Handler group cleanup

File-level `command == COMMAND_*` groups were reconciled so every handler
in `script.vi`, `script2.vi` ... `script8.vi` corresponds to its reference
numeric Script range (verified by static scan; no out-of-range handlers):
- Removed dead duplicates: `CANCEL_OVERRIDE_RESTART` from Script2
  (Script3 owns 502); `CREATE_OBJECT`/`DELETE_OBJECT` from Script3
  (core Script.cpp owns 263/264; core updated with resolve/ground);
  `GET_OBJECT_COORDINATES`/`SET_OBJECT_COORDINATES` alternatives in core
  (Script2 owns 443/444); `GET_OFFSET_FROM_CHAR_IN_WORLD_COORDS` duplicate
  from Script6 (Script7 owns 1220).
- Moved to reference files: `SCRIPT_NAME` (932) script.vi -> `script4.vi`;
  `TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME` (1113) script.vi -> `script6.vi`;
  `HAS_CHAR_BEEN_DAMAGED_BY_CHAR` (1306) script6 -> `script7.vi`;
  `IS_AUSTRALIAN_GAME` (1434) script6 -> `script8.vi`.
- Command enum names at conditional slots corrected to active PC config:
  292 `COMMAND_HAS_PAD_IN_HANDS` (replaces inactive
  `ORDER_CHAR_TO_BACKDOOR`) and 1436 `COMMAND_IS_JAPANESE_GAME` (replaces
  inactive `SET_ONSCREEN_COUNTER_FLASH_WHEN_FIRST_DISPLAYED`); handlers for
  active `HAS_PAD_IN_HANDS` and `IS_JAPANESE_GAME` added; inactive
  `SET_ONSCREEN_COUNTER_FLASH_WHEN_FIRST_DISPLAYED` handler removed.

### Cited inactive handlers removed/disabled

Removed/unsupported (verified by metadata status 2 and dispatch unsupported
test `r2.n1.cited_inactive_removed`):
`HAS_CHAR_GOT_WEAPON`, `HAS_CHAR_BEEN_DAMAGED_BY_CAR`,
`HAS_CAR_BEEN_DAMAGED_BY_CHAR`, `HAS_CAR_BEEN_DAMAGED_BY_CAR`,
`GET_MAX_WANTED_LEVEL`, `GET_RADIO_CHANNEL`,
`DISPLAY_TEXT_WITH_3_NUMBERS`, `LOCATE_SNIPER_BULLET_2D/3D`,
`SET_CAR_HANDBRAKE_TURN_RIGHT/STOP`, `ADD_BLIP_FOR_OBJECT_OLD`,
`CHANGE_CAR_LOCK`, `SET_ALL_TAXI_LIGHTS`, `ACTIVATE_GARAGE`,
`DEACTIVATE_GARAGE`, `IS_CAR_ARMED_WITH_ANY_BOMB`,
`IS_CAR_ARMED_WITH_BOMB`, `SET_SWAT_REQUIRED`, `SET_FBI_REQUIRED`,
`SET_ARMY_REQUIRED`, `ADD_AMMO_TO_PLAYER`.
Also removed `SET_ONSCREEN_COUNTER_FLASH_WHEN_FIRST_DISPLAYED`.

### Remaining active command debt (honest)

344 of 1024 active reference commands remain **deferred** (metadata status
1; dispatch returns unsupported as before). By reference group:
- Script.cpp core: 61 — e.g. var-to-var arithmetic/comparison not-equal
  families, `CHAR_FOLLOW_PATH`, `SPECIAL_0..7`, `DEBUG_ON/OFF`,
  `MISSION_HAS_FINISHED`, `LAUNCH_MISSION`, zones/camera/vehicle helpers.
- Script2: 26 — car generators, zone car/ped info, camera point/restore/
  fade, `GET_NUMBER_OF_PASSENGERS`/`GET_MAXIMUM_NUMBER_OF_PASSENGERS`,
  density/max wanted, some print variants.
- Script3: 77 — car/char locate/angled-area variants, gang ped/car/
  weapon models, animation group/cutscene/boat/heli/train/phone/etc.
- Script4: 37 — zone groups, camera zoom/behaviour, pickup-with-ammo,
  car ram, player fatigue/reload, bleeding, targettable/visibility helpers,
  big print variants.
- Script6: 56 — car generator around camera, upside-down no-damage, threat
  for ped type, RC buggy, mission load/launch, near clip, traction,
  measurements, fastest/highest stats, etc.
- Script7: 75 — closest road/node queries, cutscene loop, convoy/RC/plane/
  heli helpers, freeze positions, drowning-in-water setters, record
  collisions, etc.
- Script8: 12 — ice-cream objective/clear/customer, attractor attempt,
  collision load flags, big gun flash, gang attack with cops, frightened
  in jacked car, cutscene heli dust.

Inactive-reference compatibility handlers kept (59 metadata entries): 18
core VM/compiler pseudo/not-equal opcodes (`IF`, `IFNOT`,
`RETURN_TRUE/FALSE`, `GOTO_IF_TRUE`, not-equal variants — used by synthetic
VM tests/compiler semantics) plus 41 pre-existing legacy inactive handlers
(examples: `GET_PAD_STATE`, `ADD_BLIP...` variants? no, blip object old
removed; `IS_TAXI`, `IS_BOAT`, `ARM_CAR_WITH_BOMB`, `HAS_PHONE_DISPLAYED_MESSAGE`,
`SET_GARAGE_WITH_CAR_MODEL`, `SET_INTRO_IS_PLAYING`, etc.). Two are
explicitly task-requested inactive compat: `SET_CHAR_OBJ_GOTO_AREA_ANY_MEANS`
(669, N-4 fixes radius/ground despite commented reference block) and
`IS_CAR_DROWNING_IN_WATER` (1312, commented reference case; task explicitly
listed; active `IS_CHAR_DROWNING_IN_WATER` also implemented). Metadata marks
all 59 as `INACTIVE_COMPAT` rather than pretending they are active.

Alternatives considered:
- Generate a Python table at build time: rejected by task constraint; static
  generated table committed instead.
- New `script_coverage.vi` module: would require editing `control/control.vi`
  (outside file ownership); placed in owned `script_debug.vi` instead.
- Remove all inactive handlers including VM pseudo opcodes: rejected because
  synthetic VM/compiler tests (`tests_script.vi`) rely on core pseudo opcode
  dispatch and compatibility preservation was requested. Cited inactive
  handlers are removed.
- Mark metadata statuses by hand/curated list: rejected; parser-derived
  active set and handler scan avoids drifting counts.

## Verification

`export PATH="$HOME/.cargo/bin:$PATH"` and worktree root:

- `cargo build --release --bin hivm`: passed (existing hivm warnings only).
- `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_control_script_game.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel --lib provider=vine-city/experiments/librw-world/asset_source.vi --lib backend_select=vine-city/experiments/revc-render-backend/select_vine.vi --headless`
  -> **270 ok=true, 0 ok=false**, `ALL_REVC_CSG_TESTS ok=true` (includes 49
  new `r2.*` assertions across H1/N1/N2/N3/N4/N5).
- `tests_script.vi` -> `ALL_REVC_SCRIPT_TESTS ok=true`.
- `tests_parity_control_traffic.vi` -> `ALL_REVC_PARITY_CONTROL_TRAFFIC_TESTS ok=true`.
- `tests_parity_modules.vi` -> `ALL_REVC_PARITY_MODULE_TESTS ok=true`.
- `tests_parity_core_systems.vi` -> `ALL_REVC_PARITY_CORE_SYSTEMS ok=true`.
- Purity boundary (`verify.py::check_boundary`) -> 5/5 PASS:
  revc files present 262; no raw IO/kernel; no host file reads; no shared
  mutable/threads; no placeholders.

Commit: local commit on `exp/revc-fix-r2-script` (see `git log -1`).
