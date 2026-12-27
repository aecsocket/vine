# REVC_PARITY_RENDERER_FX — game-side renderer/FX parity port

Branch/worktree: `exp/revc-parity-renderer-fx` @
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-renderer-fx`
Base: `b2b1c6a0` (local commits only, not pushed).

Cross-links: `slop/REVC_PARITY.md` (area conventions/plan),
`slop/REVC_FREEROAM_HUD.md`, `slop/LIBRW_RENDER.md`,
`slop/LIBRW_CORE.md`. Reference snapshot is read-only under
`vine-city/references/reVC`; real data used by tests comes from
`vine-city/references/gtavc/data/{timecyc.dat,water.dat,particle.cfg}`.

## 1. Outcome

Added 33 renderer/FX `.vi` modules under `vine-city/revc/renderer/`, matching
reVC `src/renderer/` basenames (existing `draw.vi`, `font.vi`, `radar.vi`,
`hud.vi` are untouched). `renderer/renderer.vi` is both the area umbrella and
the `renderer/Renderer.cpp` port, because reVC's basename collides with the
umbrella name; scene-renderer symbols are imported as `#revc::renderer::*`.

All modules are pure Vine library code: no raw `&IO`, no host file paths, no
kernel/capability coupling, no shared mutable globals/threads. Global reVC
state became explicit owned records passed by reference; raw RW pointers and
textures became integer handles (`-1` nil) or caller-supplied
`render::Texture` for draw passes; global camera/world/callback access became
explicit inputs or callback traits. Draw passes use the existing
`#librw::render::backend::RenderBackend` / `#librw::immediate::{im2d,im3d}`
infrastructure and restore render states like the reference. No performance,
tiling, parallel or fast-path rewrite was attempted (intentionally out of
scope per `REVC_PARITY.md`).

`vine-city/experiments/revc-slice/tests_parity_renderer_fx.vi` adds 278 checks
covering every ported module (including real `timecyc.dat`, `water.dat` and
`particle.cfg` parsing via `Buffer::from_file`, real `Device` render passes,
synthetic callback worlds and deterministic RNG seeds). Final status:
`ALL_RFX_TESTS ok=true`.

## 2. Files ported and coverage

| File (`vine-city/revc/renderer/`) | reVC source | Ported coverage / explicit deferred hooks |
|---|---|---|
| `timecycle.vi` | `Timecycle.cpp/.h` | Full 24h x 7-weather `timecyc.dat` tables, bilinear current-value interpolation, fog/ambient/sun/extra colours, fog reduction, sun-direction ring, shadow vectors. Data parsed from caller text Buffer. |
| `weather.vi` | `Weather.cpp/.h` | Weather state/transitions, rain/rainbow/glare/force/lightning/streak simulation with owned deterministic LCG. Audio, pad-shake, interior/cutscene hooks and rain-streak rendering exposed as state/outputs. |
| `water_level.vi` | `WaterLevel.cpp/.h` | `water.dat` loader, fine-block rasterization, isolated-water removal, rectangle query, wave height/level/normal/depth. World collision visibility pass and streaming water geometry/wavy mask atomics deferred to world/render integration. |
| `clouds.vi` | `Clouds.cpp/.h` | Cloud/moon rotation (FIX_BUGS formula), sky colours, gradient background/horizon quads via `im2d`, horizon coords. Fluffy/low-cloud sprite passes, stars and rainbow textures deferred (tables/constants exposed). |
| `point_lights.vi` | `PointLights.cpp/.h` | Registered per-frame light array, 32-entry ground-read cache, extra directional lights, fog sprite records. Camera/ground queries explicit inputs. |
| `occlusion.vi` | `Occlusion.cpp/.h` | 350 occluder volumes, 48 active occluders, linked indices, screen-space scratch, camera view/FOV/screen inputs, process-before-render, point/box visibility, debug `im2d` lines. |
| `tex_list.vi` | `TexList.cpp/.h` | 400-entry used bitmap/name slots; texture creation deferred to `#librw` TXD layer, returning stable integer handles (PC reVC stub returned nil). |
| `instance.vi` | `Instance.cpp/.h` | Explicit instance record and `Shutdown` matrix-detach state. |
| `particle.vi` | `Particle.cpp/.h` | 750-slot pool/free list/per-system heads, sin/cos/random tables, owned LCG, AddParticle, AddParticlesAlongLine, Update (physics/wind/friction/gravity/ground collision/colour-alpha fades/rotation/Z-radius/animation), RemovePSystem/RemoveParticle, AddJetExplosion, CalWindDir, sprite render pass. `ParticleWorld` trait replaces CWorld/TheCamera globals; replay/audio/script hooks caller-side. Nested spawns are queued and flushed after system traversal to preserve reVC ordering without mutating the pool mid-iteration. |
| `particle_mgr.vi` | `ParticleMgr.cpp/.h`, `ParticleType.h` | Parses all 83 particle-system records (41 parameters per row) from `particle.cfg` including `;the end` sentinel; linked heads live in `ParticleState`. |
| `shadow_camera.vi` | `ShadowCamera.cpp/.h` | Parallel projection/frustum/light-frame view matrix, center offset, 2D raster invert/gradient/outline helpers. Scene clump/atomic render update deferred to `#librw::scene` integration. |
| `shadows.vi` | `Shadows.cpp/.h` | Shadow pools/store, static/permanent/poly-bunch state, fade/update/render state machines, texture handle ids and caller-supplied render texture. Entity/collision-driven polygon casting (`CastShadowEntity*`, `StoreShadowForVehicle/Ped/Tree/Pole`) deferred to world/entity integration. |
| `special_fx.vi` | `SpecialFX.cpp/.h` | Flags, motion-blur streaks, bullet traces (cap/lifetime/audio id), 3D markers (2D player-distance arrow/cylinder sizing, pulse/rotate/ground placement), bright lights, shiny texts, money messages; render passes emit real im3d geometry. Marker clump meshes and font text draw are caller-side hooks. |
| `fluff.vi` | `Fluff.cpp/.h` | Plane trails/banners, smoke trails, script paths (nodes/find/update objects), moving things (lightbeam/radar/fans/blimp transforms), escalators (step animation/switch off), arena scroll bar (message state machine, char table, glitches); trail/banner render passes emit im3d geometry. Entity/object pools, corona registrations and texture lookups are data/hooks. |
| `glass.vi` | `Glass.cpp/.h` | 45 falling panes, 32 entity handles, 5 triangle templates, pane gravity/turn/ground update, GeneratePanesForWindow (grid/shatter/explosion/stepmul), free-pane lookup, alpha-with-normal, textured highlight/shattered render pass. Entity/window collision response exposed as pane-generation hooks. |
| `coronas.vi` | `Coronas.cpp/.h` | 56 corona slots, lights multiplier, sun/moon screen pos, flare definitions, registration/culling/near-dist fade/update, additive sprite/flare/streak render through sprite pass; `CoronaWorld` trait replaces CWorld LOS global. Reflection/sun-reflection wet-road passes deferred to wet-road integration. |
| `m_blur.vi` | `MBlur.cpp/.h` | Raster dimensions/next-power-of-two scaling, init/open flags, drunk blur cycle, 64-entry render-FX queue with clamping/pos-inside/HUD-radar exclusions, full-screen blur/overlay draws via `im2d` + backend. Front-buffer copy and stencil water-drop/blood overlay sprites caller-side hooks. |
| `skidmarks.vi` | `Skidmarks.cpp/.h` | 32 chains x 16 points, state/fade timers, continuation/type-change rules, textured im3d triangle render. |
| `sprite.vi` | `Sprite.cpp/.h` | 64-sprite x 6-vertex buffer, near/far screen Z, reciprocal near clip, screen/clip extents, clipping/culling/colour-intensity/2-colour rotation formulas, draws through `im2d` + backend. |
| `sprite2d.vi` | `Sprite2d.cpp/.h` | Per-texture record and per-frame static state, 8 scratch vertices, batched vertex/index buffer, winding/colour/UV/state changes through `im2d` + backend. |
| `water_cannon.vi` | `WaterCannon.cpp/.h` | 3 cannons x 16 segment points, lifetime recycling, gravity integration, new-input ring, bounds helper, triangle-strip render geometry. Fire extinguish/ped push exposed as data hooks. |
| `water_creatures.vi` | `WaterCreatures.cpp/.h` | 8 sea-life slots, INIT/ACTIVE/FADE_OUT/REMOVE/DISABLED lifecycle, alpha fade, speed/heading, 65-entry properties table; `WaterCreatureWorld` trait replaces object/world/camera globals. |
| `rubbish.vi` | `Rubbish.cpp/.h` | 64 one-sheet particles, three linked lists, visibility fade, spawn-from-camera, wind animation, vehicle stir-up, textured quad render; `RubbishWorld` trait for camera/ground queries. |
| `antennas.vi` | `Antennas.cpp/.h` | 8 antenna chains x 6 segments, Init/Update/RegisterOne, segment drag physics, line render via shared helper. |
| `wind_modifiers.vi` | `WindModifiers.cpp/.h` | 16-slot modifier array and `FindWindModifier` fade/height/direction math with explicit random value input. |
| `cutscene_shadow.vi` | `CutsceneShadow.cpp/.h` | Four nested shadow cameras (raster/resample/blur/gradient), light properties, object/bounding spheres, lifecycle, border draw; scene `Update` represented by camera/frustum update + stage descriptor. |
| `player_skin.vi` | `PlayerSkin.cpp/.h` | Skin TXD slot handle, default name, frontend FOV save/restore, rotation/position animation timing, fallback asset paths/render pose params; TXD/image decode in `#librw`. |
| `render_buffer.vi` | `RenderBuffer.cpp/.h` | 512-vertex/1024-index temporary im3d buffers, StartStoring/StopStoring index-offset fixup, RenderStuffInBuffer draw. |
| `renderer.vi` | `Renderer.cpp/.h` + umbrella | Area umbrella `pub mod` declarations plus explicit visible/invisible entity handle lists, debug toggles, camera/LOD/first-person state, `SetupEntityVisibility`/`SetupBigBuildingVisibility` decision tree via `EntityView` snapshot; entity RW/render/occlusion calls caller-side. |
| `lines.vi` | `Lines.cpp/.h` | `RenderLineWithClipping` 3D line through `im3d` with packed `0xAARRGGBB` colour unpacking. |
| `credits.vi` | `Credits.cpp/.h` | Credits active/start state and scrolling line-offset layout as positioned draw records; GXT strings caller-supplied. |
| `console.vi` | `Console.cpp/.h` | 8-line ring buffer (40 chars), timestamps/colours, AddLine splitting, 20s trimming, positioned shadow/colour draw records. |
| `var_console.vi` | `VarConsole.cpp/.h` | Up to 91 entries (name, typed int/float/bool payload, tag, step/min/max/allow-exceed), Add/Remove/SortPages/Input/Enter/Exit/Check, ModifyLeft/Right clamping/wrap, callback id for function entries. |

Totals: 37 renderer `.vi` files (~14,899 lines) including the four existing
HUD files and umbrella; new renderer/FX modules ~13,750 lines. New parity test
~2.4k lines.

## 3. Design decisions and alternatives considered

- **Global state -> explicit records (selected)** vs. module globals/static
  arrays (rejected: violates pure-Vine rules, shared mutable state, ordering
  hazards) vs. passing a giant `RendererGlobals` context to every call
  (rejected: hides ownership, makes tests/embedding awkward). Each subsystem
  owns only its state and receives camera/world/time inputs.
- **Callbacks -> traits with explicit snapshot arguments (selected)** for
  `CoronaWorld`, `ParticleWorld`, `WaterCreatureWorld`, `RubbishWorld` vs.
  function-pointer fields (rejected: Vine callback/linearity friction and
  opaque state) vs. hard-coding world queries in library (rejected: breaks
  pure library boundary). Tests implement tiny synthetic worlds; the game
  integration layer can implement them over world/camera/entity stores.
- **Raw RenderWare pointers -> integer handles or caller-supplied
  `render::Texture` (selected)** vs. embedding RW object wrappers (rejected:
  duplicates `#librw` ownership) vs. returning fake textures (rejected:
  hides integration contract). Texture ids remain on records; draw passes take
  a caller-owned `render::Texture`/RenderBackend.
- **Rendering through existing `RenderBackend`/`im2d`/`im3d` (selected)** vs.
  reimplementing a rasterizer in renderer modules (rejected: duplicate
  backend, wrong layer) vs. host-side demo stubs (rejected: AGENTS.md requires
  real inet path progress). Draw functions emit real geometry and restore
  render states; platform-specific clump/font/reflection hooks stay explicit.
- **Area umbrella and `Renderer.cpp` both in `renderer.vi` (selected)** vs.
  renaming umbrella to `renderer_mod.vi` (rejected: breaks mirroring/reVC
  basename and existing `pub mod` layout) vs. putting CRenderer in a
  differently named file (rejected: basename mismatch). Documented import
  consequence: scene renderer symbols are `#revc::renderer::*`.
- **Particle nested spawn mutation**: direct recursive `particle_add` inside
  `particle_update` system traversal caused Vine net linearity/runtime failure
  (`the net did not return its IO handle` / `vicious circle`) because the pool
  was mutated while traversing. Alternatives: (a) recursive pool mutation
  (rejected: runtime failure), (b) two separate pool passes (considered, but
  order/visibility across systems needs care), (c) queue `PendingParticleSpawn`
  records during traversal and flush them after the loop (selected: preserves
  spawn results and avoids nested mutation). Tests cover raindrop->splash and
  explosion jet behavior.
- **VarConsole String-bearing entries**: `Array::new(n, struct_with_String)`
  and clearing via `Array::empty` dropped String fields in the Vine net
  runtime. Alternatives: (a) fixed array initialised by repeated
  `push_back(empty_entry())` and reset indices/fields in place (selected),
  (b) clear/reallocate entries array (rejected: runtime failure),
  (c) store strings as flat buffers (deferred; not needed for parity).
- **Particle config parsing**: parser token loop increments `type_idx` after
  each row; without it loaded count was 0. Fixed and verified against real
  `particle.cfg` (83 systems, SPARK field values).
- **`MBlur` next power of two**: reference `Pow(2, int(log2(v)) + 1)` is the
  strictly-next power of two above `v` (64 -> 128, 48 -> 64), not rounding up
  to a power >= v (would give 48 -> 64 anyway but 64 -> 64; fixed helper to
  loop `while p <= v`).
- **Marker placement distance**: reVC uses `CVector2D` (x,y) magnitude from
  `FindPlayerCentreOfWorld(0)`, not 3D distance; fixed in `special_fx.vi` and
  verified arrow sizing/cylinder ground placement.
- **No perf/tiled/parallel rewrites (rejected/deferred)**: out of scope for
  this parity branch; scalar reference math/order preserved. Future perf work
  can optimize behind same APIs.

## 4. Deferred / caveats (honest list)

- Entity/world/collision-coupled logic is intentionally exposed as hooks or
  data rather than faked: shadow polygon casting from vehicles/peds/trees/
  poles, glass window collision response, water fine-block visibility and
  streaming water geometry, corona wet-road reflections, particle replay/
  audio/script object hooks, water-cannon fire extinguish/ped push, fluff
  entity/object pool movement and corona registrations, rubbish vehicle
  stir-up, 3D marker clump meshes, font/text draw passes, and `CRenderer`
  entity RW create/render/occlusion calls.
- `ShadowCamera.Update` clump/atomic scene render and `CutsceneShadow.Update`
  post-process stages are represented by camera/frustum/stage state; actual
  `#librw::scene` integration is deferred.
- `TexList` records names/returns stable handles; actual TXD texture creation
  stays in `#librw` TXD layer.
- `PlayerSkin` returns paths/pose parameters; TXD/image decode stays in
  `#librw`.
- `Credits`/`Console` emit positioned draw records; caller's font pass draws
  them.
- `WaterCreatures` lifecycle follows reference including the comment-flagged
  `endOfLifeTime - 40000 <= current time` ACTIVE gate; tests advance timer to
  the corresponding window.
- `tests_parity_renderer_fx.vi` uses real data files only for timecycle/water/
  particle config; rendering checks use synthetic geometry and the existing
  headless `render::Device`. Full free-roam video/streaming was not rerun on
  this branch; existing HUD/core/parity-module/asset and other slice unit
  suites were verified.

## 5. Verification

Commands (from worktree root, after `cargo build --release --bin hivm` with
`$HOME/.cargo/bin` on PATH):

```sh
./target/release/hivm vine-city/experiments/revc-slice/tests_parity_renderer_fx.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# ALL_RFX_TESTS ok=true (278 RFX checks)

./target/release/hivm vine-city/experiments/revc-slice/tests_hud.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# ALL_REVC_HUD_TESTS ok=true

./target/release/hivm vine-city/experiments/revc-slice/tests_core.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# ALL_REVC_CORE_TESTS ok=true

./target/release/hivm vine-city/experiments/revc-slice/tests_parity_modules.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# ALL_REVC_PARITY_MODULE_TESTS ok=true
```

Also verified with the same invocation style: `tests_buffer`,
`tests_camera`, `tests_collision`, `tests_ped`, `tests_script`,
`tests_vehicle`, `tests_weapon` all `ok=true`; `tests_assets` (with
`--lib vine-city/kernel --lib provider=vine-city/experiments/librw-world/asset_source.vi
--lib backend_select=vine-city/experiments/revc-render-backend/select_vine.vi`)
`ALL_REVC_ASSET_TESTS ok=true`. `cargo build --release --bin hivm` finishes
successfully (warnings pre-existing in `hivm/src/native_render.rs`).

Commit: local commit on `exp/revc-parity-renderer-fx` (not pushed). Note copy
lives at main workspace `slop/REVC_PARITY_RENDERER_FX.md` as requested.
