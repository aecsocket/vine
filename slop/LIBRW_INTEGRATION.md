# LIBRW_INTEGRATION — merged subsystems, gaps and parity plan

Next game-side port scope and effort estimate (reVC source index):
`slop/REVC_PORT_INDEX.md`. V0 vertical-slice goal/result:
`slop/REVC_VERTICAL_SLICE.md` (branch `exp/revc-port`).

Status: all five first-wave subsystem branches merged into `exp/librw-port`;
core↔plugins wiring + DFF/TXD writers are tracked in `slop/LIBRW_WIRE.md`.
- core/data `78ab90dd` (`exp/librw-core` `c85a1c19`)
- renderer/immediate `6f6e5a04` (`exp/librw-render` `d6e4bdb6`)
- plugins/world/animation `22106c78` (`exp/librw-plugins` `dc91e078`)
- kernel caps/IO `14e59b51` (`exp/librw-caps` `4b43a3c8`)
- oracle/testbench `b458a59a` (`exp/librw-oracle` `e9cd247f`)

Current evidence:
- `python3 vine-city/experiments/librw-port/run.py` — core/DFF/TXD/image/oracle checks pass (`verification.json ok=true`, `oracle_compare: ok`).
- `python3 vine-city/experiments/librw-render/run_tests.py` — 64/64 checks pass; canonical 192x144 byte-identical; Infernus-wheels render coverage matches old screenshot; Infernus-only vs librw GL3 oracle IoU 0.9148, MAE 4.14/channel.
- `python3 vine-city/experiments/librw-render2/run_tests.py` — 40/40 new parity checks pass (RGBA dest alpha, border/aniso/LOD, cube/volume/RTT, MatFX dual/UV, pipeline registry, visibility/LOD culling, immediate widths/two-sided/binding, extended VGA glyphs exact). Canonical bench still golden byte-identical (latest median 226.6 ms/frame, ~20% slower from newly added per-fragment feature branches; fast-path noted).
- `python3 vine-city/experiments/librw-plugins/run.py` — 97/97 tests pass.
- `./vine-city/experiments/librw-caps/run_tests.sh` — all checks pass; `cargo test -p hivm -p ivm --release` passes.
- `python3 vine-city/experiments/librw-engine/run_tests.py` — 61/61 facade checks pass; canonical 192x144 through `#librw::engine` byte-identical to golden.ppm; scene Infernus 192x144 facade bytes equal direct scene renderer; details `slop/LIBRW_ENGINE.md`.
- Oracle: `vine-city/testbench/librw/` NULL dump + GL3 headless capture works.

## Current gaps / duplicates to resolve

1. **Core and renderer are not wired together.** `experiments/librw-render/infernus.vi` still imports the old `mesh_lib` (`parse_txd/parse_dff/decode_texture`) and manually converts to `render::*` types. It does not use `#librw::texture`, `#librw::clump`, `#librw::geometry`, `#librw::material`, `#librw::raster`. Need a `librw/scene` (or equivalent) that loads core Clump/TexDictionary, decodes all real TXD mip levels to `render::Texture`, maps materials/textures/mesh batches, and draws with `render::Device`.
   - **[done, `exp/librw-scene`]** `#librw::scene` (`vine-city/librw/scene/`) loads core TXD/Clump/Material/camera/light/MatFX, decodes all real TXD mips, applies reVC vehicle preprocessing/wheels, converts `render::Geometry/Material/Texture`, draws via `render::Device` and exports PPM; experiment `experiments/librw-scene/` renders Infernus+wheels at 320x240 with no `mesh_lib` import (43/43 checks), multi-asset smoke passes, metadata/mips match lib rw oracle. Details/limitations/alternatives: `slop/LIBRW_SCENE.md`.
2. **Plugins are not wired into core stream/readers.** Core currently retains raw `PluginChunk`s on frames/atomics/geometries/materials/textures/clumps; `plugins/*` has typed parsers/writers for NodeName, BinMesh, MatFX, UVAnim, UserData, Skin, HAnim, ExtraColours, geoplg/native/vertexfmt, rights, GTA plugins. Need plugin read/write hooks or adapter layer invoked by core, with runtime structs shared/linked for renderer (Skin/MatFX/UVAnim/HAnim).
   - **[done in `exp/librw-scene3` scene]** `#librw::scene` consumes `plugins::wire` typed `ResolvedClump`, binds Skin/HAnim rigs/palettes with explicit-time animation updates, resolves MatFX dual/embedded textures + UVAnim dictionary runtime into renderer atomics/materials, exposes UserData/2dfx/ExtraVertColour/Breakable/Collision/rights metadata, uses parsed DFF lights/cameras, and tests synthetic dual/UVAnim/skin/old+legacy Skin/BinMesh fallback + real `player.dff`; 66/66 checks. Core still retains raw plugin chunks (side-car resolve), and per-material MatFX coefficient/dual/UV atomic splitting remains deferred.
   - Core's `BinMesh PLG` already parsed internally; ensure it maps to geometry meshes/material batches instead of duplicate triangles.
   - MatFX embedded textures are raw ranges in plugins; wire to core Texture/TXD or embedded texture read.
   - Renderer has `render::Skin`/`render::MatFX` structs separate from `plugins/animation/skin`/`matfx`; render2 added dual/UV-transform fields + pipeline registry (IDs/plugin data), but conversion from core plugin `MatFXMaterial`/Skin to renderer structs still belongs to scene/core integration.
3. **Missing core writers**: DFF/geometry/clump/material/texture/TXD object stream writers (low-level chunk/stream writers exist). Needed for roundtrip parity/oracle write comparison and tooling.
4. **Core object gaps**: light/camera DFF objects currently skipped/recorded frame ids in core Clump; should construct/provoke plugins camera/light structs. PS2/Xbox native raster/instance layouts not decoded; DXT2/4 un-premultiply; exotic D3D9 depth/float/cube/volume raster formats; PNG interlace/APNG/16-bit precision. Plugin World has Vine-defined sector chunk layout because librw lacks sector stream and VC uses IDE/IPL text; IDE/IPL + GTA world streaming not ported.
5. **Renderer gaps** (render2 `exp/librw-render2` closed several; see `LIBRW_RENDER.md`):
   - **Fixed render2**: RGBA target/destination alpha via `Device.with_rgba_target` (legacy RGB888 default/export preserved).
   - **Fixed render2**: border color, LOD helpers + anisotropy (software taps), cube/volume/RTT representations/bind/samplers, `Texture::from_rgba_target`; compressed/platform native upload formats remain documented unsupported in renderer (handled in raster/texture decode).
   - **Partially fixed render2**: MatFX env + dual texture blend factors + base/dual UV transforms + generic `PipelineRegistry` data/plugin descriptors; per-fragment lighting still absent (per-vertex GL3 parity/optional specular); skin 4-weight is librw GL3 parity (documented); bump/UVAnim playback remains plugin/scene decode hook.
   - **Fixed render2**: `VisibilityFilter`/`WorldLod`/`draw_world_visible` frustum/distance/list culling + LOD geometry selection/stats (caller maps world visibility/order arrays); no direct world module dependency/streaming.
   - **Extended render2**: im2d/im3d line widths, point sizes, two-sided lines/points/triangles, textured binding; Charset all 256 VGA glyphs verified against librw vgafont; still single-threaded per draw call over linear targets (64x64 tiling not wired into renderer yet).
   - mip levels in legacy `infernus.vi` still generated by `texture_with_mipmaps` rather than real TXD mip chain; `#librw::scene` integration should decode all TXD mip levels.
6. **Capabilities/IO integration** (merged `16909654` from `exp/librw-caps2`
   `5bcade7d`): kernel mints Asset/Display/Input/Clock/Promise caps; RW
   `#librw::caps` provides Asset chunked linear-Buffer reader, Display/Surface
   present adapter, Clock next_frame wire adapter, abstract Keyboard ring
   consumer. `experiments/librw-caps-scene` loads Infernus DFF/TXD through
   Asset cap (no &IO in consumer), core-parses, renders 2 clock-gated frames
   (RE viewer-style minimal bridge), consumes input ring, presents via
   Display cap; 17/17 checks pass incl boundary lint (no raw IO/host
   from_file in library) and negative linear/policy tests. **Updated on
   `exp/librw-caps3`: replaces minimal bridge with real `#librw::scene`
   Infernus+wheels load/draw, loads all four body/wheel DFF+TXD via Asset cap
   (`read_span`/`read_all`; 296171 B/6 chunks/74043 words), real TXD mips +
   MatFX env, 2 clock-wired frames with input ring right/left yaw change,
   Display cap present byte-identical to `librw-scene` front34 reference
   (checksum 2384160057; GL3 oracle IoU 0.9335/MAE 4.8725), RGBA target/
   destination-alpha path (`Device::with_rgba_target`, export conversion,
   `present_rgba_target`) matching RGB and passing synthetic dest-alpha test;
   25/25 checks incl stale/linear/policy/unresolved-clock negatives and
   librw-wide no-raw-IO boundary lint.** Remaining: legacy Display present
   completion still sync token; bulk Buffer→Surface upload; no async Asset
   read completion; no audio/ring beyond abstract input; synthetic input
   events; scene plugin/culling/streaming gaps remain.
7. **Oracle coverage**:
   - Oracle data compare currently uses old `mesh_lib` exporter (`run_vine_parser_dump.py`); update/additional exporter to compare `#librw` core dump directly (core agent already has `oracle_compare: ok` in experiment result using fixtures; formalize as testbench contract).
   - GL3 render oracle currently single Infernus DFF/TXD without wheels; add flags for wheels/secondary DFF-TXD pair, corrected preprocessing, camera/scene matrix, and scenario fixtures for states/lighting/alpha/mips/MatFX/skin/world/im2d; add stable tolerance metrics.
   - Extract more VC corpus from `gta3.img` (vehicles, skinned peds, world/txd, MatFX/UVAnim/2dfx) using `testbench/img_archive.py`; automate oracle dumps/compare in CI script.
8. **Feature parity matrix**: all subsystem items are implemented individually but not yet end-to-end; definition of done should be a `librw-port` demo/test suite that loads core assets/plugins and renders through renderer using capabilities and matches oracle across corpus/scenarios.
   - **[partially addressed, `exp/librw-engine`]** top-level `#librw::engine` facade now provides Engine/Driver/Device/Pipeline/plugin lifecycle + API over existing modules, canonical 192x144 byte-identical render and scene smoke through facade (61/61 checks); remaining end-to-end work is wiring core object plugin callbacks/stream writers into engine lifecycle and broader corpus/scenario/oracle coverage. See `slop/LIBRW_ENGINE.md`.

## Next parallel work packages

- **W1 core↔plugins integration**: plugin hooks in core stream; shared runtime structs for Skin/HAnim/MatFX/UVAnim/UserData/2dfx; core writers; camera/light stream objects.
- **W2 core↔renderer scene integration**: `vine-city/librw/scene/scene.vi` (or similar) load core TXD+DFF (with wheels/preprocessing), decode actual mip chains, map BinMesh/material batches, plugin pipelines, render via Device; compare to oracle (with wheels/multi-pair).
- **W3 renderer parity**: destination alpha/RGBA target, real mip selection, compressed/cube/volume/RTT/anisotropy if needed, world-sector visibility/culling/LOD, pipeline callback registry, im2d/im3d/charset gaps, tiled/parallel integration with abstraction.
- **W4 oracle/testbench expansion**: new-port dump comparison, multi-pair/GL3 scenario capture and comparison runner, VC corpus extraction/fixtures, canonical scene in library test; keep evidence artifacts.
- **W5 capabilities integration**: Asset cap-backed stream/file loader for RW library, Display cap present from Device target, Clock promise frame loop; kernel mints caps; no `&IO` in RW modules.

## Integration regression gate

`python3 vine-city/testbench/run_librw_port_tests.py` runs all current
subsystem test entrypoints (core/oracle compare, renderer, plugins, caps,
canonical bench) and writes `vine-city/testbench/librw_port_test_report.json`.

Initial merged-baseline result: **all pass** (`ok: true`; core 28.83s,
render 2.46s, plugins 1.60s, caps 0.99s, canonical bench 1.95s).

## Second-wave integration merges (all landed)

- `5cfc799d` render2: RGBA target/dest alpha, border/LOD/anisotropy, cube/volume/RTT helpers, MatFX dual+UV transforms, PipelineRegistry, visibility/LOD draw, im2d/im3d widths/two-sided/texture binding, full 256-glyph VGA charset; 40/40 render2 tests + 64/64 render tests.
- `4bf1c812` wire: `plugins/wire.vi` typed plugin resolution (`parse_clump_with_plugins`/`resolve_clump_plugins`), core DFF/geometry/material/TXD writers, typed light/camera clump objects; 89/89 wire tests; librw oracle loads written DFF/TXD pairs.
- `d8c30034` + `036996ba` scene: `#librw::scene` module (`texture/geometry/rwparse/clump/draw/report`), real TXD mip levels, core→render conversion, vehicle+wheels preprocessing, matfx env, camera helpers; 43/43 scene checks; 16 textures/49 mip levels hash-match oracle; full Infernus+wheels coverage IoU 1.0, body-only oracle IoU 0.9148; multi-asset smoke admiral/banshee/player renders pass.
- `5056828e` oracle2: new `#librw` core dumper + `compare_librw_core.py`; 3673/3673 Infernus+wheels checks and 20317/20317 checks across 16 corpus assets match oracle; 7 GL3 render fixtures/scenarios captured deterministically (Infernus raw, corrected wheels, alpha/lighting/fog/mip/im2d+charset). Known dumper gaps documented in `slop/ORACLE_CORPUS.md`/`parity_report.json`.
- `16909654` + `14e59b51` caps: kernel caps + `#librw::caps` Asset/Display/Clock/Input adapters; `librw-caps-scene` 17/17 checks.
- Integration gate now includes core, wire, scene, render, render2, plugins, caps, caps_scene, canonical_bench — all pass; see `vine-city/testbench/librw_port_test_report.json`.
- **Caps3 branch (`exp/librw-caps3`, base `fd48cb6e`, not yet merged)**: full `#librw::scene` vehicle scene through Asset/Display caps + RGBA target/dest-alpha present path; `librw-caps-scene` 25/25 checks; see `slop/LIBRW_CAPS.md` § caps3. If merged, integration gate `caps_scene` will exercise full scene path.

## Remaining gaps after second wave

1. Wire typed scene plugins into `librw::scene` / renderer atomics: Skin/HAnim animation + palette binding, UVAnim material updates, UserData/2dfx/ExtraColors/rights pipeline hooks, actual MatFX coefficients/dual/UV rather than only env-map bool; BinMesh batch rendering/material assignment parity in scene (scene currently uses triangles for winding + metadata).
2. Scene/generic model support: world/IDE/IPL loading and WorldSector streaming/culling/LOD integration; camera/light from DFF wired through scene with `use_parsed_lights/use_parsed_cameras` flags and synthetic parse/use tests; cutscene/anim world; multiple clumps/instances, clump hierarchy transform; generic vehicle wheel lookup by IDE/id vs infernus-only path.
3. Capabilities: full scene loader now consumes Asset cap buffers on
4. Renderer/scene parity details: destination alpha for scene (`RenderOptions.rgba_target` wired/tested; render2 alpha suite), MatFX env LOD/V flip exactness vs oracle (scene Infernus+wheels vs corrected GL3 wheels fixture IoU 1.0 / MAE 1.0173; body-only 4.8423), per-fragment lighting if required, compressed/cube/volume/RTT upload semantics, mip/anisotropy/per-pixel parity differences vs GL3 (documented tolerance), performance fast path after new feature branches (~20% bench regression).
5. Core/oracle known gaps: raw_extensions payload hashes, plugin metadata fields not dumped, skin RLE/HAnim hierarchies, light/camera in dumper, texture raw extensions/user_data/refcounts/pair dummy behavior, exotic platform/native formats, PNG interlace/16-bit.
6. Oracle render comparisons currently compare against existing render experiment outputs for corrected wheels; `experiments/librw-scene/verify.py` now compares scene Infernus+wheels directly vs corrected `librw_render_infernus_wheels_front34.ppm` (bbox/IoU/MAE saved in `out/render_parity.json`) and smoke-renders admiral/banshee/player + player skin animation. Remaining: wire these into `testbench/librw/run_parity.py`/integration gate and compare scene corpus/scenario fixtures with tracked tolerances.
7. Feature parity definition still needs a consolidated **Vine City RenderWare API surface** (Engine/Driver/Device registry, base/stream/plugin lifecycle, all libw objects) rather than separate module APIs; ensure old `mesh_lib` is only legacy fallback for old experiments, not used by new port.
   - **[done, `exp/librw-engine`]** `vine-city/librw/engine/**` adds `Engine`/`Driver`/`Device`/`ObjPipeline`/plugin lifecycle + public facade over `render`/`camera`/`world`/`scene`/`caps` with explicit caller-owned Engine and data-oriented plugin/stream hooks; canonical 192x144 byte-identical and scene render parity verified; see `slop/LIBRW_ENGINE.md`.

## Engine facade (`exp/librw-engine`)

- `vine-city/librw/engine/**` (module added to `librw.vi`):
  - Engine state machine (`Dead/Initialized/Opened/Started`) with
    `Engine::new/init/init_with/open/start/stop/close/term`, per-engine error
    codes and opaque current camera/world/dirty-frame ids.
  - Driver registry for all platforms (`PLATFORM_NULL` + `PLATFORM_VINE=13`),
    raster conversion hooks, default `ObjPipeline`; `ObjPipeline`/renderer
    `PipelineRegistry` bridge (default/skin/matfx/custom).
  - Device facade dispatching NULL no-op or `#librw::render` software backend:
    DeviceSystem queries/subsystems/video modes/MSAA, camera begin/end/clear,
    render states, geometry/indexed/im2d/im3d hooks, showRaster to Display
    capability present or generic Buffer/PPM export.
  - Plugin lifecycle registry seeded from `wire::default_plugin_registry`
    metadata; registration offsets/flags, generic construct/destruct/copy
    callbacks, stream read/size/always/rights hooks (no stored function
    pointers / global `allPlugins`).
  - Capability/closure file adapters (`engine_file_read` over `Asset`,
    `engine_file_read_with`) and memory function descriptors/bookkeeping.
  - Camera/World facade (`camera_begin_update/end_update/clear/
    show_raster_*`, plugin camera command application, `world_render`,
    `world_render_two_pass`, `world_render_visible`).
- Experiment `vine-city/experiments/librw-engine/` (`main.vi`,
  `canonical.vi`, `run_tests.py`, `out/verification.json`):
  - 61/61 facade checks: NULL/Vine lifecycle and invalid transitions, system
    queries, driver lookup/raster conversion/image roundtrip, plugin
    lifecycle/stream callbacks, memory/file callbacks, Asset file read,
    render state get/set, canonical 192x144 render (byte-identical
    `golden.ppm`, `surface_checksum=2389332045`), visible culling, im2d/im3d,
    plugin camera command bridge, Display present, Infernus scene load/render
    through facade byte-identical to direct `scene` render.
  - Boundary lint confirms `engine/**` has no raw `&IO`, host `from_file`,
    `Arc<Mutex>` or thread assumptions.
- Full mapping, reference comparison, alternatives considered and limitations:
  `slop/LIBRW_ENGINE.md`.

## World wave (`exp/librw-world`)

Implemented `vine-city/librw/gta/{gta,text,img,ide,ipl,dat,world}.vi` and
`experiments/librw-world/` on base `fd48cb6e` (no other librw modules
edited).  IMG v1 streaming over generic `ByteSource` provider (external
Asset adapter), IDE/IPL/DAT parsers, VC sector grid + shared TXD/model cache,
stream/frustum culling and `draw_world_visible` render path; real littleha
cluster renders 320×240 PPM and 30/30 verification checks pass.  Details,
API, alternatives and remaining full-city/streaming/geometry-handle hooks:
`slop/LIBRW_WORLD.md`.  Needed hooks in existing modules: shared/Blob-backed
geometry handles for instance assembly (render `Atomic` owns `Geometry`),
optional `#librw::world` WorldSector integration, and async/bulk provider
interface; no changes were made to those modules.


## Third-wave scene integration (`exp/librw-scene3`, base `fd48cb6e`)

- `#librw::scene` now uses `plugins::wire` typed plugin resolve, adds
  `scene/rig.vi` HAnim/Skin rigs + palettes + UVAnim bindings,
  MatFX dual/embedded textures, UVAnim dictionary sampling/UV transforms,
  metadata/UserData/2dfx/ExtraVertColour/rights exposure, parsed DFF
  lights/cameras config gates, and `RenderOptions.rgba_target` support.
- Evidence: `python3 vine-city/experiments/librw-scene/run.py` **66/66 PASS**
  (`out/verification.json ok=true`), including synthetic dual/UVAnim/skin/
  old+legacy Skin/BinMesh tests, real `player.dff` skin animation
  (2374 pixels changed), smoke admiral/banshee/player, Infernus+wheels vs
  corrected GL3 wheels fixture bbox `[91,82,268,201]`/non-bg `12359`, IoU
  `1.0`, MAE `1.0173`; evidence saved in `out/render_parity.json`.
- Limitations/alternatives recorded in `slop/LIBRW_SCENE.md` (third-wave
  section): per-atomic single MatFX coefficient/dual/UV matrix (mixed-material
  split deferred), env sampler LOD 0/no V flip, skin+MatFX combined pipeline
  not available in renderer (skin priority), no `.ifp`/ANPK loading.

## Core2 parity wave (`exp/librw-core2`, base `fd48cb6e`)

Status: **merged into branch `exp/librw-core2`** (owned core paths + new
`vine-city/experiments/librw-core2/**`; not yet merged to main).  Details and
alternative analysis: `slop/LIBRW_CORE.md` core2 addendum.

Closed / improved gaps from list above:
- **Geometry/strips**: full `buildTristrips`/`correctTristripWinding`/
  `generateTriangles` port; exact oracle comparison vs unmodified librw on 12
  synthetic + real Infernus/wheels geometries (`tristrip_oracle.cpp`);
  robust `GEO_TRISTRIP` / `MESH_TRISTRIP` expansion for geometry lacking a
  triangle list; `triangles_from_meshes` legacy alias preserved for renderer.
- **Raster/texture formats**: DXT2/DXT4 premultiplied alias behavior +
  optional unpremultiply helper; PS2 PSMCT32/24/16S + PSMT8/PSMT4 swizzled
  palette decode with CSM1/alpha; Xbox swizzle/DXT/C8888/C888/C1555/C555/P8;
  GL3 RGBA/BGR byte order + RGBA5551 + bottom-up row flip (incl DXT1); D3D9
  A8P8/G16R16/A16B16G16R16/L16 + support matrix/rejection of depth/float/
  cube; palette byte-order/alpha fixtures; texture `ref_count` + raw extension
  retention.
- **Image parity**: PNG Adam7 all passes/color types/bit depths, APNG default
  image, palette tRNS alpha, 16-bit high-byte handling; librw helpers
  `make_mask`/`apply_mask`/`remove_mask`/`extract_mask`/`compress_palette`/
  `unpalletize`/`palettize` (exact ColorQuant)/`convert_to32` and RGB565/
  A1555 conversions, verified against independent Python/Pillow expectations.
- **Object/core**: material duplicate reference refcounts, light/camera core
  `ClumpObjects` parse/write/old API, native geometry with WarDrum 16-bit
  BinMesh + VertexFormat + NativeData plugin roundtrip, stream writer padding/
  empty extensions/plugin copies/Unicode header edges.

Verification (commands in `slop/LIBRW_CORE.md` / experiment README):
- `librw-core2/run.py` → `verification.json ok=true` (11 checks).
- `librw-port/run.py` (`verification ok`, oracle compare ok), `librw-wire/run.py`
  (89 pass), `librw-plugins/run.py` (97 pass), `librw-scene/run.py` (43/43).
- `testbench/librw/run_parity.py --skip-build --skip-render` → `ok=True`,
  3673/3673 Infernus+wheels and 20317/20317 corpus checks.

Remaining gaps after this wave:
- PS2/Xbox native **writers** and multi-level PS2 fixtures; PSMZ/depth and
  non-C8888 PS2 palette formats; PS2/Xbox native **geometry instancing**
  (D3D8/D3D9/GL3/Xbox instance data buffers are exposed as raw NativeData /
  VertexFormat plugin metadata, not decoded into renderer vertex streams).
- Scene/renderer still use legacy `triangles_from_meshes` ordering by design;
  opcode/skin/MatFX/world streaming gaps remain as listed above.
- D3D9 depth/float/cube/volume conversion remains rejected (matches librw).
- PNG 16-bit precision/APNG frames remain out of canonical 8-bit scope.

## Third-wave integration completed (all six branches merged)

Merged commits on `exp/librw-port`:
- `eed76055` caps3 (`exp/librw-caps3` `011bdaa5`): real `#librw::scene` through Asset/Display caps, RGBA target/dest-alpha, Clock/Input; caps-scene **26/26** checks.
- `4251e78e` engine (`exp/librw-engine` `5e5cde97`): Engine/Driver/Device/Pipeline/plugin lifecycle facade; **61/61** checks, canonical golden byte-identical, scene facade parity.
- `a7045db6` oracle3 (`exp/librw-oracle3` `88262598`): scene parity runner, expanded data checks (Infernus+wheels 5250, corpus 27917), 10 GL3 fixtures incl skinned peds/MatFX env; scene wheels IoU 1.0, MAE ~1.007.
- `ffbdc570` world (`exp/librw-world` `a01b8cae`): IMG/IDE/IPL/DAT parsers, VC sector grid/cache/culling, real littleha cluster render; **30/30** checks.
- `3c2953db` scene3 (`exp/librw-scene3` `a63038dc`): typed plugin resolution, Skin/HAnim rigs+animation, MatFX dual, UVAnim time, extra colours/2dfx metadata, parsed lights/cameras, RGBA option; **66/66** scene checks; real player skin animation.
- `b7b3fd16` core2 (`exp/librw-core2` `14545325`): tristrips oracle parity, PS2/Xbox/GL3/D3D9 raster formats, DXT2/4, PNG Adam7/APNG-default/16-bit handling, image masks/palette/ColorQuant, material refcount, native geometry; **11** core2 checks + oracle diffs.

Integration fixes on merge:
- `d68e6857`: scene `with_rgba_target` helper + caps-scene uses opts_rgba (fix RGBA-device option overwrite after scene3), oracle `scene_render.vi` options include `rgba_target`; expanded integration gate list.

Final integration gate (`python3 vine-city/testbench/run_librw_port_tests.py`) result:
**14/14 suites PASS** (`librw_port_test_report.json ok=true`): core, core2, wire, scene, render, render2, plugins, caps, caps_scene, engine, world, oracle_data, oracle_scene, canonical_bench.

Remaining documented parity gaps to track (not blockers for VC PC assets):
- Per-material MatFX mixed-material binding in scene (renderer Atomic currently holds single env/dual/UV material state; scene preserves full per-material metadata), env LOD/V-flip differences vs GL3, combined skin+MatFX pipeline.
- Full-city GTA streaming/LOD/collision/water/sky/timecycle/weather and game-side effects beyond current curated world cluster; IDE/IPL/IMG core loaders done; geometry instance sharing (renderer Atomic owns Geometry).
- PS2/Xbox native writers / instance vertex stream decode / multi-level PS2 fixtures / PSMZ depth / non-C8888 palettes; PNG 16-bit precision/APNG extra frames; D3D9 depth/float/cube/volume conversion rejected (matching librw documented unsupported).
- Renderer performance fast path after feature additions (~20% canonical bench regression), tiled/parallel device backend not wired into engine.

## Core3 native-format parity wave (`exp/librw-core3`, base `c58abe3b`)

Status: **merged into branch `exp/librw-core3`** (owned librw core paths +
new `vine-city/experiments/librw-core3/**`, tiny documented fix in
`plugins/wire.vi`, core2 fixture/expectation updates).  Full details,
evidence, oracle commands and alternatives: `slop/LIBRW_CORE.md` core3
addendum and `experiments/librw-core3/README.md`.

Closed / improved gaps from previous remaining list:
- **PS2/Xbox native TXD writers** implemented in `texture/texture.vi` and
  dispatched by wire TXD writer; writer bytes match reference librw writer
  byte-for-byte across core3 and selected core2 PS2/Xbox/D3D fixtures.
- **PS2 multi-level/PAL4/palette formats**: newstyle multi-level C8888 and
  swizzled PAL8 verified vs oracle; version/header swizzle flags,
  PAL4/PAL8 old/new layouts, palette C1555 parse/metadata + documented
  rejection, C555/depth/PSMZ rejection, oldstyle multi-level level>0
  rejection (reference rasterLock OOB bug).
- **Xbox semantics**: compressed (DXT1/3/5) vs uncompressed header byte
  rules, C8888/C888/C1555/C555/PAL4/PAL8 metadata/decode, effective
  depth/hasAlpha, uncompressed writer byte roundtrip asymmetry documented;
  oracle verified DXT/PAL/C555/custom reject cases.
- **D3D9/GL3**: D16/D24/D32 depth reject, cube metadata/reject (oracle
  crash evidence), customFormat non-DXT reject, GL3 palette metadata/reject;
  documented reference d3dformat-ignoring/palette-overflow divergences (Vine
  keeps safe direct decoders for core2 supported formats).
- **Native instance/vertex-format decode**: `uninstance_native_geometry`
  decodes Xbox NativeData+VertexFormat, D3D8 fixed layout, D3D9 declaration/
  streams to canonical arrays with exact oracle hashes; PS2 VU1/pipeline-
  dependent conversion rejected with metadata retained.
- **PNG reference semantics**: `decode_png_librw` exact `readPNG` subset
  (16-bit/gray1-4 nil, 8-bit conversion/tRNS/palette/APNG/even pal4);
  extended `decode_png` retained; odd-width pal4 reference bug documented.

Remaining documented reference limitations after core3:
- PS2 native instance conversion requires PS2 VU1/PDS pipeline data/DMA
  fixups; only metadata parse is portable (no reference PMD/PDS decode).
  PS2 oldstyle multi-level >0 and PSMZ/depth/C555/C1555-palette conversion
  remain reference-unsupported/broken (metadata retained, decode rejected).
- Xbox uncompressed writer->reader asymmetry stays (reference writes effective
  native format into compression byte); PAL8/PAL4 decode matches one-byte-
  per-pixel reference layout, C888 corrupt bpp mismatch rejected.
- D3D9 depth/float/exotic d3dformat conversion nuances remain documented
  divergences; no volume/cube RW object model in librw core; D3D palette
  rasterToImage buffer overflow remains reference bug (Vine decodes palette
  correctly); GL3 compressed `rasterToImage`/palette reference rejects while
  Vine decodes GL3 DXT as extension.
- PNG 16-bit precision / APNG extra frames remain out of canonical 8-bit
  scope; exact reference nil/odd-width pal4 behavior documented/tested.
- Scene/renderer/world gaps unchanged (per-material MatFX mixed binding,
  full-city streaming/effects, performance/tiled backend).

## Fourth-wave completion and final parity audit

Merged:
- `ab38e4bf` scene4: per-material MatFX/UVAnim/dual/env state in renderer+scene, env mip LOD, combined skin+MatFX; scene 84/84; oracle wheels MAE 1.0173 -> 0.8856.
- `3bf9f3f9` world2: shared geometry instance render hook, fast DXT world texture path, streaming/culling/LOD; 666 placements/103 sectors/54 drawn/61 instances/0 copies at 640x360; 42/42 checks.
- `18a9ab52` oracle4: 17 deterministic GL3 corpus/scenario fixtures; 11-target scene parity runner; all pass (Infernus wheels IoU1 MAE0.8753, admiral/banshee IoU1, skinned peds IoU0.997, buildings IoU1).
- `16242bac` core3: PS2/Xbox writers + native instance decode + GL3/D3D9 format parity + PNG reference semantics; 9/9 core3 checks + oracle diffs.

Final gate: **15/15 suites pass** (`vine-city/testbench/librw_port_test_report.json ok=true`).
Final full oracle parity (`run_parity.py --skip-build --skip-render`): **ok=true**;
Infernus+wheels 5250/5250, corpus 27917/27917, 11/11 scene targets ok.
See `slop/LIBRW_PARITY_STATUS.md` for the consolidated final audit and
documented remaining librw-reference/game-side limitations.
