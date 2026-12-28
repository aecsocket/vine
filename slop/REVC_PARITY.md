# REVC_PARITY — faithful reVC parity plan & current status

Branch/worktree: `exp/revc-parity` @ `/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity`
Base: `exp/revc-input` @ `3aac8841` (full-city free-roam slice with
reVC-aligned dirs, swappable render backend, native HIVM opt-in backend,
window input/loading screen, playable `revc-play/play.vi`). This branch is
**faithful reVC semantics first**; later performance experiments
(`runtime-arith`, `data-dma`, `blob-world`, `raster-fast`, `raster-parallel`,
`perf-combined`) remain separate and are intentionally excluded. Base
infrastructure (native backend, input window, loading screen/progress,
resolution from Display) is retained; `minifb 0.29.1`, loading progress phases
and Display-derived resolution from `exp/revc-integrated` were cherry-picked
without any performance commits.

Reference snapshot: read-only `vine-city/references/reVC` (250 `.cpp`, 262
`.h`, ~283,466 lines total) and `vine-city/references/gtavc` (assets/data).
Cross-links: `slop/REVC_STRUCTURE.md`, `slop/REVC_PORT_INDEX.md`,
`slop/REVC_PARITY_PEDS.md` (peds slice port status),
`slop/REVC_FREEROAM.md`, `slop/REVC_FREEROAM_*.md`,
`slop/REVC_INPUT_WINDOW.md`, `slop/REVC_LOADING_PROGRESS.md`.
Screenshot evidence: `slop/screenshots/revc_parity_ocean_beach_first.png`
(320x180, scaled 3x preview).

## 0. Final port status (all porting waves merged)

**Branch/worktree:** `exp/revc-parity` @ `/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity` (current tip `ef8d15d0`, merge of the `PedDebug` port).
Sections §1–§10 below are the historical first-pass plan/status retained for
record; this section is the current inventory and verification summary.

### Coverage

- **232 of 250 reference reVC `.cpp` files are ported** into **262 `.vi` files**
  under 19 root areas declared by `vine-city/revc/revc.vi`:
  `math`, `core`, `control`, `vehicles`, `collision`, `peds`, `weapons`,
  `renderer`, `entities`, `modelinfo`, `buildings`, `text`, `objects`,
  `animation`, `audio`, `rw`, `save`, `skel`, `extras`.
- **18 reference `.cpp` files are deliberately deferred platform/device
  backends** (confirmed out of scope for the HIVM target / sound IO ignored
  for now):
  - Audio runtime/device backends (8): `audio/eax/eax-util.cpp`,
    `audio/oal/{aldlist,channel,oal_utils,stream}.cpp`,
    `audio/sampman_{miles,null,oal}.cpp`.
  - Host CD/stream IO backends (2): `core/CdStream_posix.cpp`,
    `core/CdStream_win.cpp`.
  - PS2 frontend (1): `core/Frontend_PS2.cpp`.
  - Host window/OS skeleton backends (7):
    `skel/android/{AndroidMain,JavaWrapper,logger/log,signalhandler/SignalHandler}.cpp`,
    `skel/{glfw/glfw,sdl2/sdl2,win/win}.cpp`.
- Everything else, including game-facing audio logic/state/mixer commands
  (`audio/audio_manager|audio_logic|sampman|dmaudio|music_manager|pol_radio|
  audio_collision|audio_script_object`), full script command table/VM,
  traffic/pathfinding/AI, vehicles, peds, renderer FX, animation, rw glue,
  save logic, portable skel/extras, is ported in reVC-mirroring modules.
- Per-area coverage matrices, alternatives considered, deferred hooks and test
  evidence live in the topic notes: `slop/REVC_PARITY_{ANIMATION,AUDIO,
  COLLISION_MATH_TEXT,CONTROL_SCRIPT_GAME,CONTROL_TRAFFIC,CORE_GAME_FRONTEND,
  CORE_SYSTEMS,FINAL_PED_CDSTREAM,MODELINFO_ENTITIES,PEDS,RENDERER_FX,RW,
  SAVE_SKEL_EXTRAS,VEHICLES,WEAPONS_OBJECTS}.md` (all copied to the main
  workspace `slop/`).

### Verification on the merged branch

All 16 merged parity unit suites pass with `--lib vine-city/revc --lib
vine-city/librw --lib hivm/hivm --lib vine-city/kernel --lib
provider=vine-city/experiments/librw-world/asset_source.vi --lib
backend_select=vine-city/experiments/revc-render-backend/select_vine.vi
--headless`:

| Suite | Result |
|---|---|
| `tests_parity_modules.vi` | PASS (`ALL_REVC_PARITY_MODULE_TESTS ok=true`) |
| `tests_parity_collision_math_text.vi` | PASS (102 checks) |
| `tests_parity_modelinfo_entities.vi` | PASS (193 checks) |
| `tests_parity_weapons_objects.vi` | PASS (209 checks) |
| `tests_parity_renderer_fx.vi` | PASS (278 checks) |
| `tests_parity_animation.vi` | PASS (85 checks) |
| `tests_parity_audio.vi` | PASS (142 checks) |
| `tests_parity_rw.vi` | PASS (159 checks) |
| `tests_parity_save_skel_extras.vi` | PASS (225 checks) |
| `tests_parity_peds.vi` | PASS (348 checks) |
| `tests_parity_vehicles.vi` | PASS (278 checks) |
| `tests_parity_control_traffic.vi` | PASS (166 checks, real `paths.ipl`) |
| `tests_parity_core_systems.vi` | PASS (301 checks) |
| `tests_parity_control_script_game.vi` | PASS (194 checks) |
| `tests_parity_core_game_frontend.vi` | PASS (246 checks) |
| `tests_parity_final_ped_cdstream.vi` | PASS (20 PedDebug checks) |

Per-branch regression evidence retained: `run.py` 45/45 with golden
`slice.state_hash=1848565296` unchanged; `run_freeroam.py` 64/64 with golden
`gameplay.golden_hash=249653925` unchanged; `tests_parity_modules`,
`tests_script`, `tests_vehicle`, `tests_core`, `tests_camera`,
`tests_ped`, `tests_weapon`, `tests_hud`, `tests_assets`,
`tests_play_input` pass; headless Ocean Beach quick-launch smoke exit 0 with
`ALL_REVC_PLAY ok=true` and `play_first_frame status=0`.

Merged-tree headless Ocean Beach quick-launch smoke re-run at `ef8d15d0`
(`python3 vine-city/experiments/revc-play/run_play.py --headless
--max-presents 1 --quick-launch ocean-beach`, native backend, rc=0):
`play_city directives=71 ides=31 ipls=36 ... ide_models=4418 placements=9114
sectors=1755 col_models=4245`, `play_spawn preset=ocean-beach
player=(485.0,-115.0,9.52950859) heading=0.0 car=(485.0,-110.0,9.52950859)
... sectors=6 col_active=122`, `play_first_frame pixels=70454 tris=43144
vis=83 status=0`, `play_end ticks=1 frames=1 ... key_dropped=0
mouse_dropped=0`, `ALL_REVC_PLAY ok=true`.

### Round-3 partial-gap fix wave

Five round-3 fix branches were merged into `exp/revc-parity` @ `ee5b1c5a`:
active script command coverage expanded from 680/1024 to **1016/1024** (only
8 `COMMAND_SPECIAL_*` remain); live `ScriptRuntime` blip sync + radar
legend/menu/waypoint hooks wired into play/freeroam; remaining camera dispatch
modes and geometry hooks implemented; vehicle multibody/contact/filtered
collision/special control expansion; PlayerPed/weapon runtime ProcessControl
expansion. See `slop/REVC_PARITY_FIX_R3_RESOLUTION.md` and
`slop/REVC_PARITY_FIX_R3_*.md`. Freeroam golden hash is now intentionally
`850149922`; slice stays `1848565296`.

Final round-3 merged-tree verification at `ee5b1c5a`: all 16
`tests_parity_*.vi` suites + `tests_hud_assets` + `tests_runtime_integration` +
`tests_play_input` pass; `run.py` 45/45 PASS (`1848565296`);
`run_freeroam.py` 78/78 PASS (`850149922`); headless Ocean Beach quick-launch
rc=0 with 64 radar tiles, 20 weapon icons, `text=true`, `script_blips=0`,
`play_first_frame pixels=58026 tris=43154 vis=84 status=0`,
`ALL_REVC_PLAY ok=true`.

### Audit round-2 fix wave

A follow-up audit (`slop/REVC_PARITY_AUDIT_ROUND2.md`) verified round-1 fixes
(17 Fixed / 12 Partial / 0 Still wrong) and found 10 new confirmed mismatches
`N-1..N-10`. Five round-2 fix branches were merged into `exp/revc-parity` @
`75d771f3`: script coverage/blips/model-streaming/queries/ammo, HUD wanted
stars/radar icons+blip bridge/particle order/SpecialFX/skidmarks, PedFight/
AudioManager static/wanted+wander+PedIK runtime consumers, residual camera
modes + avoidance push-out, and real Ped pool handles/reference vehicle
physics ordering + strict collision ground queries. Finding-by-finding
disposition and remaining documented debt are in
`slop/REVC_PARITY_AUDIT_ROUND2_RESOLUTION.md`. Freeroam golden hash is
intentionally `1392906524` after reference-ordered vehicle physics; V0 slice
golden hash remains `1848565296`.

Final merged-tree verification at `75d771f3` (note commit `788528ae`): all 16
`tests_parity_*.vi` suites plus `tests_hud_assets.vi`,
`tests_runtime_integration.vi`, and `tests_play_input.vi` pass; `run.py`
45/45 PASS (`1848565296`); `run_freeroam.py` 76/76 PASS (`1392906524`);
headless Ocean Beach quick-launch rc=0 with 64 radar tiles, 20 weapon icons,
`play_first_frame pixels=58026 tris=43154 vis=84 status=0`,
`ALL_REVC_PLAY ok=true`.

### Audit fix wave (post-port parity corrections)

A static parity audit (`slop/REVC_PARITY_AUDIT.md`) identified 29 confirmed
mismatches (4 Critical, 13 High, 8 Medium, 4 Low). All seven fix workstreams
and the HUD/radar asset-wiring follow-up were merged into `exp/revc-parity`
@ `54597f98`; finding-by-finding disposition, branch/commit map, intentional
golden-hash update and remaining documented subset caveats are in
`slop/REVC_PARITY_AUDIT_RESOLUTION.md`. Key results: script arity/IP/label and
semantic handlers fixed; HUD/radar made authentic with real radar tiles and
weapon icons wired into play/freeroam; vehicle CarGen/Floater/Automobile/
CarCtrl driver-pool fixes; garage audio, projectile seek, water splash, ped
threat/wander/IK, wanted cop reset, camera input/mode processors, frontend
radio hitboxes, MBlur masks; tests rewritten against reference-derived
expectations. Unit suites on merged tip all pass.

### Gameplay completion wave (#1)

Six gameplay branches merged into `exp/revc-parity` @ `99538579`:
player runtime migration, frontend/full HUD, mission/game-flow runtime,
population/world simulation, audio/save runtime, and final play integration.
The playable slice now runs the faithful PlayerPed/weapon/IK runtime, real
frontend/menu flow (with quick-launch bypass), real `main.scm` mission runtime,
active bounded traffic/ped population with rendering, live audio state/mixer
events, and live save/load. See `slop/REVC_GAMEPLAY_RESOLUTION.md` and
`slop/REVC_GAMEPLAY_*.md`. Slice/freeroam golden hashes remain `1848565296` /
`850149922`.

Final gameplay-wave verification at `99538579`: `run.py` 45/45 PASS
(`1848565296`), `run_freeroam.py` 79/79 PASS (`850149922`), and headless Ocean
Beach quick-launch rc=0 with `ALL_REVC_PLAY ok=true` (mission loaded/started
`intro`, active population `peds=7 vehicles=2`, audio runtime initialised,
save runtime ready, 10 radar blips, `play_first_frame pixels=58061 tris=45929
vis=94 status=0`).

## 1. Scope and outcome of this first pass (historical)

> The following §1–§10 describe the initial structural pass and its
> then-current gaps; use §0 above for the completed port status.



Done on this branch:

1. **Parity inventory/plan** (this file) mapping every existing `vine-city/revc`
   module to reVC `.cpp/.h` basenames, listing missing areas/files, phases,
   dependencies and alternatives.
2. **Structural split/alignment** toward reVC dirs/basenames with API
   compatibility where practical (re-exports/updated imports across all
   experiments/tests):
   - `vehicles/vehicle.vi` (aggregate) -> `transmission.vi`,
     `handling_mgr.vi`, `vehicle.vi`, `automobile.vi` mirroring
     `vehicles/Transmission.cpp`, `HandlingMgr.cpp`, `Vehicle.cpp`,
     `Automobile.cpp`.
   - `collision/collision.vi` -> `col_model.vi`, `col_store.vi` +
     `collision.vi` (re-exports CollisionModel/CollisionDB APIs so existing
     `#revc::collision::{...}` imports stay stable) mirroring
     `collision/ColModel.cpp`, `ColStore.cpp`, `Collision.cpp` (+ FileLoader
     `.col` load subset).
   - `peds/ped.vi` -> `ped.vi` (constants/PedInput/Pad mapping) and
     `player_ped.vi` (PlayerPed/PlayerEvents/update/shooting) mirroring
     `peds/Ped.cpp`, `PlayerPed.cpp`.
   - `weapons/weapon.vi` -> `weapon_info.vi` (enums/WeaponInfo/WeaponDB/
     weapon.dat) and `weapon.vi` (WeaponState/fire/melee/update) mirroring
     `weapons/WeaponInfo.cpp`, `Weapon.cpp`.
   - `renderer/hud.vi` -> `draw.vi` (2D primitives),
     `font.vi` (glyph/text layout + heading/std text), `radar.vi`
     (HudRect/radar layout/draw), `hud.vi` (HUD assets/state/bars/icon/
     crosshair/entry) mirroring `renderer/Draw.cpp`, `Font.cpp`, `Hud.cpp`
     and `core/Radar.cpp`.
   - `core/camera.vi` -> `camera.vi` (FreeCamera/CameraTarget state, mode
     geometry, lifecycle, accessors) and `cam.vi` (orbit-chase/aim/vehicle
     update + collision clamp) mirroring `core/Camera.cpp` / `core/Cam.cpp`.
   - Area umbrellas updated: `vehicles.vi`, `collision.vi` (re-export),
     `peds.vi`, `weapons.vi`, `renderer.vi`, `core.vi`.
3. **First foundational missing reVC modules** (faithful partial subsets,
   pure Vine, unit-tested):
   - `modelinfo/base_model_info.vi` (`modelinfo/BaseModelInfo.h/.cpp`):
     `BaseModelInfo` record, constructor defaults, `ModelInfoType` enum,
     building/simple/clump predicates, name truncation, col model ownership/
     delete semantics, TXD/object/2d-effect slots, refcount add/remove
     (including uint16 wrap at 0), shutdown. Deferred: RW `DeleteRwObject`/
     `CreateInstance`, external `CColModel`/`C2dEffect`/TXD store ownership.
   - `modelinfo/model_info.vi` (`modelinfo/ModelInfo.cpp` registry subset):
     `ModelInfoStore` replacing global `ms_modelInfoPtrs[6500]` with an owned
     sparse map, add Simple/Time/Weapon/Clump/Ped/Vehicle constructors,
     `ModelInfoGet` by id, ascending-id case-insensitive `FindModelInfo` name/
     range lookups (matching `faststricmp`), initialise/shutdown/clear.
     Deferred: type-specific stores and `IsBoat/Bike/Car/Heli/PlaneModel`.
   - `entities/entity.vi` (`entities/Entity.h/.cpp` foundation):
     composition of `CPlaceable`; `eEntityType`/`eEntityStatus` exact enums;
     constructor defaults (including type/status 3-/5-bit field mask,
     visible=true, abandoned, modelIndex=-1); all 40+ flags as explicit Bool
     fields; `GetIsStatic`, type predicates, model index setter (no-create),
     placeable position/heading helpers. Raw `RwObject*`/`CReference*` become
     explicit integer handles (-1 nil); `random_seed` explicit deterministic
     seed. Deferred: Add/Remove to world sectors, RW create/delete, bounds,
     lighting/RW frame/hierarchy, references.
   - `entities/physical.vi` (`entities/Physical.h/.cpp` foundation):
     `Physical` composing `Entity`; constructor defaults (FIX_BUGS
     last_time_collided/surface default, mass/turn fields, 6 collision record
     handles, flags); exact ports of `GetSpeed`, `ApplyMoveSpeed`,
     `ApplyTurnSpeed`, `ApplyMoveForce`, `ApplyTurnForce`,
     `ApplyFrictionMoveForce`, `ApplyFrictionTurnForce`, `ApplyGravity`,
     `ApplyFriction`, `ApplyAirResistance` (both branches + ghost status).
     Deferred: `ApplyCollision`, `ApplyFriction(CColPoint)`,
     spring dampening/collision variants, `ProcessControl/Collision/Shift`,
     world sector lists.
   - `buildings/building.vi` (`buildings/Building.h/.cpp` thin wrapper):
     `Building` composing `Entity`, type BUILDING + uses_collision=true,
     `GetIsATreadable=false`. Deferred: pool new/delete,
     `ReplaceWithNewModel`, `IsBuildingPointerValid`; `Treadable.cpp` not yet
     ported.
4. **Quick-launch Ocean Beach + Infernus** bypassing any menu flow:
   - `revc-play/spawn_presets.vi` single source of truth:
     `ocean-beach` default = player `(485,-115)` heading `0.0` (+Y along the
     Ocean Beach road), Infernus 5 m ahead at `(485,-110)` heading `0.0`,
     ground fallback z `9.53`; `littleha` legacy = old `(-1080,-550)` /
     `(-1080,-540)` spawn.
   - HIVM generic trailing guest args forwarding (`hivm ... -- --spawn
     ocean-beach`, read via `io.args()` in `play.vi`); `run_play.py` exposes
     `--spawn {ocean-beach,littleha}` (default `ocean-beach`) and
     `--quick-launch [PRESET]` (default/`ocean-beach`), plus prints
     `play_spawn preset=... player=(...) heading=... car=(...) ...` and
     `play_ready preset=... spawn=(...)`.
   - All spawn/streaming focus/ground query/player/car/camera/radar positions
     derive from the selected preset (no duplicated hardcoded coordinates).
     Verified at Ocean Beach: ground z `9.52950859` both player/car, capsule
     clear at spawn/car/±5 m, streaming `sectors=6 col_active=122`, opening
     frame `pixels=70454 tris=43144 vis=83 status=0`, visible road/sidewalk/
     hotel/palms + green Infernus directly in front of player + HUD/radar.

Not done / intentionally out of scope in this pass: full reVC port breadth
(see §4), audio, saves, frontend/menus (quick-launch bypasses it), mission
script opcodes beyond the small V0 subset, animation/cutscenes, full vehicle
types, ped AI/population, full renderer FX, and all performance rewrites.

## 2. Structure conventions

- **Directories and filenames mirror reVC `src/`**: area directory lower-case
  (`core/`, `control/`, `vehicles/`, `peds/`, `weapons/`, `collision/`,
  `renderer/`, `math/`, `entities/`, `modelinfo/`, `buildings/`, future
  `animation/`, `objects/`, `text/`, `audio/`, `save/`, `rw/`). Source files
  are lower-cased reVC basenames: `vehicles/transmission.vi` for
  `vehicles/Transmission.cpp`, `peds/player_ped.vi` for `PlayerPed.cpp`,
  `core/cam.vi` for `core/Cam.cpp`.
- Every area has an umbrella `<area>/<area>.vi` declaring its `pub mod`s
  (root `revc.vi` declares areas). Where a file aggregates a small reVC
  cluster, its header documents exact covered sources; meaningful separation
  splits into individual basenames; compatibility re-exports keep existing
  `#revc::area::{...}` imports stable where practical.
- **Pure library rules** (`vine-city/revc/`): no raw `&IO`, no host paths/
  `from_file`, no `#kernel`/`#hivm::caps` dependency, no shared mutable
  globals/threads/spawn, no huge data blobs. Callers pass decoded Buffers or
  capability-loaded values; experiments load through `kernel`/`Asset`.
- **Vine constraints shape the port**: no inheritance/virtuals, no raw
  pointers or global arrays. reVC class inheritance becomes composition
  (`Physical` owns `Entity`, `Entity` owns `Placeable`); raw pointers become
  explicit integer handles/indices (`-1` nil) or store lookups; global state
  becomes explicit owned structs passed by reference (`Timer`, `World`,
  `CollisionWorld`, `ModelInfoStore`, `CityStreamer`, camera state, etc.);
  bitfields are masked explicit fields; fixed pools/arrays are owned
  `Array`/`Map` values with linear ownership/free discipline; callbacks/
  entity references are stable handles rather than pointer graphs; scalar
  math replaces VU/SSE asm (faithful FP order).
- **Performance rewrites out of scope**: no fused ALU/runtime arith hacks,
  no direct asset→buffer DMA, no blob/flat frozen collision/world fast paths,
  no raster fast/parallel/tiled replacements from perf branches on this
  branch. Faithful reVC semantics/scalar math first; native backend/input/
  loading from the base remain infrastructure only. Separate perf branches
  can later optimize hot paths behind the same module APIs.

## 3. Status matrix — existing `vine-city/revc/` modules

Totals: 43 `.vi` files / ~12,147 lines in `revc/` after this pass.
Status legend: **subset-faithful** = exact port of a bounded reVC subset
matching formulas/data; **simplified** = documented approximate/gameplay
model replacing full reVC behavior; **foundation** = first records/APIs with
major methods deferred.

| Vine module(s) | reVC source basename(s) | Status | Covered / deferred |
|---|---|---|---|
| `revc.vi` | `src/` area root | root module | Declares math/core/control/vehicles/collision/peds/weapons/renderer/entities/modelinfo/buildings. |
| `math/vector.vi` | `math/Vector.cpp/.h` | subset-faithful | `Vec3`, add/sub/scale/dot/cross/length/normalize/2d/heading/dist, trig helpers (sin/cos/atan2 Taylor). Deferred: VU/SSE asm, `CVector2D` type separation, full template math. |
| `math/matrix.vi` | `math/Matrix.cpp/.h` | subset-faithful | `Mat4` identity/scale/rotateZ/translate/from-pos-rot-z/heading/transform point&vector/multiply3x3/mul. Deferred: `Quaternion.cpp`, `Rect.cpp`, `VuVector.cpp`, full matrix ops. |
| `math/placeable.vi` | `core/Placeable.cpp/.h` | subset-faithful | `Placeable` matrix, position/forward/right/up/heading/within-area 2d/3d. Deferred: RW matrix attach/update, `SetRotate`, `GetMatrix` RW coupling. |
| `core/timer.vi` | `core/Timer.cpp/.h` | subset-faithful | FIX_BUGS timing accumulators, time scale/pause/frame/logical counters/step getters/setters/reset. Platform wall clock externalized. |
| `core/clock.vi` | `core/Clock.cpp/.h` | subset-faithful | hours/min/sec, update, set, minutes_until, range, store/restore, days_passed owned field. Deferred: HUD/audio hooks/`CStats` global. |
| `core/pad.vi` | `core/Pad.cpp/.h` | subset-faithful | `ControllerState`/`Pad` state, disable flags, modes, new-state advance/end-frame, steering/accelerate/brake/handbrake/horn/target/shoulder/stick getters, drink buffer. Deferred: `ControllerConfig.cpp` 2.9k lines, full button/cheat/menu mapping. |
| `core/pools.vi` | `core/Pools.cpp`, `core/templates.h` (`CPool`) | subset-faithful | pool flags 7-bit id/free, alloc/free/get-id/get-slot/iterate semantics. Deferred: concrete game pools/typed placement-new objects. |
| `core/world.vi` | `core/World.cpp/.h` | subset-faithful | 80x80 50m sectors, 10 list ids, sector index/world coords, add/remove entity refs, radius queries, scan code. Deferred: `CWorld::Process`, sector list linking/collision sorting/pointers, big-building lists. |
| `core/camera.vi` | `core/Camera.cpp/.h` | subset-faithful | `CameraTarget`/`FreeCamera` state, mode geometry constants/helpers, lifecycle/mode-switch, accessors. |
| `core/cam.vi` | `core/Cam.cpp/.h` | subset-faithful | Generalized orbit-chase update: follow-ped/mouse aim/vehicle chase, right-stick deadzone/look, pitch clamp, smooth/damped eye/focal, line-of-sight collision clamp. Deferred: full CCam modes/cutscene/fixed/motion blur/FOV tables. |
| `core/streaming.vi` | `core/Streaming.cpp` | simplified subset | Full-city IDE/IPL placement index -> 50m sector window with hysteresis, shared geometry cache, refcount/LRU model/TXD eviction, collision instance follow, stats. Replaces threads/blocking IO with explicit synchronous update/step; no async CD streaming/request priorities/draw-distance tables. |
| `control/script.vi` | `control/Script.cpp`, `Script2..8.cpp` (subset) | subset-faithful V0 | Script `.scm` loader/header/object/offset parsing, `CRunningScript` state, core commands 0..99 + name/RETURN_TRUE/FALSE/ANDOR/terminate-by-name; V0 free-roam scenario command subset. Deferred: ~1,300 remaining opcodes/missions/threads/timers/mission scripts/most script commands. |
| `vehicles/transmission.vi` | `vehicles/Transmission.cpp/.h` | subset-faithful | `Gear`/`Transmission`, init gear ratios, CalculateGearForSimpleCar, CalculateDriveAcceleration recursive-to-loop, boost flags. |
| `vehicles/handling_mgr.vi` | `vehicles/HandlingMgr.cpp/.h`, `handling.cfg` | subset-faithful | flags/vehicle ids, HandlingData/DB, full retail 106-row handling.cfg parser & ConvertDataToGameUnits (drag-loop cruise, bike/RC branch, boost gear ratios). Deferred: other config sections/ID tables/rest of HandlingMgr beyond car rows. |
| `vehicles/vehicle.vi` | `vehicles/Vehicle.cpp/.h` | foundation + simplified slice | Shared `Vehicle` record/constructor/forward/matrix + documented V0 kinematic slice tunables and step (used by legacy tests). Deferred: full `CVehicle` doors/damage/audio/render/occupants/wheels/pool. |
| `vehicles/automobile.vi` | `vehicles/Automobile.cpp` subset | simplified/faithful subset | Free-roam single rigid-body car physics: ProcessControlInputs smoothing/steering/pedal logic, suspension springs/damping, per-wheel surface/traction/brake/handbrake/lateral/coast forces, gravity/air resistance impulses, footprint wall sweep, ground penetration, derived pose/speed accessors/reset/upright/enter/exit. Deferred: multi-body/real articulated wheels, full CAutomobile damage/doors/engine/transmission geometry, other vehicle classes. |
| `collision/col_model.vi` | `collision/ColModel.cpp/.h` | foundation | `CollisionModel` wrapper (name/name_lower/CColModel from librw geoplg). |
| `collision/col_store.vi` | `collision/ColStore.cpp`, `core/FileLoader.cpp` (COL subset) | subset-faithful | CollisionDB model store + case-insensitive name map; complete geoplg COL parsing with tolerant byte-scan fallback for damaged/version-stamped streams (peds.col). Deferred: streaming refcounts/buildings col slots. |
| `collision/collision.vi` | `collision/Collision.cpp` + ColBox/Sphere/Triangle/Line/Point helpers | subset-faithful | CollisionWorld synthetic boxes + placed COL instances/AABB caches; local-space line tests (box/sphere/triangle), capsule sphere/box/triangle resolve; world ground_z/line/sphere queries matching reVC model-space transform/inverse-normal semantics. Deferred: `CColPoint` full fields/material/sphere tri exact reVC, TempColModels, VuCollision asm, collision cache, line-of-sight variant flags. |
| `peds/ped.vi` | `peds/Ped.cpp/.h` constants + `core/Pad.cpp` mapping | subset-faithful + peds slice | Ped constants/move/action/state ids, `PedInput`, Pad->PedInput edge/analog/crouch/aim/fire/cycle mapping; full CPed record/state/weapon/look/seek/flee/chat/die/physics API + peds subsystem port tracked in `slop/REVC_PARITY_PEDS.md`. Deferred: anim/ragdoll/remaining integration hooks listed there. |
| `peds/player_ped.vi` | `peds/PlayerPed.cpp/.h` subset | simplified/faithful subset | On-foot locomotion walk/run/sprint/crouch/aim, turn/accel/air control/jump/gravity/ground snap/wall line+sphere resolve, shooting/melee/reload/cycle via Weapon, enter/exit vehicle hooks, damage/armor/stamina, PlayerEvents. Deferred: actual ped animations/IFP hook, swimming/climb/fall damage, headshots/ped hitboxes, drive-by, vehicle search UI. |
| `weapons/weapon_info.vi` | `weapons/WeaponInfo.cpp/.h`, `WeaponType.h`, `weapon.dat` | subset-faithful | Exact enum/flag/assoc-group values, WeaponInfo/WeaponDB, weapon.dat parser (26 cols, shot-fire spread, firing-rate override), type/name/flag helpers. |
| `weapons/weapon.vi` | `weapons/Weapon.cpp/.h` subset | subset-faithful | 10-slot inventory give/equip/select/cycle/reload/ammo/cooldown/RNG seed, hitscan/melee/shotgun pellet traces, deterministic spread, audio hooks omitted. Deferred: projectiles (`ProjectileInfo`, `BulletInfo`, `ShotInfo`), `Explosion`, `WeaponEffects`, flamethrower/rocket/area effects/camera, animation/audio hooks. |
| `renderer/draw.vi` | `renderer/Draw.cpp` subset | subset-faithful | Textured quad, sprite, rotated sprite, filled circle, rect via `#librw::immediate`/`RenderBackend`. |
| `renderer/font.vi` | `renderer/Font.cpp` subset | subset-faithful | `find_new_character`, standard proportional widths, glyph atlas UV draw, heading right/std text/right/center with shadow. Deferred: full CFont font bank/unicode/font2/glyph style tables. |
| `renderer/radar.vi` | `core/Radar.cpp`, `renderer/Hud.cpp` radar subset | subset-faithful | `HudRect`, radar square layout, radar backdrop/disc/north/blip/center marker draw with explicit textures/flags. Deferred: real radar map tiles/streaming/blip pool/radar zoom. |
| `renderer/hud.vi` | `renderer/Hud.cpp` subset | subset-faithful | Real hud.txd/fonts.txd asset loading/selection, HUD state/defaults, scale, formatting money/clock, energy bars, weapon fallback icon/label, top-right money/clock/health/armor/wanted/ammo/weapon/fist, crosshair, state save/restore. Deferred: full CHud::Draw, radar map textures, weapon model icons, fonts/EFIGS/other languages, damage flash/fades. |
| `entities/entity.vi` | `entities/Entity.cpp/.h` | foundation | See §1.3; explicit fields/flags/type/status/placeable/model-index/handles. Deferred Add/Remove/RW/bounds/references/lighting. |
| `entities/physical.vi` | `entities/Physical.cpp/.h` | foundation | See §1.3; constructor + scalar force/speed/friction/gravity/air-resistance subset. Deferred collision resolution/process/springs/control. |
| `modelinfo/base_model_info.vi` | `modelinfo/BaseModelInfo.cpp/.h` | foundation | See §1.3. Deferred RW object/collision-model payload/store integration. |
| `modelinfo/model_info.vi` | `modelinfo/ModelInfo.cpp/.h` | foundation | See §1.3 store/registry subset. Deferred type-specific info stores & predicates. |
| `buildings/building.vi` | `buildings/Building.cpp/.h` | foundation | See §1.3 thin entity wrapper. Deferred pool/replace model/validity/`Treadable.cpp`. |

## 4. Missing reVC areas/files (inventory)

Counts per directory from reference snapshot (`cpp`: files/lines; `h`: files/
lines). "Covered" lists nominal existing mapping; all covered ports are
subsets unless noted in §3. Missing `.h` files follow their `.cpp` families;
header-only data tables (e.g. `AudioSamples.h`, `sampman.h`,
`ScriptCommands.h`, `FrontendTriggers.h`, `audio_enums.h`) are included in
the header line totals and listed under their area. Platform-only
`skel/`, `fakerw/`, `extras/` and non-baseline `GTA_PS2`/mobile/Neo paths
are tracked for completeness but low priority/droppable.

| Area | ref cpp/h lines | Covered existing Vine | Missing `.cpp` files | Phase/priority |
|---|---|---|---|---|
| `entities` | 3 / 3,274L; 3 / 387L | `Entity.cpp` (foundation), `Physical.cpp` (foundation) | `Dummy.cpp` | Phase 1 high: finish entity lifecycle/RW handles/bounds/references/Add/Remove and `Dummy.cpp`; unblocks objects, vehicles, peds, streaming. |
| `modelinfo` | 10 / 2,282L; 10 / 1,173L | `BaseModelInfo.cpp` (foundation), `ModelInfo.cpp` (registry subset) | `SimpleModelInfo.cpp`, `TimeModelInfo.cpp`, `ClumpModelInfo.cpp`, `VehicleModelInfo.cpp`, `PedModelInfo.cpp`, `WeaponModelInfo.cpp`, `MloModelInfo.cpp`, `ModelIndices.cpp` (+ `2dEffect` data/header) | Phase 1 high: type-specific records/LOD/vehicle/ped/weapon metadata + model index constants; needed by world build/render, vehicles, peds, weapons. |
| `buildings` | 2 / 52L; 3 / 53L | `Building.cpp` (thin wrapper) | `Treadable.cpp` | Phase 1 low: `Treadable` tag + pool/validity once entity pools exist. |
| `collision` | 10 / 3,751L; 11 / 443L | `Collision.cpp`, `ColModel.cpp`, `ColStore.cpp` (subsets) | `ColBox.cpp`, `ColSphere.cpp`, `ColLine.cpp`, `ColPoint.cpp`, `ColTriangle.cpp`, `TempColModels.cpp`, `VuCollision.cpp` | Phase 1-2 high: exact ColPoint/primitive structs/helpers, temp models for vehicle parts, cache/line-of-sight flags, scalar port of VU collision; unblocks full vehicle/ped/weapon contact. |
| `math` | 5 / 1,124L; 7 / 618L | `Vector.cpp`, `Matrix.cpp` (subsets), `Placeable.cpp` under `math/` | `Quaternion.cpp`, `Rect.cpp`, `VuVector.cpp` | Phase 1 medium: quaternion/rect + scalar matrix parity (camera/animation/world transforms). |
| `core` | 46 / 52,504L; 47 / 8,546L | `Timer.cpp`, `Clock.cpp`, `Pad.cpp` (subset), `Pools.cpp` (CPool), `World.cpp` (subset), `Cam.cpp` (subset), `Camera.cpp` (state subset), `Streaming.cpp` (simplified), `Radar.cpp` (radar subset under `renderer/radar.vi`), `Placeable.cpp` under `math/`, `FileLoader.cpp` (COL subset) | `Frontend.cpp`, `FrontEndControls.cpp`, `Frontend_PS2.cpp`, `MenuScreens.cpp`, `MenuScreensCustom.cpp`, `ControllerConfig.cpp`, `main.cpp`, `Game.cpp`, `re3.cpp`, `Stats.cpp`, `PlayerInfo.cpp`, `Zones.cpp`, `ZoneCull.cpp`, `Wanted.cpp`, `Fire.cpp`, `Ropes.cpp`, `EventList.cpp`, `References.cpp`, `SurfaceTable.cpp`, `FileMgr.cpp`, `Directory.cpp`, `CdStream_posix.cpp`, `CdStream_win.cpp`, `Debug.cpp`, `Accident.cpp`, `AnimViewer.cpp`, `IniFile.cpp`, `Lists.cpp`, `Profile.cpp`, `Range2D.cpp`, `Range3D.cpp`, `TimeStep.cpp`, `User.cpp`, `obrstr.cpp`, `timebars.cpp` | Phase 1 high: `Game.cpp`/`main.cpp`/`re3.cpp` boot state, `PlayerInfo/Stats/Wanted/Zones/SurfaceTable/References/FileMgr/Directory` data & queries; Phase 3-4: frontend/menus/controller config (bypass via quick-launch until then); drop PS2/Windows-specific CD/debug paths. |
| `control` | 31 / 35,113L; 24 / 4,458L | `Script.cpp` + `Script2..8.cpp` V0 subset only | `CarCtrl.cpp`, `CarAI.cpp`, `PathFind.cpp`, `Garages.cpp`, `Replay.cpp`, `ScriptDebug.cpp`, `Pickups.cpp`, `GameLogic.cpp`, `SceneEdit.cpp`, `TrafficLights.cpp`, `Darkel.cpp`, `Phones.cpp`, `SetPieces.cpp`, `RoadBlocks.cpp`, `Restart.cpp`, `OnscreenTimer.cpp`, `Bridge.cpp`, `AutoPilot.cpp`, `Record.cpp`, `NameGrid.cpp`, `Remote.cpp`, `Curves.cpp`, `PowerPoints.cpp` | Phase 2: `CarCtrl/CarAI/PathFind/TrafficLights` for traffic; Phase 3: full script commands (remaining Script* up to 1313 handlers), `GameLogic/Restart/Pickups/Garages/Phones/RoadBlocks/OnscreenTimer/Replay`; deferred mission replay/debug. |
| `vehicles` | 14 / 18,109L; 14 / 1,876L | `Transmission.cpp`, `HandlingMgr.cpp`, `Vehicle.cpp` (base+slice), `Automobile.cpp` (subset) | `Bike.cpp`, `Boat.cpp`, `Plane.cpp`, `Heli.cpp`, `Train.cpp`, `Cranes.cpp`, `Floater.cpp`, `CarGen.cpp`, `DamageManager.cpp`, `Door.cpp` | Phase 2 high: complete Automobile damage/doors/geometry/audio hooks + Bike/Boat/Plane/Heli/Train/Cranes/Floater; CarGen/DamageManager/Door. |
| `peds` | 16 / 29,047L; 13 / 2,085L | `Ped.cpp` (constants/input only), `PlayerPed.cpp` (subset) | `PedAI.cpp`, `PedFight.cpp`, `Population.cpp`, `CopPed.cpp`, `PedAttractor.cpp`, `CivilianPed.cpp`, `EmergencyPed.cpp`, `PedIK.cpp`, `PedDebug.cpp`, `PedType.cpp`, `PedChat.cpp`, `Gangs.cpp`, `PedRoutes.cpp`, `PedPlacement.cpp` | Phase 2 high: CPed full state/anim/physics + PedAI/Fight/IK/attractors/population/gangs/cop/civilian/emergency; PedDebug optional. |
| `weapons` | 7 / 5,254L; 8 / 441L | `Weapon.cpp`, `WeaponInfo.cpp` (subsets) | `BulletInfo.cpp`, `ProjectileInfo.cpp`, `ShotInfo.cpp`, `Explosion.cpp`, `WeaponEffects.cpp` | Phase 2 medium-high: projectiles/bullets/shot/explosion/effects, flamethrower/rocket/area/camera weapons + audio/animation hooks. |
| `animation` | 11 / 4,481L; 12 / 965L | none (base `librw` IFP/rig pose helper only in experiments) | `AnimManager.cpp`, `CutsceneMgr.cpp`, `FrameUpdate.cpp`, `RpAnimBlend.cpp`, `AnimBlendNode.cpp`, `AnimBlendAssociation.cpp`, `AnimBlendSequence.cpp`, `AnimBlendAssocGroup.cpp`, `AnimBlendHierarchy.cpp`, `Bones.cpp`, `AnimBlendClumpData.cpp` | Phase 2 high: animation manager/blend tree/time update/cutscene manager; connect `PlayerPed`/peds/vehicles to real anims; IFP loading exists in `librw`. |
| `objects` | 7 / 2,834L; 7 / 361L | none | `ParticleObject.cpp`, `Object.cpp`, `Stinger.cpp`, `CutsceneObject.cpp`, `ObjectData.cpp`, `Projectile.cpp`, `DummyObject.cpp` | Phase 2 medium-high: CObject/particles/stinger/cutscene/projectile; needed by script/weapons/pickups/renderer. |
| `renderer` | 36 / 28,029L; 38 / 3,158L | `Draw.cpp` (primitives), `Font.cpp` (subset), `Hud.cpp` (subset), `Radar.cpp` under `renderer/radar.vi` | `WaterLevel.cpp`, `Particle.cpp`, `ParticleMgr.cpp`, `Shadows.cpp`, `ShadowCamera.cpp`, `RenderBuffer.cpp`, `Renderer.cpp`, `SpecialFX.cpp`, `Fluff.cpp`, `Glass.cpp`, `Coronas.cpp`, `Credits.cpp`, `MBlur.cpp`, `VarConsole.cpp`, `Weather.cpp`, `Timecycle.cpp`, `Sprite.cpp`, `Sprite2d.cpp`, `Occlusion.cpp`, `Clouds.cpp`, `Rubbish.cpp`, `PointLights.cpp`, `WaterCannon.cpp`, `WaterCreatures.cpp`, `CutsceneShadow.cpp`, `Skidmarks.cpp`, `PlayerSkin.cpp`, `Antennas.cpp`, `Console.cpp`, `Lines.cpp`, `WindModifiers.cpp`, `TexList.cpp`, `Instance.cpp` | Phase 2-4: first world/timecycle/weather/water/shadows/sprites/coronas/specialFX/particles/glass; then HUD full/credits/console optional; requires renderer feature work and perf separate. |
| `text` | 3 / 1,545L; 3 / 205L | none | `Text.cpp`, `Messages.cpp`, `Pager.cpp` | Phase 1 low-medium: GXT parsing/string tables/message formatting/pager; needed by frontend/script/missions. |
| `audio` | 15 / 23,432L; 16 / 17,231L | none | `AudioLogic.cpp`, `AudioManager.cpp`, `MusicManager.cpp`, `PolRadio.cpp`, `AudioCollision.cpp`, `AudioScriptObject.cpp`, `DMAudio.cpp`, `oal/stream.cpp`, `oal/channel.cpp`, `oal/aldlist.cpp`, `oal/oal_utils.cpp`, `eax/eax-util.cpp`, `sampman_miles.cpp`, `sampman_oal.cpp`, `sampman_null.cpp` | Phase 4 high effort: decide decoder/mixer/device capability; game audio logic/music/radio independent of replaceable Miles/OpenAL backends; headers/data tables large. |
| `save` | 4 / 4,593L; 5 / 459L | none | `MemoryCard.cpp`, `GenericGameStorage.cpp`, `PCSave.cpp`, `Date.cpp` | Phase 4 medium-high: explicit versioned serializer or PC-save compatible codec; requires entity/state handle mapping. |
| `rw` | 12 / 4,590L; 8 / 573L | replaced partly by `#librw`; none in `revc/` | `VisibilityPlugins.cpp`, `RwHelper.cpp`, `TexRead.cpp`, `Lights.cpp`, `RwMatFX.cpp`, `ClumpRead.cpp`, `TxdStore.cpp`, `TexturePools.cpp`, `MemoryHeap.cpp`, `MemoryMgr.cpp`, `RwPS2AlphaTest.cpp`, `NodeName.cpp` | Low/medium: replace with `#librw` equivalents; port only game-specific visibility/texture/model store glue when wiring entities/streaming. Drop heap/allocator/fake wrappers. |
| `extras` | 7 / 4,798L; 10 / 1,626L | none | `debugmenu.cpp`, `custompipes.cpp`, `custompipes_gl.cpp`, `custompipes_d3d9.cpp`, `postfx.cpp`, `screendroplets.cpp`, `frontendoption.cpp` | Optional/deferred (debug/Neo/custom pipeline, not baseline PC semantics). |
| `fakerw` | 1 / 1,013L; 11 / 1,474L | none | `fake.cpp` | Drop/replace (fake RW headers/allocation; superseded by `#librw`). |
| `skel` | 10 / 10,615L; 12 / 894L | replaced by HIVM/kernel input/display/caps | `win/win.cpp`, `glfw/glfw.cpp`, `sdl2/sdl2.cpp`, `crossplatform.cpp`, `events.cpp`, `skeleton.cpp`, Android files | Replace/drop; semantic event mapping only. |

Nominal existing mapping touches 40 of 250 `.cpp` basenames (most as bounded
subsets); 210 `.cpp` files remain wholly unported or platform-only. Even
where files exist, porting depth is intentionally small (e.g. `Script*.cpp`
~20k lines vs ~1.1k-line V0 subset; `Ped.cpp` 9.6k vs subset; `Automobile.cpp`
5.9k vs free-roam physics subset).

## 5. Porting phases, priorities, dependencies

- **Phase 0 (this pass, done):** reVC-aligned structure, foundational
  `entities/entity`, `entities/physical`, `modelinfo/base_model_info`,
  `modelinfo/model_info`, `buildings/building`; quick-launch Ocean Beach +
  Infernus; verification baseline preserved.
- **Phase 1 — Core data/foundation parity (near-term, high priority):**
  1. `modelinfo` remaining types (`SimpleModelInfo`, `TimeModelInfo`,
     `ClumpModelInfo`, `VehicleModelInfo`, `PedModelInfo`,
     `WeaponModelInfo`, `ModelIndices`, 2d effects) + model lookup/predicates
     — depends on BaseModelInfo/ModelInfo; unblocks world/models/vehicles.
  2. `entities` full Entity/Physical/Dummy lifecycle, bounds, references,
     RW object handle bridge to `#librw::scene`; world sector Add/Remove;
     `core/References.cpp`/surface table/zones/player info/stats/wanted;
     `text/Text.cpp` GXT; `math/Quaternion.cpp`, `Rect.cpp`; `buildings/Treadable`.
  3. Wire `modelinfo`/`entities` into existing streaming/world/peds/vehicles
     without changing deterministic hashes until intentionally replacing
     aggregate structs with handle-based entity records (keep compatibility
     tests/golden hashes updated deliberately with oracle scenarios).
- **Phase 2 — Gameplay subsystem breadth:**
  1. Full vehicle classes & Automobile completion (damage/doors/wheels/
     collision records) + `Bike/Boat/Plane/Heli/Train/Cranes/Floater/CarGen/
     DamageManager/Door`; use collision `ColPoint`/primitives/temp models.
  2. Ped full CPed + PedAI/Fight/IK/attractors/Population/Civilian/Cop/
     Emergency/Gangs/Routes/Chat/Placement; animation manager/blend/cutscene
     runtime hooked to peds/vehicles; objects (Object/Particle/Stinger/
     Cutscene/Projectile/DummyObject) and weapon projectiles/explosions/
     effects.
  3. Renderer game passes: timecycle/weather/water/shadows/sprites/coronas/
     particles/specialFX/glass/clouds/skidmarks/player skin; keep performance
     rewrites on separate branches.
- **Phase 3 — Control/game-flow/script parity:**
  full `Script*.cpp` command handlers/missions/threads; `CarCtrl/CarAI/
  PathFind/TrafficLights/Garages/Pickups/GameLogic/Restart/Phones/
  RoadBlocks/OnscreenTimer/Replay`; core `Game/main/re3` boot + `Frontend`/
  menus/controller config (then quick-launch can coexist with full frontend
  bypass); `Wanted/Stats/Zones` integration.
- **Phase 4 — Audio/save/remaining FX/frontend polish:**
  `audio/` game logic + decoders/mixer/device capability; `save/` explicit
  serializers (PC-compatible optional); remaining renderer/UI/text/pager/
  credits; multi-language/fonts decision.
- **Phase 5 — Parity hardening & oracle:**
  headless reVC reference/oracle harness (fixed-step states, script VM
  traces, vehicle/ped trajectories, audio buffers, screenshots), full-map
  driving/mission regression, save compatibility, fidelity fixes; keep
  performance experiments separate and merge only behind stable module APIs.

Dependencies are explicit state/handle/ownership foundations first
(Phase 1), then gameplay systems (Phase 2) whose APIs script/frontend consume
(Phase 3); renderer features and audio/save can run in parallel once entity/
model/streaming contracts freeze. Every phase should leave `revc-slice/run.py`,
`run_freeroam.py` and/or new parity unit suites green.

## 6. Alternatives considered (all solutions)

| Option | Idea / how it works | Attractive | Costs / risks / failure modes | Verdict |
|---|---|---|---|---|
| A. Incremental faithful port with reVC layout (selected) | Keep mirrors of reVC dirs/basenames; port bounded subsets into pure Vine with explicit state/handles, tests as each file grows; keep existing working slice building. | Preserves executable baseline, makes parity reviewable file-by-file, avoids breaking linear/ownership semantics, lets quick-launch coexist with progressive port, keeps perf experiments separate. | Long incremental effort (full reVC is ~10× librw); temporary aggregate structs/duplicate representations during migration; risk of drift unless status matrix/notes updated every pass. | **Selected** (this pass executes structure + first foundation modules). |
| B. Full clean-sheet data-oriented Vine rewrite first | Design complete ECS/handle graph/script VM/renderer interfaces, then implement all reVC behavior from scratch. | Potentially cleaner final architecture, performance-friendly, no transitional aggregates. | Huge upfront risk, delays playable/verified result, hard to validate parity until most systems exist, easy to miss reVC semantics; loses the working free-roam slice unless reimplemented. | **Deferred / not for this pass** (may emerge gradually via handles/pools as Phase 1-2 proceeds). |
| C. Structural-only split now | Only rename/split files into reVC paths and stop; no new modules or quick-launch. | Low risk, fast, no behavior change. | Fails user's "get rest of reVC ported" + quick-launch deliverables; no new semantics/parity progress; still needs inventory. | **Partially included, rejected as sole pass** — split done together with foundations + quick-launch. |
| D. Line-by-line C++ transliteration (classes/vtables/pointers/globals) | Emulate C++ classes with struct vtables/raw pointer arrays/global singletons. | Looks superficially fast/close to source. | Violates Vine linear/no-shared-mutable-globals/no-raw-IO rules, invites unsound aliasing, compiler limits, unidiomatic; fails boundary/ownership requirements. | **Rejected**. |
| E. Keep reVC C++ game running on host, port only renderer or shim | Compile reVC on host and exchange frames/input with Vine. | Fast visual parity demo. | Does not deliver GTA VC on Vine/inet hardware; host game/process dependency; violates porting goal. | **Rejected**. |
| F. Automatic C++→Vine transpiler | Source-to-source translator for classes/pointers/containers then patch output. | Could help mechanical command tables/data. | Needs full C++ frontend + runtime pointer/object emulation; output non-idiomatic/slow; still requires manual architectural port + tests; high tooling cost. | **Deferred as possible helper only** for generated data/enums, not primary route. |
| G. Frontend/menu-first parity (port Frontend.cpp first) | Recreate main menu/load flow before gameplay/quick-launch. | Matches original boot UX eventually. | Huge UI/frontend/input/assets dependency before users can play; blocks quick testing/validation; not needed to unblock gameplay parity. | **Deferred**; quick-launch bypass implemented now; full frontend Phase 3-4. |
| H. Pull perf branch code/optimizations into this branch | Reuse runtime arith/data-DMA/blob-world/raster fast/parallel implementations to speed iteration. | Faster current rendering/loading, builds on integrated work. | Mixes semantics changes/optimizations with faithful port, invalidates parity/hash comparison, violates user's separation of perf experiments. | **Rejected for this branch**; perf branches remain separate. |
| I. Keep aggregated Vine files and just add reVC-style comments/aliases | Avoid splitting/paths churn. | Minimal edits/import churn. | Does not achieve requested dir/file parity; blocks side-by-side comparison and per-file porting progress; status matrix becomes approximate. | **Rejected**; meaningful splits applied with re-exports/import updates. |
| J. Structure split via symlinks/proxy files | Create reVC-named `.vi` stubs re-exporting old aggregate modules. | Easy path parity. | Fake parity (files not real), confusing duplicate ownership, import cycles, doesn't improve reviewability or actual port fidelity. | **Rejected**; real code moved into reVC-named files. |

## 7. Constraints and risks

- Vine has no inheritance, virtual dispatch, raw pointers, globals, shared
  mutable aliasing or host ref transparency: reVC's 527 classes/344 virtuals/
  global objects/pointer graphs must become explicit records/handles/stores
  passed linearly. This is the main semantic rewrite surface.
- Keep all `revc/` pure library code: no `&IO`, no `#kernel`/`#hivm::caps`,
  no `from_file`/host paths, no threads/spawn/locks, no placeholder fakes.
- Array/Map/string ownership/copy costs and no mutation through shared
  references constrain designs; large reVC arrays/pools need explicit
  capacity/eviction/LRU (already visible in streaming).
- Scalar math/Vine F32 trig approximations must match deterministic hashes;
  replacing asm/FP order later risks drift (keep oracle/hash tests).
- Asset loading is synchronous bounded `Asset` reads today; reVC async
  streaming/threads will need inet/async or explicit state machine.
- Full-game frontend/interactive UX is not required for quick-launch, but
  future full frontend must bypass cleanly into the same spawn preset path.
- Audio/save need new capability/format decisions (no raw IO/global heap,
  linear persistence), likely blocking full parity if deferred too long.
- Scope discipline: performance motivation is real (current frames are slow)
  but correctness/faithful structure first; perf work stays on separate
  branches/behind APIs.
- Testing: reVC has no automated tests; existing Vine suites guard the slice
  and freeroam hashes. New parity modules have unit tests; broader reVC-like
  oracle scenarios are needed before replacing aggregates.

## 8. Near-term milestones (next passes)

1. **M1 — Model/entity/world foundation completion:** port remaining
   modelinfo records + `ModelIndices`, `entities/Dummy`, references/bounds/
   world Add/Remove, `core/SurfaceTable`, `text/Text` GXT; add unit tests
   for each; wire modelinfo into world/streaming without changing legacy
   hashes yet.
2. **M2 — Collision/vehicle exactness:** port ColPoint/ColSphere/Box/Line/
   Triangle/TempColModels helpers and full Automobile damage/doors/wheels
   contact subset; add oracle fixed-step vehicle trajectory tests; verify
   freeroam deterministic hash or document intentional change.
3. **M3 — Animation/ped/object/weapon breadth:** animation manager/blend/
   IFP runtime wired to PlayerPed; objects/projectiles/explosions/effects;
   ped AI/population first slices; parity tests.
4. **M4 — Script/control expansion:** grow `control/script*.vi` command
   coverage with a command table/registry matching reVC ids; port
   CarCtrl/PathFind/GameLogic/restart; add script trace oracle.
5. **M5 — Renderer/FX/text/audio/save/frontend:** game render passes,
   timecycle/weather/water/shadows/particles, audio architecture, explicit
   saves, frontend with bypass to Ocean Beach quick-launch.
6. **Continuous:** update this note's status matrix/missing lists every pass;
   keep `revc-slice/run.py`, `run_freeroam.py`, `tests_play_input.vi` and
   headless quick-launch smoke green; never merge perf experiments into this
   branch.

## 9. Quick-launch and verification details

Quick-launch command (also documented in `revc-play/README.md`):

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release --bin hivm
python3 vine-city/experiments/revc-play/run_play.py                    # default quick-launch ocean-beach
python3 vine-city/experiments/revc-play/run_play.py --quick-launch ocean-beach
python3 vine-city/experiments/revc-play/run_play.py --spawn littleha  # legacy spawn
```

Ocean Beach preset (`revc-play/spawn_presets.vi`):
- player `(485, -115)` heading `0.0` (+Y), ground collision z `9.52950859`;
- Infernus `(485, -110)` heading `0.0`, ground z `9.52950859`, spawn z
  `cg + 0.6` matching existing vehicle spawn lift; 5 m directly ahead/in view;
- streaming focus uses preset player pos; initial streaming loads `sectors=6`
  and `col_active=122` with the existing 55 m radius/budget (64 models/40
  TXDs); ground/radius verified no obstruction (0.45 m radius capsule clear at
  player, car, ±5 m along street);
- headless smoke log:
  `play_spawn preset=ocean-beach player=(485.0,-115.0,9.52950859) heading=0.0 car=(485.0,-110.0,9.52950859) car_heading=0.0 sectors=6 col_active=122`;
  `play_first_frame pixels=70454 tris=43144 vis=83 status=0`;
  `play_ready preset=ocean-beach spawn=(485.0,-115.0,9.52950859) W=320 H=180 ...`;
  `ALL_REVC_PLAY ok=true`.
- Screenshot `slop/screenshots/revc_parity_ocean_beach_first.png` (320x180
  native, scaled preview): visible Ocean Beach road with lane markings and
  sidewalk, hotel/building and palm/tree/lamp props across the street, green
  Infernus parked directly in front of the on-foot player (player seen from
  behind in center), HUD top-right (clock/money/health/armor/wanted/weapon
  icon/ammo), radar disc bottom-left, clear sky. (Earlier candidate
  `(485,-165)` was rejected: its huge ground-tile placement origin was ~98 m
  away, outside the 55 m streaming radius, so the road was not drawn even
  though a fallback/far collision existed; `-115` is within ~49 m of the
  tile origin `(476,-67)` and renders the road at radius 55.)
- Legacy `--spawn littleha` smoke still passes: `play_spawn preset=littleha
  player=(-1080.0,-550.0,10.0997639) heading=-1.57079637
  car=(-1080.0,-540.0,10.2698441) ... sectors=6 col_active=75`,
  `play_first_frame ... status=0`, `ALL_REVC_PLAY ok=true`.

Additional note on hivm: `hivm/src/main.rs` now has generic trailing guest
args (`#[arg(trailing_var_arg=true, allow_hyphen_values=true)] args: Vec<String>`)
forwarded through `platform::all(args, ...)` so scripts can read
`io.args()`; `run_play.py` appends `-- --spawn <preset> ...`.

Verification run on this branch (final):

| Command | Result |
|---|---|
| `cargo build --release --bin hivm` | ok (warnings only) |
| `cargo test --release -p hivm --lib` | **30 passed, 0 failed** (includes loading progress/animation/input/display tests) |
| `python3 vine-city/experiments/revc-slice/run.py` | **45/45 checks PASS**; `slice.state_hash=1848565296` (golden unchanged), world placements 666, frames 480x270 nonblank/distinct |
| `python3 vine-city/experiments/revc-slice/run_freeroam.py` | **64/64 checks PASS** (previous 62 + parity unit marker/no-fail); `gameplay.golden_hash=249653925` unchanged; all 12 unit suites incl. `tests_parity_modules`; full city 31 IDE/36 IPL/33 COL, 4418 models, 9114 placements, 1755 sectors, 4245 col models; streaming initial 6 sectors/75 col, movement loaded 10/unloaded 3, final 7 sectors/62 col; freeroam shooting 4/4 hits, enter tick 56 exit 211, ground contacts 4 |
| `tests_play_input.vi` (with `spawn_presets` lib) | **23/23 checks PASS** (key/mouse/edges/pad/ped + Ocean Beach defaults/Littleha find/unknown) |
| `tests_parity_modules.vi` | **72/72 checks PASS** (BaseModelInfo defaults/classification/name/col ownership/refs/2d effects/shutdown; ModelInfoStore add/get/name/range/overwrite/clear; Entity defaults/bitmask/placeable; Physical defaults/forces/friction/speed/gravity/move+turn speed/air resistance; Building) |
| `run_play.py --headless --max-presents 1 --screenshot ...` (Ocean Beach default) | exit 0, `ALL_REVC_PLAY ok=true`, `status=0`, screenshot as above |
| `run_play.py --headless --max-presents 1 --spawn littleha` | exit 0, `ALL_REVC_PLAY ok=true`, legacy coords/ground retained |

No deterministic hashes or golden PPM behavior changed for existing suites;
all existing unit suites pass unchanged. Generated frame dumps under `out/`
were not committed as part of this pass; committed evidence is the single
Ocean Beach PNG under `slop/screenshots/`.

## 10. Files touched/added in this pass

- New reVC-named modules: `revc/vehicles/{transmission,handling_mgr,vehicle,automobile}.vi`,
  `revc/collision/{col_model,col_store,collision}.vi`,
  `revc/peds/{ped,player_ped}.vi`, `revc/weapons/{weapon_info,weapon}.vi`,
  `revc/renderer/{draw,font,radar,hud}.vi`, `revc/core/{camera,cam}.vi`,
  `revc/entities/{entity,physical}.vi`, `revc/modelinfo/{base_model_info,model_info}.vi`,
  `revc/buildings/building.vi` (+ area umbrellas). Existing files split/updated
  and all experiment/test imports updated; `revc.vi` declares new areas;
  `core/core.vi`, `renderer/renderer.vi`, etc. updated.
- New tests: `experiments/revc-slice/tests_parity_modules.vi`; spawn preset
  checks appended to `experiments/revc-play/tests_play_input.vi`;
  `run_freeroam.py`/`verify_freeroam.py` include parity suite/layout.
- New quick-launch: `experiments/revc-play/spawn_presets.vi`,
  `play.vi`/`run_play.py`/`README.md`, `hivm/src/main.rs` trailing args.
- Notes: this file, plus `slop/REVC_INPUT_WINDOW.md`/`REVC_LOADING_PROGRESS.md`
  from cherry-picked UX commits; screenshot `slop/screenshots/revc_parity_ocean_beach_first.png`.
- Cherry-picked UX-only commits from `exp/revc-integrated`:
  `4ac9a1ce` minifb 0.29.1 bump, `e543a8e7` loading progress phases (conflicts
  resolved preserving this branch's split import paths/caps API),
  `a8aeeaee` resolution derived from Display params. No performance commits
  pulled.
