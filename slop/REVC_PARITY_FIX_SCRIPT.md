# REVC_PARITY_FIX_SCRIPT — script VM / control / NameGrid / garages audit fixes

Branch: `exp/revc-fix-script` (worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-script`, based on
`exp/revc-parity` @ `6e75a34e`).

Scope: audit findings **C-2, H-1, H-2, H-3, M-8, L-3**.  All edits are pure
Vine library code under `vine-city/revc/`, except the regression tests in
`vine-city/experiments/revc-slice/tests_parity_control_script_game.vi`.
Reference files under `vine-city/references/reVC/src/` were read only.

## Summary of status

| Finding | Status | Main changes |
|---|---|---|
| C-2 script8/script3 IP/arity/label desyncs | Fixed for all listed commands; regression streams added | `script8.vi`, `script3.vi`, `script.vi` exports/tests |
| H-1 Script8 semantic logic errors | Fixed for listed commands; focused tests added | `script8.vi`, `script_runtime.vi`, `script.vi` tick mirror |
| H-2 Script2/3/4/6/7 stubbed/wrong handlers | Fixed cited handlers and removed cited invented/commented handlers; broader 1457-command VM still has unimplemented active commands (see Deferred/caveats) | `script2..7.vi`, `script_runtime.vi`, `control_defs.vi`, `script_types.vi` |
| H-3 Garage door validation | Fixed; table test over 0..32 plus max-stored-cars | `garages.vi` |
| M-8 Test expectations for velocity/rectangles | Fixed; scale/center-size true/false/boundary tests added | tests |
| L-3 NameGrid inferred TODO behavior | Reference behavior kept; inferred helpers isolated under `namegrid_ext_*` / `row_ext_*` / `player_name_ext_*` with old names kept as compatibility aliases | `name_grid.vi` |

## C-2 — parameter arity, labels, and instruction pointer

Reference evidence and fixes:

- `SET_MAXIMUM_NUMBER_OF_CARS_IN_GARAGE` (`Script8.cpp:63-66`) collects 2
  parameters (`garage`, `num`).  `script8.vi` now collects 2 and calls
  `garages_set_max_num_stored_cars`.
- `REGISTER_BEST_POSITION` (`Script8.cpp:126-129`) collects 2 parameters.
  `script8.vi` now collects 2 and preserves `best_positions` update semantics.
- `GET_BUS_FARES_COLLECTED_BY_PLAYER` (`Script8.cpp:89-96`) collects 1 player
  parameter and stores the fare result through the next output parameter,
  resetting `last_bus_fare_collected`.  Implemented with explicit output write
  and zeroing.
- `IS_PLAYER_IN_INFO_ZONE` (`Script8.cpp:130-141`) collects 1 player index and
  then reads the 8-byte text label from the stream.  `script8.vi` now consumes
  the label via `read_text_label_from_script` and compares against the
  information-zone name prefix.
- `SET_CAR_PROOFS` (`Script3.cpp:1485-1498`) collects 6 parameters (handle +
  five proof flags).  `script3.vi` now consumes 6 and sets all five vehicle
  proof fields.
- `GET_RANDOM_CHAR_IN_ZONE` (`Script3.cpp:1853-1905`) reads the 8-byte zone
  label first; only if the zone resolves does it advance the IP by the label
  length, then it collects 3 filter parameters and stores one result.  The
  handler now uses `peek_text_label_from_script`, conditionally advances by
  `KEY_LENGTH_IN_SCRIPT`, consumes 3 parameters, applies all reference filters
  (last random id, `RANDOM_CHAR` ownership, in control, remove/fade, wait
  state, valid ped type/civ/gang/criminal, leader, zone containment, Z/roof
  window), updates the ped to `MISSION_CHAR`/`responds_to_threats=false`, and
  stores the handle.
- `GET_RANDOM_CHAR_IN_AREA` is commented out in `Script3.cpp:1804-1852` and
  is no longer handled; a program issuing it stops unsupported, matching the
  reference dispatcher.

Tests added in `test_c2_stream_alignment` and `test_h2_random_char_zone`:

- A synthetic bytecode stream chains all affected commands with a sentinel
  `SET_VAR_INT` after each command; asserts every sentinel, final state,
  the label comparison, fare reset, proof flags, and `last_unsupported == -1`.
- Random-char-in-zone tests exercise label + 3 params, descending slot order,
  mission-owned skip, wait/in-control/leader filters, civ/gang filter choices,
  ownership conversion, and the commented-out area command stopping unsupported.

## H-1 — Script8 semantic corrections

- `WANTED_STARS_ARE_FLASHING`: compares `min_wanted_level - wanted_level > 0`
  on the active player record instead of returning constant false.
- `GET_PROGRESS_PERCENTAGE`: returns percentage from `ScriptStatsState`
  (`100 * progress_made / (total_progress_in_game - 1)` non-nasty, or
  `total_progress_in_game` nasty case, clamped to 100), matching
  `CStats::GetPercentageProgress`.
- `SET_ALLOW_HURRICANES`: stores the parameter in
  `stats.no_more_hurricanes` rather than discarding it.
- `IS_CHAR_DUCKING`: reads ped `is_ducking` state (the explicit-state
  equivalent of the reference clump `ANIM_STD_DUCK_DOWN` check).
- `GET_ANGLE_BETWEEN_2D_VECTORS`: normalizes dot product with clamped cosine
  and returns `RADTODEG(Acos(c))` under `FIX_BUGS` semantics (degrees), instead
  of `atan2(cross, dot)` radians.
- `DO_2D_RECTANGLES_COLLIDE`: interprets each quadruple as
  `(centerX, centerY, width, height)`, computes expanded AABBs, and uses the
  reference strict `>` separation checks (touching boundaries collide).
- Object velocity/rotation conversions now obey
  `GAME_SPEED_TO_METERS_PER_SECOND` (50x):
  - `GET_OBJECT_VELOCITY` multiplies stored speed by 50;
  - `GET_OBJECT_ROTATION_VELOCITY` multiplies turn speed by 50;
  - `SET_OBJECT_ROTATION_VELOCITY` divides by 50 and clears `is_static` /
    adds to moving list;
  - `ADD_TO_OBJECT_ROTATION_VELOCITY` adds scaled delta and transitions
    static -> moving list;
  - `GET_OBJECT_SPEED` multiplies magnitude by 50;
  - `ADD_VELOCITY_RELATIVE_TO_OBJECT_VELOCITY` scales by
    `script_runtime_time_step(rt) / 50`, constructs the reference cross-product
    basis, and updates non-static object velocity.
- `SET_SHORTCUT_PICKUP_POINT` calls
  `game_logic_add_shortcut_point_after_death` (append) instead of overwriting a
  single field.  `SET_SHORTCUT_DROPOFF_POINT_FOR_MISSION` calls the dropoff
  helper.  The `REGISTER_ODDJOB_MISSION_PASSED` path removes mission dropoff.
- `PLAY_ANNOUNCEMENT` calls
  `dmaudio_play_radio_announcement(rt.dmaudio, value + 25)` rather than adding
  a generic positional audio event at origin.
- `SET_VEHICLE_TO_FADE_IN` stores `clump_alpha`; duplicate script8 handlers
  that had been copied into `script7.vi` were removed (and velocity/angle/rect
  logic lives only in `script8.vi`).
- `script_engine_process_with_runtime` now mirrors `timer_ms`/`time_step` into
  `rt.timer` and runs `script_runtime_update_upside_down_cars` and
  `script_runtime_stuck_process` at the start of the tick, matching
  `CTheScripts::Process`.

Alternative considered: leaving Script8 logic in whichever range file had a
colliding branch.  Rejected after duplicate arms caused dead/conflicting
handlers; the final ownership boundary matches `Script8.cpp` (1400..1499) and
the tick-level checker processing is in `script.vi`.

## H-2 — Script2/3/4/5/6/7 handler fixes

State is explicit on `ScriptRuntime` (no globals, no raw IO): added initialized
`DMAudio`, `TheZones`, `FireManager`, `Timer`, up to 6 `UpsideDownCarEntry`,
16 `StuckCarEntry`, ped/vehicle/object proof and gameplay parity fields, stats
best/progress fields, model availability, loaded animation list, card stack,
script/state flags, and helper predicates (`script_runtime_is_valid_random_ped`,
`script_runtime_is_vehicle_upside_down_for_check`,
`script_runtime_vehicle_is_law_enforcement`, etc.).

Fixed cited/adjacent handlers include:

- Script2: `IS_CAR_STUCK_ON_ROOF`, `ADD/REMOVE_UPSIDEDOWN_CAR_CHECK`,
  `IS_CAR_STOPPED`, mission flag raw-byte handling, `SET_PLAYER_CONTROL`
  safe/proof flags; removed invented inactive `SET_CHAR_OBJ_FLEE_CHAR_ON_FOOT_TILL_SAFE`
  path per reference comments where applicable (see caveat list).
- Script3: `SET_CHAR_PROOFS`, `SET_CAR_PROOFS`, `IS_SCRIPT_FIRE_EXTINGUISHED`,
  `REMOVE_SCRIPT_FIRE`, `IS_CAR_IN_WATER`, `GET_RANDOM_CHAR_IN_ZONE`,
  `SET_CHAR_RUNNING`, `IS_CHAR_SHOOTING`/`IS_PLAYER_SHOOTING`,
  `GET_GROUND_Z_FOR_3D_COORD`, `SET_CHAR_OBJ_GOTO_COORD_ON_FOOT` (3 params),
  `CHANGE_GARAGE_TYPE` (2 params), `SET_GARAGE`, `START_SCRIPT_FIRE` (3 params
  + output), collectable/garage query arities, stats/progress, removed
  `GET_RANDOM_CHAR_IN_AREA`; removed commented `SET_FREE_BOMBS` handler.
- Script4: mission audio load/play/loaded/finished/position through explicit
  `DMAudio`; stuck-car check add/remove/`IS_CAR_STUCK`; random car in area
  5-param semantics; `SET_OBJECT_VELOCITY`/`ADD_TO_OBJECT_VELOCITY` scaling;
  `UNDRESS/DRESS_CHAR`, weapon/stat utilities, message clear helpers,
  audio/radio helpers, pickup blip arities.
- Script5: `script5_check_damaged_weapon_type` rewritten to reference
  ANYMELEE/ANYWEAPON rules.
- Script6: removed invented `IS_CHAR_IN_CONTROL`, inactive
  `IS_CAR_DOOR_CLOSED`, `GET_BODY_CAST_HEALTH`, `GET_AMMO_IN_CHAR_WEAPON`,
  commented `FLASH_RADAR_BLIP`, `INCREASE_CHAR_MONEY`, duplicate/wrong-file
  arms; implemented `CLEAR_SMALL_PRINTS`, `USE_TEXT_COMMANDS`, split car damage
  states, chatting, register-stats arities, phone-on, ammo 2-param, radio
  2-param, protection pickup, model availability, char water, tyre burst,
  object rotation, targeting, splash/end-tune audio, pickup bubble, mission
  audio clear.
- Script7: fixed `SET_CAR_FORWARD_SPEED` (`/50` speed scaling), `SET_AREA_VISIBLE`
  arity 1, distance-between-coords 2D 4-param / 3D 6-param,
  `SET_CHAR_CROUCH` 3-param, `SET_CHAR_AS_PLAYER_FRIEND` 3-param,
  `IS_PLAYER_WEARING` 1-param + lowercase label compare,
  request/has/remove animation label-only using runtime animation state,
  short-range sprite blip var semantics, `HAS_CHAR_BEEN_PHOTOGRAPHED`,
  heli orientation commands, RC detonate on contact, straight-line distance,
  can-burst-tyres, auto-aim, drive-by, mood, shut-player-up, drunkenness,
  object water, police vehicle check, clothes pickup, random driver/passenger,
  player max health/armour, shuffle into drivers seat, pop boot,
  `PRINT_HELP_FOREVER` (no number), and proof/order flags.
  Removed commented/inactive handlers in Script7: sony CD reads,
  `ADD_SHORT_RANGE_BLIP_FOR_COORD(_OLD)`, `SET_CHAR_ARMOUR`,
  `DISPLAY_NTH_ONSCREEN_COUNTER` (kept `..._WITH_STRING` active arm),
  `DISPLAY_TEXT_WITH_3_NUMBERS`, `GET_MAX_WANTED_LEVEL`,
  `GET_RADIO_CHANNEL`, `ADD_MONEY_SPENT_ON_AUTO_PAINTING`,
  `DOES_VEHICLE_EXIST`, `SET_PLAYER_DRUG_LEVEL`,
  `PRINT_HELP_WITH_NUMBER`/`PRINT_HELP_FOREVER_WITH_NUMBER`,
  `IS_CHAR_IN_FLYING_VEHICLE`, `IS_CHAR_TOUCHING_VEHICLE`,
  `REMOVE_WEAPON_FROM_CHAR`, and duplicate Script8 arms.  Active
  `IS_PLAYER_IN_FLYING_VEHICLE` / `IS_PLAYER_TOUCHING_VEHICLE` / `DOES_CHAR_EXIST`
  remain.
- Tests `tests_parity_control_script_game.vi` updated to use only active
  reference commands for previously-inactive fixtures (e.g.
  `ADD_ARMOUR_TO_CHAR` instead of commented `SET_CHAR_ARMOUR`,
  `ADD_SHORT_RANGE_SPRITE_BLIP_FOR_COORD` instead of commented old blip,
  removed `SET_FREE_BOMBS`/`INCREASE_CHAR_MONEY`/`FLASH_RADAR_BLIP` fixture
  commands and adjusted expectations).  NameGrid traffic compatibility remains
  covered by aliases.

Alternatives considered:

- Keeping global singleton mirrors of `DMAudio`/`TheZones`/`FireManager`:
  rejected by pure-Vine constraints and parallel work; explicit `ScriptRuntime`
  ownership is deterministic and testable.
- Implementing commented-out handlers as compatibility no-ops: rejected for
  commands whose reference handlers are commented out (e.g. `GET_RANDOM_CHAR_IN_AREA`,
  `IS_CHAR_IN_CONTROL`); those now stop unsupported as in the reference VM.
- Adding a generated arity table at runtime instead of fixing each handler:
  deferred; per-handler explicit consumption is simple and already matches the
  bytecode reader.  A future metadata-driven audit can compare all 1457 cases.

## H-3 — Garage door predicate

`garages_is_model_index_a_door(id)` now returns true exactly for the reference
door models: `2..7`, `9..16`, and `18..26` (all 2..26 except 1, 8, 17).  Added
`garages_set_max_num_stored_cars` (used by C-2).  Added a table-driven test
over indices 0..32 plus explicit checks for 1/8/17 false and 2/7/9/16/18/26
true, and a max-stored-cars state check.

## M-8 — Test expectations for reference scaling/geometry

- `SET_OBJECT_ROTATION_VELOCITY` now expected/asserted to store
  `(1,2,3)/50`, and `GET_OBJECT_ROTATION_VELOCITY` output asserts it returns
  `(1,2,3)` after the 50x conversion; object velocity getter/speed also tested.
- `DO_2D_RECTANGLES_COLLIDE` tests use non-square center/size inputs:
  overlapping true, disjoint near-miss false, and exact-edge boundary true
  (reference strict `>` checks).

## L-3 — NameGrid TODO isolation

Reference `NameGrid.cpp` implements only cursor deltas
(`ProcessAny{Left,Right,Up,Down}JustDown`), and `Process()` call order; the
rest are TODO/empty.  `name_grid.vi` now:

- Keeps exact `ProcessAny*` cursor deltas and `grid_process` order
  (controller input -> display grid -> display name with `2 * player_name.len`).
- Moves inferred TODO behavior into explicitly named extension functions:
  `namegrid_ext_grid_process_controller_input`,
  `namegrid_ext_grid_process_dpad_cross_just_down`,
  `namegrid_ext_grid_all_done_make_player_name`,
  `namegrid_ext_grid_display_grid`,
  `row_ext_set_letter`, `row_ext_get_letter`,
  `player_name_ext_display_name`.
- Keeps old names (`grid_process_controller_input`, `grid_process_dpad_cross_just_down`,
  `grid_all_done_make_player_name`, `grid_display_grid`, `row_set_letter`,
  `row_get_letter`, `player_name_display_name`) as combinations compatibility
  aliases delegating to the extensions, so `tests_parity_control_traffic.vi`
  remains passing without editing that non-owned suite.
- Added `test_l3_namegrid_extensions` covering defaults, reference cursor
  deltas, extension names, display-name output and alias behavior.

Alternative considered: making all TODO methods pure no-ops/void.  Rejected
because existing traffic tests and callers expect the inferred state helpers;
isolating them under extension names preserves reference truth while keeping
source compatibility.  If reference later implements those methods, only the
extension bodies need to be replaced with the real behavior.

## Verification

All commands run from the worktree root with release `hivm` and standard libs:

```
cargo build --release --bin hivm
./target/release/hivm vine-city/experiments/revc-slice/tests_parity_control_script_game.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi \
  --lib backend_select=vine-city/experiments/revc-render-backend/select_vine.vi --headless
```

Results:

- `cargo build --release --bin hivm`: passed (existing hivm warnings only).
- `tests_parity_control_script_game.vi`: **221 ok=true, 0 ok=false**,
  `ALL_REVC_CSG_TESTS ok=true`.
- `tests_script.vi`: `ALL_REVC_SCRIPT_TESTS ok=true`.
- `tests_parity_modules.vi`: `ALL_REVC_PARITY_MODULE_TESTS ok=true`.
- `tests_parity_control_traffic.vi`: `ALL_REVC_PARITY_CONTROL_TRAFFIC_TESTS ok=true`
  (name-grid compatibility aliases).
- `tests_parity_core_systems.vi`: `ALL_REVC_PARITY_CORE_SYSTEMS ok=true`.
- Boundary check (`verify.py::check_boundary`): 5/5 PASS — no raw IO/kernel,
  no host file reads, no shared mutable/threads, no placeholders.

## Deferred / caveats (honest scope)

- The full reVC SCM command table is much larger than the prior slice.  Many
  active commands outside the sampled/fixed handlers remain unimplemented and
  still return unsupported from `process_extended` (documented previously as
  a coverage caveat in `REVC_PARITY_CONTROL_SCRIPT_GAME.md`).  This change does
  not claim complete 1457-command VM parity; it fixes all audit-cited
  C-2/H-1/H-2 cases and adjacent stubs, and removes the cited invented
  commented-out handlers.
- World/collision/streaming/audio/renderer side effects for script commands
  remain explicit state/event hooks rather than full engine systems (e.g.
  ped/vehicle proof flags are state fields consumed by gameplay systems;
  DMAudio announcement/radio state is updated but no host audio is opened).
- Mission scripts / real `main.scm` gameplay was not run end-to-end; tests are
  deterministic synthetic bytecode/state fixtures plus the existing real
  `tests_script.vi` header/smoke checks.
- The runtime tick now ticks upside-down/stuck check timers and mirrors the
  timer; it still does not implement all other `CTheScripts::Process` HUD/text
  cleanup side effects outside the ported slice.
