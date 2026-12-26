# LIBRW_SCENE — core DFF/TXD to RenderWare scene integration

Status: **implemented and verified** on branch `exp/librw-scene` (base
`d7c283bc`, all librw subsystems merged).  Owned new files:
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

## Experiment and evidence

Files: `vine-city/experiments/librw-scene/{infernus,smoke,tests}.vi`,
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

- MatFX: per-atomic single coefficient/fbAlpha; env map sampling in renderer
  has no derivative LOD (always mip 0) and samples V without gl3 shader's
  V flip; scene supplies camera-frame env matrix; `env_frame`/dual/bump/UV
  transform effects are parsed in metadata but not rendered.
- Skin/animation, HAnim, morph animation, UVAnim, 2dfx/UserData are not
  consumed by scene atomics; geometry target-0 only.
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
