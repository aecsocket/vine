# REVC_PARITY_AUDIO — faithful reVC audio subsystem port (logic/data only)

Branch/worktree: `exp/revc-parity-audio` @
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-audio`
Base: `exp/revc-parity` @ `2ecfe38c`.
Reference: read-only `vine-city/references/reVC/src/audio` and
`vine-city/references/gtavc/Audio` (retail `sfx.SDT` metadata).
Cross-links: `slop/REVC_PARITY.md` (audio Phase 4 plan/inventory),
`slop/REVC_PORT_INDEX.md`, `slop/REVC_STRUCTURE.md`,
`slop/REVC_MEMORY_ARCH.md` (owned state/capability model),
`slop/REVC_FREEROAM.md` and `slop/REVC_PARITY_COLLISION_MATH_TEXT.md`
(adjacent parity passes).

## 1. Outcome

Ported the game-facing reVC audio subsystem to pure Vine, mirroring reVC
`src/audio/` basenames. **Platform/device audio IO is intentionally omitted**
(no OpenAL/Miles/EAS handles, file/stream decoding, host audio device, raw
`&IO`, threads, or globals). `SampleManager` owns mixer voice/channel state and
streams and emits explicit `MixerCommand` records that a future inet/hardware
audio capability can drain; gameplay logic fills requested/active queues and
updates explicit owned state.

Reference build defines (checked in `core/config.h`): `GTA_PC`,
`EXTERNAL_3D_SOUND`, `AUDIO_REFLECTIONS`, `AUDIO_REVERB`, `FIX_BUGS`,
`PS2_AUDIO_CHANNELS`, `RADIO_SCROLL_TO_PREV_STATION` etc. Key constants follow
the PC baseline: `NUM_CHANNELS_GENERIC=42`, `CHANNEL_POLICE_RADIO=43`,
`NUM_CHANNELS=44`; sample bank aliases on PC (`SFX_BANK_BUILDING_* = 0`,
`MAX_SFX_BANKS=2`, car bank IDs from 4); `GTA_BRIDGE` is not enabled, so bridge
audio is omitted.

## 2. Files added/ported

All under `vine-city/revc/audio/` (umbrella `audio.vi`; `revc/revc.vi` adds
`pub mod audio;`):

| Vine file | reVC source(s) | Coverage / status |
|---|---|---|
| `audio_enums.vi` | `audio_enums.h` | faithful enums/constants: radio stations (incl USERTRACK), music modes, player moods, streamed track IDs key subset (0..103 + mission name subset + `TOTAL_STREAMED_SOUNDS=1224`/`NO_TRACK`), audio types, handles/errors, channel IDs/counts, sound/script/stream statuses, sample bank IDs (PC aliases), ped/vehicle model-index constants used by music/police, crime types, mission slots, shared owned records `SoundSample` (`tSound`), `AudioEntity`, `PedComment`, `AudioRandom`. |
| `audio_samples.vi` | `AudioSamples.h` + `gtavc/Audio/sfx.SDT` | Curated sample ID namespace: all `SFX_BANK_0` IDs 0..523 (`SAMPLEBANK_START..END`) plus key ped/player/default/cop voice IDs, police boat/heli, `PLAYER_COMMENTS_START/END`. 574 real `SampleMeta` entries (offset/size/frequency/loopStart/loopEnd) extracted from retail 20-byte records of `sfx.SDT`; injectable extra metadata. |
| `soundlist.vi` | `soundlist.h` | exact full `eSound` (0..205) and `eScriptSounds` (0..69) constants. |
| `sampman.vi` | `sampman.h`, `sampman_null.cpp`, game-facing parts of `sampman_miles.cpp` | `SampleInfo`/metadata registry, volume/fade/MP3 state, banks, ped-comment circular slots (7, last 3 loaded), mission player-comment loaded flag, 44 `ChannelState` voices and 3 `StreamState` streams, `MixerCommand` log (init/start/stop/volume/pan/frequency/loop/reverb/3D pos/dist/stream ops; bounded 512, drain API). Implements PC sample manager initialise defaults + curated real metadata, bank load/unload, `InitialiseChannel` sample/bank/comment gates, channel setters/getters (`Clamp`/cutscene attenuation), streams preload/start/pause/stop/position/loop/service, effective stream volume incl MP3-boost proxy, `GetStreamedFileLength` with corrected `tTrack` width (PC `uint8` reference truncation documented in code). Null backend device calls replaced by state/commands. |
| `audio_collision.vi` | `AudioCollision.cpp/.h` | `AudioCollision`/`AudioCollisionManager` (10 slots, nearest-first insertion), `ReportCollision` midpoint/building/distance threshold logic, `GetDistanceSquared`, exact one-shot collision ratio table (all surfaces), `gOneShotCol` surface→sample mapping, car/ped & car-panel substitutions, looping terrain/surface ratio/sample/frequency/volume classification (grass/hedge rain, water, gravel/mud/sand, ped silent, scrape). Manager queue-to-sample setup methods added in `audio_manager.vi` (also in AudioCollision.cpp in reVC) to keep Vine module graph acyclic. |
| `pol_radio.vi` | `PolRadio.cpp/.h` | 14 audio-zone name/sample table + explicit zone-rect bounds (replaces `CTheZones` global lookup), `PoliceRadioQueue` 60-entry FIFO add/remove/remaining, `Crime` record + 1200-timer aging, full `SetupCrimeReport` phrase enqueue (crime type downgrades, FIX_BUGS `SFX_CRIME_1-1`, N/S/E/W/Central directions), `PlaySuspectLastSeen` phrase enqueue, complete 95-row `gCarColourTable` colour entry function and complete 93-case vehicle model→police radio category switch, on-foot suspect phrase. |
| `music_manager.vi` | `MusicManager.cpp/.h` | `StreamedSample` array (1224 tracks), station/radio/ambient/frontend/cutscene modes, starting track positions with NewGameRadioTimers, constructor/init/terminate, mode-change pacing/state clearing, script radio override/position, radio-in-car & script radio, uses police/taxi radio model rules, retune/station cycling/static timers/announcements, track service/change/loop/volume latency, ambience track selection + ambience volume calculation (riot/water/height/weather/wind), slow-motion distance/pan & duck/cutscene fade, listen-time stats/favorite station/radio position, Malibu/Strip track positions, cutscene/frontend preload/play/stop, announcements, pending one-shot/crackle request queues for AudioManager dispatch, explicit player vehicle/ped adapter snapshot. Platform clock/RTC/weather/camera/ped values are explicit `MusicContext` inputs; sample stream durations are synthetic configurable defaults (real asset probing is external IO). |
| `audio_script_object.vi` | `AudioScriptObject.cpp/.h` | `AudioScriptObject` record/reset/copy, owned `AudioScriptObjectStore` with slot/id handles, alloc/insert/get/remove/set_entity, `AUD\0` save/load block codec (20-byte layout: int16 AudioId+pad, Vec3 Pos bits, int32 AudioEntity; header 'A','U','D',0 + payload byte size + int32 pool_size + handle/object records; deterministic ascending handles). Global pool replaced by explicit owned store; loaded AudioEntity wiring done by DMAudio. |
| `audio_manager.vi` | `AudioManager.cpp/.h` | `AudioManager` owned state (requested queues 2×42, order lists, counts, active 42 samples, 250 audio entities/order list, script object index list, police/crime/mission/ped comment/collision fields, random table/owned PC LCG `myrand` seed, time scale/step, pause/frame counters, static counters hoisted from logic). Faithful core: Volume, Pan/FrontRear (64-entry PanTable), Doppler (Clamp2 ±1.5), RandomDisplacement, requested queue priority/final-priority insertion/eviction, releasing sounds (FIX_BUGS fractional frames/time-step/emitting volume), active queue processing (existing active matching/loop finish, channel updates/doppler/volume/pan/3D position+distances/reverb, stop unused, free-channel allocation from channel offset, loop duration frames, 2D pan→3D X conversion, time-scale frequency), entity create/destroy/status/pointer, `PlayOneShot` exact 204-entry OneShotPriority ordering + script-object one-shot path, 4-event cap, random table generation, timer reset, destroy all game entities, collision report/service + one-shot/looping sample setup (variation/random freq/loop/emitting/counter), police crackle, game-specific post-init/pre-terminate init/terminate, police zones/radio init/reset. |
| `audio_logic.vi` | `AudioLogic.cpp` (substantial faithful subset) | Service frame orchestration (`GenerateIntegerRandomNumberTable`, timer reset, pause transitions, `ServiceSoundEffects`, MusicManager.Service, drain music one-shot/crackle requests), ProcessSpecial/player mood, ProcessEntity dispatch, ProcessPhysical, ProcessExplosions (all types/frequencies/max distances), ProcessFires (building/ped/default + water extinguish), ProcessWaterCannon, `ProcessScriptObject` + one-shot script cases (seaplane low fuel, Willie/BombBeep, boxes, metal, tire, hit ball, gunshell surface variants, bullet hits, payphone, glass×4, ambulance ouch→ped comments, cell/garage clunks) and looping script cases (bar 1-4, Malibu 1-3 with music track seek, strip 1-3, church, snoring, bank alarm, cell/garage sliding, shooting range, waterfall), ProcessWeather (lightning/rain/palm wind + tree reset), ProcessFrontEnd (full sound→sample/stereo/center/pickup-mission cooldown/radio dial/volume/pan mapping), ProcessProjectiles (teargas/rocket/molotov), ProcessEscalators, ProcessExtraSounds fixed arcade positions, ProcessGarages subset, ProcessFireHydrant, vehicle one-shot subset (heliblade, windshield, door open/close all door types/appearance, engine start, weapon hit, bomb arming/tick, light break, plane ground, jerk, hydraulic 1-3, water fall, car splash, jump/jump2, tyre pop, vehicle weapon shot incl heli/UZI/TEC/Silenced/MP5, splatter, car/ped collision, tank turret), ped one-shot subset (shirt wind flap, minigun 1-3, skating, fall/collapse, step per surface/move state, weapon bullet echo, flamethrower, weapon shot types), ped comment queue Add/Process (priority, 20-slot 2 queues, duplicate suppression last 10, loading via ped/mission slots, timeout carry), phrase selection + generic/player/default/cop talk subsets, SetupPedComments generic/ped, mission audio name table subset + Preload/Loading/SetLocation/PlayLoaded/Duck/Playing/Finished/Clear/slot state machine/ProcessMissionAudio phone ducking/global SFX multiplier, police radio report crime/cooldown/duplicate update/crime report/suspect report/service channel FIFO playback/crackle/mission script police audio/crime aging. |
| `dmaudio.vi` | `DMAudio.cpp/.h` | owned `DMAudio` facade: samples + audio + music + script object store + explicit `AudioLogicScene` + `MusicContext`; initialise/terminate/service dispatch, entity/status/one-shot/destroy-all, volume/MP3/output/speaker/provider state (clamping matching DMAudio.cpp), 3D provider queries (state-only), police resets/crime/collision/suspect, looping/one-shot script object create/destroy/play-one-shot + save-block load (creates looping entities), frontend sound/announcement/track, reset timers/music mode/cutscene music, mission audio API, radio-in-car/channel/positions/listen time/favorite, ped talking/mood/shut-up, mixer command drain. |
| `tests_parity_audio.vi` | new suite (142 checks) | manager init/shutdown/reinit, sample IDs/metadata, sample manager metadata/banks/ped slots/mission comment, mixer channel state/commands/streams/MP3 proxy, volume/pan/doppler/translation/random/priority eviction/3D emitter queue→active channel, music mode/start/retune/cycle/script radio/favorite/announcement/cutscene/frontend, script object save/load/one-shot/looping/cleanup, collision ratios/table/queue ordering/service, explosion/frontend/weather triggers, vehicle/ped event triggers, mission audio load/play/finish/duck/clear, police crime/suspect/zones/colour/vehicle tables/channel playback/reset. |

## 3. Coverage caveats / deferred (honest list)

- **Device IO intentionally omitted**: no decoding of `sfx.RAW`/ADF/MP3/WAV,
  no host audio output, no OpenAL/Miles/EAS, no stream threads. `MixerCommand`
  and channel/stream state replace device calls; actual hardware audio cap will
  consume commands/state and report channel completion via
  `sampman_mark_channel_finished`.
- **Data tables**: `AudioSamples.h` has 9,941 sample IDs; all bank-0 IDs
  (0..523) + key ped/player/default/cop/police IDs + 574 retail metadata records
  are embedded. Remaining ~9,367 comment IDs are numeric ranges not dumped;
  `sampman_register_sample`/`sampman_register_meta` accept decoded metadata from
  a future asset cap. `audio_enums.h` has 1,224 streamed IDs; key first 103
  (radios/ambience/announcements/cutscenes/MissionCompleted) + selected mission
  audio IDs/names are ported. Full MissionAudioNameSfxAssoc (~900 entries),
  streamed filename table, and MissionAudioNameSfxAssoc reverse labels beyond
  the curated subset are deferred. Stream lengths for radio/ambient/cutscene
  are synthetic deterministic defaults (real media duration probing is external
  IO) and overridable via `sampman_set_streamed_length`.
- **AudioLogic.cpp breadth** (reference 10,414 lines): ported core service/
  event/queue/mission/police/frontend/script/collision/ped-comment logic and
  representative vehicle/ped one-shot tables as listed above. Deferred:
  full `ProcessVehicle` continuous engine/horn/siren/skid/road/wet/cesna/boat/
  plane/jumbo/train state machines and `aVehicleSettings` 110-row engine table;
  full `ProcessPedOneShots` weapon cases (chainsaw, reload/hit/step splash,
  weapon-specific projectile tails beyond ported cases), all ~70 ped model talk
  phrase functions (ported player/generic male+female/default/cop subsets),
  full `GetPedCommentSfx` model dispatch and phrase cooldown static timers;
  full `ProcessGarages` crusher/door states beyond normal console subset;
  `ProcessWaterCannon` multi-position details simplified to active positions;
  audio reflections (AUDIO_REFLECTIONS) position/raycast/additional queue
  entries deferred (reverb flag/state and basic reflection boolean retained);
  full `AUDIO_REVERB` EAX/room processing deferred (dynamic acoustic flag is
  explicit state); PS2 DTS/44-channel dual paths omitted (PC 44-slot state
  kept); `GTA_BRIDGE` audio disabled in reference baseline.
- **`USE_TIME_SCALE_FOR_AUDIO`**: channel/stream frequency uses explicit
  `time_scale`; slow-motion ambience/radio target pan uses explicit context
  target pan computed in service from camera transform. Full slow-motion
  vehicle/ped sound filters not ported.
- **Platform/provider/CD**: provider enumeration/name/selection, CD audio
  file/drive checks, digital handle release/reacquire, speaker config are
  explicit state/no-op wrappers matching device-less semantics; no real
  capability probing (future hardware cap).
- **Integration deferred**: `control/script*.vi` script opcodes that call audio
  are not wired in this pass; `DisplayRadioStationName` UI text drawing is
  deferred with frontend/text integration; full save/game integration only
  provides the `AUD` block codec and store/DMAudio load wiring; vehicle/ped
  sound integration uses explicit adapter snapshots (`AudioLogicScene`,
  `MusicContext`, `VehicleAudioState`, `PedAudioState`) instead of pointers.
- **Wine/Vine architecture note**: reVC mutually includes AudioManager/
  AudioLogic/MusicManager/SampleManager as translation units with shared
  globals. Pure Vine requires acyclic module graph and explicit owned state:
  `AudioManager` core lives in `audio_manager.vi`; methods that call AudioLogic
  event handlers and MusicManager service live in `audio_logic.vi`; collision
  sample setup lives in `audio_manager.vi` while pure collision tables/queue
  live in `audio_collision.vi`; police radio pure queue/tables live in
  `pol_radio.vi` with playback service in `audio_logic.vi`. This keeps
  semantics and APIs/allocation explicit without cycles.

## 4. Alternatives considered

| Option | Idea | Attractive | Costs/risks/failure | Verdict |
|---|---|---|---|---|
| A. Pure Vine state + explicit mixer commands (selected) | Port manager/logic/music/radio/collision/script store with owned state; SampleManager emits command log + state snapshots; no device IO. | Matches purity constraints, testable headlessly, future hardware cap consumes commands, faithful formulas/data. | Needs adapter contexts for camera/world/vehicle/ped/time; stream durations/metadata external; less than full 10k AudioLogic coverage. | **Selected**. |
| B. Literal `sampman_null` behavior everywhere | Implement null backend returns (no banks/metadata/channel success, lengths 1) exactly. | Minimal device surface. | `InitialiseChannel`/metadata/logic tests would all fail; cannot model 3D emitters/music streams or queue behavior; not useful for future hardware. | **Rejected as sole**; null semantics used as device-less baseline, replaced by state/commands + real metadata. |
| C. Define abstract audio backend trait/plugin now | Introduce Vine traits for backend/decoder/output and keep OAL/Miles-like adapter behind trait. | Pluggable backend, closer to reVC sample manager shape. | No hardware audio capability/decoder exists yet; trait/vtable complexity in pure Vine; host paths/IO forbidden in `revc`; speculative API. | **Deferred** to actual hardware audio cap design. |
| D. Generate full 9.9k sample enum + full metadata dump | Auto-emit every `AudioSamples.h` id and every SFX.SDT record. | Complete IDs/names. | Giant generated file (~10k+ lines), violates "no giant data dumps"; most IDs are ped comment phrase tables unused by current logic; asset cap will load real metadata. | **Rejected**; curated bank0+key IDs+574 metadata with injection API. |
| E. Port full AudioLogic 10k-line ped phrase/vehicle state machines now | Mechanical port of all talk voice functions, engine curves, Jumbo/boat/plane loops, garages/fires full details. | Highest behavioral completeness. | Huge dependency surface (vehicle physics/ped model/anim/world state not yet mature); would require inventing many adapter fields; distracts from core queue/manager/music/radio/events; high bug risk without oracle. | **Deferred**; bounded faithful subset + explicit scene adapter; next increment add tables when vehicle/ped models stabilize. |
| F. Include platform audio IO/OpenAL/Miles in this pass | Wire actual file decoding/device output. | Audible game immediately. | Explicitly out of scope/forbidden by objective; host IO/paths/threads/caps violate pure Vine; not portable to inet hardware; would hide logic parity behind device bugs. | **Rejected**. |
| G. Emulate reVC C++ globals/pointers via one mutable singleton | Create one global AudioManager/Music/Sample struct with raw pointer emulation. | Fast literal transliteration. | Violates no-shared-mutable-globals/ownership rules; Vine linear types; untestable isolated modules; unsafe aliasing. | **Rejected**; explicit `DMAudio` aggregate owns state. |
| H. Keep existing free-roam aggregate audio hooks only | Add stub functions called by game code without full tables/queue. | Tiny diff. | Fails "no stubs pretending done"/port real logic/data; no meaningful tests; no future device contract. | **Rejected**. |

## 5. Verification

Built with `export PATH="$HOME/.cargo/bin:$PATH"; cargo build --release --bin hivm` (ok).

| Command | Result |
|---|---|
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_audio.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | **142/142 checks ok=true**, `ALL_REVC_PARITY_AUDIO_TESTS ok=true` |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_modules.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | **73/73 checks ok=true**, `ALL_REVC_PARITY_MODULE_TESTS ok=true` |
| `python3 vine-city/experiments/revc-slice/run.py` | **45/45 PASS** (`verification.json ok=True`); `slice.golden_hash=1848565296` unchanged; tests_core/script/vehicle all green |

Note: test script warnings are unused import warnings only; runtime clean (no
linear/net cycle) and existing suites unchanged.

## 6. Files touched in this pass

- New `vine-city/revc/audio/`: `audio.vi`, `audio_enums.vi`, `audio_samples.vi`,
  `soundlist.vi`, `sampman.vi`, `audio_collision.vi`, `pol_radio.vi`,
  `music_manager.vi`, `audio_script_object.vi`, `audio_manager.vi`,
  `audio_logic.vi`, `dmaudio.vi`.
- New test `vine-city/experiments/revc-slice/tests_parity_audio.vi`.
- `vine-city/revc/revc.vi`: `pub mod audio;`.
- New note `slop/REVC_PARITY_AUDIO.md` (copy to main `slop/` at handoff).
