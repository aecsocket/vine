# LIBRW_SCENE — core DFF/TXD to RenderWare scene integration

Status: **implemented and verified** on branch `exp/librw-scene` (base
`d7c283bc`, all librw subsystems merged) and extended on branch
`exp/librw-scene3` (base `fd48cb6e`, second-wave integrations merged) and
extended on `exp/librw-scene4` (base `c58abe3b`, third-wave merged; per-material
MatFX/UVAnim parity).  Owned new files:
`vine-city/librw/scene/{scene,texture,geometry,rwparse,clump,draw,report}.vi`,
`vine-city/librw/librw.vi` (+1 line `pub mod scene;`),
`vine-city/experiments/librw-scene/**`.  No other librw subsystem/reference/
asset files were edited.  Cross-links: `slop/HANDOFF.md` (architecture),
`slop/LIBRW_CORE.md`, `slop/LIBRW_RENDER.md`, `slop/LIBRW_PLUGINS.md`,
`slop/LIBRW_INTEGRATION.md`, `slop/ORACLE.md`.

## Goal / result

Replace the old `mesh_lib` adapter in renderer experiments with a real
library module that loads assets through the merged **core** subsystems
(`#librw::texture`/`raster`, `clump`/`geometry`/`material`, `plugins::matfx`
and plugins camera/light chunks) and produces `#librw::render` scene objects
(`Texture`, `Geometry`/`Material`/`Vertex`/`Tri`, `Atomic`, `World`,
`Camera`, `Light`, `Device` draw/export helpers).

The experiment renders Infernus+wheels 320×240 front34 using only the new
`#librw::scene`/`#librw::render` modules (verified import list contains no
`mesh_lib`), plus multi-asset smoke (`admiral`/`banshee`/`player`) and
mip-level/oracle verification.

## Public API (re-exported from `#librw::scene`)

Files are submodules, re-exported by `scene/scene.vi`.

### `scene/texture.vi`
- `TextureLevelMeta { index,width,height,source_size,alpha_kind,decode_ok,
  fnv1a32_canonical, fnv1a64_rgba }`, `TextureMeta { name,mask,source,
  platform,format,d3d_format,compression,filter_addressing,filter,
  address_u,address_v,width,height,source_has_alpha,source_levels,
  render_levels,alpha_kind,has_alpha,decode_ok,levels }`,
  `TextureSet { textures:Array[render::Texture], names, masks, metas }`.
- `load_txd_textures(&Buffer, len, source) -> TextureSet`: parses TXD via
  `texture::parse_txd`; decodes **every real TXD mip level** via
  `texture::decode_level`/`raster` into packed RW-order RGBA words and builds
  `render::Texture::from_levels` with real offsets/widths/heights; maps
  filter (1..6) and addressing (wrap/mirror/clamp/border), classifies alpha
  per level (level-0 kind -> renderer alpha_kind/has_alpha); computes 32-bit
  canonical FNV and 64-bit RGBA FNV hashes (matching librw oracle
  `decoded.rgba_hash`) on the converted words; only if a core texture has no
  decodable levels falls back to a 1×1 white placeholder (`decode_ok=false`).
  Never synthesizes mip levels.
- `merge_texture_sets(&a, &b)`, `empty_texture_set()`,
  `decode_core_texture(&src, &core_tex, source)`,
  `decode_embedded_native_texture(src, ChunkHdr, source)`,
  `canonical_word_to_rw` (canonical `0xAARRGGBB` -> RW `0xAABBGGRR`),
  `rw_word_to_canonical`, `map_filter`, `map_address`,
  `find_texture_index(&set, name, mask)` (delegates core material lookup).

### `scene/geometry.vi`
- `MaterialMeta` (color raw/rw, surface props, textured/name/mask/index/
  resolved, MatFX plugin/effect/coefficient/fb_alpha/embedded texture
  metadata), `GeometryMeta` (source, vertices/triangles/materials, raw/geo
  and renderer flags, lighting/modulate, UV set count/presence, normals/
  prelit, morph count, BinMesh flags/count/total indices/material indices/
  index counts, material triangle batch counts, skipped triangles, missing
  UV/normal flags, unresolved texture refs, MatFX counters).
- `convert_material(&src, &core_material, &tex_set)`:
  - material color in RenderWare byte order (`RGBA::to_stream_word`),
    surface props, textured flag;
  - real texture index resolution from core `material.texture_index`, with
    name/mask fallback; unresolved refs counted;
  - MatFX: reads `ID_MATFX` plugin payload via
    `plugins::matfx::read_matfx_material_chunk`; resolves embedded env
    texture chunk (`ID_TEXTURE` reference by name/mask against the merged
    dictionary, or embedded `ID_TEXTURENATIVE` raster decoded through core)
    into `render::Material.env_texture` and metadata; preserves filter from
    embedded reference.
- `convert_geometry(&src, &core_geometry, &tex_set, source) -> (render::Geometry, GeometryMeta)`:
  - vertices from target-0 positions/normals/UV set 0 (+ UV set 1 into
    `u2/v2` via `Vertex.with_uv2`), prelit colors canonical->RW, white
    default and zero UV/normal when data missing (clears corresponding
    renderer flags; reports `missing_uvs`/`missing_normals`);
  - renderer geometry flags preserve `GEOM_POSITIONS`, `GEOM_TEXTURED`
    (if UVs), `GEOM_TEXTURED2` (if 2nd UVs), `GEOM_NORMALS` (if normals),
    `GEOM_PRELIT` (if colors/flag), `GEOM_LIGHT`, `GEOM_MODULATE`; device
    `SHADE_SMOOTH/FLAT` remains caller/device option;
  - triangles use the core **geometry triangle list** (`Triangle.mat_id`)
    as authoritative winding and material assignment; BinMesh (`mesh_header`)
    metadata is converted/validated (material indices + index counts + mesh
    flags) and used as triangle source fallback when the list is absent
    (native geometry) or carries no material ids while BinMesh has multiple
    batches.  Triangle counts per material recorded;
  - material batch `tri.mat` indexes renderer materials in order; out-of-range
    indices clamp to 0.

### `scene/rwparse.vi`
- `CameraMeta`, `SceneCamera`, `LightMeta`, `SceneLight`,
  `matrix_to_m4(&core::Matrix)` (right/up/at/pos rows -> renderer columns).
- `parse_rw_cameras(src, len, &clump, width, height)`: re-walks clump
  light/camera wrapper chunks (core clump parser skips bodies), invokes
  `#librw::camera::read_camera_chunk`, converts frame LTM + view
  window/offset/near/far/fog/projection to `render::Camera::from_rw`.
- `parse_rw_lights(src, len, &clump)`: parses `ID_LIGHT` chunks through
  `#librw::light::read_light_chunk`; converts ambient/directional/point/spot/
  softspot with frame LTM position/direction into `render::Light`.
- `default_test_lights()` / `default_light_metas()`: ambient 0.4 + directional
  0.7 rotated 150° about X `(0,-0.5,-0.8660254)` (librw render oracle).

### `scene/clump.vi`
- `SceneConfig { width,height,hide_damaged,attach_wheels,wheel_frame,
  wheel_scale,wheel_dummy_names,enable_matfx,use_default_lights }`;
  `default_scene_config(width,height)` (hidden suffixes filtered, wheel frame
  `wheel_rim_l0`, scale 0.74, four wheel dummies, MatFX+default lights on).
- `AtomicMeta`, `Scene { world, textures, texture_metas, geometries,
  geometry_metas, atomics, atomic_metas, lights, light_metas, cameras,
  camera_metas, bounds_*, base/wheel/hidden/requested counts,
  wheel_geometry_index, default_lights_applied, unresolved_texture_refs,
  matfx_* counts }`.
- `load_clump_scene(&dff, len, &tex_set, &config) -> Scene`: arbitrary DFF/
  TXD pair; optional `_dam`/`_vlo`/`_lo` filtering; converts geometries,
  atomics with frame-LTM world matrices, MatFX pipeline selection (atomic
  `ID_MATFX` enable flag + per-geometry first env coefficient/fbAlpha;
  per-material env textures), lights/cameras or default test lights, bounds
  via core `compute_bounds`.
- `load_vehicle_scene(body_dff, body_txd, wheels_dff, wheels_txd, &config) -> Scene`:
  loads/merges body+wheels TXDs in one dictionary order, parses both clumps,
  filters hidden body atomics, selects configured wheel frame
  (`wheel_rim_l0`) geometry, scales via core `scale_geometry`, appends it and
  attaches atomics to configured wheel dummy frames via core
  `add_named_atomic` (flags 0x5); converts body/wheel geometries against
  their source buffers (MatFX refs resolve in the correct DFF buffer).
- MatFX pipeline: atomic-level `MatFX` data uses `env_texture: None` so only
  material-batch `env_texture` activates the renderer pipeline; coefficient/
  `fb_alpha` from the geometry's first resolved env effect; `apply_light=false`,
  `use_mat_color=false`, `env_color=white` (librw MatFX defaults).
- Generic loader uses `config.width/height` only for parsed RW camera
  conversion; vehicle loader parses camera/lights from the body DFF.

### `scene/draw.vi`
- `RenderOptions { width,height,clear_rgba,clear_mode,cull_mode,depth_func,
  shade_mode,fog_enable,alpha_test_enable,two_pass }`;
  `default_render_options(width,height,clear_rgba)` (cull back, depth LESS,
  alpha test GE/10, blend SRCALPHA/INVSRCALPHA, shade smooth, fog off,
  two-pass); `clear_rgba_from_rgb24(0xRRGGBB)`;
  `configure_scene_device(&dev,&opts)`.
- Cameras: `camera_look_at_focal`, `camera_look_at_fov`,
  `camera_for_view(center,radius,view_name,focal,near,far,w,h)` supporting
  `front34`/`rear34`/`top`/`clumpview`, `scene_front34_camera(&scene,...)`,
  `primary_camera(&scene,w,h)` (clump camera if present else front34).
- `matfx_env_matrix_for_camera(&camera)`: normal->env-UV matrix equal to
  librw gl3 default env frame (inverse camera frame * normal2texcoord) using
  `render::Camera.view`; `render_world_to_target` updates MatFX atomics'
  `env_matrix` for the camera before drawing.
- `build_scene_world(scene, include_base, include_wheels)` subsets;
  `render_world_to_target` (configure, reset stats, begin_camera, clear,
  `draw_world_two_pass` or `draw_world`, return stats);
  `render_world_atomics_to_target` (explicit per-atomic draws);
  `render_world_to_ppm` / `render_scene_to_ppm` /
  `render_scene_subset_to_ppm` (allocate linear color/depth/stencil targets,
  render, `Buffer.export_ppm`, free, return `RenderStats`).

### `scene/report.vi`
- `metadata_json(&scene) -> String`: compact JSON with schema
  `librw-scene/1`, per-texture/meta/level hashes (padded 16-hex 64-bit RGBA
  FNV + 32-bit canonical FNV), per-geometry/material/MatFX/BinMesh batch
  metadata, atomics, lights, cameras, bounds and counts.  Pure string
  builder, no host IO.

## Third-wave plugin/rig/UVAnim integration (`exp/librw-scene3`)

Owned additions/changes: `scene/rig.vi` (new), `scene/geometry.vi`,
`scene/clump.vi`, `scene/draw.vi`, `scene/report.vi`, `scene/scene.vi`,
`experiments/librw-scene/{plugins_synth.vi,skin.vi,run.py,verify.py,README.md}`.
No core/plugins/render/world edits.

### Wired functions / data

- **Typed plugin resolution**: loaders now parse with
  `plugins::wire::parse_clump_with_plugins_uv` and re-resolve filtered clumps
  with `resolve_clump_plugins`. `convert_geometry_resolved` /
  `convert_material_resolved` consume typed `ResolvedGeometry` /
  `ResolvedMaterial` records instead of raw plugin chunks
  (`convert_geometry`/`convert_material` remain for direct/synthetic callers
  and parse the same plugin types).
- **Skin + HAnim** (`scene/rig.vi`): `build_hanim_rigs` maps HAnim node IDs to
  frames via per-frame `ID_HANIM.id`, records frame/world bind LTMs, and
  builds `HAnimRig`s; `skin_palette_for_binding` uses
  `skin_compute_bone_palette(skin, hierarchy, atomic_world, false)` to map
  `inverseBind * boneWorld * atomic^-1` to `render::Skin` bone palettes.
  Geometry Skin plugin (new or old payload formats) or legacy atomic Skin
  vertices are quantized into 4×8-bit indices/weights on `render::Vertex`;
  atomic legacy Skin falls back to geometry Skin when present in loader
  conversion. `scene_set_rig_animation`/`scene_update_rig_time` sample HAnim
  keyframes at explicit times, update hierarchy matrices with Push/Pop/Local
  semantics, update atomic world matrices for atomics attached to hierarchy
  frames, and recompute palettes. Static bind pose seeds hierarchy matrices
  from frame LTMs so geometry renders in bind pose.
- **MatFX**: per-material env textures still live on `render::Material`;
  dual textures/blends are resolved from typed `MatFXMaterial` via the same
  embedded `ID_TEXTURE`/native decoder (including `resolve_matfx_plugins`
  records) and populated into first dual-material `render::Atomic.matfx`;
  metadata records env/bump/dual flags, dual name/mask/index/resolved,
  blend factors, UVAnim presence/channels and UV transform status. Env
  coefficient/fbAlpha remains first resolved env effect per geometry (known
  renderer single-atomic limitation, documented below).
- **UVAnim**: `load_uvanim_dictionary(&Buffer,len)` parses standalone
  `ID_UVANIMDICT`; `load_clump_scene_uv` / `load_vehicle_scene_uv` resolve
  material UVAnim channels against supplied dictionary.
  `scene_advance_uvanim(&scene, dt)` advances channel time, samples matrices
  with existing `uvanim::*`, and writes `render::MatFX.uv_transform`,
  `uv_base`/`uv_dual` plus promoting default pipeline to MATFX. Initial time
  0 is sampled at load.
- **Metadata**: `GeometryMeta` exposes skin counts/skinned vertices/legacy
  format, extra colours count/applied, UserData arrays, raw 2dfx/Breakable/
  Collision byte lengths, morph plugin, NativeData platform/length, vertex
  format; `MaterialMeta` exposes MatFX env/bump/dual/dual texture/blend/UVAnim/
  UV transform/UserData/Rights; `AtomicMeta` exposes legacy Skin, Rights,
  Visibility, UserData, skin palette count/rig index; `Scene` exposes rigs,
  skin/UVAnim bindings, clump UserData/Visibility, HAnim frame count,
  skin/legacy-skin atomic counts, UVAnim material/active counts. `report.vi`
  includes all new fields; schema `librw-scene/1` only extends with additive
  keys (existing verification parses old keys).
- **ExtraVertColour / prelit**: when core geometry has no prelit colors but
  ExtraVertColour count covers vertices, colors are mapped to RW vertex colors
  and `GEOM_PRELIT` is set (`extra_colours_applied=true`); missing UV/normal
  handling unchanged. Raw 2dfx/Breakable/Collision chunks never parsed as
  structured format (librw/VC do not parse DFF 2dfx; preserved as typed raw
  metadata).
- **BinMesh**: triangle list remains authoritative for winding/material IDs;
  BinMesh expansion fallback handles missing triangle lists (tested by
  synthetic skinned geometry with 0 triangles in STRUCT and 2 BinMesh
  triangles; `used_binmesh=true`, per-material counts match). With both
  available the triangle list/`Tri.mat` per-material batch rendering is used
  (metadata already verified against librw oracle).
- **Camera/light**: `SceneConfig.use_parsed_lights/use_parsed_cameras`
  (default true) gate parsed clump light/camera usage; default test lights
  only apply when no parsed lights or parsed lights disabled. Synthetic DFF
  light/camera scene test verifies point light radius/color/frame, perspective
  camera near/far/fog/window/offset and non-default-lights flag.
- **Render options**: `RenderOptions.rgba_target` (default false) calls
  `Device.set_rgba_target`, and `render_world_to_ppm` converts RGBA targets
  with `export_rgba_target_to_rgb888` before PPM export. `render_world_to_target`
  respects it; default RGB888 path unchanged (Infernus masks unchanged).

### Evidence (latest run)

Commands (`exp-librw-scene3`, release `hivm`):

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-scene/run.py
```

`run.py` -> **ALL CHECKS PASS: 66/66** (`out/verification.json ok=true`),
including all prior 43 checks unchanged plus:
- `plugins_synth`: 160×120 synthetic scene renders 2888 pixels with dual quad
  exactly `(0,0,255)` (1444 px), texture UV quad red/green; after
  `scene_advance_uvanim(&sc,0.5)` 1444 pixels differ; RGBA target renders;
  parsed 1 point light + 1 camera used (`default_lights_applied=false`);
  metadata flags all true; synthetic new/old Skin, legacy atomic Skin,
  BinMesh fallback and HAnim animation (`skin_static` 1444 px vs anim 1444 px,
  1900 pixels differ); old/legacy skin PPMs 1444 px; `plugins_synth.json`
  saved.
- `skin.vi` real `player.dff`: 1 rig / 1 binding / 24 bones / 25 frame HAnim
  entries; static render output 1364 px; reconstructed bind-local animation
  with one bone translated changes 2374 pixels (`skin_player.json`, PPMs).
- Smoke admiral/banshee/player: existing 3 assets render and metadata passes;
  player now verified with `rigs=1`, `skin_atomics=1`, `skin_bones=24`,
  `skinned_vertices=1153`, `hanim=25`; admiral/banshee MatFX counts 43/43 and
  18/18.
- Infernus+wheels vs corrected GL3 wheels oracle
  (`librw_render_infernus_wheels_front34.ppm`): bbox `[91,82,268,201]` both,
  non-bg 12359 both, IoU **1.0**, MAE **1.0173**/channel, 15.19% any diff
  (max 255 on edge/MatFX samples); saved in `out/infernus_comparison.json`
  and `out/render_parity.json`. Body-only vs front34 oracle unchanged IoU
  0.9148 / MAE 4.8423; vs corrected `mesh-tiled` reference IoU 1.0 / MAE
  4.428.

### Alternatives considered / rejected / deferred (third wave)

1. **Per-material splitting into multiple render geometries/atomics** to give
   mixed MatFX coefficients/dual textures/UV matrices separate atomic
   MatFX state (deferred): would require remapping geometry/atomic indices and
   changing oracle metadata counts for assets with mixed coefficients;
   Infernus/admiral/banshee materials share env coefficient/fbAlpha. Kept
   per-material metadata/env textures + first atomic coefficient/dual/UV
   binding and documented limitation. A future scene-level splitter can use
   `MaterialMeta`/UVAnim bindings without renderer changes.
2. **Adding per-material coefficient/dual fields to `render::Material`**
   (rejected for this branch): would change renderer public structs occupied by
   another subsystem; scene owns conversion and can split later if renderer
   owner adds material MatFX overrides.
3. **Binding Skin palette directly in scene loader by mutating frames**
   (rejected): keeps core clump immutable; rigs own copied hierarchy matrices
   and atomics own palettes. Static bind uses seeded frame LTMs rather than
   fake identity animation. Runtime API updates explicit time values (no host
   clock/thread state).
4. **Reusing `AnimInterpolator` mutable scalar state in rig** (avoided): rig
   stores its own `Animation` and samples at explicit `time` using
   `anim_sample_hanim`; avoids pointer/scalar-copy mutation pitfalls in linear
   structs and supports seeking to arbitrary times, not only increments.
5. **Encoding legacy atomic Skin by creating extra scene geometries**
   (rejected): instead loader detects legacy atomic Skin per geometry, passes
   it into geometry vertex conversion (weights/indices packed) and uses it as
   palette source when geometry has no plugin Skin; preserves geometry counts.
6. **Parsing DFF 2dfx/Breakable/Collision structured payloads** (deferred):
   librw/reVC do not define DFF 2dfx formats (VC uses IDE 2dfx); expose typed
   raw blobs/lengths and never crash on unknown chunk data.
7. **Adding MatFX V flip/derivative LOD inside renderer** (deferred to render
   owner; prior +Y flip experiment worsened oracle MAE): scene keeps camera
   env matrix and documents residual wheel-oracle MAE 1.0173/channel with
   exact coverage.
8. **Using reused `UVAnim` dummy animations when dictionary absent** (kept):
   `read_uvanim_material_payload` uses dummy identity initial frames; scene
   only binds when dictionary/animation channels exist.
9. **RGB888 vs RGBA target default**: kept RGB888 default to preserve existing
   golden outputs; `RenderOptions.rgba_target` opt-in tested on synthetic scene
   (opaque render; alpha destination semantics covered by render2 suite).

## Fourth-wave per-material MatFX/UVAnim parity (`exp/librw-scene4`)

Base `c58abe3b` (all third-wave integrations merged).  Owned changes:
`vine-city/librw/render/render.vi` (MatFX/material-batch parts only),
`vine-city/librw/scene/{geometry,clump,draw,scene}.vi`,
`vine-city/experiments/librw-scene/{per_material.vi,plugins_synth.vi,run.py,verify.py,README.md}`,
`slop/LIBRW_SCENE.md`; no core/plugins/reference/asset edits.

### Selected design: per-material override on render::Material (not atomic split)

- `render::Material` gains `matfx: Option[MatFX]` and `pipeline: Option[N32]`
  with builders `.with_matfx`, `.without_matfx`, `.with_pipeline`; existing
  `Material::new/with_texture/with_env_texture/with_surface` defaults stay
  `None` (inherit atomic `MatFX`/pipeline), so every existing render test and
  raw atomic caller keeps its old behavior.
- `MatFX` gains env builders `.with_env_color`, `.with_use_mat_color`,
  `.with_apply_light`, `.with_fb_alpha` (plus existing env/dual/UV/env-matrix
  builders).  `draw_geometry_into` resolves the effective pipeline/MatFX per
  material batch (per `Tri.mat` batch):
  - `None` override falls back to the atomic `MatFX` only for MATFX pipelines
    (legacy skin priority preserved).
  - `Some` override uses that material's env texture/coefficient/fbAlpha/
    envColor/useMatColor/applyLight/envMatrix, dual texture/blends and UV
    transform; an explicit `MatFX::none()` prevents atomic bleed.
  - Default/skin/matfx selection: per-material `pipeline` id is resolved via
    `Device.pipelines`; `PIPELINE_SKIN` still applies skinning, and a skin
    pipeline with a per-material MatFX override also runs MatFX (combined
    skin+MatFX) instead of dropping MatFX.
- Scene conversion (`convert_material_common`) now builds one override per
  material from the resolved core `MatFXMaterial` + UVAnim plugin: env
  coefficient/fbAlpha, default librw config `apply_light=false`,
  `use_mat_color=false`, `env_color=white`; dual texture + mapped RW blend
  factors; UVAnim transform flag/matrices.  Every geometry material is
  independent (no first-material coefficient/dual/env fallback).
- `convert_atomics` sets atomic `pipeline = MATFX` when the atomic plugin is
  enabled (or UVAnim exists) and any material override has an active stage;
  atomic `matfx` is a neutral fallback (`MatFX::none()`).  Skin atomics keep
  metadata pipeline `SKIN` and now combine with per-material MatFX in draw.
- `scene_advance_uvanim` updates each bound material's own `uv_base`/`uv_dual`
  (and promotes default-pipeline atomics to MATFX), rewriting the canonical
  scene geometry and every atomic/world copy referencing it.  `world_for_camera`
  refreshes camera-relative `env_matrix` on every material override (and legacy
  atomic MatFX) and copies only atomics with env overrides; all scene draw
  paths (`render_world_to_target`, `render_world_atomics_to_target`) use it.
- Env map sampling in the software rasterizer now computes perspective-correct
  env UV derivatives and samples through `compute_lod`/`sample_texture` (or
  `sample_texture_derivs` when env anisotropy > 1), matching GL3 stage-1 mip
  filtering.  The envColor formula was corrected to `max(preMaterialLit,
  clamp) * envColor` (previous code also multiplied by material color, wrong
  when `useMatColor=false`/non-white material colors).

### Evidence (latest run 84/84)

- `python3 vine-city/experiments/librw-scene/run.py` -> **84/84 PASS**
  (`out/verification.json ok=true`), including prior 66 checks plus:
  - `plugins_synth.vi` mixed-material DFF geometry (one geometry, 3 materials
    at env/dual/plain panels): rendered panels exactly `(0,0,90)` env blue
    (coefficient .5), `(0,180,0)` dual green (ONE/ZERO), `(180,0,0)` plain
    red, gaps clear; confirms per-material state in scene conversion + draw.
  - `per_material.vi` renderer tests: one geometry with six material batches
    and conflicting global atomic MatFX (magenta) renders per-material env
    applyLight `(0,0,39)`, env coefficient/envColor `(0,100,0)`, useMatColor
    `(0,223,0)`, dual `(0,0,200)`, plain `(200,100,50)` (no bleed), per-material
    UV transform four-quadrant colors; per-material fbAlpha `(0,100,0)` vs
    `(0,200,0)` and env matrices red/white/green `(255,0,0)/(255,255,255)/
    (0,255,0)`; combined skin+MatFX translated quad renders env blue at
    shifted location (old location clear).
  - Infernus+wheels vs corrected GL3 wheels fixture: exact bbox/non-bg 12,359,
    IoU **1.0**; MAE improved **1.0173 -> 0.8856**/channel (body-only oracle
    MAE **4.8423 -> 4.7886**); corrected mesh-tiled reference MAE 4.428 ->
    4.3816.
- `python3 vine-city/testbench/librw/run_scene_parity.py --runs 1` ->
  `ok=True`: wheels IoU 1.0 / MAE 0.8753, no-wheels IoU 0.9148 / MAE 4.7881,
  metadata 10/10.
- Regression: `librw-render/run_tests.py` **64/64**, `librw-render2/run_tests.py`
  **40/40**, `librw-caps-scene/run_tests.py` **26/26** (scene checksum updated
  to 128357165 and matches `librw-scene`), `librw-engine/run_tests.py` **61/61**
  (canonical golden byte-identical, scene direct/engine equal),
  `librw-render/run_bench.py` canonical golden byte-identical (`verification=True`).

### Alternatives considered / rejected / deferred (fourth wave)

1. **Split scene geometry into one render::Atomic per material** (rejected for
   this branch): would change atomic/geometry counts in oracle metadata and
   break metadata parity tests, require index remapping and duplicate shared
   geometry/skin state per batch, and multiply atomics for 44-material
   vehicles.  Extending `render::Material` with an optional per-material
   `MatFX`/pipeline override preserves all counts/metadata and keeps atomic
   fallback compatibility.
2. **Change `render::Atomic` / `MatFX` defaults for all callers** (rejected):
   old render/render2 tests and external callers rely on atomic-level MatFX;
   kept `Material.matfx=None` inheritance and neutral scene atomic fallback.
3. **Always apply atomic MatFX to scene materials when material override is
   absent** (rejected): caused first/atomic env bleed into plain batches; scene
   materials without MatFX keep `None` while atomic fallback is
   `MatFX::none()`, and mixed geometries still render correctly.
4. **Apply GL3 `1-v` flip to env sampler** (tested, rejected): with derivative
   LOD in place, flipping env V regressed Infernus+wheels oracle MAE 0.8856 ->
   1.6147 and body MAE 4.7886 -> 5.0714; direct V convention retained (matching
   existing base-texture/TXD orientation).  Derivative LOD was measurable and
   kept.
5. **Keep old envColor multiply by material color** (rejected): did not match
   gl3 `v_envColor = max(v_color, u_colorClamp) * u_envColor`; corrected and
   covered by per-material tests (current Infernus default white/applyLight
   false path was unaffected).
6. **Per-material `applyLight`/`envColor` config from DFF** (not applicable):
   DFF/matfx plugin stream carries only effect types/coefficients/fbAlpha/
   textures; `envMapApplyLight`/`envMapUseMatColor`/`envMapColor` are librw
   globals.  Scene uses librw defaults per material; renderer exposes per
   material fields/builders for callers.
7. **Combined skin+MatFX as a new pipeline kind** (deferred; implemented as
   orthogonal stages): a `SKIN` pipeline with per-material MatFX override runs
   both skinning and MatFX; public pipeline metadata remains `SKIN` (existing
   oracle/tests), no new registered pipeline id needed.  If later a distinct
   `PIPELINE_SKIN_MATFX` metadata kind is required, it can be added without
   changing this override path.
8. **Scene `enable_matfx=false` with UVAnim materials** (edge noted): UVAnim
   still promotes a geometry to MATFX; env/dual overrides are per-material
   and would also be eligible on that atomic.  Default config is true and
   Infernus/wheels/assets unaffected; a future config-gated strip can rebuild
   overrides if needed.

### Remaining limitations after fourth wave

- `envMapFlipU`/non-camera MatFX env frames still not represented in DFF
  material data; scene uses camera-relative env matrix per material.
- Per-material MatFX/pipeline state is optional override on renderer Material;
  legacy atomic-level MatFX remains for direct callers (scene uses neutral
  fallback; no first-material state).  No per-material bump-map pipeline.
- Texture/UVAnim channel transforms are sampled at explicit API time only; no
  implicit clock/thread/animation playback in library.
- Other documented gaps (mip/platform/raster formats, world streaming, full
  `.ifp` loading, tiled backend, etc.) remain as in earlier sections.

## Experiment and evidence

Files: `vine-city/experiments/librw-scene/{infernus,smoke,tests,per_material,plugins_synth,skin}.vi`,
`run.py`, `verify.py`, `README.md`, `out/**`.  Run:

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-scene/run.py
```

Latest run: **PASS 43/43** (`out/verification.json ok=true`).  Build/test
commands: `cargo build -q --release --bin hivm`; `run.py` invokes
`target/release/hivm <script> --lib vine-city/librw --lib hivm/hivm --headless`
for tests/infernus/smoke and then `verify.py`.

Evidence:
- `tests.vi`: scene load (16 textures, 49 levels, 13 geoms, 10 atomics = 6
  base + 4 wheel, 6 hidden/12 requested, 21 MatFX mats/resolved, bounds
  radius 3.13730359); real mip chain count/dims/sizes/offsets/hash verified
  on assembled renderer `Texture` data (hash of every RW word level equals
  metadata/oracle hash), MIPNEAREST sampling offsets, filter/address/alpha;
  material/BinMesh batch metadata (44 material metas, 2025 triangles, 44
  mesh batches); missing UV/normal synthetic conversion (`missing_uvs=true`,
  `missing_normals=true`, textured/normals flags cleared, no crash); RW
  camera chunk parse from synthetic clump (`near 0.5/far 200/fog 100`, eye
  z=5) and explicit focal/FOV camera helpers.
- Metadata vs oracle `librw/fixtures/librw_oracle_infernus_wheels.json`:
  all 16 textures (5 Infernus + 11 wheels), 49 mip levels match level count,
  width/height, raw byte size, alpha kind and 64-bit RGBA hash; all 12 body
  geometry material/BinMesh batch + wheel geometry metadata matches
  (vertices 2542, triangles 2025, materials 44); base visible atomics match
  oracle after `_dam`/`_vlo`/`_lo` filtering; 4 wheel atomics attached to
  wheel dummies; 21 MatFX materials resolve `infernus86speca` env texture
  coefficient 0.3, fbAlpha false; bounds match verified `librw-port` expected
  (min `(-1.35936618,-2.68411183,-0.61971736)`, max
  `(1.3593154,2.8181076,0.686058521)`, radius `3.13730359`).
- Infernus+wheels 320×240 front34 (`out/infernus_wheels_front34.ppm`):
  non-bg 12,359, bbox `[91,82,268,201]`, unique colors 2,397; vs corrected
  `mesh-tiled/screenshots/front34.ppm` non-bg IoU **1.0**, same bbox/count,
  MAE 4.428/channel (16.07% any diff; differs mainly due MatFX env-map
  enablement and RenderWare byte order vs legacy reference); vs old
  no-MatFX `librw-render` render IoU 1.0, MAE ~1.14.
- Body only (`out/infernus_nowheels_front34.ppm`): non-bg 11,983, bbox
  `[91,82,268,201]`; vs librw GL3 oracle fixture
  `librw_render_infernus_front34.ppm` non-bg IoU **0.9148**, MAE
  **4.8423**/channel, 16.8% pixels any diff (oracle is raw unprocessed clump
  with hidden atomics/GL3 raster/mips; Vine is corrected filtered clump with
  real TXD mips/MatFX camera env matrix).  Camera env matrix improved MAE
  from 5.038 (identity env matrix) to 4.842; MatFX still adds ~0.7 vs no-MatFX
  (4.14) likely due renderer env sampler using LOD 0 / no V flip convention
  and coverage/raster differences.
- Wheels-only (`out/infernus_wheels_only_front34.ppm`): 2,443 non-bg,
  bbox `[93,96,249,187]`, 346 colors; full coverage mask equals body ∪
  wheels-only exactly (`full_mask == now_mask | wheels_mask`).
- Smoke (`admiral` 7 tex/24 geom/12 atomics, 3,001 non-bg; `banshee`
  6/16/8, 2,765 non-bg; `player` 1 texture with 9 mip levels/1/1, 1,219
  non-bg): all metadata/refs resolved, no unresolved texture refs; fallback
  to loose infernus/wheels pairs if `/tmp/opencode/librw_corpus` is absent.

## Architecture constraints honored

- **Library only**: `vine-city/librw/scene/` takes caller-owned `&Buffer`
  bytes and returns values; it never reads files/`&IO`.  Experiments use
  `Buffer::from_file` and `Buffer.export_ppm` only.
- **Generic memory**: textures are immutable `Blob`s frozen from linear
  host `Buffer`s; no shared mutable state, no `Arc<Mutex>`, no VM atomics,
  no process/domain, no thread/worker assumptions, no hardware raster/GPU.
- **Lifetime/ownership**: `Scene` owns renderer values (`render::Texture`
  blobs are immutable); source DFF/TXD buffers are only borrowed during
  load/conversion and can be freed afterward; no raw `&IO` reaches librw.
- **Linear render path**: Device writes caller-owned linear color/depth/
  stencil buffers; capture/export is a host Buffer helper.

## Alternatives considered (including rejected/deferred)

1. **Use BinMesh strip expansion as primary triangles** (tested, rejected
   for cull-back correctness): core `triangles_from_meshes` expansion of
   `MeshHeader.flags=1` matched the geometry triangle list's 110/110 wheel
   triangle sets and material assignment, but 58/110 wheel triangles and
   ~half of body/vehicle triangles had opposite winding relative to vertex
   normals/triangle list (degenerate-strip parity across multiple strip
   runs).  With `CULL_BACK` this dropped wheel coverage (12,076 vs 12,359
   non-bg) and painted holes; oracle GL3 uses cull none so it masks this.
   Selected: use authoritative geometry triangle list for winding/material
   ids (matching legacy verified reference) and keep/verify BinMesh batch
   metadata + explicit material assignment/tri counts; fall back to BinMesh
   expansion for missing/native triangle lists or all-zero material ids.
   A future native-strip renderer needs per-strip winding correction.
2. **Synthesize mips (`texture_with_mipmaps`) like old adapter** (rejected):
   old adapter decoded level 0 and generated chains for textures with
   `num_levels>1`; new loader decodes all real TXD levels (7/8 for Infernus)
   and keeps wheels at 1 level.  Oracle metadata hashes/sizes confirm exact
   parity; no invented levels.
3. **Enable MatFX by default vs disable** (explored): enabling MatFX matches
   librw oracle semantics (atomic plugin enable + embedded env texture
   resolution + env map shader) and renders body with env map; oracle MAE vs
   no-MatFX was slightly lower due remaining env-sampler differences (LOD 0/
   flip/GL raster).  Kept `enable_matfx: true` in `SceneConfig` with option
   to disable; metadata records MatFX resolution.
4. **Modify renderer `sample_env_opt` to flip V or compute derivative LOD**
   (deferred): changing/adding renderer behavior belongs to render owner;
   scene computes camera-relative `env_matrix` (matching librw inverse camera
   frame * normal2texcoord) and passes it via atomic MatFX; an attempted +Y
   flip variant increased oracle MAE (5.09 vs 4.84) so reverted.
5. **Edit core modules** (avoided): no core edits needed; core clump skips
   camera/light bodies, so scene re-walks clump chunks using core stream and
   plugins camera/light readers rather than changing `clump/clump.vi`
   (documented gap remains that core Clump itself still only records frame
   indices).  A temporary core `triangles_from_meshes` cyclic order tweak was
   reverted as non-essential (same winding).
6. **Store source Buffer references in Scene / parse lazily at draw** (
   rejected): linear ownership forbids retaining caller buffers; all source
   offsets (MatFX refs, embedded textures, geometry/material/plugin data) are
   consumed during load into renderer values/Blobs/metadata strings.
7. **Per-material MatFX coefficient in renderer** (deferred): renderer
   `Atomic` carries one `MatFX` parameter block; scene uses first resolved
   env effect coefficient/fbAlpha per geometry (all Infernus MatFX effects
   share 0.3/false).  Extending renderer material with env coefficient/fb
   alpha or using multiple geometry splits would be needed for mixed-effect
   geometry.
8. **Map camera-relative MatFX env matrix at load time** (rejected because
   camera is chosen after load): computed in `draw` per camera; direct
   `render::draw_world*` callers keep whatever `env_matrix` they set
   (default normal2texcoord).  Non-camera env frames (`MatFXEffect.env_frame`)
   are not stored in material stream and default to camera frame.
9. **Full plugin integration in core stream readers** (not done; outside
   scene ownership): scene directly parses `ID_MATFX` plugin chunks and
   camera/light chunks with plugins helpers; skin/HAnim/UVAnim/2dfx/UserData
   are retained in core metadata/plugins but not wired into renderer atomics
   (skin pipeline hook exists; scene uses `Skin::empty()`), noted as next
   integration step.
10. **JSON output via host File writer inside library** (rejected for
    library): `metadata_json` returns String; experiment (`File::create`)
    writes it, preserving library no-IO rule.  Structured metadata lives in
    public structs, JSON is a serialization helper.

## Limitations / open questions

- MatFX: third-wave per-atomic single coefficient/fbAlpha/dual/UV limitation
  is **fixed in fourth wave** (`exp/librw-scene4`): per-material overrides on
  `render::Material` carry env/dual/UV state per triangle batch; env sampling
  now uses derivative mip LOD (direct V convention; 1-v flip rejected as it
  regressed oracle MAE); scene supplies camera-relative env matrix per
  material; UVAnim base/dual matrices update the bound material.  Bump map
  pipeline remains unimplemented (metadata only). Geometry target-0 only
  (morph animation not played).
- Skin/HAnim: rigs expose explicit-time update API and clean bind/legacy/new/
  old Skin conversion; HAnim `Push/Pop/Local` matrices and attached-frame
  atomic world updates implemented, but animation database `.ifp`/ANPK
  loading and combined skin+MatFX material pipeline (renderer one pipeline
  per atomic; skin takes priority) remain deferred. Runtime atomic world
  updates for skinned bones recompute palettes; non-node parent animation
  dependencies rely on caller-supplied hierarchy frames.
- Camera/light parsing covers clump camera/light chunks and converts to
  render types; light frame LTM handling for old (<0x30300) light angle is
  in plugins; camera view/projection uses render `from_rw`; no world sector
  culling/LOD (renderer world loop draws all visible atomics).
- Mip filtering/rendering uses renderer's sampler (bilinear/mip chain);
  texture format coverage inherits core raster (PS2/Xbox/exotic formats not
  decoded; TXD with no decodable level becomes 1×1 placeholder).
- Renderer target RGB888 lacks destination alpha (renderer owner limitation);
  PPM export generic.
- Smoke fallback only exercises infernus/wheels loose assets when corpus is
  entirely absent; partial corpus missing one asset skips that asset.
- Oracle diff vs GL3 includes hidden raw atomics/higher coverage and
  rasterizer/mip differences; structural coverage vs corrected reference is
  exact (IoU 1.0).

## Next experiments

1. Wire Skin/HAnim/UVAnim plugin data into scene atomics (pipeline skin/
   matfx hooks), and parse/emit camera/light core objects natively.
2. Fix renderer MatFX env sampler (derivative LOD + gl3 V flip) and verify
   oracle MAE improvement; compare per-material MatFX coefficients.
3. DFF/TXD stream writers roundtrip through scene metadata; multi-DFF scene
   assembly (e.g. wheels + body + props) and world-sector visibility/LOD.
4. More corpus extraction (skinned peds, MatFX/UVAnim/2dfx/world TXDs) with
   oracle multi-pair GL3 captures and scene smoke fixtures.
5. Tiled/parallel software backend behind the same scene/Device draw seam.
