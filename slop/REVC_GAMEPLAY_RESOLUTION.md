# REVC_GAMEPLAY_RESOLUTION — playable Vice City gameplay completion wave

Base: `exp/revc-parity` @ `1f20b696`. Final merged tip: `99538579` (after
integration branch), note commit pending.

## Branch / merge map

| Branch | Tip commit | Merge commit | Note |
|---|---|---|---|
| `exp/revc-gameplay-frontend` | `4d2f924b` | `ca0f72c3` | `slop/REVC_GAMEPLAY_FRONTEND.md` |
| `exp/revc-gameplay-player` | `17fcc5d8` | `9f784530` | `slop/REVC_GAMEPLAY_PLAYER.md` |
| `exp/revc-gameplay-mission` | `00ead35e` | `9b4a7a33` | `slop/REVC_GAMEPLAY_MISSION.md` |
| `exp/revc-gameplay-audio-save` | `fa3a581a` | `e61b1ddc` | `slop/REVC_GAMEPLAY_AUDIO_SAVE.md` |
| `exp/revc-gameplay-population` | `20e068c2` | `0a667543` | `slop/REVC_GAMEPLAY_POPULATION.md` |
| `exp/revc-gameplay-integrate` | `39e5955f` | `99538579` | `slop/REVC_GAMEPLAY_INTEGRATION.md` |

## What is now implemented and integrated

- **Faithful player/weapon runtime in play/freeroam:** `GameplayRuntime` ->
  `player_process_control`, `PlayerControlContext`/`PlayerHooks`/`WeaponRuntime`,
  world/vehicle/object weapon targeting and hit events, PedIK look/gun pose into
  animation rig, faithful action/weapon/vehicle animation selection, timed
  vehicle enter/exit, drive-by store/restore/fire, fall damage, death/respawn,
  crouch toggle. Quick-launch controls preserved.
- **Frontend/menu + full HUD:** real `FrontendManager` menu/options/controller/
  pause/quit flow wired into `play.vi` via `--frontend`/`--menu` (and frontend
  harness), HUD-font/GXT overlay; quick-launch bypass remains default. Full HUD
  messages/help/zone/vehicle/subtitles/big messages/OddJob/timers/counters/
  radio name/replay & widescreen gating/styled wrapped text with real fonts;
  legacy `hud_draw` hashes preserved.
- **Mission/game flow:** `MissionRuntime` + real `main.scm` + real
  `info/map/navig.zon`; mission threads/waits/timers/pass/fail/retry/deatharrest/
  fade/camera/HUD/world/player hooks; harness reaches mission `intro` with 51
  active scripts and `unsupported=0`; integrated into play via
  `gameplay_integration.vi` with live text/help/big-message/audio/radar-blip/
  retry/restart hooks.
- **Active population/world simulation:** `PopulationRuntime` budgets/
  streaming gates/despawn/model selection + CarCtrl/CarAI traffic spawning,
  general `GenerateOneRandomCar` boundary, shared ped pool occupants,
  `world_sim.vi` owned ped/vehicle pools, deterministic snapshots, real
  `default.ide`/`ped.dat`/`pedgrp.dat`/`handling.cfg`/`weapon.dat`/full
  `paths.ipl` (9642 nodes), AI/traffic-light/wanted/cop updates, collisions,
  bounded nearby traffic vehicles and skinned peds rendered in play, weapon
  targeting/damage against them; warmup 12 ticks populates opening frame
  (bounded 6 peds/4 vehicles initially; runtime pools grow).
- **Live audio runtime:** `audio_runtime.vi` owns `DMAudio`, emitter
  bindings/event queue/frame application, vehicle/player state ingestion,
  world entity/radio persistence/mixer snapshots/drain; 110-row vehicle sample
  table; wired into play loop with engine/footstep/weapon/impact/mission/
  frontend events; radio cycling (`[`/`]`), mixer commands/state output (sound
  device IO remains command boundary).
- **Real save/load runtime:** `save/game_state.vi` explicit Buffer codecs for
  simple vars, player info, player ped/weapons, automobile, streaming, stats,
  zones, radar, restart, audio script objects; `save_runtime.vi` capture/apply,
  8-slot in-memory PC save store, PC framing/checksum/header, corruption
  detection; wired to F5/F9 slot 0 and `--save-test` live mutate/save/load/
  apply roundtrip in play.
- **Integration tests:** `tests_gameplay_integration.vi` 24 checks
  (`ALL_REVC_GAMEPLAY_INTEGRATION ok=true`), plus frontend harness (31 checks),
  mission runtime tests/harness, population runtime tests, audio runtime tests
  (66), save runtime tests (71), existing parity suites.

## Intentional golden/hash notes

- Slice V0 golden remains `1848565296`; freeroam golden remains `850149922`.
- Play startup now includes frontend/mission/population/audio/save integration
  and bounded active traffic/ped rendering; quick-launch smoke output changes
  intentionally (`play_warmup peds=6 vehicles=2`,
  `play_first_frame pixels=58061 tris=45929 vis=94 status=0`, etc.) and is
  logged/recorded in `REVC_GAMEPLAY_INTEGRATION.md`.

## Verification

- Targeted merged-tree suites passed after integration merge:
  `tests_gameplay_integration` (needed `ulimit -s 16384`),
  `tests_runtime_integration`, `tests_mission_runtime`,
  `tests_population_runtime`, `tests_audio_runtime`, `tests_save_runtime`,
  `tests_parity_*`, `frontend_harness`, `tests_play_input`.
- Full merged-tree verification at `99538579` (note `983caa09`):
  - `run.py`: **45/45 PASS**, `slice.golden_hash obs=1848565296 exp=1848565296`.
  - `run_freeroam.py`: **79/79 PASS**, `gameplay.golden_hash obs=850149922 exp=850149922`.
  - Headless Ocean Beach quick-launch (`--headless --max-presents 4 --quick-launch ocean-beach`, `ulimit -s 16384`): rc=0, `ALL_REVC_PLAY ok=true`; logs:
    `play_integration frontend=false mission=true zones=210 store=(107,127) meta=127 models=107 paths=23484 path_nodes=9642 audio=true`,
    `play_warmup peds=6 vehicles=2 peds_spawned=6 vehicles_spawned=2`,
    `play_first_frame pixels=58061 tris=45929 vis=94 status=0`,
    `play_population peds=7 vehicles=2 ... hash=437286324`,
    `play_mission loaded=true started=true ticks=4 state=running index=1 name=intro unsupported=0 active=51 ...`,
    `play_audio initialised=true ticks=4 events=4 ... engine_sample=297 engine_freq=20150 engine_vol=75 mixer_cmds=58`,
    `play_save saves=0 loads=0 slot0_status=1 ...`,
    `play_end ticks=4 frames=4 ... script_blips=10`.

## Remaining documented debt / caveats

- `play` combined graph may need `ulimit -s 16384` outside `run_play.py`.
- 24-tick warmup with traffic hit an IVM net-cycle; 12-tick warmup used.
- Mission-spawned entities are not yet rendered/world-simulated; mission intro
  stays waiting after 4 ticks; auto-complete streaming enabled.
- Ped rendering reuses player skinned clump (no per-ped DFF/model cache);
  traffic wheels not separately attached; population uses synthetic zone
  densities and probabilistic traffic spawns.
- Audio output is mixer/event boundary (no host/hardware sound device); save
  slots are in-memory and do not serialize mission threads or population pools.
- Frontend overlay uses HUD fonts rather than full menu sprites; interactive
  New Game transition covered in integration tests.
- Full windowed FPS/performance not measured; full city load dominates smoke
  (~5–6 min).
