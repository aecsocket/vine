# REVC_PORT_INDEX — reVC source index and Vine port effort estimate

Status: source index/effort estimate; V0 vertical slice implemented on
branch `exp/revc-port` — see `slop/REVC_VERTICAL_SLICE.md` for the V0 goal,
implementation and evidence.
Reference snapshot: read-only `vine-city/references/reVC`, branch `miami`,
commit `a26fff4a` (2026-10-02).
Asset/data corpus referenced read-only: `vine-city/references/gtavc`
(Vice City PC install, `gta3.img`, `data/`, `Audio/`, `data/main.scm`).
Prerequisite renderer library: Vine `#librw` port on `exp/librw-port`
(@ `773b49d8` and the 720p world-render commit), not yet merged into main
`vine-city`.

Scope of this estimate: port the reVC game logic to Vine so the original
Vice City data, scripts, and assets run on the Vine/IVY/IVM/HIVM stack,
reusing the Vine RenderWare port and capability architecture. The estimate
is not a commitment to port optional PS2/Xbox/mobile/Neo-exclusive/debug
paths; see assumptions below.

## 1. Snapshot metrics (excludes `vendor/` and build scripts)

| Metric | Value |
|---|---:|
| `src/` C++ sources | 250 `.cpp`, 262 `.h` (512 files) |
| Implementation lines (`.cpp`) | **236,440** |
| Header lines (`.h`) | **47,026** |
| Total `.cpp` + `.h` lines | **283,466** |
| Approx. functions/method defs | ~4,144 (regex estimate) |
| Header-only data/enums (largest) | `AudioSamples.h` 10,133; `sampman.h` 2,734; `ScriptCommands.h` 1,511; `FrontendTriggers.h` 1,393; `audio_enums.h` 1,350 |
| Class/struct definitions | ~527 class, ~231 struct; 77 explicit inheritance declarations |
| OOP/unsafe features | 344 `virtual`, 3 `union` definitions, 50 `goto`, 13 `template<`, ~297 `new`, ~290 `delete` |
| Global state | 375 `extern` lines, ~384 file-scope `static` declarations |
| std containers | 112 references (`vector` 55, `string` 45, `pair` 23, `queue` 10, `unordered_map` 2) |
| RenderWare API call sites | **~4,206** (`Rw*`/`Rp*`, incl. `renderer/` ~2,063) |
| Script opcodes | 1,462 enum entries; 1,547 `case` arms; 1,313 unique `COMMAND_*` handlers |
| Preprocessor config | 3,284 `#if/#ifdef/#ifndef/#elif` lines; 594 `FIX_BUGS`, 116 `GTA_PS2`, 69 `MORE_LANGUAGES`, 54 `COMPATIBLE_SAVES`, etc. |
| External/platform APIs | SDL2 (130 refs), OpenGL (~35), D3D (~508), OpenAL (~328), MSS/Miles, mpg123 (22), Ogg/Opus, libsndfile, pthreads (65), X11/GLFW/Win32/Android |
| Inline asm | VU/SSE asm in `math/` and `collision/` (plus 801 lines of `.s` VU collision routines); reVC code has ~27 `__asm__` sites |
| Audio assets used by reference | ~1.0 GiB: 1,120 WAV (38 MB), 90 MP3 (160 MB), 9 ADF radio streams (529 MB), SFX.RAW bank (340 MB), SFX.SDT |
| World/asset data | 313 MB `models/gta3.img`, 32 map IDE/IPL pairs, `main.scm` 1.3 MB, 254-line `handling.cfg`, 389-line `timecyc.dat`, etc. |
| Automated tests in reVC | none for game logic; new headless oracle/differential harness must be built |

Line counts include comments/blank lines and generated tables. Excluding
obvious replaceable/platform/generated layers still leaves roughly
**180k–210k lines** of C++ game logic to re-express in Vine.

## 2. Directory index

`cpp`/`h` columns are line counts; "role" lists the main files/responsibilities;
"Vine action" is the expected reuse/replacement/port path.

| Dir | cpp / h lines | Role / key files | Vine action | Complexity |
|---|---:|---|---|---|
| `core/` | 52,504 / 8,546 | Bootstrap/main (`main.cpp`, `Game.cpp`, `re3.cpp`), cameras (`Cam.cpp` 5,468, `Camera.cpp` 4,147), streaming/file IO (`Streaming.cpp` 3,254, `FileLoader.cpp` 1,470, `FileMgr.cpp`, `CdStream_*`), frontend/menus (`Frontend.cpp` 6,747, `FrontEndControls.cpp` 1,887, `Frontend_PS2.cpp` 3,020), input (`Pad.cpp` 3,735, `ControllerConfig.cpp` 2,973), pools/timing (`Pools.cpp`, `Timer.cpp`, `Clock.cpp`), world/zones (`World.cpp` 2,312, `Zones.cpp` 800), stats/radar/wanted/player info | Rewrite around owned `GameState`, entity IDs/pools, capability-minted IO/input/clock, async streaming state machine; port cameras, PlayerInfo, Stats, Wanted, zones; drop PS2/Windows/Android-only paths | Very high |
| `control/` | 35,113 / 4,458 | Script VM + ~1,313 command handlers (`Script*.cpp`, 20,155 lines with headers), `CarCtrl.cpp` 3,370, `Garages.cpp` 2,495, `PathFind.cpp` 1,988, `Replay.cpp` 1,911, `Pickups.cpp` 1,742, `ScriptDebug.cpp` 1,765, `GameLogic`, `TrafficLights`, `Phones`, `RoadBlocks`, `Darkel`, `SceneEdit`, `OnscreenTimer` | Port script VM/opcodes onto explicit state + command dispatch; port AI/traffic/pathfinding/game systems; debug/replay/mission-replay optional | Very high |
| `peds/` | 29,047 / 2,085 | `Ped.cpp` 9,662, `PedAI.cpp` 6,948, `PedFight.cpp` 4,201, `PlayerPed.cpp` 2,267, `Population.cpp` 1,815, `PedType`, `Gangs`, `CopPed`, `CivilianPed`, `EmergencyPed`, `PedAttractor`, `PedIK`, routes/movement | Rewrite entity/state machine + AI/combat/population; skin/rig rendering can call `#librw::scene`; behavior parity is a major tuning/oracle risk | Very high |
| `renderer/` | 28,029 / 3,158 | Game-side RenderWare FX/UI: `WaterLevel.cpp` 3,377, `Particle.cpp` 2,534, `Shadows.cpp` 2,515, `Hud.cpp` 2,089, `Font.cpp` 1,938, `Renderer.cpp` 1,687, `SpecialFX.cpp` 1,493, `Fluff.cpp` 1,364, `Glass.cpp` 1,027, `Coronas.cpp` 959, `MBlur.cpp`, `Timecycle.cpp`, `Weather.cpp`, `Sprite*`, `Credits.cpp`, `Console`, `VarConsole`, `Occlusion`, `Clouds`, `WaterCannon`, `WaterCreatures`, `Rubbish`, `Skidmarks` | Port game-side render passes on top of `#librw::render/immediate/scene`; extend Vine renderer where needed (water, shadows, particles, 2D text/sprites/HUD, alpha sorting); drop D3D8/9/GL custom-pipe platform code | High |
| `audio/` | 23,432 / 17,231 | `AudioLogic.cpp` 10,414 (gameplay sound logic), `AudioManager` 1,444, `MusicManager.cpp` 1,526, `PolRadio.cpp` 750, `AudioCollision.cpp`, `DMAudio.cpp`; replaceable playback backends: `sampman_miles.cpp` 2,603, `sampman_oal.cpp` 2,086, `oal/stream.cpp` 1,837, EAX utils; huge data headers (`AudioSamples.h` 10,133, `audio_enums.h` 1,350, `sampman.h` 2,734) | Port game audio logic/radio/music state; define Vine audio output cap + software mixing; replace Miles/OpenAL/pthread streaming with Vine/inet scheduling; solve WAV PCM/IMA-ADPCM, MP3, ADF/RAW SFX decoding | Very high (codec/backend is a separate design) |
| `vehicles/` | 18,109 / 1,876 | `Automobile.cpp` 5,911, `Bike.cpp` 2,962, `Vehicle.cpp` 2,518, `Boat.cpp` 1,489, `Plane.cpp` 1,069, `Heli.cpp` 1,049, `Train.cpp`, `Cranes`, `HandlingMgr`, `CarGen`, `DamageManager`, `Transmission`, `Door` | Data-oriented vehicle/physics port; keep deterministic fixed timestep; visual model/animation hooks through `#librw::scene`; handling data parser; feature-by-type port | Very high |
| `collision/` | 3,751 / 443 | `Collision.cpp` 2,597, `ColModel`/`ColStore`/`TempColModels`, sphere/box/triangle tests, line-of-sight, collision cache; VU assembly files excluded | Rewrite scalar collision math; parse COL models; port line-of-sight/vertical/capsule queries; match reVC math/order for determinism | High |
| `entities/` | 3,274 / 387 | `Physical.cpp` 2,295, `Entity.cpp` 912, `Dummy.cpp` 67; base entity hierarchy, references, bounds, flags, RW object attach | Replace inheritance/raw `CEntity*` with tagged entity records + stable handles; explicit reference tables; adapt RW object handles | High |
| `objects/` | 2,834 / 361 | `ParticleObject.cpp` 1,345, `Object.cpp` 858, `Stinger`, `CutsceneObject`, `ObjectData`, `Projectile` | Port object classes as tagged entity variants; particle spawn definitions; interact with script/streaming/physics | Medium-high |
| `animation/` | 4,481 / 965 | `AnimManager.cpp` 1,453, `CutsceneMgr.cpp` 686, `FrameUpdate.cpp` 668, `RpAnimBlend.cpp` 517, blend nodes/hierarchies/sequences/associations, bone updates | Port `.ifp` animation loading/EDF blending/time update; feed existing `#librw` skinning/rig/HAnim structures; cutscene manager | High |
| `modelinfo/` | 2,282 / 1,173 | Model registries/types (`VehicleModelInfo.cpp` 1,193, `BaseModelInfo`, `ClumpModelInfo`, `SimpleModelInfo`, `PedModelInfo`, `TimeModelInfo`, `ModelIndices.h` 624) | Replace C++ type hierarchy with tagged model records/handles; integrate with existing IMG/IDE/world pipeline | Medium-high |
| `weapons/` | 5,254 / 441 | `Weapon.cpp` 3,382, `Explosion.cpp`, `ProjectileInfo`, `BulletInfo`, `ShotInfo`, `WeaponEffects`, `WeaponInfo` | Port weapon state machines, projectiles, explosions, damage, effects; hook to peds/vehicles/objects/audio | High |
| `save/` | 4,593 / 459 | `MemoryCard.cpp` 3,084 (PS2/memcard + generic block save/load), `GenericGameStorage.cpp` 1,245, `PCSave.cpp` 173, `Date.cpp` | Decide save compatibility: explicit versioned serializer for all game state/pools/script state (or PC-save-compatible codec); replace filesystem/user-folder APIs with capability | Medium-high |
| `rw/` + `fakerw/` | 4,590+1,013 / 573+1,474 | reVC's RenderWare wrappers (`RwHelper`, `ClumpRead`, `TexRead`, `TxdStore`, `VisibilityPlugins`, `RwMatFX`, `Lights`, `MemoryHeap`) and fake RW headers; `MemoryMgr` global new/delete | Mostly already replaced by Vine `#librw` core/scene/world; port only game-specific helpers (visibility/alpha ordering, texture/model store glue, streaming read hooks); drop heap/allocator and fake layers | Low (replace) / medium hook work |
| `extras/` | 4,798 / 1,626 | Debug menu, console, custom pipelines/shaders (`custompipes*`), `screendroplets`, `postfx`, `ini.h`, custom option helpers | Defer/drop optional debug/Neo/post-processing; `ini.h` replaced by capability-backed config; add selected options only if needed | Optional |
| `skel/` | 10,615 / 894 | Platform skeletons: Win32, GLFW, SDL2, Android; crossplatform helpers, event loop, window/input/audio bootstrap | Replace with Vine capabilities (`Display`, `Keyboard`/mouse/gamepad `Input`, `Clock`, `Asset`, future `Audio`/writable storage); reuse only semantic event mappings, not code | Replace |
| `math/` | 1,124 / 618 | `Matrix.cpp`, `Quaternion.cpp`, `Vector*`, VU/SSE asm fast paths | Reuse/port into Vine math helpers (some math already in `#librw::base`); replace asm with scalar Vine, verify parity | Low-medium |
| `core/Frontend*` (UI portion in `core/`) | ~13,500 / included above | Menus, menu widgets, frontend options/triggers, controller config, radar, credits, frontend flow/state; includes PS2-only `Frontend_PS2.cpp` 3,020 | Rewrite menu state machine + 2D UI rendering over Vine display/immediate + assets; drop platform-specific frontend | High |
| `text/` | 1,545 / 205 | GXT localization, message formatting, pager | Port GXT parsing/string tables/message formatting; handle wide/Unicode text representation | Low-medium |
| `buildings/` | 52 / 53 | `Building`, `Treadable` thin entity wrappers | Port as entity/model tags; trivial once entities/models exist | Low |

Notes:
- `AudioLogic.cpp` and `Ped.cpp` are each ~10k lines in one file; split by
  behavior when rewriting rather than transliterating.
- `Script*.cpp` 20k lines are the opcode interpreter + command library, not
  mission scripts. Mission logic lives in the external `data/main.scm`
  (1.3 MB bytecode) and depends on exact command semantics.
- `Frontend_PS2.cpp` and most `#ifdef GTA_PS2`/Android/Xbox branches are
  excluded under the assumed PC-style baseline unless explicitly requested.
- `extras/` includes ~4.8k lines of Neo/custom pipeline and debug code; not
  needed for the baseline game path.

## 3. Largest implementation hot spots

| File | Lines | Why it is costly |
|---|---:|---|
| `audio/AudioLogic.cpp` | 10,414 | Every vehicle/ped/weapon/world system reports audio events; dense game-state coupling and 3D falloff/radio logic |
| `peds/Ped.cpp` | 9,662 | Core ped state machine/physics/animation/weapons/inventory; hundreds of fields and branchy behavior |
| `peds/PedAI.cpp` | 6,948 | Wandering, combat decisions, events, navigation, attractors, law-enforcement behavior |
| `core/Frontend.cpp` | 6,747 | Full menu state machine, input, save/load, display/audio options, startup flow |
| `vehicles/Automobile.cpp` | 5,911 | Vehicle physics, damage, doors, handling, collisions, processing |
| `core/Cam.cpp` / `core/Camera.cpp` | 9,615 | Camera modes, collision/frustum, cutscene/follow logic; heavy global state |
| `peds/PedFight.cpp` | 4,201 | Melee/combat/weapon use, hit reactions, AI coordination |
| `core/Pad.cpp` + `ControllerConfig.cpp` | 6,708 | Input mapping, controller config, camera/vehicle control state, cheats |
| `renderer/WaterLevel.cpp` + `Particle.cpp` + `Shadows.cpp` | 8,426 | Game-specific render passes requiring new renderer features/tuning |
| `control/Script.cpp` + `Script2..8.cpp` | ~20,155 | 1,462 opcodes; mostly mechanical once game-state APIs exist, but touches every subsystem |
| `control/CarCtrl.cpp` | 3,370 | Traffic AI/path following/mission car behavior, coupled to vehicles/script/path nodes |
| `vehicles/Bike.cpp` | 2,962 | Separate bike physics/ragdoll-ish behavior |
| `core/Streaming.cpp` | 3,254 | Streaming budgets, channel scheduling, model/TXD/anim/collision loads, LOD/request lists |
| `vehicles/Vehicle.cpp` | 2,518 | Shared vehicle entity/state/damage/render/sound hooks |
| `control/Garages.cpp` | 2,495 | Garage state machines, doors, car storage, script interactions |
| `core/World.cpp` | 2,312 | Sector entity lists, spatial queries, collision scans, entity lifecycle |
| `core/PlayerInfo.cpp` / `Radar.cpp` / `Stats.cpp` | ~4,134 | Player state, radar/map/UI drawing, stats/progress persistence |

These 17 files alone are ~100k lines (~42% of the code) and represent much
of the coupling surface.

## 4. Cross-cutting portability audit

### 4.1 Already available or reusable from Vine `#librw` work

- RenderWare core data/stream/TXD/DFF/geometry/plugins/animation/immediate/
  renderer/scene engine: ~33k Vine lines, 15/15 integration suites, oracle
  parity data 5,250 + 27,917 checks, 11/11 scene parity targets.
- Software renderer with device/render states, textures/mips, lighting,
  fog/alpha, MatFX, skinning, RGBA/RGB targets, 2D immediate mode, fonts,
  camera/frustum basics; real texture/model loading from VC TXD/DFF/IMG.
- `#librw::gta` IMG/IDE/IPL/DAT loaders, sector grid/cache/culling, shared
  geometry instances, fast TXD path, real Littleha exterior render.
- `#librw::caps`: `Asset` read capability adapter, `Display`/`Surface`
  presentation, `Keyboard` input capability, frame clock/promise caps.
- `#librw::scene`: DFF/TXD scene loading, cameras/lights, rigs/skinning,
  MatFX/UVAnim, reVC vehicle preprocessing, PPM render helpers.
- Useful starting math/geometry (librw matrices, vectors, quaternions,
  collision/frustum primitives) and renderer state/pipeline helpers.

### 4.2 Missing foundations / required new architecture

1. **Game state + ownership model.** reVC has 527 class definitions, 344
   virtual methods, 285+ global objects, raw pointers (`CEntity*`), linked
   lists, template pools with placement-new, and object save dumps. Vine
   forbids shared mutable aliasing and has no classes; entities, pools,
   references, and script variables need a handle/ID + arena/tagged-record
   design passed explicitly (linear state or explicit shared ownership).
   This is the single biggest rewrite difference from librw.
2. **Entity/component storage and references.** Replace `CPool<T>` raw slot
   memory, `CPtrList`, `CReference` pointer fixups, and virtual dispatch with
   dense handle pools/generations + explicit enum/tag dispatch; preserve
   script handle semantics and save/load IDs.
3. **Game loop and scheduling.** reVC uses host event loop + fixed timestep
   plus blocking/sleeping frame delay; Vine/IVM architecture mandates
   inets/futures and capability-owned clock/present, not a host frame loop.
   Need deterministic game tick pipeline (input -> script/world/physics ->
   audio -> render -> present) as inet state machines with async streaming
   requests (currently `Asset::read` is synchronous bounded-window I/O).
4. **Platform capabilities not yet defined:** writable save/config files,
   directory listing / asset catalogs beyond single `Asset`, audio output
   (device + software mixing), keyboard/mouse/gamepad mapping (current Input
   state is minimal), and window/display resize/pacing options. HIVM/kernel
   must mint these; game code cannot see raw `&IO`.
5. **Audio.** 15k lines of game audio logic plus 8.4k lines of replaceable
   platform backend; 1 GB of original WAV/MP3/ADF/RAW SFX assets; decoders
   (PCM/IMA-ADPCM, MP3, ADF, raw bank) and mixer/3D spatialization have no
   Vine implementation yet. Decide: port decoders/mixer to Vine, define a
   kernel/HIVM audio cap, or predecode assets (would violate direct original
   asset loading unless treated as an experiment).
6. **Rendering game-side features + performance.** Existing Vine renderer
   renders offline test scenes, not 30 fps gameplay. Measured current costs:
   Littleha 640×360 exterior took ~77 s end-to-end (load ~48 s, render ~28 s)
   and 720p is ~4× pixels; Vine tiled Infernus 960×540 took ~4.33 s with 16
   workers for a small scene. A full game needs ~30–60 fps at target
   resolution — roughly **two+ orders of magnitude** faster than current
   single-threaded/tiled prototypes. This requires renderer fast paths
   (tile/parallel backend, batching, culling/LOD, memory layout) and likely
   target hardware acceleration; it is a gating risk outside the reVC line
   count estimate.
7. **Save format.** `MemoryCard.cpp`/`GenericGameStorage.cpp` save raw structs
   and pools with `memcpy`/block checksums (`COMPATIBLE_SAVES` wraps field
   compatibility). Vine's tagged/handle layout cannot raw-dump; explicit
   serializers are needed. Decide PC-save compatibility (more work, oracle
   testable) vs new Vine save format.
8. **Input mapping and menus.** `Pad.cpp`/`ControllerConfig.cpp` 6.7k lines +
   `Frontend.cpp` 6.7k lines; need capability-backed raw events, mapping,
   deadzones/rumble contract, and 2D UI/input focus model.
9. **Async/threaded streaming and audio.** reVC uses pthreads/Windows threads
   in `CdStream_*` and `oal/stream.cpp`; Vine has no host threads in game
   semantics. Convert to inet promises/state machines; avoid blocking.
10. **Inline asm / VU.** `math/Matrix.cpp`, `Quaternion.cpp`, `VuVector.cpp`,
    `collision/Collision.cpp`, `CompressedVector.h`, `VuCollision.cpp` have
    inline SSE/VU asm; replace with scalar/vectorized Vine code and oracle
    tests for exact FP ordering where behavior depends on it.
11. **Compile-time feature matrix.** 3,284 `#if` lines including `FIX_BUGS`,
    `GTA_MOBILE`, `NEW_RENDERER`, `EXTENDED_PIPELINES`, `CUSTOM_FRONTEND_OPTIONS`,
    `MISSION_REPLAY`, `AUDIO_OAL`, `VU_COLLISION`, `COMPATIBLE_SAVES`. Pick a
    canonical behavior set up front; otherwise porting cost expands further.
12. **Oracle/test harness.** reVC has no automated tests. Build a host reVC
    reference runner with deterministic fixed-step scenarios (scripted input,
    state/entity/position hashes, script VM traces, audio buffer checks,
    screenshot comparisons) before large parallel porting.

### 4.3 External dependencies to eliminate or replace

| Dependency in reVC | Used for | Vine plan |
|---|---|---|
| librw GL3/D3D/PS2 backends | Renderer backend | Already replaced by Vine `#librw` software renderer |
| SDL2 / GLFW / Win32 / Android / X11 | Window, input, timer, event loop | Kernel/HIVM capabilities (`Display`, `Input`, `Clock`) |
| OpenAL / Miles / EAX + pthread stream thread | Audio playback/3D/effects | New Vine audio cap + software mixer; adapt game audio logic |
| mpg123 / Ogg / Opus / libsndfile | Audio decoding | Port decoders to Vine or defined decode capability; scope decision |
| pthreads / Windows threads (`CdStream`) | Async asset streaming | Inet promises / streaming state machines |
| Win32 file IO / user folders / INI / editor APIs | Files, saves, config | Capability-backed asset/store APIs |
| D3D shader/custom pipeline code in `extras/` | Neo/postfx optional features | Drop/defer unless required for parity target |

## 5. Architectural alternatives considered

| Option | Idea | Evaluation | Status |
|---|---|---|---|
| A. Data-oriented Vine rewrite with reVC behavior oracle | Re-express reVC logic in Vine using explicit `GameState`, handle/pool tables, tagged entity dispatch, capability IO, `#librw` renderer; validate scenarios against reVC headless oracle | Matches Vine ownership/no-shared-mutable-aliasing and capability rules; predictable behavior; larger upfront design than transliteration but avoids impossible pointer/class emulation; best path to inet/HIVM | **Selected** |
| B. Line-by-line C++ transliteration | Emulate classes with pointer structs/vtables and global mutable singletons | Fast for trivial functions, but violates linear/shared state rules, reproduces raw pointer graphs/global aliasing, and creates unsafe/ugly Vine; likely dead-ends on `Buffer`/caps and compiler limits | **Rejected** |
| C. Keep reVC C++ as host engine; port only renderer/parts | Link/compile reVC on host and send frames/input to Vine | Does not meet goal (GTA VC on inet hardware/Vine/Ivy/IVM); leaves host game logic/process dependency | **Rejected** |
| D. Automatic C++→Vine transpiler | Build source-to-source translator for classes/pointers/containers then patch | Could help mechanical script opcodes/data, but requires building a C++ frontend and still needs runtime emulation of shared pointers/objects; output would be non-idiomatic and slow | **Deferred** (possible helper for enumerations/data, not primary route) |
| E. Staged vertical slice before full port | First deliver one-island sandbox (load map, walk/drive, basic script/HUD/audio) on Vine, then broaden | Gets an executable/benchmarkable target early, surfaces renderer/perf/audio risks, gives user something visible; does not produce full parity by itself | **Selected as delivery strategy within A** |

Open decisions to settle before/at the foundation spike:
- Audio: port decoders + software mixer in Vine vs design a decode/audio
  capability; radio ADF/MP3 scope; target sound device/HIVM path.
- Save compatibility: preserve original PC `.b` save files via explicit
  codecs, or define a new Vine save format (PC compatibility is measurable
  with oracle/golden saves).
- Baseline features: drop mobile-only/Neo/custom pipeline/PS2/Xbox code and
  debug/extras; decide whether cutscene videos (`movies/`), replay, mission
  replay, multilingual fonts/GXT are in scope.
- Target render budget: resolution/fps on host IVM vs HIVM; whether renderer
  speed work happens in parallel with game port.
- Whether `Asset` streaming should become async/ring-buffer backed before
  world streaming port (currently bounded synchronous read windows).

## 6. Effort estimate

### Method and calibration

- Counts are from the snapshot above; effort is **focused engineer effort**
  (one experienced engineer familiar with C++ game code and Vine), including
  implementation, unit/scenario tests, and that subsystem's integration work.
  It is not calendar time for a specific team size.
- Calibration reference: the Vine `#librw` port re-expressed ~15.4k core C++
  lines (plus ~30k backend/API-equivalent behavior) in ~33k Vine lines with
  15 suites, oracle parity, and the GTA world pipeline. That scope took a
  multi-agent wave effort; the 33k Vine lines are roughly 1/10 of the expected
  game-port code volume (effective 180–210k C++ lines; Vine expansion
  typically ~1.5× because of explicit handles/state/tests), with much higher
  coupling and behavior/performance risk.
- Estimate ranges are deliberately wide; ±50% changes are likely after the
  foundation spike and renderer-performance prototype.

### Workstreams

| Workstream | Scope (approx. raw C++) | Effort low | Effort high | Notes |
|---|---:|---:|---:|---|
| Runtime/bootstrap, game loop, capabilities, input, pools/handles, oracle harness | ~20k incl. 10.6k replaceable `skel` + core bootstrap/pools/input | 20 pw | 32 pw | Includes new caps/API design and deterministic harness; excludes kernel/HIVM hardware work |
| World data, full map streaming, collision/model loaders, zones/culling | ~13k | 20 pw | 32 pw | Reuses existing IMG/IDE/IPL/fast TXD and sector cache; adds COL/water/path/timecycle load, full residency budgets |
| Entities, objects, scene graph, RW/scene bridging, animation core | ~12k | 18 pw | 30 pw | Handle pools/tagged entities, references, anim manager/IFP blending/cutscenes |
| Collision/physics core queries and integration | ~5.5k | 18 pw | 28 pw | Math-heavy; replace asm; exact ray/sphere/box/triangle/capsule + cache behavior |
| Vehicles (land/air/water/rail physics, handling, damage, AI glue) | 18.1k | 28 pw | 44 pw | Many vehicle types + tuning; oracle physical trajectories |
| Peds/player/AI/combat/population | 29.0k | 36 pw | 56 pw | Largest gameplay state machine/AI tuning surface |
| Weapons/projectiles/explosions/fire object logic | ~5.8k | 12 pw | 20 pw | Coupled to peds/vehicles/objects/FX/audio |
| Control/game systems excl. script (CarCtrl, pathfind, garages, pickups, traffic, replay, game logic, etc.) | ~15k | 22 pw | 34 pw | Includes mission/game-flow glue and recording/replay |
| Script VM + 1,313 opcode handlers + mission compatibility | ~20.2k | 22 pw | 36 pw | Mechanical but exhaustive; every handler calls game systems; validate with original `main.scm` traces |
| Game-side renderer/FX/UI/frontend/menus/radar/text | ~43k incl. 28k renderer + 13.5k UI + 1.5k text | 44 pw | 72 pw | Water/shadows/particles/HUD/menus/2D sprites/text; needs renderer features beyond current parity tests |
| Audio logic + backend replacement/mixing/decoders | 23.4k | 28 pw | 48 pw | 1 GB original audio; codecs/mixer/cap design uncertain; can be de-risked early |
| Save/load/restart/persistence + explicit serializers | ~4.6k | 12 pw | 20 pw | PC save compatibility option adds oracle/golden-save work |
| Integration/parity testing, full-map runs, mission/gameplay tuning, hardening | cross-cutting | 40 pw | 70 pw | Headless replay/oracle expansion, performance regressions, bug fixing across module seams |
| **Total** | | **320 pw** | **522 pw** | **≈ 74–120 person-months (6.2–10.1 person-years)** |

External/possibly dominating effort not included:
- **Target hardware/renderer performance**: making one Vine frame hit 30–60 fps
  at 480p/720p on IVM/HIVM (current prototype is seconds/frame). This may
  require a parallel/tiled renderer rewrite, batching, memory-layout changes,
  and/or HIVM accelerator work; needs its own benchmark spike before a
  credible calendar estimate.
- Kernel/HIVM capability implementation for audio/save/input/display and
  hardware-dependent media (audio device, video playback).
- Reverse-engineering/validation against original `gta-vc.exe` rather than
  reVC oracle, if binary-exact parity is required.

### Milestone/stage estimate (still within A/E)

| Gate | Deliverable | Effort |
|---|---|---:|
| 0. Foundation spike | Merge/establish `exp/librw-port` base; reVC headless oracle + deterministic tick/state dump; handle/pool/GameState model; capability contracts (Input/Clock/Asset/Display/writable Store/Audio stub); performance measurement harness | 4–7 pm |
| 1. Static city | Load full VC map (`gta_vc.dat` -> IDE/IPL/IMG/TXD/COL/water/paths/timecycle), sector streaming/residency/eviction, free camera, basic world render + culling | 8–14 pm |
| 2. Sandbox gameplay | Player ped spawn/walk/drive one island, basic vehicles/peds, collision/physics, animation/skinning, controls, chase camera, basic HUD/radar, subset script commands, input caps | 16–28 pm |
| 3. Feature parity | All vehicle types/ped AI/population/weapons/combat, full script VM + 1,313 commands/missions, menus/frontend/cutscenes/GXT, full audio/radio, save/load, game FX/timecycle/weather/water/particles/shadows | 34–52 pm |
| 4. Parity + performance hardening | Full-map/free-roam/mission regression, save compatibility, audio/UI polish, deterministic replay checks, renderer fast path + target frame budget, bug fixing | 12–20 pm |
| **Total** | | **74–121 pm** |

A useful rule of thumb: the **first playable one-island vertical slice**
(load map, walk/drive, minimal HUD/audio/script) is on the order of
**20–35 person-months**; the remaining ~60–75% of effort is breadth (all
game systems, content/script compatibility), audio/UI/save, and performance/
parity hardening.

### Agent-parallel outlook

- Subsystems are well suited to parallel agents once the `GameState`/handle/
  capability contracts and headless oracle exist: world/collision loaders,
  animation, audio decoder/mixer, renderer FX/UI, script opcodes, vehicles,
  peds, weapons can proceed in separate worktrees with minimal direct file
  overlap.
- The coupling is through state/share semantics and script/game-system
  behavior: every script command and AI/audio hook touches shared entity /
  world state. Expect a **serial foundation phase**, then broad parallel
  waves, then a long integration/parity tail.
- Compared with the librw port (33k Vine lines, mostly pure library/data
  parity), reVC is ~10× the code volume and much more behavior/timing-heavy.
  Plan multi-month agent program effort, not a single-session port; quote
  calendar dates only after Gate 0's vertical slice + render-budget numbers.

## 7. Recommended next steps (before porting code)

1. Merge/rebase the finished `#librw` foundation (`exp/librw-port`) as the
   base for game work; keep renderer/tiled/perf experiments separate until
   selected.
2. Build the **reVC headless reference oracle**: compile reVC with a null/
   headless skeleton, fixed 30 Hz timestep, scripted input, deterministic RNG
   seeds, state dumps (entities, vehicles, peds, script vars, world streaming),
   and screenshot/audio capture for Gate scenarios.
3. Run a **two-week (or one agent-wave) foundation spike** to lock down:
   entity handle/pool layout, tagged object dispatch, game-state ownership,
   capability contracts, streaming-as-promises design, and baseline config
   feature choices (drop PS2/Xbox/mobile/Neo/extras).
4. Build the **render-budget prototype** early: static full map, 640×480 /
   1280×720 target, measure frame time on IVM/HIVM with the tiled/parallel
   backend; decide renderer architecture/hardware before committing to full
   game port.
5. Start low-coupling ports in parallel: data parsers/COL loaders, animation
   runtime, audio decoder/mixer prototype, renderer 2D/text/immediate
   helpers, math port; then entity/vehicle/ped core once state contracts are
   frozen.
6. Re-run this index/estimate after the foundation spike; update this note
   with actual LOC, chosen scope, measured frame times, and revised effort.

Cross-links: `slop/LIBRW_PARITY_STATUS.md`, `slop/LIBRW_COVERAGE.md`,
`slop/LIBRW_INTEGRATION.md`, `slop/LIBRW_WORLD.md`, `slop/LIBRW_SCENE.md`,
`slop/LIBRW_CAPS.md`, `slop/HANDOFF.md`.

## Appendix A — `.cpp` inventory by directory

_Generated from the reference snapshot; `dir (N cpp, L lines): file lines, ...`._

- **animation/** (11 cpp, 4481 lines): `AnimBlendAssocGroup.cpp` 187, `AnimBlendAssociation.cpp` 232, `AnimBlendClumpData.cpp` 36, `AnimBlendHierarchy.cpp` 129, `AnimBlendNode.cpp` 314, `AnimBlendSequence.cpp` 200, `AnimManager.cpp` 1453, `Bones.cpp` 59, `CutsceneMgr.cpp` 686, `FrameUpdate.cpp` 668, `RpAnimBlend.cpp` 517
- **audio/** (15 cpp, 23432 lines): `oal/aldlist.cpp` 291, `AudioCollision.cpp` 405, `AudioLogic.cpp` 10414, `AudioManager.cpp` 1444, `AudioScriptObject.cpp` 103, `oal/channel.cpp` 264, `DMAudio.cpp` 410, `eax/eax-util.cpp` 706, `MusicManager.cpp` 1526, `oal/oal_utils.cpp` 181, `PolRadio.cpp` 750, `sampman_miles.cpp` 2603, `sampman_null.cpp` 412, `sampman_oal.cpp` 2086, `oal/stream.cpp` 1837
- **buildings/** (2 cpp, 52 lines): `Building.cpp` 44, `Treadable.cpp` 8
- **collision/** (10 cpp, 3751 lines): `ColBox.cpp` 21, `ColLine.cpp` 9, `Collision.cpp` 2597, `ColModel.cpp` 206, `ColPoint.cpp` 16, `ColSphere.cpp` 27, `ColStore.cpp` 255, `ColTriangle.cpp` 32, `TempColModels.cpp` 306, `VuCollision.cpp` 282
- **control/** (31 cpp, 35113 lines): `AutoPilot.cpp` 136, `Bridge.cpp` 163, `CarAI.cpp` 802, `CarCtrl.cpp` 3370, `Curves.cpp` 55, `Darkel.cpp` 439, `GameLogic.cpp` 632, `Garages.cpp` 2495, `NameGrid.cpp` 87, `OnscreenTimer.cpp` 165, `PathFind.cpp` 1988, `Phones.cpp` 404, `Pickups.cpp` 1742, `PowerPoints.cpp` 22, `Record.cpp` 107, `Remote.cpp` 58, `Replay.cpp` 1911, `Restart.cpp` 250, `RoadBlocks.cpp` 298, `SceneEdit.cpp` 1127, `Script.cpp` 3264, `Script2.cpp` 1557, `Script3.cpp` 2421, `Script4.cpp` 2348, `Script5.cpp` 2810, `Script6.cpp` 1814, `Script7.cpp` 1404, `Script8.cpp` 618, `ScriptDebug.cpp` 1765, `SetPieces.cpp` 325, `TrafficLights.cpp` 536
- **core/** (46 cpp, 52504 lines): `Accident.cpp` 128, `AnimViewer.cpp` 437, `Cam.cpp` 5468, `Camera.cpp` 4147, `CdStream_posix.cpp` 679, `CdStream_win.cpp` 536, `Clock.cpp` 136, `ControllerConfig.cpp` 2973, `Debug.cpp` 170, `Directory.cpp` 74, `EventList.cpp` 251, `FileLoader.cpp` 1470, `FileMgr.cpp` 547, `Fire.cpp` 500, `Frontend.cpp` 6747, `Frontend_PS2.cpp` 3020, `FrontEndControls.cpp` 1887, `Game.cpp` 1355, `IniFile.cpp` 29, `Lists.cpp` 26, `main.cpp` 2454, `MenuScreens.cpp` 356, `MenuScreensCustom.cpp` 819, `obrstr.cpp` 119, `Pad.cpp` 3735, `Placeable.cpp` 62, `PlayerInfo.cpp` 880, `Pools.cpp` 647, `Profile.cpp` 71, `Radar.cpp` 1811, `Range2D.cpp` 28, `Range3D.cpp` 30, `re3.cpp` 1354, `References.cpp` 143, `Ropes.cpp` 176, `Stats.cpp` 1443, `Streaming.cpp` 3254, `SurfaceTable.cpp` 156, `timebars.cpp` 121, `Timer.cpp` 331, `TimeStep.cpp` 5, `User.cpp` 135, `Wanted.cpp` 510, `World.cpp` 2312, `ZoneCull.cpp` 172, `Zones.cpp` 800
- **entities/** (3 cpp, 3274 lines): `Dummy.cpp` 67, `Entity.cpp` 912, `Physical.cpp` 2295
- **extras/** (7 cpp, 4798 lines): `custompipes.cpp` 543, `custompipes_d3d9.cpp` 724, `custompipes_gl.cpp` 738, `debugmenu.cpp` 1312, `frontendoption.cpp` 170, `postfx.cpp` 494, `screendroplets.cpp` 817
- **fakerw/** (1 cpp, 1013 lines): `fake.cpp` 1013
- **math/** (5 cpp, 1124 lines): `Matrix.cpp` 629, `Quaternion.cpp` 296, `Rect.cpp` 17, `Vector.cpp` 46, `VuVector.cpp` 136
- **modelinfo/** (10 cpp, 2282 lines): `BaseModelInfo.cpp` 103, `ClumpModelInfo.cpp` 205, `MloModelInfo.cpp` 41, `ModelIndices.cpp` 34, `ModelInfo.cpp` 258, `PedModelInfo.cpp` 168, `SimpleModelInfo.cpp` 194, `TimeModelInfo.cpp` 33, `VehicleModelInfo.cpp` 1193, `WeaponModelInfo.cpp` 53
- **objects/** (7 cpp, 2834 lines): `CutsceneObject.cpp` 182, `DummyObject.cpp` 14, `Object.cpp` 858, `ObjectData.cpp` 161, `ParticleObject.cpp` 1345, `Projectile.cpp` 15, `Stinger.cpp` 259
- **peds/** (16 cpp, 29047 lines): `CivilianPed.cpp` 610, `CopPed.cpp` 874, `EmergencyPed.cpp` 412, `Gangs.cpp` 125, `Ped.cpp` 9662, `PedAI.cpp` 6948, `PedAttractor.cpp` 802, `PedChat.cpp` 153, `PedDebug.cpp` 349, `PedFight.cpp` 4201, `PedIK.cpp` 375, `PedPlacement.cpp` 58, `PedRoutes.cpp` 79, `PedType.cpp` 317, `PlayerPed.cpp` 2267, `Population.cpp` 1815
- **renderer/** (36 cpp, 28029 lines): `Antennas.cpp` 129, `Clouds.cpp` 473, `Console.cpp` 96, `Coronas.cpp` 959, `Credits.cpp` 820, `CutsceneShadow.cpp` 269, `Draw.cpp` 113, `Fluff.cpp` 1364, `Font.cpp` 1938, `Glass.cpp` 1027, `Hud.cpp` 2089, `Instance.cpp` 9, `Lines.cpp` 74, `MBlur.cpp` 801, `Occlusion.cpp` 530, `Particle.cpp` 2534, `ParticleMgr.cpp` 259, `PlayerSkin.cpp` 164, `PointLights.cpp` 330, `RenderBuffer.cpp` 52, `Renderer.cpp` 1687, `Rubbish.cpp` 423, `ShadowCamera.cpp` 549, `Shadows.cpp` 2515, `Skidmarks.cpp` 259, `SpecialFX.cpp` 1493, `Sprite.cpp` 603, `Sprite2d.cpp` 434, `TexList.cpp` 41, `Timecycle.cpp` 526, `VarConsole.cpp` 786, `WaterCannon.cpp` 317, `WaterCreatures.cpp` 275, `WaterLevel.cpp` 3377, `Weather.cpp` 662, `WindModifiers.cpp` 52
- **rw/** (12 cpp, 4590 lines): `ClumpRead.cpp` 223, `Lights.cpp` 389, `MemoryHeap.cpp` 501, `MemoryMgr.cpp` 138, `NodeName.cpp` 77, `RwHelper.cpp` 808, `RwMatFX.cpp` 312, `RwPS2AlphaTest.cpp` 247, `TexRead.cpp` 491, `TexturePools.cpp` 221, `TxdStore.cpp` 185, `VisibilityPlugins.cpp` 998
- **save/** (4 cpp, 4593 lines): `Date.cpp` 91, `GenericGameStorage.cpp` 1245, `MemoryCard.cpp` 3084, `PCSave.cpp` 173
- **skel/** (10 cpp, 10615 lines): `android/AndroidMain.cpp` 432, `crossplatform.cpp` 515, `events.cpp` 831, `glfw/glfw.cpp` 2664, `android/JavaWrapper.cpp` 73, `android/logger/log.cpp` 65, `sdl2/sdl2.cpp` 2042, `android/signalhandler/SignalHandler.cpp` 102, `skeleton.cpp` 428, `win/win.cpp` 3463
- **text/** (3 cpp, 1545 lines): `Messages.cpp` 817, `Pager.cpp` 184, `Text.cpp` 544
- **vehicles/** (14 cpp, 18109 lines): `Automobile.cpp` 5911, `Bike.cpp` 2962, `Boat.cpp` 1489, `CarGen.cpp` 309, `Cranes.cpp` 740, `DamageManager.cpp` 233, `Door.cpp` 170, `Floater.cpp` 324, `HandlingMgr.cpp` 439, `Heli.cpp` 1049, `Plane.cpp` 1069, `Train.cpp` 766, `Transmission.cpp` 130, `Vehicle.cpp` 2518
- **weapons/** (7 cpp, 5254 lines): `BulletInfo.cpp` 344, `Explosion.cpp` 514, `ProjectileInfo.cpp` 437, `ShotInfo.cpp` 149, `Weapon.cpp` 3382, `WeaponEffects.cpp` 133, `WeaponInfo.cpp` 295
