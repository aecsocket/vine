# REVC_GAMEPLAY_AUDIO_SAVE — live gameplay audio + real save/load runtime

Branch/worktree: `exp/revc-gameplay-audio-save`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-gameplay-audio-save`),
based on `exp/revc-parity` @ `1f20b696`.

Cross-links: `slop/REVC_PARITY_AUDIO.md` (pure audio library port),
`slop/REVC_PARITY_SAVE_SKEL_EXTRAS.md` (pure save/PcSave/GenericGameStorage/
MemoryCard port), `slop/REVC_FREEROAM.md` and
`slop/REVC_FREEROAM_PLAYER.md` / `REVC_FREEROAM_VEHICLE.md` (playable-state
owners this adapter reads from), `slop/REVC_PARITY.md` (overall reVC port).

## 1. Outcome

Delivered the pure-Vine runtime integration layer between the playable reVC
state (`PlayerPed`, `Automobile`, streaming, stats, zones, radar, restart,
script objects, DMAudio) and the already-ported `audio/*` and `save/*`
libraries, without touching forbidden gameplay/orchestration files.

New/changed files (only allowed areas):

- **New** `vine-city/experiments/revc-play/audio_runtime.vi` (~1547 lines):
  explicit `AudioRuntime` adapter owning `DMAudio`, emitter bindings, event
  queue, per-frame event application, vehicle/player state ingestion, world
  entities, mixer snapshot/command drain, and hardware channel-completion API.
- **New** `vine-city/revc/audio/vehicle_samples.vi`: complete 110-row reVC
  `aVehicleSettings` table (`AudioLogic.cpp`) + engine sample/door helpers.
- **Changed** `vine-city/revc/audio/audio_logic.vi`: continuous vehicle engine
  audio helper (car/bike subset) wired into `ProcessPhysical`, transmission
  snapshot fields on `VehicleAudioState`, and a real reference bug fix in
  `audio_logic_ped_comments_process` (old active queue now drains into the new
  active queue instead of clearing the wrong queue; timeout copy decremented).
- **Changed** `vine-city/revc/audio/audio.vi`: export `vehicle_samples`.
- **New** `vine-city/revc/save/game_state.vi` (~1247 lines): explicit-Buffer
  serializers/deserializers for the saveable gameplay state blocks.
- **Changed** `vine-city/revc/save/save.vi`: export `game_state`.
- **New** `vine-city/experiments/revc-play/save_runtime.vi` (~913 lines):
  `SaveRuntime` + `SaveGameState`, 8-slot in-memory PC save store, capture/
  apply helpers, PC container build/parse with checksum, extract/import,
  metadata/status helpers, Drop cleanup.
- **New** `vine-city/experiments/revc-slice/tests_audio_runtime.vi`:
  66 live audio runtime checks + ALL marker.
- **New** `vine-city/experiments/revc-slice/tests_save_runtime.vi`:
  71 save runtime checks + ALL marker (requires `ulimit -s 16384`; see §4).

No forbidden files (`play.vi`, `freeroam.vi`, `runtime_bridge.vi`,
`control/script*`, `peds/population/car_ctrl`, `core/frontend`,
`renderer/hud`) were edited. Reference `vine-city/references/reVC` remains
read-only.

## 2. Live audio runtime design

### Selected: experiment adapter owning DMAudio + explicit bindings

`AudioRuntime` is an experiment-layer object (like the existing play/freeroam
adapters) because `DMAudio` and game state are owned records, not globals.

- Lifecycle: `audio_runtime_new`, `audio_runtime_initialise` (creates DMAudio,
  wires weather/explosion/hydrant objects), `audio_runtime_shutdown`.
- Emitter bindings: stable entity handle ↔ gameplay uid for peds, vehicles,
  garages (`add_*`, `remove_*`, `entity_for_*`, `ped_state`/`vehicle_state`).
- Per-frame types: `AudioGameFrame` (player/ped/vehicle presence, camera,
  weather, time, script/frontend/mission flags) and `AudioRuntimeStats`.
- Events: `AudioGameEvent` queue with constructors for ped/vehicle/garage/
  frontend/collision/fire/escalator/water/hydrant/projectile/weather/script/
  police/explosion/audio-script cases; queued events are applied at frame tick
  through the ported `audio_logic`/`audio_manager` entry points.
- State ingestion convenience APIs:
  - `audio_runtime_update_vehicle_from_automobile` pulls position/heading/
    speed/gas/brake/health/radio/engine/horn/door/wheel/transmission data from
    `Automobile` + handling snapshot.
  - `audio_runtime_update_player_from_ped` maps `PlayerPed` state/weapon/
    movement to `PedAudioState`.
  - `audio_runtime_ingest_player_hooks` drains pending player-hook one-shots
    into queued game events.
- Radio stability: the frame snapshot only updates
  `MusicManager.player_vehicle_radio_station` when the incoming frame value
  changes or vehicle presence toggles, so retune/cycle state persists between
  ticks instead of being overwritten every frame.
- Mixer boundary: `AudioMixerState`, per-channel/stream snapshots,
  `audio_runtime_drain_commands`, and explicit
  `audio_runtime_mark_channel_finished` for host/hardware completion. Static
  one-shot channels do not self-release in headless mode; tests simulate
  completion explicitly. Looping engine channels (`loop_count=0`) release over
  ~8 ticks once stopped.

### Vehicle engine helper

`audio_logic_process_vehicle_engine` implements the car/bike subset of reVC
`ProcessVehicleEngine`: setting lookup from the new 110-row table, sample/loop
selection, gas-pedal/gear/speed pitch & volume shaping, 3D loop setup, and
transmission fields carried explicitly on `VehicleAudioState` to avoid
cross-module field coupling/cycles.

### Rejected/deferred audio runtime options

| Option | Why considered | Why rejected/deferred |
|---|---|---|
| Put runtime adapter in `play.vi`/`freeroam.vi` | Fewer call-site arguments | Explicit task constraint forbids editing those orchestration files; experiment adapter also keeps gameplay state ownership clean. |
| Turn DMAudio into a global singleton | Simplifies calls in event constructors | Violates pure-Vine no-globals rule and breaks deterministic multi-runtime tests. |
| Recreate full 10k-line `AudioLogic.cpp` vehicle state machine now | Maximal parity | Large risk/time; chosen subset covers continuous engine + door/horn/radio hooks needed for live driving, remaining one-shots stay event-driven. |
| Use host audio device / raw `&IO` inside runtime | Immediate audible output | Violates pure library boundary and inet target; hardware audio consumes mixer commands/snapshots instead. |
| Auto-release static one-shot channels after N ticks | Simpler tests/headless cleanup | Wrong semantics: one-shots must be released by real playback completion; explicit `mark_channel_finished` preserves hardware contract. |

## 3. Real save/load runtime design

### Selected: pure block codecs + owning runtime + in-memory slot Buffers

`save/game_state.vi` provides explicit-Buffer codecs matching reVC layouts:

| Block | Layout / coverage |
|---|---|
| Simple vars | existing `SimpleVars` 0xE4-byte layout + nested script chunk + clock/weather/settings via `generic_build_simple_and_script_payload`. |
| `PED\0` (block 0) | PlayerPed core fields + weapon state and 13 weapon slots; deterministic magic/size framing. |
| `VEH\0` (block 3) | Automobile core fields incl handling/model/transform/formula vectors/health/damage/flags/doors/wheels/passengers/bomb/extra/audio/rng. |
| `RST\0` (block 9) | Restart points: `'RST\0'` header + payload size, 292 bytes total incl hospital/police points, override point/headings/levels/fades. |
| `RDR\0` (block 10) | Radar: `'RDR\0'` + payload, fixed 75 packed 48-byte blip records (signed sprite/i16 wrap preserves reference negative sprite values). |
| `ZNS\0` (block 11) | Zones: exact 35808-byte block header/layout, 90 nav + 48 info + 2×48 infos + 32 map zones + 96 audio zones. |
| `AUD\0` (block 15) | Existing `audio_script_object` codec, applied into live `DMAudio.objects`. |
| PlayerInfo (block 17) | Exact reference field order/size (128 bytes): money, wb state/time, traffic multiplier, road density, visible money, packages, booleans/bytes, 70-byte name, busted audio fields. |
| Stats (block 18) | Exact reference order incl checkpoint update (`stats_checkpoint_reached_successfully` matching `SaveStats`), 23 ped kill types, distance/score/property arrays, budgets, radio list, mission name. |
| `STR\0` (block 20) | Streaming focus xyz, load/unload radii, cache limits, draw scale, LOD/collision config, update count, active sectors. |

Blocks not yet backed by ported live systems (garages, scripts, cranes, etc.)
remain the framing library's empty blocks (0 length), matching
`GenericGameStorage`'s 22-block structure.

`save_runtime.vi`:

- `SaveRuntime` owns 8 slot Buffers of `SAVE_RUNTIME_SLOT_STRIDE` bytes plus
  `PcSave`/`GenericStorageState`/`MemoryCard` metadata and a scratch Buffer.
- `SaveGameState` owns per-block Buffers with explicit Drop cleanup; capture
  helpers serialize live state; apply helpers deserialize into live state.
- PC file build uses `GenericGameStorage` framing/checksum and PC slot-header
  (`PCSave.cpp` layout, 68 bytes), writes 22 blocks via `generic_write_block`,
  finishes with `generic_save_finish`; saved file length ~201840 bytes inside
  the 202000-byte slot stride.
- Save/load validates checksum/framing, parses all 22 blocks, returns
  `SAVESTATUS_*` codes, tracks save/load counts and last error/bytes/checksum.
- Slot metadata exposes status (`SLOT_OK`/`SLOT_EMPTY`/`SLOT_CORRUPTED`), name,
  formatted time (`date_format_save` -> `"15 MAR 2024 14:07:09"`), filename
  (`TEST\GTAVCsf1.b`), per-slot length, refresh from stored bytes, delete,
  extract/import raw PC bytes, build/parse standalone Buffer, status JSON.

### Alternatives considered

| Option | Why considered | Why rejected/deferred |
|---|---|---|
| Host filesystem reads/writes in runtime library | Persistent saves cheaply | Pure-Vine boundary forbids host IO in `vine-city/revc`; runtime uses explicit Buffers and leaves byte persistence to host/cap layer (extract/import covers it). |
| One opaque serialized blob of whole game state | Simple capture | Not compatible with reVC PC save block framing/checksum/slot tools; per-block codecs let ported blocks match reference bytes and keep future blocks incremental. |
| Reuse original reference save bytes unchanged | Zero serializer code | Live owned structs (PlayerPed/Automobile/PlayerInfo) have no raw PC memory layout; explicit field codecs are required. |
| Capture only simple vars/player info first | Smaller scope | Task asks real save/load for playable state; blocks for ped/vehicle/streaming/stats/zones/radar/restart/audio are all exercised live now. |
| Store raw `PlayerPed`/`Automobile` including fields backed by unrouted data (wheels/doors etc.) | More fields | Port lacks full serialization for every nested gameplay subsystem; selected core fields preserve roundtrip of live gameplay state and remain extensible. |
| Persist slot data to disk directly from runtime | Ready-to-use saved files | No host IO in pure runtime; `extract_slot`/`import_slot`/`build_buffer`/`parse_buffer` make persistence trivial outside the boundary. |

## 4. Verification

All commands run in worktree. `cargo` needed
`export PATH="$HOME/.cargo/bin:$PATH"`.

| Command | Result |
|---|---|
| `cargo build --release --bin hivm` | exit 0 (`Finished release profile`, pre-existing warnings only) |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_audio.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | exit 0, 158 `ok=true` lines, `ALL_REVC_PARITY_AUDIO_TESTS ok=true` |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_save_skel_extras.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | exit 0, 226 `ok=true` lines, `ALL_REVC_PARITY_SAVE_SKEL_EXTRAS_TESTS ok=true` |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_modules.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | exit 0, 73 `ok=true` lines, `ALL_REVC_PARITY_MODULE_TESTS ok=true` |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_audio_runtime.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib audio_runtime=vine-city/experiments/revc-play/audio_runtime.vi --headless` | exit 0, 67 `ok=true` lines (66 checks + ALL), `ALL_REVC_AUDIO_RUNTIME_TESTS ok=true` |
| `ulimit -s 16384; ./target/release/hivm vine-city/experiments/revc-slice/tests_save_runtime.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib save_runtime=vine-city/experiments/revc-play/save_runtime.vi --headless` | exit 0, 72 `ok=true` lines (71 checks + ALL), `ALL_REVC_SAVE_RUNTIME_TESTS ok=true` |
| Pure boundary check (same regex logic as `vine-city/experiments/revc-slice/verify.py::check_boundary` over all 264 `vine-city/revc/**/*.vi`) | `BOUNDARY_OK True`: no `&IO`, no `from_file/path`, no `#hivm::caps`/`Asset`/`#kernel`, no threads/Arc/Mutex/RwLock, no `PLACEHOLDER`; 264 files present |
| `git diff --check` | clean |

### Hivm stack note for `tests_save_runtime.vi`

Running the combined save runtime suite with the default 8 MiB process stack
aborts in `ivy::net::TreeNet::resolve_links::visit` (confirmed via gdb
backtrace: deep recursive tree traversal while resolving the compiled net
containing all reachable save/zone helpers). This is not a logic failure:
each test group passes independently, and the full suite passes with
`ulimit -s 16384` (16 MiB); 64 MiB also passes. The test header documents the
`ulimit -s 16384;` prefix. Future Hivm work should make `resolve_links`
iterative or raise the worker stack for large pure modules; no Hivm core
changes were made in this branch to keep scope to gameplay audio/save.

## 5. Honest remaining debt / next steps

- **No real audio device yet**: runtime emits mixer commands/snapshots and
  consumes explicit hardware completion; the Vine/inet hardware audio backend
  still needs to decode samples/streams and drive channels.
- **Audio coverage gaps**: full vehicle siren/skid/wet/road/boat/plane/train
  state machines, remaining ped one-shot/talk tables, full garage/mission
  breadth remain ported-subset + event-driven. `audio_runtime` provides the
  event/entity hooks to add them incrementally.
- **Save coverage gaps**: blocks for garages, scripts, cranes, pickups, weapon
  inventory beyond player ped, streaming loaded models, etc. still need their
  owning live state and codecs; current runtime writes empty framing for them.
  `AUD\0` script-object block and `PED\0`/`VEH\0`/`RST\0`/`RDR\0`/`ZNS\0`/
  `STR\0`/PlayerInfo/Stats are live.
- **Play/freeroam wiring**: integration calls belong in the untouched
  orchestration files (`play.vi`, `freeroam.vi`, `runtime_bridge.vi`) or a
  follow-up task; this branch exposes pure APIs and verifies them in isolation.
- **Stack/heap residency on inet**: explicit-Drop Buffers already satisfy
  linear ownership; future hardware save storage and memory-mapped asset
  buffers should be routed through the capability layer outside `revc`.
