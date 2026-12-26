# LIBRW_PLUGINS — World, camera, light, animation and plugins port

Status: **implemented and tested** on branch `exp/librw-plugins` (based on
skeleton `9f7f34a9`).  Worktree:
`/var/home/boris/Projects/worktrees/vine-city/exp-librw-plugins`.

Cross-links: `slop/HANDOFF.md` (authoritative architecture decisions),
`slop/VINE_TILED.md` / `slop/MEMORY.md` (linear Buffer/Blob), `slop/MESH.md`
(core DFF/TXD parser history), `slop/DISPLAY.md` (capabilities/display).
Owned files only:

- `vine-city/librw/world/world.vi`
- `vine-city/librw/camera/camera.vi`
- `vine-city/librw/light/light.vi`
- `vine-city/librw/animation/{animation,anim,hanim,skin,morph}.vi`
- `vine-city/librw/plugins/{plugins,math,stream,registry,userdata,matfx,uvanim,geoplg,gta}.vi`
- tests/docs: `vine-city/experiments/librw-plugins/{main.vi,run.py,README.md}`

No edits were made to `base/stream/geometry/clump/material/texture/raster/
image/render/immediate`, root `librw.vi`, or reference clones/assets.

---

## Architecture compliance

- All parsing, interpolation, lighting/culling/camera/plugin logic is **Vine
  code**.  Host memory is only the existing generic linear `Buffer` and
  immutable `Blob`; `ByteWriter` stores little-endian bytes in a Vine `List`
  and materializes them into a `Buffer` via `write_u32s` (no host RW logic).
- No raw `&IO`, processes/domains, `Arc<Mutex>`, VM atomics/refcounts, or
  thread/worker assumptions in the library modules.
- No shared mutable aliasing: API functions take `&Buffer` byte views or
  owned/extendable structures; world links use **opaque IDs** and owned
  descriptors rather than mutable pointer graphs.  Buffers are linear; code
  avoids holding two overlapping mutable chains.
- Modules do not depend on the core agent's object/stream types yet:
  `plugins/stream.vi` works on `(buffer, start, end)` slices and a local
  `ChunkHdr`; `plugins/math.vi` provides local `Vec2/Vec3/Mat4/Quat/Plane/
  Sphere/BBox/RGBA` using RenderWare's row-vector matrix conventions.

### Expected core interfaces / integration notes

- **Stream/core objects**: replace/import `plugins/stream` helpers with the
  core `RwStream`/chunk implementation once stabilized (same byte-slice
  bounds and RW chunk layout; `UnpackVersion`/`PackLibraryID` already match
  librw).  Plugin registration helpers return librw-compatible byte offsets
  and mark stream/rights/always metadata; concrete payload codecs are typed
  functions here.
- **Geometry/Material/Atomic/Frame**: call typed decoders from core object
  read/write callbacks using the plugin IDs and registration helpers:
  - Geometry: Skin (`read/write_skin_payload`), BinMesh
    (`read/write_mesh_payload`), NativeData (`read/write_nativedata_payload`),
    VertexFormat (`read/write_vertexfmt_payload`), MatFX effect flag (if
    attached), ExtraVertColour, UserData (`read/write_userdata_chunk`).
  - Material: MatFX (`read/write_matfx_material_chunk`; embedded ID_TEXTURE
    ranges must be decoded by core `Texture::streamRead`), UVAnim
    (`read/write_uvanim_material_payload`), UserData, MaterialRights.
  - Atomic: legacy Skin (`read/write_legacy_skin_payload`), MatFX atomic flag,
    AtomicRights, Visibility plugins, UserData.
  - Frame: NodeName (`read/write_nodename_payload`), HAnim
    (`read/write_hanim_plugin_payload`), Visibility frame, UserData.
  - Camera/Light/Texture: Camera/Light streams (`read/write_camera_chunk`,
    `read/write_light_chunk`), UserData extension data.
- **Animation**: core frame hierarchy supplies local/world `Mat4` LTMs
  (`mat_compose(parent, local)` = parent * local in RW convention); HAnim
  update takes `root_parent_ltm`; Skin palette takes an `HAnimHierarchy` and
  atomic world matrix.  UVAnim material update returns `(uv0, uv1)` matrices
  that the renderer/MatFX UV-transform path consumes.
- **Camera/Device**: `Camera.frame_buffer`/`z_buffer` are generic `RasterRef`
  descriptors (`present,width,height,format,id`), not core raster internals.
  `camera_begin_update/end_update/clear/show_raster` append
  `CameraDeviceCommand` records (`Kind`, camera/frame id, raster refs, view
  matrix, clear color/mode, flags) for the core `Device`/renderer to consume.
- **World**: `World` stores owned descriptors keyed by stable `N32` IDs for
  atomics/clumps/lights/cameras; core can replace IDs with its handles or
  map IDs to core objects.  World culling/enumeration take `&Array[Mat4]`
  frame LTMs.  Sector stream format is documented below; GTA VC world
  loading is IPL/IDE text (not yet ported), so this stream is a Vine-defined
  RW-chunk-compatible format for synthetic/core use until IDE/IPL integration.

---

## Implemented APIs and formats

### `plugins/math.vi`
Local value types and math: `Vec2/3/4`, `RGBA`, `RGBAf`, `Quat`, `Mat4`
(RW right/up/at/pos), `Plane`, `Sphere`, `BBox`; vector/quat/matrix/bbox
helpers.  Server-free `sin/cos/tan/atan/atan2/asin/acos` (range-reduced
Taylor; accuracy verified ~1e-4 max test tolerance, typically <1e-6),
`floor/ceil/clamp/lerp`.  `mat_mult(a,b)` matches librw `Matrix::mult(a,b)`
(src1 then src2); `mat_compose(parent, local)` = `mat_mult(local, parent)`;
`mat_from_quat` matches `Matrix::makeRotation(Quat)`.

### `plugins/stream.vi`
Chunk IDs for core/toolkit/world/GTA plugins; `unpack_version`,
`unpack_build`, `pack_library_id`; bounds-safe `ld_u8/u16/i16/u32/i32/f32`;
`ChunkHdr`/`read_chunk_hdr`/`find_chunk`; `read_cstr`;
`parse_extension` -> `Array[RawChunk]`; `ByteWriter` (`w_u8/u16/u32/i32/f32/
bytes/pad/cstr/chunk_hdr`, `writer_to_buffer`).

### `plugins/registry.vi`
Data-oriented port of `rwplg.h`/`plg.cpp`:
- `PluginList` with 8-byte aligned extension offsets, `register_plugin`,
  `register_stream`, `set_stream_rights_callback`,
  `set_stream_always_callback`, `get_plugin_offset`,
  `stream_get_size_for`, `always_callback_ids`, `rights_callback_ids`.
- `PluginObject` word slots with `plugin_get_u32`/`plugin_set_u32`.
- `extension_chunks` scans an ID_EXTENSION window, reporting
  registered/read/always status per chunk and skipping unknown IDs by length.

### `plugins/userdata.vi` (ID_USERDATA 0x11F)
Payload layout matches librw: `i32 numArrays`; each array: `i32 nameLen`
(includes NUL), name bytes, `u32 datatype` (`NA/INT/FLOAT/STRING`), `i32
numElements`, data (int32/f32/stringLen+bytes).  API: `UserDataExtension`,
`userdata_new/add/remove/count/find/get`, `read_userdata_chunk`,
`write_userdata_chunk`, `register_userdata_plugin`.

### `plugins/matfx.vi` (ID_MATFX 0x120)
- Overall types `NOTHING/BUMPMAP/ENVMAP/BUMPENVMAP/DUAL/UVTRANSFORM/
  DUALUVTRANSFORM`; `matfx_set_effects` fills the two FX slots like
  `MatFX::setEffects`; accessors for bump/env/dual/UV matrices; config struct
  mirrors `envMapFlipU/ApplyLight/UseMatColor/EnvColor`.
- Material payload parse/write exactly follows librw: `u32 type`, then per
  slot `u32 fxType` + bump (`f32 coef`, texture flags+ID_TEXTURE chunks),
  env (`f32 coef`, `i32 fbAlpha`, texture), dual (`i32 src/dst blend`,
  texture).  Embedded ID_TEXTURE chunks are stored as `(chunk_start,
  chunk_end)` ranges into the source `Buffer` and copied verbatim on write;
  core texture code decodes them.  Verified byte-exact against infernus.dff.
- Atomic payload = 4-byte enable flag (`read/write_matfx_atomic_chunk`).
- Registration helpers for atomic/material lists.

### `plugins/uvanim.vi` (ID_UVANIMATION 0x135, ID_UVANIMDICT 0x2B)
- Interpolator IDs 0x1C0 linear, 0x1C1 parameter.  Dummy animation helper
  and case-insensitive dictionary lookup (`uvanim_dict_*`).
- Dictionary stream: `ID_UVANIMDICT` -> `ID_STRUCT` (`i32 count`) + repeated
  `ID_ANIMANIMATION` chunks; parse/write implemented.
- Material payload: plugin payload starts with nested `ID_STRUCT` (`u32 mask`
  + up to 8 × 32-byte names).  Parse creates channels and resolves names
  through the dictionary or creates dummy animations; write preserves mask
  and names; `uvanim_material_size` matches librw `getSizeUVAnim`.
- Runtime: `uvanim_exists`, `uvanim_add_time` (reset at duration),
  `uvanim_apply_update` samples each channel node (using
  `nodeToUVChannel`) and returns `(uv0, uv1)` affine matrices; param matrix
  matches `uvAnimParamApplyCB` rotation-about-(0.5,0.5) + scale/skew/
  translate.
- **Deviation**: dummy animation UV frames are initialized to identity
  (librw leaves malloc memory uninitialized; identity avoids degenerate zero
  scale when a dictionary is absent).

### `animation/anim.vi`
- `Animation` with `interp_id/num_frames/flags/duration/frames[]/
  uv_name/node_to_uv_channel`.  `AnimKeyFrame` stores `time, quat(x,y,z,w),
  trans, uv[6], prev index`.
- Stream parse:
  - Modern payload: `u32 0x100`, `u32 interpId`, `u32 numFrames`, `u32 flags`,
    `f32 duration`; HAnim frames `time, quat, trans, prev/36` (36-byte
    HAnim keyframe); UV frames custom `i32 pad, name[32], channel[8]` then
    `time, uv[6], prev index`.
  - Legacy HAnim payload (`streamReadLegacy`): `numFrames, flags, duration`,
    frames `quat(conj), trans, time, prev/36`.
  - Full `ID_ANIMANIMATION` chunk read/write helpers.
- Interpolation: HAnim slerp+lerp; UV linear; UV param with shortest angular
  delta for theta; `animation_find_pair` (block layout of `num_nodes`
  frames per key), `animation_num_nodes` ported from librw prev-chain count;
  portable `AnimInterpolator` (`create/set_anim/add_time/sample_hanim`).

### `animation/hanim.vi` (ID_HANIM 0x11E)
- `HAnimHierarchy` (flags, num_nodes, max_key_size, matrices, node info
  id/index/flags/frame, parent frame/hierarchy, interpolator),
  `HAnimData {id, has_hierarchy, hierarchy}`.
- Create/index lookup by id/frame; attach by id against per-frame id array;
  `hanim_set_anim`, `hanim_add_time`; `hanim_update_matrices` ports the
  stack PUSH/POP algorithm and RW matrix composition.
- Frame plugin payload `0x100, id, numNodes, [flags, maxKeySize, per node
  id/index/flags]`; read/write and `hanim_plugin_size` (version/streaming
  rules including 0x35000 empty suppression).

### `animation/skin.vi` (ID_SKIN 0x116)
- `Skin` data: bones/used bones/weights, used bones, inverse bind matrices
  (`Mat4`), per-vertex 4 indices + 4 f32 weights, split-mesh RLE data
  (`boneLimit/numMeshes/rleSize/remapIndices/rleCount/rle`), legacy flag.
- Geometry payload parser/writer:
  - old format (`header[1]==0`, old streams): `u8 bones, u8 0, u8 0, u8 0`,
    indices (4 bytes/vertex), weights (16 bytes/vertex), per-bone
    `0xdeaddead` skip + 64-byte inverse matrix; recomputes
    `findNumWeights/findUsedBones`.
  - new format: `u8 numBones, numUsedBones, numWeights, 0`, used bones,
    indices, weights, inverse matrices, split data header + packed
    `remapIndices`, `RLEcount` pairs, `RLE` pairs.
- Legacy atomic payload (`numBones, numVertices, indices, weights, per-bone
  id/index/flags + inverse matrix`), `LegacySkinResult` exposes node table.
- Helpers: `skin_find_num_weights`, `skin_find_used_bones`,
  `skin_get_influence`, `skin_split_data_size`.
- Renderer hook: `skin_compute_bone_palette(skin, hierarchy, atomic_world,
  local_space)` returns per-bone `invBind * boneWorld` (with optional
  `atomic_world^-1` composition matching librw GL3 `uploadSkinMatrices`).

### `animation/morph.vi`
`MorphTarget` struct, bounding-sphere calculation, position/normal blend,
multi-target weighted evaluation helper.

### `light/light.vi`
- Types `DIRECTIONAL=1, AMBIENT=2, POINT=0x80, SPOT=0x81, SOFTSPOT=0x82`;
  flags `LIGHTATOMICS/LIGHTWORLD`; `Light` fields frame/world/clump, radius,
  RGBAf color, `minus_cos_angle`, added inner cone `inner_cos_angle` (hook
  metadata only; RW stream has one cone), private grayscale flag.
- APIs: create/set frame/flags/radius/color/angle/cone/inner angle;
  `read_light_payload/chunk`, `write_light_chunk` with modern
  (`>=0x30300`) `-cos` and old `tan` conversion.
- `LightingState` (`WorldLights` equivalent) and `LightingRenderHook`
  (`kind, color, direction, position, radius, minus_cos_angle,
  inner_cos_angle, specular`); `light_build_renderer_hooks`,
  `light_evaluate_vertex` reference contribution helper.

### `camera/camera.vi`
- `Camera` (frame/world/clump ids, viewWindow/offset, near/far/fog,
  projection, viewMatrix, zScale/zShift, 6 frustum planes with RW closest
  flags, 8 corners, frustum BBox, generic frame/z buffer `RasterRef`, optional
  dev matrices).
- `camera_sync` ports view matrix/projection, perspective and parallel frustum
  construction and plane/bbox setup; `camera_calc_z_shift_scale`; setters;
  `camera_set_fov`; `camera_frustum_test_sphere` (`OUTSIDE/BOUNDARY/INSIDE`
  per RW) and robust bbox AABB-vs-plane test (`camera_frustum_test_bbox`,
  `camera_bbox_fully_inside`).
- Stream `ID_CAMERA` + `ID_STRUCT` 32-byte CameraChunkData read/write.
- Device hooks append `CameraDeviceCommand` records (`BEGIN_UPDATE`,
  `SET_VIEW_MATRIX`, `CLEAR`, `SHOW_RASTER`, `END_UPDATE`) with clear
  flags/colors and generic raster refs — no mutable device state in Camera.

### `world/world.vi`
- Runtime: `World` config (GTA defaults 80×80, origin (-2400,-2000), 50×50
  sector size), `WorldSector` (grid x/y, id, name, flags, BBox, atomic/light
  id lists, collision planes, LOD parent/distance/children, visibility),
  `WorldAtomic` (frame/geometry ids, flags/normals, local/world bounding
  spheres, clump/sector ids, ordering bucket/sort bias, render callback
  metadata, link state), `WorldLight`, `WorldClump`, `WorldPluginData`.
- Add/remove atomic/clump/light/camera, add atomic to sector, set order,
  sector bounds/LOD, grid index/world lookup helpers, sector lookup by id/
  grid.
- Lighting: `world_enumerate_lights_atomic` (ambient sums, directional only
  with normals/flags, local sphere intersection, max caps; uses frame LTMs
  for light pos/atomic sphere) and `world_enumerate_lights_all` (im3d
  variant), returning `LightingState`.
- Traversal/culling/visibility: `world_scan_sector_poly` convex polygon
  scan to sector IDs (cell-center sampling), `world_visibility_cull` returns
  visible sectors/atomics, offscreen atomics, visible lights, LOD decisions
  and bucket/depth render items sorted by `world_order_render_items`
  (road/opaque/LOD/alpha; alpha far-to-near).
- LOD hooks: `sector_lod_decision`, `world_lod_for_sector` (`lod_parent`
  used past `lod_distance`), children list.
- Streaming layout (documented in file; ID_WORLD 0x0B):
  - `ID_STRUCT` 56 bytes: `flags, numSectors, cols, rows` u32,
    `originX, originY, sectorSizeX, sectorSizeY` f32, `bbox inf/sup` 6 f32.
  - `ID_ATOMICSECT` (0x09): `ID_STRUCT` header 56 bytes: `id, nameLen,
    flags, bbox inf/sup (6 f32), numAtomics, numLights, lodParent (i32),
    lodDistance (f32), numLodChildren`; then name bytes, each atomic 48 bytes
    (`id, frame(i32), geometry(i32), flags, localSphere(4f), worldSphere(4f)`),
    light IDs u32[], LOD children u32[].  Sector grid x/y derived from id.
  - `ID_PLANESECT` (0x0A): `ID_STRUCT`: `sectorId, numPlanes`, then per plane
    `normal xyz f32, distance f32, flags u32` (20 bytes).
  - `ID_EXTENSION` (0x03): raw world plugin chunks copied into
    `World.plugins` and re-emitted losslessly.
  - Reader/writer: `read_world_chunk`, `write_world_chunk`,
    `world_stream_get_size`.

### `plugins/geoplg.vi`
- **BinMesh / MeshHeader** (`ID_MESH` 0x50E = `rwID 0x50E`): header `flags,
  numMeshes, totalIndices` u32; per mesh `numIndices u32, matIndex i32`; then
  indices as u32 for non-native or u16 for native/War Drum with data; native
  no-data leaves index table empty.  `read/write_mesh_payload`,
  `mesh_payload_size`, `mesh_header_guess_num_triangles`, registration.
- **NativeData** (`ID_NATIVEDATA` 0x510): raw preservation + platform probe
  matching librw's header/libid check (`PLATFORM_D3D8` etc, fallback WDGL);
  `read/write_nativedata_payload`, registration.
- **VertexFormat** (`ID_VERTEXFMT` 0x511): u32 format read/write,
  `vertex_fmt_make` and `vertex_fmt_stride` port including size table
  `{0,1,2,2,4,4}`, registration.
- **GTA VC collision model**:
  - `.col` file: `COLL` header (`u32 ident 0x4C4C4F43, u32 size`), payload
    `name[24] + CColModel` (`size` includes 24-byte name).  `ColEntry`
    parser `parse_col_file`/`write_col_file` (multiple entries).
  - `CColModel`: bounding sphere (4f), bounding box (6f), spheres
    (`i16 count + pad`, each 20 bytes: radius, center, surface/piece),
    lines (`i16 + pad`, 24 bytes each), boxes (`i16 + pad`, 28 bytes each),
    vertices (`i16 + pad`, 12-byte float xyz on VC PC), triangles
    (`i16 + pad`, 16 bytes: 3×u32 indices + surface/pad).  `parse_col_model`/
    `write_col_model`; synthetic and real `vehicles.col`/`weapons.col`
    verified (including Infernus 17 spheres/10 tris).  VU compressed vectors
    are deferred (VC PC assets use float format).

### `plugins/gta.vi`
- **NodeName** (`0x0253F2FE` Frame): payload raw name bytes; read/write
  helpers (23-char clamp matching 24-byte frame plugin buffer), registration.
- **ExtraVertColour / Extra Colors** (`0x0253F2F9` Geometry): accepts
  `u32 count + count*RGBA` or direct `numVertices*RGBA`; retains raw range;
  write with optional count prefix.  Layout heuristic documented because
  librw does not implement this plugin.
- **Raw plugin blobs**: 2dfx (`0x0253F2F8`), Breakable (`0x0253F2FD`),
  CollisionModel DFF (`0x0253F2FA`) preserved raw with source-Buffer ranges
  and lossless write.  (librw/reVC do not parse these DFF extensions; GTA VC
  2dfx effects are loaded from IDE lines instead — not fabricated parity.)
- **Visibility plugins** (Atomic `0x0253F200`, Clump `0x0253F201`, Frame
  `0x0253F202`): constructors/helpers for model info, atomic flags/id,
  frame hierarchy id, clump alpha/visible/callback metadata, registration.
- **AtomicRights / MaterialRights** (`ID_RIGHTTORENDER` 0x1F): 8-byte
  payload `pluginId u32, pluginData u32`; size 8 iff pipeline pluginId != 0;
  read/write/registration.
- Note: reVC's `ID_RPANIMBLEND` uses `0x0253F2FD`, colliding numerically with
  the Breakable extension ID in `dumprwtree`; no RpAnimBlend codec is
  implemented here (out of scope of librw plugins).

---

## Verification / evidence

Commands run from worktree root:

```sh
PATH="$HOME/.cargo/bin:$PATH" cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-plugins/run.py
```

Result: **97 passed, 0 failed**, `returncode=0` (headless HIVM).

Coverage highlights:

- Synthetic tests for trig/matrix/quat/bbox math; registry offsets/alignment,
  callbacks, extension scanning; UserData int/float/string roundtrip; MatFX
  env parse/write + slot mapping + atomic payload; UVAnim dict/material
  payload/apply/linear/param; Anim modern+legacy/chunk/interpolator; HAnim
  hierarchy/update/plugin payload; Skin new/old/legacy/bone palette; morph;
  Light modern/old stream + hooks/evaluation; Camera sync (perspective/
  parallel), sphere/bbox frustum tests, FOV, stream, command hooks; World
  grid/add/remove/lights/enumeration/cull/order/polygon scan/stream with
  planes+LOD/plugins; BinMesh/VertexFormat/NativeData/collision roundtrips;
  NodeName/ExtraColors/raw blob/rights/visibility/registration.
- Real read-only reference assets (skipped gracefully if absent):
  - `infernus.dff`: NodeName `infernus`; 12 `ID_MESH` chunks parsed; first
    BinMesh validated; MatFX ENVMAP payload parsed (coefficient 0.3, embedded
    ID_TEXTURE present) and **byte-exact** payload roundtrip.
  - `wheels.DFF`: 20 `ID_MESH` chunks, NodeName + BinMesh parsed.
  - `infernus.txd` / `wheels.TXD`: dictionary header accessible.
  - `vehicles.col`: >50 entries / >1000 spheres / >500 triangles, Infernus
    entry (17 spheres, 10 tris), single-entry write/read roundtrip.
  - `weapons.col`: 4 entries (`molotov`, ...) parsed.

Observations:
- Passing `&buf` and `buf.byte_len()` in the same call expression hit a Vine
  linear-ownership/runtime hazard; tests bind `blen = buf.byte_len()` first.
  Library code avoids calling host methods on a buffer in the same call as a
  borrowed slice argument.
- Fixed during testing: `mat_translate` initially reused the input matrix's
  basis for the translation matrix (wrong); now uses identity basis.
  `camera_frustum_test_bbox` switched to standard center/extents signed
  distance test (closest-flag corner test was sign-inverted).  UVAnim dummy
  animation identity UV init prevents zero-scale transforms.

---

## Alternatives considered / rejected or deferred

1. **Wait for core `RwStream`/object types before implementing modules**
   (deferred): would block independent parity work.  Chose local byte-slice
   stream helpers and local RW math/object descriptors so everything compiles
   and is testable now; integration is a mechanical import/adaptation step.
2. **Function-pointer plugin registries / trait objects** (rejected): Vine
   lacks C-style fat function objects/FFI and raw pointer offsets; chose
   data-oriented `PluginList` metadata + typed codecs keyed by ID.  This keeps
   all semantics in Vine and preserves librw offset/stream callback behavior.
3. **Own world sector stream format vs guessing unknown binary RW world
   stream** (selected local format, deferred IPL/IDE): librw `world.cpp` has
   no world sector streaming and GTA VC stores world instances in text
   IPL/IDE + `.col`.  A documented RW-chunk layout (`ID_WORLD`/`ID_ATOMICSECT`/
   `ID_PLANESECT`/`ID_EXTENSION`) gives deterministic streaming/read-write and
   tests; GTA IPL/IDE text loading and model/instancing pipeline remain next
   core/game integration work.
4. **World storing mutable object pointers/aliases** (rejected): violates
   no-shared-mutable-aliasing; chose owned descriptors + opaque IDs and
   immutable frame matrices passed in for transforms.
5. **MatFX parsing embedded textures into core Texture objects directly**
   (rejected for now): duplicates core texture stream ownership.  Store raw
   ID_TEXTURE chunk byte ranges and let core `Texture::streamRead` decode;
   write copies raw bytes from source, giving byte-exact roundtrip.
6. **Exact reVC `ScanSectorPoly` edge rasterization** (deferred): implemented
   cell-center polygon scan for visibility; simpler and deterministic for
   synthetic tests, but edge-cell inclusion may differ at fractional
   boundaries.  Exact scanline edge traversal is future work if matching
   GTA's render list ordering precisely.
7. **Camera device hooks as stored callbacks/function pointers** (rejected):
   chose explicit command records so Camera has no device coupling/mutable
   state; core Device executes commands.
8. **Fabricating 2dfx/Breakable/CollisionModel DFF structured parsers**
   (rejected): librw doesn't handle these DFF extensions and VC 2dfx comes
   from IDE; preserve raw blobs losslessly and expose `ExtraVertColour` with
   two documented layout heuristics instead of claiming unverified layouts.
9. **Compressed VU collision vectors / platform-native skins** (deferred):
   VC PC `.col` uses float vertices and PC/GL3 uses non-native skin streams;
   implement those first, add compressed/platform readers later against
   oracle fixtures (PS2/Xbox/WDGL native plugins).
10. **Host trig/extension or table math** (rejected): host F32 currently
    exposes arithmetic/sqrt/exp/ln; kept semantics in Vine with range-reduced
    Taylor trig, acceptable for camera/HAnim/light tests.  If precision/perf
    matters later, add a core Vine math module rather than host RW logic.
11. **UVAnim dummy animation zero UV** (changed): librw leaves malloc garbage
    in dummy frames; chose identity UV init for deterministic safe fallback.

## Limitations / next work

- Core integration: wire plugin decoders into core `stream`/`geometry`/
  `clump`/`material`/`texture` object readers; unitify `plugins/math.vi` with
  core `base` types; attach plugin offsets via registration helpers.
- Renderer: consume `LightingRenderHook`, camera `CameraDeviceCommand`, Skin
  palette, UVAnim matrices, MatFX dual/env/bump params; no GPU/software
  pipelines implemented in these modules.
- World: add GTA IDE/IPL text parsers, model/instancing integration, occlusion/
  glass/small-object stream request hooks, exact ScanSectorPoly if needed;
  current culling is bbox/sector + atomic sphere/frustum and local lighting
  sphere intersection only.
- Plugins: ExtraColors/2dfx/Breakable exact on-disk layouts need oracle
  validation if assets with those chunks appear; native platform skin/
  collision compressed formats deferred; UserData remove/copy semantics are
  minimal.
- Animation: HAnim update covers hierarchy stack and matrix composition;
  exact interpolator keyframe cursor caching (`nextFrame`) not replicated
  (samples by time directly); `AnimDatabase`/`ID_ANIMDATABASE` (0x17) not
  implemented yet; GTA `.ifp` ANPK wrapper not parsed (only RW
  `ID_ANIMANIMATION` streams).
- Camera/light: platform-specific `devView/devProj` matrices are stored but
  not built (core Device/platform build step); `camera_set_fov` depends on
  raster dimensions in `RasterRef`.
- Tests currently use synthetic streams plus read-only Infernus/wheels/TXD/
  `.col`; add skinned DFF/ped/vehicle animation and 2dfx/breakable fixtures
  when available/extracted.
