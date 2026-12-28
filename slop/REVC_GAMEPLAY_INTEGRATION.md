# REVC_GAMEPLAY_INTEGRATION — integrated playable Vice City loop

**Worktree:** `/var/home/boris/Projects/worktrees/vine-city/exp-revc-gameplay-integrate`
**Branch:** `exp/revc-gameplay-integrate` (based on merged `exp/revc-parity` @ `0a667543`)
**Date:** 2026-12-28
**Cross-links:** `slop/REVC_GAMEPLAY_{PLAYER,FRONTEND,MISSION,POPULATION,AUDIO_SAVE}.md`,
`slop/REVC_FREEROAM*.md`, `slop/REVC_PARITY_FIX_R3_*.md`,
`slop/REVC_PARITY_AUDIT_ROUND2_RESOLUTION.md`.

## 1. What is wired

| Area | Status | Main files |
|---|---|---|
| Frontend/menu flow in boot + pause/options/quit | Wired (state machine + HUD-font overlay) | `experiments/revc-play/gameplay_integration.vi`, `play.vi`, `play_input.vi`, `run_play.py` |
| Real `main.scm` mission runtime + hooks | Wired each gameplay tick | `gameplay_integration.vi` (`MissionIntegration`), `revc/control/mission_runtime.vi` |
| Active population/world sim + rendered traffic/peds | Wired each tick + bounded rendering | `experiments/revc-play/world_sim.vi`, `play.vi` |
| Live audio runtime + mixer drain + radio | Wired each tick | `experiments/revc-play/audio_runtime.vi`, `play.vi` |
| Save/load runtime + F5/F9 + `--save-test` | Wired in-memory slot 0 | `experiments/revc-play/save_runtime.vi`, `play.vi` |
| Integration tests | Added | `experiments/revc-slice/tests_gameplay_integration.vi` |
| Small needed library fix | Applied | `revc/control/car_ctrl.vi` (40 m on-foot preferred distance scales with `camera_generation_dist_multiplier`; default 1.0 unchanged) |

`play.vi` now owns/uses all subsystems together in the playable Ocean Beach loop.
Quick-launch defaults remain unchanged (`run_play.py` default passes
`--spawn ocean-beach` -> quick launch bypass). `--frontend` (alias `--menu`)
opts into the start menu. `slice.vi` / `freeroam.vi` were not modified.

### 1.1 Frontend

- `play_input.vi` gained arrow/enter-up/escape/backspace/tab/home/end/page/wheel
  edges, F5/F9 and `[`/`]` edges (all existing key mappings preserved).
- `gameplay_integration.vi` maps `PlayInput` -> `FrontendInput`, boots the real
  `FrontendManager` (`gi_frontend_boot_start_menu` via
  `frontend_switch_menu_on_and_off`; `gi_frontend_boot_quick_launch` via
  `frontend_open_quick_launch_bypass`), steps `frontend_process` /
  `frontend_draw_frontend` / `frontend_update_fade_at`, consumes
  `START_NEW_GAME`/`want_to_restart` into the Ocean Beach preset + mission
  start, drains frontend events into `AudioRuntime` music mode/stop-track
  events, and quits on `MENUPAGE_OUTRO`.
- `--frontend` boots with the menu active, game not started; HUD is hidden and
  a lightweight overlay draws the current screen title, GXT entry labels from
  `american.gxt`, selected row highlight, and help footer using the real HUD
  font atlas (`draw_font_text`). Menu state/options/controller/rebind logic is
  the real library from `frontend_harness.vi`; only drawing is the lightweight
  overlay (not full reference background/sprites/sliders/controller UI).
- Escape during gameplay opens the real pause menu; Resume/Map/Stats/Briefs/
  Options/Exit confirmation use the real frontend state machine. Exit confirm
  reaches `MENUPAGE_OUTRO` and stops the loop. `--frontend` test evidence is
  in §4 (live transition exercised in `tests_gameplay_integration`; headless
  `--frontend` smoke boots/renders the menu).
- Quick-launch smoke confirms bypass: `frontend=false`, `mut_game_started=true`,
  mission starts immediately, no menu input required.

### 1.2 Mission / `main.scm`

- `MissionIntegration` (in `gameplay_integration.vi`, owning `MissionRuntime`,
  `ScriptEngine`, `ScriptRuntime` with `restart_initialise`) loads real
  `data/main.scm` and `data/info.zon`/`map.zon`/`navig.zon` through the asset
  capability, starts main script, enables command trace (24k), and sets
  `auto_complete_streaming=true` (deterministic model-load completion because
  mission requests are not routed into the city streamer yet).
- Each gameplay tick syncs the live player pos/heading/health/armour/money/
  wanted/in-vehicle into ScriptRuntime player ped 0, calls
  `mission_runtime_tick`, then consumes hooks:
  - text/help hooks -> `HudExtraState` subtitles/help/big messages (GXT resolved
    through loaded `american.gxt`; big style 0 for `M_FAIL`/`M_PASS*`, else 1);
  - audio hooks -> `AudioRuntime` script one-shot/loop, mission preload, radio
    announcement events;
  - events/player/fade/HUD/world hooks -> `MissionIntegration` counters,
    `PlayerInfo.money/wb_state`, wanted level -> `world_sim_set_wanted_level`;
  - HUD/radar blips sync from the live mission `ScriptRuntime` via
    `hud_runtime_sync_script_blips_at` (observed `script_blips=10`).
- Mission flow hooks: retry prompt (Enter accepts, Backspace rejects through
  `mission_runtime_retry_accept/reject`), player death notifies wasted
  (`mission_runtime_notify_player_wasted`), mission restart completion
  teleports live player to `last_restart_pos` and restores health 100.
  Pass/fail/retry/deatharrest state machines are covered by
  `tests_mission_runtime.vi`; live smoke reaches `intro` (state running,
  index 1, active 51 scripts, unsupported=0) after 4 ticks.
- Mission-created world entities are not yet mirrored into `WorldSim`/render;
  script commands run with auto-complete streaming and their hook records are
  consumed, not yet rendered as mission actors.

### 1.3 Population / world sim

- Startup loads real `default.ide` (via asset), `ped.dat`, `pedgrp.dat`,
  `weapon.dat`, `handling.cfg`, `paths.ipl` (23484 parsed entries, 9642
  prepared nodes), builds a `ModelInfoStore` (107 vehicles + 127 peds),
  `PedModelMetaDB` (127), and `WorldSimVehicleModel` table (107 models).
- `WorldSimConfig`: seed 21, max_peds 6, max_vehicles 4, pools 12/8,
  max_peds_per_tick 3, max_random_cars 10, parked car generators disabled
  (parked spawning disabled). `WorldSimCtx.zone` is a synthetic city zone
  (density 10/10, car thresholds 1000) because real `info.zon` zone-density
  tables aren't loaded into ZoneInfo yet.
- Each gameplay tick updates streamed sectors (active streamer sectors plus a
  7x7 sector ring around the player for the 40–50 m population ring),
  syncs player/camera/car state, calls `world_sim_update` (ped AI/occupancy/
  despawn, traffic + parked budgets, car AI/rails/physics, traffic light
  states, wanted/cop response, collisions/ground against streamed
  `CollisionWorld`), and applies proximity car-vs-player collision damage with
  a 700 ms cooldown.
- Small adapter changes in `world_sim.vi`:
  - ped spawn search now biases candidate ped path nodes to the local
    `[min_dist-15, max_dist+15]` ring around the player (uniform sampling over
    the 6291-node city graph almost never hit the local ring with 96 attempts);
  - added `world_sim_damage_vehicle(handle, damage)` reducing live
    `Automobile` health / setting damaged flag.
- Small library fix `car_ctrl.vi`: on-foot `40.0` preferred distance now scales
  with `ctx.camera_generation_dist_multiplier` (default 1.0 preserves existing
  tests). Play context uses multiplier 0.85 so the odd-frame 34 m off-screen
  spawn ring is inside the 40 m off-screen gate and within streamed collision
  while the even-frame 93.5 m on-screen ring remains available. (Root cause of
  zero traffic before: real graph has only ~4 links crossing the 40 m ring,
  generator randomly samples all 3351 nodes and often returns no crossing;
  plus 40 m positions just beyond the 40 m gate / 110 m positions beyond
  active collision.)
- Render integration in `play_render_frame`: nearby traffic vehicles are drawn
  from real GTA IMG DFF/TXD clumps loaded on demand into a **separate**
  `pop_cache = world::cache_new()` via `world::cache_load_model` (bounded 8
  drawn/8 load attempts per frame; 130 m distance + frustum sphere test; real
  model lookup via IDE model id/name). Nearby on-foot peds are drawn with the
  skinned player-like clump (`player_scene`) with per-ped transform/lift
  (bounded 8, 80 m + frustum; in-vehicle peds skipped). Traffic and ped
  snapshots within 45 m are added as `GameplayTarget` boxes; shots apply
  `world_sim_damage_vehicle` / `world_sim_damage_ped`; firing raises wanted
  level 1 and queues an audio crime event.
- Observed quick-launch deterministic warmup (12 ticks): 6 peds, 2 traffic
  vehicles spawned; after 4 gameplay frames: 7 peds, 2 vehicles, 9 peds
  spawned/2 despawned, 3 vehicles spawned/1 despawned, hash `437286324`.
  Warmup summary also logged `peds=6 vehicles=2 peds_spawned=6
  vehicles_spawned=2`. First frame renders population geometry (triangles
  45929 vs baseline world+player+car 43154; pixels 58061).
- Rendering limitation: peds do not yet load per-ped DFF/TXD models (real ped
  model index/name lookup is performed, but the skinned player clump is reused
  for all peds; animation playback also uses the player's current pose).
  Vehicles are loaded per model clump; wheels are not separately attached for
  traffic models (`load_clump_scene` body clump only). Frustum/distance caps
  mean not every simulated ped/vehicle is drawn. No persistent culling beyond
  the per-frame distance/frustum sphere test.

### 1.4 Audio

- Startup creates `AudioRuntime`; when initialised, binds player ped uid 0 and
  Infernus uid 100, queues initial radio station + music mode game.
- Each gameplay tick: updates AudioGameFrame (time/camera/player state/vehicle/
  wanted/beach area/music mode), feeds player ped + Automobile engine/
  transmission/radio to AudioRuntime, drains `PlayerHooks.audio` and
  `WeaponHooks.audio` into queue events, queues footstep one-shots every 22
  frames while moving on ground, landing collision events, weapon-fire crime
  events, mission audio hooks, frontend music/stop-track events; handles
  `[`/`]` radio cycle and radio-in-car on vehicle entry; calls
  `audio_runtime_tick` and drains mixer commands (count logged).
- Mixer snapshot/mixer commands remain the hardware boundary; no host device
  output in headless play. Observed smoke: `initialised=true ticks=4 events=4
  oneshots=1 music_mode=1 engine_sample=297 engine_freq=20150 engine_vol=75
  mixer_cmds=58 radio_in_car=10`.
- Audio event breadth is still event/hook driven (full reVC vehicle siren/
  skid/road surface tables, ped comment/talk full state machines, and
  mission audio slot loading remain subset as documented in
  `REVC_GAMEPLAY_AUDIO_SAVE.md`).

### 1.5 Save / load

- Startup owns `SaveRuntime`, `SaveSimpleVars`, `PlayerInfo` (money 12345),
  `Stats`; captures simple vars/clock/timer/camera, `PlayerInfo`, live
  `PlayerPed`, `Automobile`, `CityStreamer`, `Stats`, mission-runtime `zones`
  and `restarts`, `HudRuntime.radar`, and `AudioRuntime.dmaudio.objects`.
- F5 saves slot 0, F9 loads slot 0 and applies via `save_runtime_apply_*`
  (restoring clock fields from simple vars, player/car/streaming/stats/zones/
  radar/restart/audio objects). `--save-test` on the first gameplay tick saves,
  mutates player pos/health/money, loads/applies and logs:
  `play_save_test ok=true save_status=0 load_status=0 applied=true
  saved=(485.0,-115.0,100.0,12345) restored=(485.0,-115.0,100.0,12345)`.
  Slot length 201836, checksum 2238299. Bad/corrupt imports are rejected
  without touching live state (unit test).
- Slots are in-memory only (no host disk persistence wired in play; runtime
  extract/import Buffer APIs exist). Saved coverage is the live blocks above;
  mission script thread/state and population pools are not serialized (still
  empty framing blocks per `REVC_GAMEPLAY_AUDIO_SAVE.md`). Save/load does not
  by itself restart mission or world sim deterministically.

## 2. Controls / CLI

- Quick launch default preserved:
  `python3 vine-city/experiments/revc-play/run_play.py` /
  `--quick-launch ocean-beach` -> bypass menu, Ocean Beach spawn.
- Frontend mode: `python3 .../run_play.py --frontend` (play guest flag
  `--frontend`/`--menu`). Arrow keys/Enter/Escape/Backspace drive real frontend;
  New Game transitions to Ocean Beach and starts mission/gameplay.
- Save test: `--save-test` guest flag (run_play.py forwards it).
- Existing controls kept (WASD/arrows+mouse, F/Enter car, LMB fire/drive-by,
  RMB aim, Shift run, Space jump/handbrake, Q/E weapon, R reload, C crouch).
  Added Escape=pause menu (Exit confirm quits), F5/F9 save/load, `[`/`]` radio
  prev/next, Enter/Backspace accept/reject mission retry prompt.
- `run_play.py` now passes the new experiment libs (`gameplay_integration`,
  `world_sim`, `audio_runtime`, `save_runtime`) and raises the child
  `RLIMIT_STACK` to 16 MiB (matches test requirement for the combined runtime
  graph).

## 3. Alternatives considered (kept/rejected/deferred)

1. **Inline all integration in `play.vi`** — rejected: new
   `gameplay_integration.vi` provides shared frontend/mission/model-store/hook
   glue exercised by both play and tests; play still owns render/input/loop.
2. **Make frontend the default invocation** — rejected: user requirement to
   preserve quick-launch default and headless smoke; explicit `--frontend`.
3. **Full reference frontend drawing** (backgrounds/sprites/sliders/controller
   setup graphics) — deferred: library layer is state-only; implemented
   lightweight HUD-font overlay over the 3D frame so menu state/selection is
   visible and interactive; tests cover real state transitions.
4. **Mission entity rendering/world sync** — deferred: mission hooks are
   consumed into HUD/audio/player/script state and blips, but mission-spawned
   peds/vehicles are not merged into `WorldSim`/rendered yet; auto-complete
   streaming avoids model waits in deterministic runs.
5. **Uniform random ped path sampling** — rejected after real map showed
   almost zero local spawns; local ring candidate scan selected.
6. **Traffic spawn via random request only** — initially yielded 0 vehicles in
   smoke (real graph sparse crossing + gate/ground geometry); kept reference
   request policy and tuned the adapter context multiplier + car_ctrl scaling +
   7x7 population sector ring, then 12-tick warmup produced 2 active vehicles.
7. **Warmup 24 ticks** — rejected for now: 24-tick warmup with two traffic
   vehicles triggered IVM runtime `net did not return IO handle / vicious
   circle` after first frame; 12-tick warmup passes reliably and already shows
   traffic/peds. Root cause not fully isolated (likely interaction-net size/lazy
   graph scaling with vehicle+city state); debug traces also changed behavior.
8. **Render population models through the streamer's `WorldCache`** — rejected:
   mutating `streamer.cache` while `play_render_frame` also holds the aliased
   `WorldCache`/`WorldInstances` pair for the same streamer triggered an IVM
   net cycle when a new traffic model loaded during gameplay ticks (first
   frame/menu worked). Selected separate `pop_cache = world::cache_new()` for
   traffic clumps, eliminating the alias; streamer cache remains read-only.
9. **Per-ped real model clump/scene cache (8 ped DFF/TXD loads)** — deferred
   for memory/compile/runtime budget and per-frame load cost; ped model index/
   name lookup is real and transforms/culling are per ped, but skinned clump
   reuse is documented. Next step if visuals need distinct peds: cache a small
   LRU of `scene::load_clump_scene` peds and apply idle/bone animation.
10. **Persist saves to host files** — deferred (messaging/runtime boundary);
    in-memory 8-slot store works and Buffer extract/import is ready for host
    capability integration.
11. **Persist population/mission into save blocks** — deferred: script/pool
    capture needs codecs and live restoration policy; current save keeps
    documented block coverage.
12. **WorldSim real `info.zon` density tables** — deferred: current play uses
    synthetic zone density/thresholds; real zones are loaded into mission/
    script runtime for script zone checks. Next step load zone-info density
    arrays from shipped data.
13. **Vehicle traffic physics collision resolution vs player** — partial:
    proximity damage/audio only, no rigid-body response; avoids destabilizing
    player `Automobile` physics/controller loop.
14. **Hardware audio output** — deliberately out of scope (mixer command drain
    + snapshot contract exposed).

## 4. Verification / observed outputs

Build: `export PATH="$HOME/.cargo/bin:$PATH"; cargo build --release --bin hivm`
— success (existing warnings only).

Tests (all exit 0):
- `tests_play_input.vi` -> `ALL_REVC_PLAY_INPUT_TESTS ok=true`.
- `frontend_harness.vi` -> 31 checks, `FRONTEND_HARNESS ok=true`.
- `tests_gameplay_integration.vi` (ulimit 16 MiB, libs revc/librw/hivm/kernel/
  provider/play_input/spawn_presets/gameplay_integration/world_sim/audio_runtime/
  save_runtime) -> all 24 `GI_TEST` checks ok=true; outputs:
  - `mission_summary ticks=8 active=51 unsupported=0 state=running index=1
    name=intro text=1 help=0 audio=1 fade=5 hud=10 events=86`
  - `population_summary model_store=(107,127) meta=127 models=107
    path_nodes=9642 peds_spawned=2 peds_active=2 vehicles_spawned=1
    vehicles_active=1 pcount=2 vcount=1 hash=4004876316 hash2=4004876316`
  - `audio_summary ticks=16 events=7 oneshots=1 channels=1 cmds=90
    engine_sample=294 engine_freq=22250 engine_vol=75 music_mode=1 radio_in_car=4`
  - `save_summary slot0_bytes=201836 checksum=1651257 saves=1 loads=1
    corrupt_parse=7`
  - `ALL_REVC_GAMEPLAY_INTEGRATION ok=true`.
- `tests_population_runtime.vi` -> `ALL_REVC_POPULATION_RUNTIME_TESTS ok=true`
  (also after world_sim ped-spawn/damage changes).
- `tests_mission_runtime.vi` -> `ALL_MISSION_RUNTIME_TESTS ok=true`.
- `tests_audio_runtime.vi` -> `ALL_REVC_AUDIO_RUNTIME_TESTS ok=true`.
- `tests_save_runtime.vi` -> `ALL_REVC_SAVE_RUNTIME_TESTS ok=true`.
- `tests_runtime_integration.vi` -> `ALL_REVC_RUNTIME_INTEGRATION ok=true`.
- `tests_parity_audio.vi`, `tests_parity_peds.vi`,
  `tests_parity_control_traffic.vi` -> all `ALL_* ok=true`.
- `verify.py`/`verify_freeroam.py` boundary scan equivalent: no raw IO/kernel
  added in `vine-city/revc` (only `car_ctrl.vi` one-line multiplier change);
  `git diff --check` clean.

Headless Ocean Beach quick-launch smoke (exact command):
`python3 vine-city/experiments/revc-play/run_play.py --headless --max-presents 4 --quick-launch ocean-beach`
— exit 0, wall ~5m38s (city load dominates):
```
play_city directives=71 ides=31 ipls=36 ide_files=31 ipl_files=36 col_files=33 ide_models=4418 placements=9114 sectors=1755 col_models=4245
play_hud radar_tiles=64 count=64 weapon_icons=20 colt45_icon=true text=true
play_spawn preset=ocean-beach player=(485.0,-115.0,9.52950859) heading=0.0 car=(485.0,-110.0,9.52950859) car_heading=0.0 sectors=6 col_active=122
play_integration frontend=false mission=true zones=210 store=(107,127) meta=127 models=107 paths=23484 path_nodes=9642 audio=true
play_warmup peds=6 vehicles=2 peds_spawned=6 vehicles_spawned=2
play_first_frame pixels=58061 tris=45929 vis=94 status=0
play_ready preset=ocean-beach spawn=(485.0,-115.0,9.52950859) W=320 H=180 controls=WASD/Arrows+Mouse, F/Enter=car,LMB=fire/driveby,RMB=aim,Shift=run,Space=handbrake/jump,Q/E=weapon,R=reload,C=crouch,Esc=pause/menu,F5=save,F9=load,[/]=radio
play_gameplay frames=4 aim_scans=0 shots=0 world_hits=0 vehicle_hits=0 vehicle_damage=0.0 damage=0 deaths=0 respawns=0 vehicle_fire=0 ik_look=5 ik_gun=0 sel_changes=2
play_population peds=7 vehicles=2 peds_spawned=9 peds_despawned=2 vehicles_spawned=3 vehicles_despawned=1 wanted=0 traffic_attempts=16 ped_attempts=3 rej_ped=(budget=13,unstreamed=0,clear=2,ground=0,nopath=8,pool=0) rej_veh=(budget=0,model=0,nopath=8,unstreamed=0,clear=2,ground=0,onscreen=0,dir=3,lanes=0,water=0,rate=0,pool=0) hash=437286324
play_mission loaded=true started=true ticks=4 state=running index=1 name=intro unsupported=0 active=51 text=0 help=0 audio=1 events=83 retry_accept=0 retry_reject=0 wasted=0
play_audio initialised=true ticks=4 events=4 oneshots=1 collisions=0 crimes=0 radio_cycles=0 music_mode=1 engine_sample=297 engine_freq=20150 engine_vol=75 mixer_cmds=58 radio_in_car=10
play_save saves=0 loads=0 slot0_status=1 slot0_len=0 checksum=0
play_end ticks=4 frames=4 pos=(485.0,-115.0,9.52950764) car=(485.0,-110.0,10.129509) in_vehicle=false key_events=0 mouse_events=0 key_dropped=0 mouse_dropped=0 script_blips=10
ALL_REVC_PLAY ok=true
```
(Play `first_frame` pixels/tris intentionally differ from pre-integration baseline because peds/traffic are rendered; no play pixel golden assertion.)

Frontend headless smoke:
`python3 .../run_play.py --headless --max-presents 2 --frontend`
— exit 0, wall ~5m49s:
`play_integration frontend=true mission=true zones=210 ...`;
`play_warmup peds=6 vehicles=2`; `play_first_frame pixels=114696 tris=45911
vis=94 status=0` (menu overlay draws over populated frame); `play_mission
started=false ticks=0 state=idle`; `play_gameplay frames=0`; `ALL_REVC_PLAY
ok=true`.

Save-test smoke:
`python3 .../run_play.py --headless --max-presents 4 --quick-launch ocean-beach --save-test`
— exit 0, `play_save_test ok=true save_status=0 load_status=0 applied=true
saved=(485.0,-115.0,100.0,12345) restored=(485.0,-115.0,100.0,12345)`,
`play_save saves=1 loads=1 slot0_status=0 slot0_len=201836 checksum=2238299`,
`ALL_REVC_PLAY ok=true`.

Slice/freeroam goldens: `slice.vi` and `freeroam.vi` untouched; `run.py`
slice golden `1848565296` and `run_freeroam.py` golden `850149922` are unaffected
by source changes (play/world_sim/car_ctrl only; targeted runtime/parity/pop
suites pass). Full `run.py`/`run_freeroam.py` wrappers were not rerun in this
pass due their multi-minute city/freeroam wall time; run targeted suites +
direct smoke instead.

## 5. Remaining limits / debt (honest)

- **Headless play time** ~5m38s per smoke because full city parsing dominates;
  population warmup/render adds small extra over baseline. Interactive live
  window performance (FPS with population + mission + audio) was not measured
  on a windowed host; headless only proves frame status 0 and population
  geometry rendering.
- **Warmup 12 / net failure at 24**: with traffic present, 24-tick warmup
  produced IVM `net did not return IO handle / vicious circle` after first
  frame in this environment; 12 passed. Could be interaction-net scale/laziness
  with full `WorldSim` + city collision; watch if increasing warmup/budgets or
  adding mission entities. This is a real stability caveat.
- **Mission**: intro stays waiting after 4 ticks; no full free-roam mission
  playthrough/objective completion; mission-spawned entities not rendered/AI
  simulated; auto-complete streaming cheats model loads; mission fades/camera
  fixed controls captured but not applied to live camera/fade (reticle/hud
  gating uses wide_screen only); script player position is overwritten by play
  sync each tick, so script teleports/mission objectives that set script player
  pose may be ignored except restart teleport hook.
- **Population**: synthetic zone densities; traffic spawn policy depends on
  random request over sparse real graph (not guaranteed every frame); 7x7
  population sector gating is wider than actual streamed collision (real
  collision probes still limit ground spawns); ped rendering reuses player
  skinned clump; no per-ped animation/model; traffic wheel geometry not
  attached; mission entities excluded; wanted/cop escalation only from weapon
  fire simple level 1; no full weapon projectile/target resolution for traffic
  (single ray outcome/damage), no traffic-vs-player kinematics collision;
  collision damage heuristic.
- **Audio**: no hardware playback; event/hook subset; no full vehicle siren/
  skid/road/talk/radio playlist stream decoding; mixer commands drained and
  discarded in play (host backend absent); some events only count/queue.
- **Save**: in-memory only (no disk persistence); mission script/thread state
  and population pools not saved; applying save doesn't restart mission or
  transform world sim; slot metadata limited; F5/F9 fixed slot 0; save/load
  does not preserve audio mixer state exactly (only audio script objects block).
- **Frontend**: overlay uses HUD font/GXT rather than reference menu sprites/
  slider/controller screens; map screen pan/zoom not implemented (library
  debt); headless smoke cannot inject interactive menu inputs, so interactive
  New Game transition is verified via `tests_gameplay_integration` driving the
  same helper path; menu preset switching beyond Ocean Beach (`--spawn
  littleha --frontend`) logs a preset mismatch and keeps loaded spawn.
  Controller config UI state is real, but play input uses direct keyboard/mouse
  rather than deriving gameplay controls from `ControllerConfig` bindings.
- **Save/test stack**: combined runtime graph needs ~16 MiB stack for hivm IVM
  compile/net resolution; `run_play.py` sets it via `preexec_fn`. Direct hivm
  invocation of `play.vi` with all new libs may need `ulimit -s 16384` too.
- **Source warnings**: play.vi has unused imports/helpers from prior code; not
  cleaned to avoid churn beyond scope.
