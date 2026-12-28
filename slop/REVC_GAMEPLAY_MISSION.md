# reVC gameplay / mission runtime

Status: **selected and implemented** in worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-gameplay-mission`
(branch `exp/revc-gameplay-mission`, based on `exp/revc-parity` @ `1f20b696`).

## Goal

Move from a command-handler/smoke-test script VM to an actual Vice City
mission/game-flow runtime that:

- loads and parses the shipped retail `main.scm`;
- starts the main script and real mission threads (`INDEX` / `LOAD_AND_LAUNCH_MISSION_INTERNAL`);
- runs deterministic ticks where `main.scm` drives mission start/update/pass/fail/cleanup;
- implements waits/timers, HUD/text/help/audio/render/fade/camera/objective/world/player hooks;
- implements `FailCurrentMission`, `MISSION_REPLAY` retry state machine, deatharrest,
  wasted/busted restart, and `IS_RETRY` / `IS_MISSION_SKIP`;
- exposes explicit runtime adapters rather than hidden globals or host IO;
- is testable against both real `main.scm` and synthetic SCM fixtures with no
  unsupported-command/IP-desync leaks.

## Architecture

### `vine-city/revc/control/mission_runtime.vi` (new)

`MissionRuntime` is an explicit `pub struct*` passed alongside
`&ScriptEngine` and `&ScriptRuntime`:

```vine
mission_runtime_new()
mission_runtime_load_main(&mr, &e, &rt, &scm, scm_len)
mission_runtime_start(&mr, &e, &rt)
mission_runtime_tick(&mr, &e, &rt, timer_ms, time_step_ms)
mission_runtime_launch_mission(&mr, &e, &rt, index, timer_ms)
mission_runtime_request_mission(&mr, &rt, index)
mission_runtime_enable_trace(&mr, &rt, limit)
mission_runtime_set_auto_complete_streaming(&mr, enabled)
mission_runtime_notify_player_wasted(...) / _busted(...)
mission_runtime_retry_accept(...) / retry_reject(...)
```

Owned data:

- `main_scm_words: Array[N32]` (little-endian words of the whole SCM, including
  mission slices past `SIZE_MAIN_SCRIPT`; avoids linear `Buffer` Drop/Fork issues);
- parsed `ScriptHeader` (var space, objects, main size, mission offsets);
- mission state (`mission_state`, `mission_index`, `mission_slot`,
  `mission_name`, pass/given/fail/cleanup counts, fail reason);
- retry state (`MISSION_RETRY_STAGE_*`, prompt/relaunch pending, wait timer,
  health-reset latch);
- wasted/busted restart state (reason, fade flag, restart count, last restart pose);
- explicit hook logs:
  `events`, `thread_events`, `objective_hooks`, `text_hooks`, `help_hooks`,
  `audio_hooks`, `render_hooks`, `fade_hooks`, `camera_hooks`, `hud_hooks`,
  `world_hooks`, `player_hooks`;
- previous-state snapshots (`prev_slot_*`, `prev_*` counts/flags/poses) so hooks
  are edge summaries rather than duplicated per-tick dumps.

Key behaviour:

- `mr_load_mission_slice` copies an arbitrary mission offset into
  `e.space` at `SIZE_MAIN_SCRIPT` (225512), using one word-aligned loop directly
  over `main_scm_words`; this conservative implementation was chosen because a
  byte-at-a-time loader inlined into launch caused Ivy compiles to blow up
  (`TreeNet::resolve_links` stack overflow).
- `mission_runtime_tick` runs pre-script game-flow work (wasted/busted restart
  timers, retry stage machine, `FailCurrentMission` countdown), then
  `script_engine_process_with_runtime`, then services launch requests, updates
  mission name/outcomes/cleanup/termination, and captures hooks.
- Mission thread creation is via `LOAD_AND_LAUNCH_MISSION_INTERNAL` request
  servicing or direct `mission_runtime_launch_mission`; exclusive-mission guard
  matches the reference early return (`number_of_exclusive_mission_scripts > 0
  and index <= 65533`).
- Pass/fail/cleanup detection is driven by the existing runtime stats and the
  `mission_finished_processed` flag, not by invented globals.
- `M_FAIL` printed with `PRINT_BIG` arms `WAIT_FOR_SCRIPT_TO_TERMINATE` for the
  57 replayable mission names (reference `CanAllowMissionReplay` list);
  `IS_RETRY` exposes the stage (with the reference `porno4` boolean tweak), and
  `IS_MISSION_SKIP` exposes `rt.mission_skip_level`.
- Retry progression: `WAIT_FOR_SCRIPT_TO_TERMINATE -> START_PROCESSING ->
  WAIT_FOR_DELAY (2500 ms) -> WAIT_FOR_MENU -> WAIT_FOR_USER -> prompt;
  accept -> START_RESTARTING -> WAIT_FOR_TIMER_AFTER_RESTART (500 ms, health
  reset) -> NORMAL + relaunch of `mission_retry_script_index`; reject -> NORMAL.
- Wasted/busted: `mr_update_restart` emits restart start/fade/complete, finds
  hospital/police points through `restart_find_closest_*` (fallback/override
  respected), resets health/vehicle/wanted state and sets fade state.
- Fade/camera/HUD/player/world hooks are explicit change captures; `auto_complete_streaming`
  completes pending model/special-model loads between ticks for deterministic
  real-`main.scm` runs.

### VM/runtime integration changes

- `control/control.vi`: exports `mission_runtime`.
- `script_runtime.vi`:
  - explicit `fail_current_mission`, `mission_retry_stage`,
    `mission_retry_script_index`, `mission_script_active`,
    `mission_script_index`, `number_of_exclusive_mission_scripts`,
    `deatharrest_count`;
  - `ScriptCommandTrace` (`slot`, `ip`, `command`, `timer_ms`) with enable/limit/clear;
  - retry helpers and the replayable mission name list;
  - special-model APIs now accept model ids (e.g. 295..298) by mirroring into
    the per-model stream table while preserving the 0..7 compatibility slots;
  - initial `mission_skip_level` corrected from `-1` to `+0`.
- `script_types.vi`: `MISSION_RETRY_STAGE_*` constants plus
  `script_load_mission_words` / `words_byte_len`.
- `script.vi`:
  - command trace recorded in `process_one_command`;
  - `TERMINATE_THIS_SCRIPT` clears mission-active flags and advances
    `WAIT_FOR_SCRIPT_TO_TERMINATE -> START_PROCESSING`;
  - `CREATE_PLAYER` now places/activates the player ped at the supplied
    coordinate (ground-z hook) and writes the player index output;
  - `PRINT_BIG "M_FAIL"` arms retry;
  - `LAUNCH_MISSION` marks mission script but not `mission_flag` (matching
    reference `StartNewScript` semantics; flag belongs to internal load);
  - deatharrest check runs before a mission script's command dispatch;
  - `FailCurrentMission == 1` unwind pops a mission-flag script's single
    GOSUB return address, matching `CRunningScript::Process`.
- `script5.vi`: reference-shaped `DoDeatharrestCheck` (requires mission script,
  `deatharrest_enabled`, `OnAMissionFlag == 1`, wasted/busted; unwinds stack to
  return address, clears small messages, clears OnAMissionFlag, increments
  `deatharrest_count`, arms replay).
- `script6.vi`:
  - `FAIL_CURRENT_MISSION` sets `fail_current_mission = 2` and
    `mission_skip_level = 0` instead of mutating the mission flag;
  - `LOAD_AND_LAUNCH_MISSION_INTERNAL` sets request fields and retry index only
    when no exclusive mission blocks it.
- `script7.vi`: hoisted `models.clothes` before `pickups_generate_new_one` to
  avoid the IVM alias/net-cycle bug (`f(&models, models.field)`).
- `script8.vi`: `IS_RETRY` / `IS_MISSION_SKIP` read runtime state (replacing
  hardcoded zero).

## Alternatives considered / rejected or deferred

1. **Put mission state in globals/statics** (e.g. module-level mutable state
   mirroring `CTheScripts`).
   - Attractive: less plumbing and close to reference globals.
   - Rejected: violates Vine linear ownership and the project rule of explicit
     runtime state; makes deterministic multi-instance tests impossible.
   - Chosen: explicit `MissionRuntime` + `ScriptRuntime` fields.
2. **Store SCM copy in a `Buffer` inside `MissionRuntime`**.
   - Attractive: natural compact storage and byte access.
   - Rejected: `Buffer` needed linear Drop/Fork handling and triggered
     non-Fork issues; `Array[N32]` of little-endian words avoids ownership
     friction and gives direct word access for mission slices/tests.
3. **Byte-at-a-time mission slice loader inlined into launch**.
   - Attractive: simplest transcription of `CFileMgr::Read`.
   - Rejected: Ivy compiled it into a huge interaction net and hit
     `TreeNet::resolve_links` stack overflow. Current single word-loop is
     conservative and verified on real `main.scm` (97 missions, INTRO launch).
   - Deferred: reuse `script_load_mission_words` once compiler behaviour is
     re-evaluated; runtime currently uses its own word loop.
4. **Load `.zon` text through `mission_runtime_load_zones_text`**.
   - Attractive: keep mission runtime able to construct zones from text.
   - Rejected/deferred: exporting a `Buffer`-based helper in the `revc` library
     pulled `librw::gta::text` into the game library and exposed Ivy
     alias/net issues (`Buffer` parameter + inline loops). Instead the harness
     loads real `info.zon`/`map.zon`/`navig.zon` via explicit experiment-side
     adapters calling `zones_create_zone` + `zones_post_zone_creation`.
5. **Automatically complete streaming loads inside mission runtime**.
   - Attractive: lets a headless harness run without a streaming consumer.
   - Selected only as an **optional explicit flag** (`set_auto_complete_streaming`)
     so production integration can supply real streaming completion; harness
     enables it to advance INTRO deterministically.
6. **Auto-drive real script text/cutscene commands / fake gameplay outcomes**.
   - Attractive: could force `main.scm` farther quickly.
   - Rejected: would hide missing command/IP bugs and invent game decisions.
     Harness only completes pending resource loads; mission pass/fail/retry are
     driven by real script commands or explicit test fixtures.
7. **Rely on `Unsupported=0` alone for no-desync verification**.
   - Attractive: simple assertion.
   - Rejected: supplemented with per-tick command trace length equal to
     `e.commands_executed`, slot/command lookups, and real `main.scm` startup
     checks so label/IP drift surfaces even before an unsupported opcode.
8. **Use host IO / asset loading in `revc/control`**.
   - Rejected by purity boundary; all file reads stay in experiment harnesses
     (`#hivm::buffer::Buffer::from_file`) and explicit runtime calls.

## Harness and tests

### `vine-city/experiments/revc-slice/mission_runtime.vi`

Deterministic real-asset harness:

- loads `vine-city/references/gtavc/data/main.scm` into `MissionRuntime`;
- prints real mission names (`initial`, `intro`, `hotel`, `lawyer1`, ...);
- loads real `info.zon`, `map.zon`, `navig.zon` (165 + 33 + 12 entries,
  totals 166 / 34 / 13) so `IS_PLAYER_IN_ZONE` uses real zones;
- creates an explicit world fixture (active mission ped + vehicle + objective)
  so objective/player/world hooks are observable;
- runs 32 fixed 16 ms ticks with auto-complete streaming and command trace,
  logging state, hooks, thread events, snapshots and command summaries;
- ends with `ALL_MISSION_HARNESS ok=true`.

Verified output:

```text
mission_harness zones info=165 map=33 nav=12 info_total=166 nav_total=13 map_total=34
mission_summary loaded=true start=true ticks=32 cmds_last=717 active=52 unsupported=0 mission_state=running mission_index=1 mission_name=intro pass_count=0 fail_count=0 cleanup_count=0 events=89 threads=86 objectives=32 world=70 player=2 text=1 help=0 audio=1 render=0 fade=6 camera=1 hud=10
ALL_MISSION_HARNESS ok=true
```

Observed real flow:

- tick 0 (t=0): 353 commands, main script reaches initialization wait;
- tick 1 (t=16): 1391 commands, INITIAL mission runs and terminates, HUD/text hooks fire;
- tick 2 (t=32): real main requests launch of `intro`; mission + ~40 background
  threads start (`active=52`), INTRO loads characters/models, requests audio/fade,
  displays `INTRO` text, sets player control/fade state, pauses on its wait;
- ticks 3..31: all 52 threads tick without unsupported commands/IP desync
  (`unsupported=0` throughout), with saved hooks for text/audio/fade/camera/HUD/world/player.

### `vine-city/experiments/revc-slice/tests_mission_runtime.vi`

Reference-derived deterministic tests (synthetic SCM builder mirrors reVC
`ReadMultiScript`: GOTO chain to var space/object span/meta, mission offsets,
and mission-local negative GOTO labels):

1. `test_real_main_startup`: real `main.scm` header names (`initial`, `intro`,
   `hotel`), startup tick counts (353 commands), INITIAL termination, INTRO
   launch with >=40 active scripts, no unsupported commands.
2. `test_mission_pass_and_hooks`: synthetic main launches mission 0 via
   `LOAD_AND_LAUNCH_MISSION_INTERNAL`; verifies mission thread start slot,
   `SCRIPT_NAME`, `REGISTER_MISSION_GIVEN`, `WAIT 100` sleep/resume timing,
   `SET_CHAR_OBJ_GOTO_COORD_ON_FOOT` objective hook, `DISPLAY_TEXT` text hook,
   `PRINT_HELP` help hook (8-char labels), `ADD_ONE_OFF_SOUND` audio hook,
   `WAIT 50`, `REGISTER_MISSION_PASSED` / `MISSION_HAS_FINISHED` cleanup and
   `TERMINATE_THIS_SCRIPT`; verifies command trace count equals executed command
   count each tick and expected commands appear at the mission slot; zero
   unsupported commands.
3. `test_fail_retry_accept`: `lawyer1` mission runs `DECLARE_MISSION_FLAG`,
   `FAIL_CURRENT_MISSION`, `PRINT_BIG "M_FAIL"`, terminate; verifies failed event
   (reason command), stage transitions (`START_PROCESSING ->
   WAIT_FOR_SCRIPT_TO_TERMINATE` handled by terminate, `WAIT_FOR_DELAY` with
   2500 ms timer, `WAIT_FOR_MENU`, `WAIT_FOR_USER` prompt), retry accept,
   `START_RESTARTING`, 500 ms timer/health-reset/retry-complete, automatic
   relaunch also emitting `RETRY_PROMPT`/`MISSION_STARTED`, and a second mission
   execution (`G_CNT` 1 -> 2) with `unsupported=0`.
4. `test_deatharrest_restart_reject`: `lawyer2` mission runs GOSUB into a wait
   loop with `OnAMissionFlag=1`; player killed -> deatharrest unwinds to return
   address, clears mission flag, increments deatharrest/fail count (reason death),
   arms retry; verifies wasted start, fade at >2048 ms, restart completion at
   >4096 ms teleports to the added hospital point (100,200,11), resets health
   and WB state, then prompt -> retry reject returns stage NORMAL and does not
   relaunch.

Verified output:

```text
MRT real_main_startup ok=true ... tick0=true tick1=true tick2=true names=true active=42 mission_slot=41 mission_index=1 ... unsupported=0
MRT mission_pass_and_hooks ok=true ... t0=true t1=true t2=true t3=true t4=true t5=true ... pass=1 cleanup=1 unsupported=0
MRT fail_retry_accept ok=true ... relaunched=true second=true cnt=2 fails=1 starts=2 stage=0 unsupported=0
MRT deatharrest_restart_reject ok=true ... death=true fade=true restart=true menu=true prompt=true reject=true deatharrest=1 restarts=1 stack=1 health=100.0 pos=(100.0,200.0,11.0) stage=0 unsupported=0
ALL_MISSION_RUNTIME_TESTS ok=true
```



## Compiler / IVM pitfalls recorded

- **Alias pattern `f(&rt, rt.field)`** creates an IVM net leak / “vicious
  circle”. Hit in `mr_relaunch_retry_mission` calling
  `mission_runtime_launch_mission(&mr, &e, &rt, rt.mission_retry_script_index, ...)`;
  fixed by hoisting `let retry_idx = rt.mission_retry_script_index;`. Same
  hoisting applied to the public relaunch helper. (Earlier same class of bug
  was fixed for `models.clothes` in `CREATE_CLOTHES_PICKUP`.)
- **Non-Fork `ScriptEngine`**: avoid `let _ = e;`; fixed in mission runtime
  loader path before it could cause net-cycle faults.
- **Large unconditional loaders**: byte loops inlined into big functions can
  overflow Ivy net-resolution stacks; minimize loop size / use word loops.
- **Synthetic SCM meta alignment**: `object_span` GOTO is 7 bytes, then one pad
  byte before meta at `object_span+8`; missing that pad shifted mission fields
  and produced zero missions.
- **Key length**: SCM text keys are 8 bytes (`KEY_LENGTH_IN_SCRIPT`); labels
  longer than 8 are truncated (use `TEXTPASS`/`HELPPASS` in tests).

## Honest limitations / open questions

- Harness runs deterministic 32 ticks; it does not play through a full mission
  to a natural gameplay objective (no world simulation/AI/player input yet).
  INTRO is paused at its fade/wait point after real script assets/audio/text
  commands; auto-complete streaming only advances resource availability.
- `mission_runtime_load_zones_text` was removed; the harness owns text ZON
  loading through `zones_create_zone`/`zones_post_zone_creation`. If a future
  integration needs text zones inside the library, design an explicit
  non-`Buffer` adapter (e.g. pre-parsed zone records) instead of importing
  `librw::gta::text` into `revc/control`.
- Retry state timers use host `timer_ms` directly; `AddExtraDeathDelay` has not
  been wired into the 2500/4000 ms delay branch (currently fixed 2500 ms as in
  the base reference branch), and `porno4` `IS_RETRY` only mirrors the stage
  boolean as documented in code.
- `WaitForMissionActivate` / `WaitForSave` are tracked as timers in
  `MissionRuntime` but not yet driven by a frontend/save-game host implementation.
- HUD/world/audio/render hooks capture `ScriptRuntime` queues/state; actual
  audio mixing, rendering, collision/ped/vehicle consumers still live outside
  this runtime and are expected to consume these explicit records in future
  gameplay integration.
- Real `main.scm` zones are loaded by the experiment adapter, not by the core
  game initializer; future play integration must load them at the right point.
- `tests_parity_control_script_game`, `tests_script`, traffic/core/modules
  suites and `run.py` were rerun; `run_freeroam.py`/free-roam verification is
  being run/documented below (see Verification).

## Verification performed

- `cargo build --release --bin hivm` — success (no Rust changes needed; only
  existing warnings).
- `tests_mission_runtime.vi` — `ALL_MISSION_RUNTIME_TESTS ok=true` (exit 0).
- `mission_runtime.vi` harness (with provider/backend libs) — 32 ticks,
  `ALL_MISSION_HARNESS ok=true`, `unsupported=0` (exit 0).
- `tests_script.vi` — `ALL_REVC_SCRIPT_TESTS ok=true` (exit 0).
- `tests_parity_control_script_game.vi` — `ALL_REVC_CSG_TESTS ok=true` (exit 0).
- `tests_parity_control_traffic.vi` — `ALL_REVC_PARITY_CONTROL_TRAFFIC_TESTS ok=true` (exit 0).
- `tests_parity_core_systems.vi` — `ALL_REVC_PARITY_CORE_SYSTEMS ok=true` (exit 0).
- `tests_parity_modules.vi` — `ALL_REVC_PARITY_MODULE_TESTS ok=true` (exit 0).
- Purity boundary (`verify.py::check_boundary` and
  `verify_freeroam.py::check_boundary`) — all checks PASS after renaming local
  `spawn` to `spawn_pos` (purity regex flags standalone `spawn` word).
- `python3 vine-city/experiments/revc-slice/run.py` — exit 0, 45/45
  verification checks PASS (including script/tests and slice oracle).
- `run_freeroam.py` — attempted; the full sequential runner exceeded the
  900 s command budget while running the unrelated long `tests_parity_animation`
  suite, after all of these passed: `tests_core`, `tests_buffer`, `tests_script`,
  `tests_vehicle`, `tests_collision`, `tests_weapon`, `tests_ped`, `tests_hud`,
  `tests_camera`, `tests_assets`, `tests_streaming`, `tests_parity_modules`.
  The remaining script-relevant suites were then run directly:
  `tests_runtime_integration.vi` passed (`ALL_REVC_RUNTIME_INTEGRATION ok=true`,
  exit 0), while standalone `freeroam.vi` timed out at 360 s after completing
  city/streaming/HUD/player-animation initialization (it is rendering-heavy
  and unrelated to mission-runtime code paths; full `run_freeroam.py` should
  be run on a longer budget in the main verification pass). No failures were
  observed in any completed suite.

## Cross-links

- `slop/REVC_PARITY_CONTROL_SCRIPT_GAME.md` — script/control command coverage.
- `slop/REVC_PARITY_CONTROL_TRAFFIC.md` — control/traffic parity tests.
- `slop/REVC_PARITY_FIX_R3_SCRIPT_COVERAGE.md` — command coverage work.
- `slop/REVC_FREEROAM.md` and related free-roam notes — host scenario/runtime bridge.
- `slop/DISPLAY.md`, `slop/MEMORY.md` — overall Vine/inet directions.
