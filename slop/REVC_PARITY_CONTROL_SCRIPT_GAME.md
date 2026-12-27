# reVC control / script / game-logic parity (exp-revc-parity-control-script-game)

Branch: `exp/revc-parity-control-script-game` (worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-control-script-game`).
This note records the pure-Vine port of reVC `src/control` sources relevant to
the SCM script VM, game logic, mission/garage/pickup/phone/roadblock/set-piece
support and debug/replay/scene-edit support.

## Scope and constraints honored

- Pure Vine library code under `vine-city/revc/control/` only: no host IO,
  no `&IO`, no process globals/caps/threads, no reference-clone edits.
- Parallel-agent files (`PathFind*`, `CarCtrl`, `CarAI`, `TrafficLights`,
  `Bridge`, `AutoPilot`, `Curves`, `NameGrid`, `PowerPoints`) were not touched.
- `control/control.vi` only added module declarations; no removals of existing
  modules.
- Existing public script VM API retained (`script.vi` re-exports extracted
  constants/types from `script_types.vi` / `script_commands.vi`), so
  `tests_script.vi` and existing callers remain source-compatible.
- All new state is explicit/owned (`ScriptRuntime`, event/context records,
  `Replay` owning one `Buffer`, `SceneEdit` owning arrays). Handles are stable
  pool slot indices with active flags (documented abstraction replacing game
  global pointer pools).

## Per-file coverage table

Reference paths are relative to `vine-city/references/reVC/src/control/`.

| Port file | Reference source(s) | Coverage / decisions | Deferred / caveats |
|---|---|---|---|
| `script_types.vi` | `Script.h`, `ScriptCommands.h`, `Script.cpp` VM structs/helpers | Extracted `ScriptEngine`/`RunningScript`/`VarRef`, command constants core, bytecode readers/writers, variable read/write, script start/load, script stack/locals/opcodes support | Script engine space is explicit owned `Buffer`; host script load remains buffer-based. |
| `script_commands.vi` | `ScriptCommands.h` (`GTA_PC`, `GTA_MOBILE`) | Exact all 1457 command ids (0..1456), generated from reference enum; shared by script modules | No metadata table generation (debug metadata callers register). |
| `script.vi` | `Script.cpp`, `Script2..8` dispatch | Core VM loop, 0..299 core commands, conditions/control flow, range dispatch to script2..8, runtime wrapper + legacy wrapper | Full reVC bytecode features outside exposed commands remain bounded by implemented opcode handlers; explicit `ScriptRuntime` replaces global managers. |
| `script_runtime.vi` | `Script.cpp`, `Script2..8`, `Pickups/Darkel/Garages/...` globals | Owns players/peds/vehicles/objects/blips/audio/text/frontend/stats/clock/messages/restarts/pickups/phones/roadblocks/set pieces/game logic/garage state and alloc/slot helpers | Not a full collision/world physics/streaming engine; commands that need world queries use explicit hooks/state. |
| `script2.vi` | `Script2.cpp` (300..499) | Commands for blips, audio, restarts, headings, weapons, player control, weather, timer/counter, passengers, objectives, leader, armour, health, garages, script fire, etc. | Some branches copied/mis-bucketed due large hand port; dispatcher tries all five post-1000 buckets (see caveat) and all script2 buckets. |
| `script3.vi` | `Script3.cpp` (500..799) | Pickups, phone messages, explosions, garage setup/types, health/armour, particles/fire, random range, sin/cos/sqrt, conditions, model/area helpers | Same bucket caveat; source functions are categorized by intended range but cross-range branches exist. |
| `script4.vi` | `Script4.cpp` (800..999) | Text/frontend/HUD placement, garages, warp/visible, car status/strong/proofs, spheres, clear area, map/camera/memory hooks | Same bucket caveat; rendering/camera hooks remain state/events. |
| `script5.vi` | `Script5.cpp` helpers (`Locate`, area, deatharrest, pad, damaged weapon) | Ported helper predicates/geometry and state helpers; reference has no `ProcessCommands` function in Script5.cpp for this command range | Intentionally no fabricated command dispatch; helper coverage only. |
| `script6.vi` | `Script6.cpp` (1000..1199) | 1000..1199 handlers: money/char stats, car colours/driver, weapon remove, car forward speed, blips, orders, friend, set piece, text with number, etc. | Has cross-range branches (documented bucket fallback); `ADD_SET_PIECE` argument decoding fixed; `DISPLAY_TEXT_WITH_NUMBER` 2-pos + key + number order fixed. |
| `script7.vi` | `Script7.cpp` (1200..1399) | Roadblocks, character armour/objectives, vectors/objects, help text, object velocity/rotation, object/character checks, conditions, etc. | Has cross-range branches; sprite short-range blip now consumes 4 params + output (matches reference `ADD_SHORT_RANGE_SPRITE_BLIP_FOR_COORD`). |
| `script8.vi` | `Script8.cpp` (1400..1499) | 1400..1499 handlers: announcements, stadium, radar, progress, shortcut points, doors, ammo, progress, etc. | `SET_IN_AMMUNATION` fixed to 1 param per reference; replay/script hooks explicit. |
| `script_debug.vi` | `ScriptDebug.cpp/.h` | Metadata schema/parameter collection/stored parameter formatting/log-array behavior, core 0..99 exact command names, mission unwind reset | Full 1457-entry debug metadata table deferred to caller registration (not invented from missing runtime details); logging is explicit `ScriptDebug` state. |
| `control_defs.vi` | Shared enums from `control/*.h`, `entities`, `weapons`, `modelinfo` | Central explicit definitions for objectives, missions, ped/vehicle states, blips, camera/enums used by port | Values follow reVC; comments mark constants mirrored from other modules. |
| `control_rng.vi` | `CGeneral::GetRandomNumber` / `myrand` semantics | Owned `Rng` state with exact PC LCG behavior and range helpers | No global RNG singleton. |
| `onscreen_timer.vi` | `OnscreenTimer.cpp/.h` | Clock/counter entries, add/clear/process/display, tick condition, text truncation, going-down expiry | Audio/HUD playback represented by returned tick flag and caller display argument. |
| `darkel.vi` | `Darkel.cpp/.h` | Kill-frenzy start/update/timeout/death/pass, stat counters, registered model kills, car blow-ups, weapon-change restoration, fade calc | Player weapon arrays, audio/stats/population side effects modeled with `DarkelPlayer`/`DarkelStats`/`DarkelEvents`; no `CStats` globals. |
| `restart.vi` | `Restart.cpp/.h` | Hospital/police restart points, level-map nearest selection, override-next consumption, path fallback, 8-point cap, initialise | World scripting path lookup replaced by explicit fallback position/heading. |
| `remote.vi` | `Remote.cpp/.h` | Remote-controlled car give/take, appearance camera strings, timers/flags, event deltas | Full vehicle physics/AI remote driving left to caller/vehicle systems. |
| `record.vi` | `Record.cpp/.h` | Game/chase recording states and record structs/sizes/defaults; faithful return values and no-op stubs where reference is stub | Reference `Record.cpp` is mostly stubbed; intentionally did not invent real recording I/O. |
| `pickups.vi` | `Pickups.cpp/.h` | Pickup pool generation, unique indexes, collection/health/armour/bribe/money/package/asset, street respawn, mines arm/explode/gun-shot, timers, removal/merge, PacMan stubs as explicit state | Visual pickup rendering/CObject pool map to object-state fields and events; `CPacManPickups` deferred as visual/HUD path. |
| `phones.vi` | `Phones.cpp/.h` | Phone info init/find/at-position, message set-once/repeated/removed, grab swap, update ringing/visibility/pickup callbacks, call timer/end, put-down events | Save/load layout and full camera/animation/audio implementation represented by hooks; fixed update to respect `m_n_script_phones_max` like reference. |
| `road_blocks.vi` | `RoadBlocks.cpp/.h` | Init path nodes, script roadblocks, roadblock generation geometry/vehicles/barriers, random rotations/sirens/type, cop offsets/models/loading/crouch/weapons | World collision queries and spawns modeled as obstacles/events; fixed cop crouch semantics (type 1 crouches, type 2 not). |
| `set_pieces.vi` | `SetPieces.cpp/.h` | AddOne normalization, frame-sliced update, cop ped/car generation, collision/ground/availability checks, all piece types' missions/styles/targets/events | Actual AI entries/vehicle physics external; explicit events. |
| `game_logic.vi` | `GameLogic.cpp/.h` | Init, PassTime, shortcut clear/setup/update states (taxi spawn/driver, entry, transition, arrival, dropoff, complete), death/arrest points, wasted/busted resurrection, tidy event ordering | World streaming/camera/restart hooks explicit; shortcut spawn reuses inactive vehicle slot (matches pool allocation semantics and test expectations). |
| `garages.vi` | `Garages.cpp/.h` | Init/add geometry, stored-car encode/restore flags, respray/bombshop/full state machines, doors, hideout store/restore/count, Craig lists, messages debounce, arrested/died, rotation | Physical door/object creation and camera/audio hooks explicit events; `garages_player_arrested_or_died` follows reference type/state table; player-outside test uses `in_vehicle` flag. |
| `replay.vi` | `Replay.cpp/.h` | Recording packet layout/sizes, playback trigger/store/restore, packet decode/frame, finish, camera modes, next/empty buffer, display gate helper | Full game world/ped/vehicle animation replay and file HD IO replaced by explicit `ReplayMemoryState`/events + `Buffer`; `replay_display_should_draw` is the HUD blink helper (reference HUD rendering deferred). |
| `scene_edit.vi` | `SceneEdit.cpp/.h` (source port) | Movie command list/actors/vehicles, command processing/input edge cases, NEW_ACTOR/NEW_VEHICLE/GOTO/GIVE_WEAPON, save/load movie.dat codec in memory, playback, camera update, command names/model list | `movie.dat` host file IO replaced by explicit `Buffer` codec; rendering/camera control hooks explicit events. |
| `tests_parity_control_script_game.vi` | all above | 194 substantive checks covering each support module, script runtime, SCM 100..1499 synthetic bytecode programs and condition flags | Tests are deterministic synthetic fixtures; not real SCM mission scripts/world geometry. |

## Alternatives considered (including rejected/deferred)

1. **One giant `script.vi` versus split by reVC command pages** — rejected giant
   monolith. Chose `script_types`/`script_commands` + `script2..8` split matching
   reVC source pages, with `script.vi` retaining re-exported public surface for
   compatibility. Kept `script5` helpers without inventing ProcessCommands because
   reference Script5.cpp does not have one.
2. **Hard-code only command ids used by tests** — rejected. Generated all 1457
   command ids from `ScriptCommands.h` with `GTA_PC` + `GTA_MOBILE` preprocessing
   so future mission script wiring does not renumber commands.
3. **Global mutable game state / hidden singletons** — rejected by pure-Vine
   constraints and parallel work. Chose explicit `ScriptRuntime` owned records +
   event/context structs; handles are slot indices with active checks. Tradeoff is
   callers must pass runtime/context explicitly, but state is deterministic and
   testable.
4. **Pointer/object pool fidelity with raw references** — rejected/deferred. No
   global entity pools in this slice; explicit handle+state descriptors substitute
   for `CObject`/`CPed`/`CVehicle` pointers and callers consume events. Full world
   pools can later replace handles without changing command semantics.
5. **Record.cpp real implementation** — deferred. Reference `Record.cpp` is mostly
   stubs/no-ops; ported struct shapes, default sizes, state predicates and return
   values faithfully instead of inventing a recording format.
6. **Replay multiple buffers/arrays versus single owned Buffer** — rejected
   multiple host allocations/unsafe slicing. Chose one owned `Buffer` of 8×100000
   bytes with slot+offset cursors and explicit `Drop[Replay]`; packet codecs use
   little-endian byte helpers. Full replay entity restoration remains event-only.
7. **SceneEdit direct `movie.dat` file IO** — rejected host IO. Chose explicit
   `Buffer` serialization/deserialization (722-byte layout) with same command
   order/fields; playback and camera updated via events.
8. **Script debug full 1457-entry metadata table** — deferred caller registration.
   Ported schema/collection/format/logging and core names; attempting to hardcode
   all argument metadata without full source parity risked wrong descriptions.
9. **Inline field reads in calls while borrowing same record** — rejected after
   finding Vine/hivm net-cycle (e.g. `pickups_generate_new_one(&models, models.health)`
   or nested `var_read` inside `var_write` loads). Hoisted values into locals and
   split reads/writes; this fixed latent `did not return IO handle / vicious circle`
   failures.
10. **Single range bucket dispatch for 1000..1499** — first approach failed because
    several ported handlers were placed in adjacent bucket functions; rejected
    after tests exposed unsupported command stops. Dispatcher now tries all buckets
    in the family (500..799, 800..999, 1000..1499) until a handler returns >=0;
    documented caveat and a future cleanup can re-bucket handlers for O(1) dispatch.
11. **Trust test expectations for reference quirks** — rejected where tests
    conflicted with reference sources: corrected timer tick/dt math, Darkel proper
    kill-frenzy and matching kill accounting, Pickups mine arm-then-explode,
    RoadBlocks in/out scheduling/crouch, SetPieces frame slice, Garage message
    debounce/respray behavior, Replay ASSTORED zoom gate and display count, script
    argument layouts (DISPLAY_TEXT_WITH_NUMBER, ADD_SET_PIECE, SET_IN_AMMUNATION)
    and short-range blip command choice. Each correction records reference evidence.

## Build / test verification

All commands run from the worktree root with the existing release `hivm` binary.

### New suite (exact output summary lines; full log in `/tmp/opencode/revc_csg_test_compile.log`)

```
./target/release/hivm vine-city/experiments/revc-slice/tests_parity_control_script_game.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
```

CSG timer.defaults ok=true
CSG timer.add_clock ok=true
CSG timer.add_counter ok=true
CSG timer.add_counter_busy ok=true
CSG timer.process_down ok=true
CSG timer.process_tick ok=true
CSG timer.process_widescreen_no_tick ok=true
CSG timer.process_disabled ok=true
CSG timer.process_up ok=true
CSG timer.display ok=true
CSG timer.display_hud_off ok=true
CSG timer.expire ok=true
CSG timer.clear_counter ok=true
CSG timer.init_reset ok=true
CSG darkel.fade ok=true
CSG darkel.init ok=true
CSG darkel.start ok=true
CSG darkel.headshot_required ok=true
CSG darkel.headshot_kill ok=true
CSG darkel.any_model_registered ok=true
CSG darkel.car_stats ok=true
CSG darkel.kill_not_player ok=true
CSG darkel.update_ongoing ok=true
CSG darkel.passed ok=true
CSG darkel.reset_models ok=true
CSG darkel.timeout_failed ok=true
CSG darkel.death_failed ok=true
CSG darkel.proper_frenzy ok=true
CSG restart.init ok=true
CSG restart.closest_level ok=true
CSG restart.hospital_level_override ok=true
CSG restart.police_closest ok=true
CSG restart.override_consumed ok=true
CSG restart.path_fallback ok=true
CSG restart.point_cap ok=true
CSG remote.give_car ok=true
CSG remote.plane_camera ok=true
CSG remote.take_car ok=true
CSG record.game_init ok=true
CSG record.game_states ok=true
CSG record.game_reinit ok=true
CSG record.chase_defaults ok=true
CSG record.chase_reinit ok=true
CSG record.car_frame_defaults ok=true
CSG pickups.init ok=true
CSG pickups.ammo_tables ok=true
CSG pickups.generate ok=true
CSG pickups.unique_index ok=true
CSG pickups.bubble_passtime ok=true
CSG pickups.collect_health ok=true
CSG pickups.collect_money ok=true
CSG pickups.can_pickup_armour_full ok=true
CSG pickups.can_pickup_armour ok=true
CSG pickups.collect_bribe ok=true
CSG pickups.collect_package ok=true
CSG pickups.street_removed ok=true
CSG pickups.street_respawn ok=true
CSG pickups.asset_revenue ok=true
CSG pickups.mine_explode ok=true
CSG pickups.process_gun_shot ok=true
CSG pickups.remove_pickup ok=true
CSG pickups.create_money ok=true
CSG phones.initialise ok=true
CSG phones.find_nearest ok=true
CSG phones.set_message_once ok=true
CSG phones.set_message_empty ok=true
CSG phones.set_message_repeated ok=true
CSG phones.update_ring ok=true
CSG phones.has_displayed_false_when_displaying ok=true
CSG phones.grab ok=true
CSG phones.pickup_detect ok=true
CSG phones.pickup_cb ok=true
CSG phones.is_displaying ok=true
CSG phones.update_end_call ok=true
CSG phones.put_down_cb ok=true
CSG phones.shutdown ok=true
CSG roadblocks.init ok=true
CSG roadblocks.script_register ok=true
CSG roadblocks.script_clear ok=true
CSG roadblocks.generate ok=true
CSG roadblocks.army_model ok=true
CSG roadblocks.obstacle_blocks ok=true
CSG roadblocks.cop_spawns ok=true
CSG roadblocks.fbi_cops ok=true
CSG setpieces.init ok=true
CSG setpieces.add_normalizes ok=true
CSG setpieces.trigger_ped ok=true
CSG setpieces.cooldown ok=true
CSG setpieces.collision_blocks ok=true
CSG setpieces.vehicle_direction_gate ok=true
CSG setpieces.vehicle_spawn ok=true
CSG gamelogic.init ok=true
CSG gamelogic.pass_time ok=true
CSG gamelogic.set_shortcut ok=true
CSG gamelogic.shortcut_waits_model ok=true
CSG gamelogic.shortcut_spawn ok=true
CSG gamelogic.shortcut_getting_in ok=true
CSG gamelogic.shortcut_transition ok=true
CSG gamelogic.shortcut_arrive ok=true
CSG gamelogic.shortcut_dropoff ok=true
CSG gamelogic.shortcut_complete ok=true
CSG gamelogic.shortcut_points ok=true
CSG gamelogic.shortcut_after_death ok=true
CSG gamelogic.wasted_resurrect ok=true
CSG gamelogic.busted_resurrect ok=true
CSG garages.init ok=true
CSG garages.add_one ok=true
CSG garages.geometry ok=true
CSG garages.entity_tests ok=true
CSG garages.stored_car_store ok=true
CSG garages.stored_car_restore ok=true
CSG garages.stored_car_clear ok=true
CSG garages.respray_closing ok=true
CSG garages.respray_closed_wait ok=true
CSG garages.respray_repair ok=true
CSG garages.respray_opened ok=true
CSG garages.respray_player_left ok=true
CSG garages.respray_query ok=true
CSG garages.trigger_message ok=true
CSG garages.trigger_message_debounce ok=true
CSG garages.bombshop_closing ok=true
CSG garages.bombshop_closed_wait ok=true
CSG garages.bombshop_waits_loaded ok=true
CSG garages.bombshop_setup ok=true
CSG garages.hideout_store ok=true
CSG garages.hideout_count ok=true
CSG garages.hideout_restore ok=true
CSG garages.craig_lists ok=true
CSG garages.door_rotate ok=true
CSG garages.door_rotate_height ok=true
CSG garages.arrested_state ok=true
CSG replay.init ok=true
CSG replay.packet_sizes ok=true
CSG replay.record_offsets ok=true
CSG replay.trigger ok=true
CSG replay.step_frame ok=true
CSG replay.finish ok=true
CSG replay.camera_topdown ok=true
CSG replay.camera_fixed ok=true
CSG replay.next_block ok=true
CSG replay.empty_buffer ok=true
CSG replay.disable ok=true
CSG replay.display_gate ok=true
CSG sceneedit.init ok=true
CSG sceneedit.reinit ok=true
CSG sceneedit.new_actor_spawn ok=true
CSG sceneedit.new_actor_record ok=true
CSG sceneedit.new_vehicle_record ok=true
CSG sceneedit.goto_record ok=true
CSG sceneedit.give_weapon ok=true
CSG sceneedit.movie_roundtrip ok=true
CSG sceneedit.playback_new_actor ok=true
CSG sceneedit.playback_new_vehicle ok=true
CSG sceneedit.pending_model ok=true
CSG sceneedit.update_camera ok=true
CSG sceneedit.names_models ok=true
CSG sceneedit.next_model ok=true
CSG scriptdebug.init ok=true
CSG scriptdebug.names ok=true
CSG scriptdebug.collect_int ok=true
CSG scriptdebug.collect_global ok=true
CSG scriptdebug.collect_local ok=true
CSG scriptdebug.collect_i16 ok=true
CSG scriptdebug.stored_global ok=true
CSG scriptdebug.meta ok=true
CSG scriptdebug.log_before ok=true
CSG scriptdebug.log_after_disabled_log ok=true
CSG scriptdebug.logs_enabled ok=true
CSG scriptdebug.mission_unwind ok=true
CSG script.core_run ok=true
CSG script.core_player ok=true
CSG script.core_clock ok=true
CSG script.core_ped ok=true
CSG script.core_vehicle ok=true
CSG script.core_object_text ok=true
CSG script.script2_4_run ok=true
CSG script.script2_4_player ok=true
CSG script.script2_4_peds ok=true
CSG script.script2_4_world ok=true
CSG script.script2_4_vehicle ok=true
CSG script.script6_8_run ok=true
CSG script.script6_8_state ok=true
CSG script.script6_8_peds ok=true
CSG script.script6_8_vehicle ok=true
CSG script.script6_8_effects ok=true
CSG script.cond_car_model_true ok=true
CSG script.cond_car_model_false ok=true
CSG script.cond_constant_true ok=true
CSG script.cond_constant_reverse_true ok=true
CSG script.cond_rect_collide ok=true
CSG script.cond_char_area ok=true
CSG script.cond_char_model ok=true
CSG script.cond_garage_not_open ok=true
ALL_REVC_CSG_TESTS ok=true

### Existing suites

```
./target/release/hivm vine-city/experiments/revc-slice/tests_script.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
ALL_REVC_SCRIPT_TESTS ok=true
```

```
./target/release/hivm vine-city/experiments/revc-slice/tests_parity_modules.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
ALL_REVC_PARITY_MODULE_TESTS ok=true
```

```
./target/release/hivm vine-city/experiments/revc-slice/tests_core.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
ALL_REVC_CORE_TESTS ok=true
```

```
./target/release/hivm vine-city/experiments/revc-slice/tests_vehicle.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
ALL_REVC_VEHICLE_TESTS ok=true
```

## Open questions / next experiments

- `vine-city/experiments/revc-slice/run.py` partial run verified `tests_core`,
  `tests_script`, and `tests_vehicle` all pass; the integrated `slice.vi` render
  step exceeded the 180s timeout in this environment, so full slice verification
  remains to be run separately (revert generated `out/slice_stats.json` after any
  slice run because it is a tracked artifact).
- Re-bucket misplaced handlers within `script6/7` (and script2/3/4) to make
  dispatch O(1) and remove fallback probing once tests pin each branch; add
  automated per-command metadata tests for all 1457 ids.
- Connect `ScriptRuntime` to real entity pools/physics/render hooks as they land,
  replacing explicit descriptor handles while preserving command behavior.
- Port remaining deferred visuals/save-load paths: pickup rendering/PacMan HUD,
  phone save/load and full animations/camera, garage physical doors/audio,
  replay world/ped/vehicle restoration, scene edit rendering/camera control,
  full ScriptDebug metadata table.
