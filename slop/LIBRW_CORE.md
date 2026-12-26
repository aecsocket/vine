# LIBRW_CORE — Vine librw core/data subsystem port

Status: **implemented and verified** on branch `exp/librw-core` (base skeleton
commit `9f7f34a9`).  Owned directories: `vine-city/librw/{base,stream,geometry,clump,material,texture,raster,image}`;
test/loader program under `vine-city/experiments/librw-port/`.  Root
`vine-city/librw/librw.vi` and other subsystems were not edited.

Cross-links: `slop/HANDOFF.md` (architecture decisions), `slop/MESH.md`
(earlier parser/renderer experiment), `slop/VINE_TILED.md` (linear
`Buffer`/`Blob` memory), and the read-only reference implementation
`vine-city/references/librw` (`base.cpp`, `stream` in `base.cpp`, `plg.cpp`,
`geometry.cpp`, `clump.cpp`, `frame.cpp`, `texture.cpp`, `raster.cpp`,
`d3d/d3d.cpp`, `d3d/d3d8.cpp`, `d3d/d3d9.cpp`, `image.cpp`, `tga.cpp`,
`bmp.cpp`, `png.cpp`).

## Implemented Vine APIs

All parsing/decoding is Vine; host `Buffer` is only generic linear byte/word
storage (no host asset/parser/render semantics).  APIs take immutable
`&Buffer` source slices plus explicit offsets/end windows, and decoders write
canonical RGBA words into a caller-owned linear `Buffer`.  No shared mutable
aliasing, no `Arc<Mutex<...>>`, no process model, and no raw `&IO` inside
`vine-city/librw/`.

### `base/base.vi`

- Engine/version/build constants, `library_id_pack/unpack_version/unpack_build`,
  all core/toolkit/world plugin and chunk IDs, geometry/atomic/frame/texture/
  raster format constants, `COMBINE_*`, error codes and `error_name`.
- Math: `V2d`, `V3d`, `V4d`, `TexCoords`, `Line`, `Rect`, `Sphere`, `Plane`,
  `BBox`, `Quat`, `RGBA`/`RGBAf`, `SurfaceProperties`, `RawMatrix`, `Matrix`
  (row/vector conventions matching librw `base.cpp`), vector/quaternion ops,
  `Matrix::{identity, optimize, mult, invert, invert_orthonormal,
  invert_general, transpose, make_rotation_axis, make_rotation_quat, rotate,
  rotate_quat, translate, scale, transform, get_rotation, look_at,
  transform_point, transform_vector}`, `RawMatrix::{identity, mult,
  transpose, from_matrix, to_matrix}`, `BBox::{initialize, add_point,
  calculate, contains_point}`, `Sphere::from_points`, deterministic
  `sin/cos` (Taylor/range reduction since Vine lacks builtin trig).
- Plugin architecture: immutable `PluginList`/`PluginDef`/`PluginChunk`
  descriptors with register/offset/ids and `geometry_default()` (`ID_MESH`
  BinMesh and `ID_NATIVEDATA` slots); parsed objects retain ordered plugin
  chunks and downstream hooks are closure-based (`stream::read_plugin_extension`
  / `plugin_chunks` / `find_plugin_chunk`), replacing librw global mutable
  function-pointer plugin lists.
- Color/word/hash helpers (`rgba_word`, `rgb_word`, `unpack_*`,
  `fnv1a_bytes`).

### `stream/stream.vi`

- `ChunkHdr` + bounds-checked `read_chunk_header` (`readChunkHeaderInfo`,
  version/build unpack), `find_chunk` (`findChunk`, stops at `ID_NAOBJECT`),
  `find_all_chunks`, `list_chunks`, `find_struct`, `read_string_chunk`.
- Primitive readers `u8/u16/u32/i32/f32_at`, tuple `v2/v3_at`, `cstr_at`,
  `fixed_string_at`, cursor helpers and `in_bounds`.
- Plugin/extension hooks: `plugin_chunks`, `read_plugin_extension` (called with
  a closure for each child plugin chunk), `find_plugin_chunk`,
  `skip_plugin_extension`, `plugin_chunk_from_hdr`.
- Writer over a zeroed linear `Buffer`: `set_u8/u16/u32/f32_at`,
  `write_chunk_header(_at)`, `begin_chunk`/`end_chunk` (backpatch length),
  `begin_struct`/`begin_string`, `write_bytes_at`/`write_cstr_at`/
  `write_fixed_string_at`, `begin_plugin_chunk`/`end_plugin_chunk`,
  `write_plugin_extension_at`.
- Little-endian PC stream semantics only (same as VC assets); big-endian
  console streams are not swapped.

### `material/material.vi`

- `TextureRef` (embedded material texture reference: name/mask/
  filter_addressing/plugins) parsed per `Texture::streamRead` semantics,
  including U/V address copy when V is 0.
- `Material` with raw stream word `color_raw`, canonical `color: RGBA`,
  `surface_props`, `textured`, embedded `texture` ref, resolved name/mask/
  `texture_index`, plugin chunks; old (`<0x30400`) defaults to surface props
  1/1/1.
- `parse_texture_ref`, `parse_material`, `parse_matlist` (negative entries
  introduce MATERIAL children, non-negative duplicate earlier indices),
  `parse_material_chunk`, `find_texture_index_by_name`.

### `geometry/geometry.vi`

- Full `Geometry` model: version/build, raw/flags, counts, `positions`,
  `normals`, all `tex_coords` sets (`Array[Array[V2d]]`), canonical prelit
  `colors` (`0xAARRGGBB`), `triangles`, `materials`, `morph_targets`,
  bounding center/radius, legacy surface props, `mesh_header`, plugin chunks.
- `parse_geometry` / `parse_geometry_at` ports `Geometry::streamRead`:
  flags/texcoord-set derivation, prelit, multi-UV, 16-bit triangle list,
  morph targets (all target bounding spheres/vertices/normals), MATLIST,
  `ID_EXTENSION` plugin capture.
- BinMesh PLG (`0x50E`, `parse_bin_mesh`): mesh header flags/num meshes/total
  indices, per-mesh numIndices/materialIndex and index lists (32-bit
  platform-independent indices, native 16-bit WarDrum data when present).
- Native geometry flags skip platform-independent arrays (kept metadata/plugin
  data); old geometry versions `<0x34000` consume the 12-byte surface props.
- Helpers: `calculate_bounding_sphere`, `has_colored_material`,
  `tex_coord_set`, `triangles_from_meshes` (list + triangle strip expansion).

### `clump/clump.vi`

- `Frame` (right/up/at/pos, parent, local optimized matrix, NodeName and all
  frame plugin chunks), `Atomic` (frame/geometry/flags/plugins), `Clump`
  (version/build, requested atomics, lights/cameras counts + frame indices,
  frames/frame_names, geometries, atomics, `num_materials`, plugins).
- `parse_frame_list`: 56-byte frame records, matrix optimize, per-frame
  EXTENSION children including NodeName (`0x0253F2FE`).
- `parse_atomic`: standard 16-byte struct and old `<0x30400` embedded
  `ID_GEOMETRY` streamRead path; atomic plugin extension chunks.
- `parse_clump`: clump struct, frame list, geometry list (`>=0x30400`),
  atomics, light/camera wrapper records (frame index + skip full chunk),
  clump plugins; old clumps without geometry list supported through embedded
  geometry atomics.
- Helpers: `frame_name`, `find_frame`, `find_frame_atomic_geometry`,
  `frame_local_matrix` (keeps near-identity local transforms exact),
  `frame_ltm`, `frame_ltm_frames`, `add_named_atomic`,
  `filter_visible_atomics` (reVC `_dam`/`_vlo`/`_lo` filter), `compute_bounds`,
  `scale_geometry` (positions + morph positions/bounds).

### `raster/raster.vi`

- RW raster format constants, `D3DFMT_*` constants, `format_has_alpha`,
  `calculate_num_levels`, `level_width/height/size`.
- Decode all formats to canonical `0xAARRGGBB` words in a caller `Buffer`:
  DXT1 (4-colour and 1-bit cutout mode), DXT2/3 (explicit 4-bit alpha),
  DXT4/5 (interpolated alpha palette), RGB565 expansion using librw's
  `v*255/(31|63)` formula; uncompressed RW formats `C8888`, `C888`,
  `C565`, `C1555`, `C4444`, `C555`, `LUM8`, `PAL8`, `PAL4`; D3D9 formats
  `A8R8G8B8`, `X8R8G8B8`, `A8B8G8R8`, `X8B8G8R8`, `R8G8B8`, `R5G6B5`,
  `A1R5G5B5`, `X1R5G5B5`, `A4R4G4B4`, `X4R4G4B4`, `A8`, `L8`, `A8L8`,
  `A4L4`, `A2B10G10R10`, `A2R10G10B10`, `A8R3G3B2`, `R3G3B2`, P8.
- `classify_alpha` (0 opaque / 1 cutout / 2 smooth), FNV-1a pixel/word
  hashes, `DecodedLevel` metadata.

### `texture/texture.vi`

- `TextureLevel` (index/dims/offset/size/bounds), `Texture` (platform,
  filter/addressing, name/mask, RW format, D3D format, flags, alpha, dims,
  depth, numLevels, type, compression, palette, levels, plugins),
  `TexDictionary`.
- `parse_txd` / `parse_texture_native`: D3D8 (platform 8), D3D9 (platform 9),
  GL3 (platform 12) native headers, complete mip level tables, palettes
  (PAL4/PAL8), plugin extension chunks; unknown platforms (PS2/Xbox) retain
  header/platform and plugins without raster decode.
- `decode_level` / `decode_level0` (into caller `Buffer`), `texture_names/
  masks`, `find_texture` case-insensitive, filter/address naming and helpers,
  `total_level_bytes`, `has_mipmap`.

### `image/image.vi`

- `Image` with canonical top-left RGBA `px: Array[N32]`, optional palette and
  indices, source depth/bpp/stride/format; mask helpers (`with_mask`,
  `apply_mask`, `with_alpha_removed`, `extract_mask`), `Image::pixel/hash`.
- Decoders:
  - **TGA**: palette/truecolor/grayscale, 8/16/24/32-bit, uncompressed and
    RLE (packet/run), top/bottom + left/right origin, colormap 24/32-bit.
  - **BMP**: BI_RGB and BI_BITFIELDS, 1/4/8/16/24/32-bit, palettes,
    top-down/bottom-up rows, 555 default and arbitrary bitfield masks/alpha
    (BI_RGB 32-bit alpha ignored like librw).
  - **PNG**: non-interlaced color types 0/2/3/4/6, bit depths 1/2/4/8/16,
    PLTE + tRNS (palette/gray/RGB), all five PNG filters, zlib inflate with
    stored/fixed/dynamic Huffman blocks, 16-bit samples scaled to canonical
    8-bit high byte.
- Encoders: `encode_tga` (24/32-bit truecolor top-left), `encode_bmp`
  (24-bit BI_RGB bottom-up, rows padded), `encode_png` (RGB/RGBA 8-bit,
  filter 0, valid stored DEFLATE blocks + CRC32/Adler32).
- `decode_image` format hint/magic auto-detection.

## Loader / test program and verification

Files under `vine-city/experiments/librw-port/`:

- `main.vi` — loads Infernus+wheels DFF/TXD through the new library,
  applies reVC-style preprocessing (hide `_dam`/`_vlo`/`_lo`, scale
  `wheel_rim_l0` 0.74 and attach at four wheel dummy frames), prints counts,
  bounds, plugin summary, material/texture metadata, all-level hashes; runs
  codec fixtures, TGA/BMP/PNG roundtrips, stream/plugin-hook tests and
  synthetic D3D8/D3D9 TXD raster tests; writes `result.json`.
- `fixtures.py` — generates PNG/TGA/BMP image fixtures and synthetic
  D3D8/D3D9 TXD fixtures under `/tmp/opencode/librw-fixtures/` (never
  committed assets); computes expected canonical-pixel hashes.
- `run.py` — generates fixtures, runs `hivm`, runs `verify.py`; saves
  `run.log`.
- `verify.py` — independent verification: compares DFF counts/bounds/material
  metadata with the existing mesh-tiled Python parser and `mesh-base` JSON;
  independently parses TXD and decodes every mip level (DXT1/3/5 +
  uncompressed) and compares hashes/metadata; checks all 21 image fixtures
  plus VC `models/generic/player.bmp` against expected/PIL pixels; validates
  PNG encoder output with Pillow; checks synthetic TXD raster formats; and if
  the oracle fixture is present (sibling `exp-librw-port` worktree or
  `vine-city/testbench/librw/fixtures/`), compares every TXD texture's all
  mip levels pixelwise against librw's 64-bit FNV hashes/metadata and compares
  geometry counts/BinMesh/material metadata with the librw NULL oracle.
  Writes `verification.json`.
- `result.json` / `run.log` / `verification.json` — recorded results.

Commands (from worktree root):

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-port/run.py
```

Latest result (`verification.json` `ok: true`, run ~28 s default 1 worker):
- Infernus + wheels: 10 visible atomics (6 hidden of 12 requested), 27 frames
  (27 NodeName), 13 geometries (12 + scaled `wheel_rim_l0`), 41 materials,
  2,542 vertices, 2,025 triangles, 13 morph targets total; bounds
  `min=(-1.35936618,-2.68411183,-0.61971736)`,
  `max=(1.3593154,2.8181076,0.686058521)`, radius `3.13730359`; every geometry
  has BinMesh PLG (`26` geometry plugin chunks, `13` headers), matching
  existing `mesh-base`/`mesh-tiled` independently verified values and the
  librw oracle geometry/material dump.
- TXD: 16 textures (5 Infernus + 11 wheels), all mip levels (7/8 for Infernus,
  1 for wheels) decode; every level's pixels/hash/alpha metadata match the
  independent Python decoder and the librw oracle (`oracle_compare` ok on all
  16 textures/all levels, geometry counts/BinMesh/materials).
- Codecs: all 21 generated PNG/TGA/BMP fixtures pass exact canonical-hash
  comparison (RGBA/RGB/LA/L/palette/1-bit/16-bit/PNG filters/tRNS, TGA
  RLE/palette/24/32, BMP 8/16/555/565/24/32/bitfields); VC `player.bmp`
  matches Pillow's RGBA hash `3901040609`; TGA/BMP/PNG encode roundtrips match
  and Pillow reads Vine-encoded PNG.
- Synthetic TXD raster fixtures: 13 formats pass all-level expected hashes
  (D3D8 C8888 mip chain, C565, C1555, C4444, C888, PAL8, PAL4, LUM8; D3D9
  A8R8G8B8, X8R8G8B8, A4R4G4B4, A8L8, DXT5).
- Stream/chunk and plugin-hook synthetic tests pass (chunk header roundtrip;
  EXTENSION child plugin chunk parse, node-name string and callback hook).

## Alternatives considered / rejected / deferred

- **Window/offset parser over `&Buffer` vs owning `Stream` object with mutable
  cursor/current-buffer**: chose functional windows (`ChunkHdr` with
  payload/end) over a passed mutable cursor because Vine `Buffer` is linear and
  cannot be stored/copied in a fan-out struct; this matches earlier
  `slop/MESH.md` choice and keeps bounds checks explicit.  Cursor read/write
  helpers exist for convenient sequential parses.
- **Global plugin registry with function pointers/mutable state vs immutable
  `PluginList` descriptors + per-object retained `Array[PluginChunk]` +
  closure hooks**: chose the latter (no global mutable registry, no VM atomic
  refcount hooks, safe to fork/read concurrently); librw's `PluginList`
  offset allocation semantics are preserved in `PluginList::register`.
  Trade-off: plugin writes are helper-driven rather than automatic object
  callbacks.
- **Copying geometry/plugin payloads into new buffers vs retaining source
  offsets**: retained source offsets for plugin chunks (zero-copy; caller
  keeps asset Buffer alive during parse/downstream plugin use, matching linear
  ownership).  Could add owned blobs later if plugins need assets after source
  eviction.
- **Packed interleaved fields vs canonical types**: geometry `tex_coords`
  stored as per-set arrays (multi-UV), colors canonical `0xAARRGGBB` plus raw
  material color word retained for parity with existing stats; plugin/object
  structs are `struct*` with arrays (ergonomic, fork/drop), while large pixel
  data uses caller-owned linear `Buffer`s.
- **DXT RGB565 expansion bit replication vs librw division formula**: initial
  Vine decoder replicated bits (`(r5<<3)|(r5>>2)`), matching earlier
  `mesh-base` assets by eye but differing by 1 channel from librw.  Oracle
  feedback showed 14 DXT1 textures mismatch max delta 1; selected librw's
  `v*255/(31|63)` formula so all levels now match the librw oracle pixelwise.
  (The old `experiments/mesh-*` parser still uses bit replication; migrate
  renderers to the new raster decode when ready.)
- **PNG inflate implementation**: chose pure-Vine DEFLATE (stored/fixed/
  dynamic Huffman) writing into a bounded scratch `Buffer` with in-place scan
  line unfilter.  Alternatives: host zlib/libpng (rejected: would move codec
  semantics into host Rust) or stored-only inflate (rejected: cannot read real
  PIL/librw PNG fixtures).  PNG encoding uses valid stored blocks (simple and
  correct; larger files; compression can be added later).
- **BMP/E TGA behaviors**: followed librw for 32-bit BI_RGB alpha (ignored),
  palette bytes as RGBA, top-left canonical orientation; extended support to
  BI_BITFIELDS masks, 1/4-bit BMP, TGA RLE/grayscale, and PNG color types
  0/2/3/4/6 bit depths 1/2/4/8/16 for broader VC/librw codec coverage.
- **Image storage as `Array[N32]` canonical vs palette-preserving depth**:
  chose always-canonical pixels plus optional palette/indices metadata;
  simpler/hash-friendly, but palettized raw encode roundtrip is not
  bit-preserving (encoding outputs truecolor 24/32 TGA, 24-bit BMP, RGB/RGBA
  PNG).  Raw source depth/bpp retained as metadata.
- **Oracle comparison**: oracle fixtures live on sibling worktree
  `exp-librw-port`; `verify.py` auto-detects either
  `vine-city/testbench/librw/fixtures/` or the sibling path, compares
  pixelwise all TXD mip hashes (64-bit FNV over librw RGBA bytes) and geometry/
  material metadata, and records `oracle` in `verification.json`.  It skips
  cleanly if the oracle is absent (not blocking).  Frame
  local/LTM hashes and raw-extension payload hashes are not yet compared
  directly against oracle JSON in `verify.py`; independent Python DFF parse/
  corrected bounds and geometry/material oracle fields are checked instead.

## Limitations / next steps

- Core object **streamWrite** for DFF/TXD/Geometry/Clump/Material/Texture is
  not implemented yet (stream chunk/plugin writers and image encoders are
  present); needed for round-trip/serialization tests and reVC dynamic assets.
- `Light`/`Camera` core chunks are skipped with frame indices recorded, not
  parsed into runtime objects (owned by `camera/`/`light/` subsystems).
- Native platform raster plugins (PS2 GS swizzles, Xbox, D3D8/D3D9 native
  instance data, vertex format PLG, ADC/morph animation) are not decoded;
  plugin chunks are exposed for downstream `plugins/`, `animation/`,
  `render/` owners.  D3D8/D3D9/GL3 texture headers are parsed; PS2/Xbox native
  texture/raster metadata is a placeholder.
- D3D9 format decoding covers the common uncompressed/DXT formats tested
  above; exotic D3D9 depth/float/cube/volume formats (D3DFMT_D*, float16/32,
  volume/cube) are not decoded.  DXT2/DXT4 reuse DXT3/DXT5 decode without
  un-premultiplying color.
- Palette TXD byte order is assumed RGBA (librw Image convention); synthetic
  PAL4/PAL8 tests pass; no VC asset in this corpus exercises paletted TXD
  (could differ on console palettes).
- PNG: interlace Adam7, APNG, 16-bit output depth (16-bit inputs are downscaled
  to canonical 8-bit high byte), color management/gamma not handled.  TGA
  4-bit packed palette indices are a best-effort high-nibble path; 8/16/24/32
  tested.  BMP RLE compression not supported.
- Trig is a deterministic polynomial approximation (no Vine builtin); exact
  enough for transform/matrix construction, not a general math library.
- Default 1-worker test takes ~28 s (all mip decoding + image fixtures +
  synthetic raster tests); can pass `--workers` for host scheduling, but no
  worker count is baked into library semantics.
- Future: migrate `mesh_*` experiments/renderer to use `vine-city/librw`
  types/decoders; implement object writers; add plugin handlers for Skin/
  MatFX/UVAnim/UserData/2dfx; compare frame LTM hashes and raw plugin
  extension hashes against oracle; add more D3D9/GL3 raster fixtures and
  stream round-trip DFF/TXD tests.

---

## Core2 parity addendum — branch `exp/librw-core2` (base `fd48cb6e`)

Status: **implemented and verified** on branch `exp/librw-core2` (owned
`vine-city/librw/{base,stream,geometry,clump,material,texture,raster,image}`
plus new experiment `vine-city/experiments/librw-core2/**`; no edits to
renderer/plugins/world/scene/caps except none needed).  Cross-links:
`slop/LIBRW_WIRE.md`, `slop/LIBRW_INTEGRATION.md`, `slop/ORACLE_CORPUS.md`.

### Added / changed library APIs

- **Geometry/tristrips (`geometry/geometry.vi`)**
  - Ported `tristrip.cpp` `Geometry::buildTristrips` (`build_tristrips`),
    `makeMesh` strip generation/stitching, `verifyMesh`
    (`verify_tristrip_mesh`), `Geometry::correctTristripWinding`
    (`correct_tristrip_winding`), `Geometry::generateTriangles`
    (`generate_triangles`), and non-strip `Geometry::buildMeshes`
    (`build_meshes`).  Node graph is a flat `Array[N32]` per material
    (`NS_STRIDE=20`: v0..v2, edge node/conn/other/strip, parent/visited/
    stripVisited/isEnd/stripId) mirroring `StripNode`/`GraphEdge`.
  - `generate_triangles` expands TRISTRIP and list BinMesh exactly like librw
    (alternating window, degenerate strips skipped); `triangles_from_meshes`
    remains a backwards-compatible alias with the original odd-window vertex
    ordering so existing scene/render experiment output is unchanged.
  - Robust empty-material handling (zero-index mesh) and degenerate/short strip
    guards beyond librw's `verifyMesh` unsigned underflow; `tunnel()` is
    disabled/commented in reference `buildTristrips` and intentionally not
    ported.
- **Raster/texture formats (`raster/raster.vi`, `texture/texture.vi`)**
  - DXT2/DXT4: decode remains DXT3/DXT5 block-layout with **no** colour
    un-premultiply, matching librw (which does not un-premultiply and has no
    DXT2/4 `d3d::rasterToImage` branch; Xbox aliases DXT2=0x0E DXT3 and
    DXT4=0x0F DXT5).  Added explicit `dxt_has_premultiplied_alpha` and
    `unpremultiply_rgba` helper for callers wanting S3TC DXT2/4 semantics.
  - D3D9: added constants/decoders for A8P8(40), G16R16(34),
    A16B16G16R16(36), L16(81); depth/float/packed-normal formats now return
    `ok=false` (instead of magenta) matching librw image-conversion rejection
    (`ERR_INVRASTER`/`ERR_FORMAT_UNSUPPORTED` semantics); exported
    `d3d9_format_image_support` (0 supported / 1 raw-only / 2 unknown).
    D3D9 `flags & 2` cube maps parse metadata but `decode_level` rejects with
    `ok=false` (librw d3d9 reader asserts "Can't have cube maps yet").
  - Xbox native TXD header parser (`parse_texture_xbox`, BGRA palette ->
    canonical RGBA, 92-byte header + levels) plus `decode_xbox_level` using
    `xbox.cpp unswizzle`: DXT1/3/5 custom formats (DXT1 `hasAlpha=false`
    removeMask), C8888/C888/C1555/C555, P8 palette, non-power-of-two swizzle
    dimensions; C565/C4444/LUM8/PAL4 reject like / instead of librw's broken
    palette aliasing.  `XBOX_D3DFMT_*` constants added.
  - PS2 native TXD nested header parser (`parse_texture_ps2`: `StreamRasterExt`
    64-byte struct, nested STRUCT/data chunks, oldstyle version<2 and
    newstyle version>=2 data layouts, `StreamRasterExt` metadata stored on
    `Texture`) plus `decode_ps2_level`: PSMCT32 (RGBA bytes, alpha `/128`), PSMCT24
    (4-byte slots, alpha 255), PSMCT16S C1555/C555 (ABGR1555 byte order),
    PSMT8/PSMT4 palette textures with `swizzle`/`unswizzleRaster` GS swizzle
    (SWIZZLED8/SWIZZLED4), CSM1 palette index swap, palette alpha `/128` ->
    `*255/128 & 0xFF`.  PSMZ depth/unsupported pixel formats reject.
  - GL3 native layouts corrected: C8888 RGBA bytes, C888 RGB888 bytes,
    C1555 RGBA5551 (alpha bit0/red bits11-15), bottom-up row order for
    uncompressed levels and compressed `decode_dxt` outputs (vertical flip
    matching `d3d_to_gl3`/`gl3raster.cpp`).
  - `Texture` gained `ref_count` (1 for freshly streamed/created objects) plus
    PS2/Xbox metadata fields; raw plugin/extension chunks remain in `plugins`
    and synthetic texture extension retention is tested.
- **Image parity (`image/image.vi`)**
  - PNG unified Adam7 pass decoder: all 7 interlace passes, color types
    0/2/3/4/6, bit depths 1/2/4/8/16, filters 0-4, palette/tRNS (tRNS now
    updates palette alpha as well as canonical pixels), APNG default image
    (`acTL`/`fdAT` ignored).  16-bit samples still downscale to high byte.
  - Added librw `image.cpp` helpers (free functions + `Image::` methods):
    `make_mask`/`with_mask` (indexed palette entries vs RGBA pixels),
    `apply_mask` (palette/32-bit mask alpha, 16/24-bit mask rejection),
    `remove_mask`/`with_alpha_removed`, `extract_mask` (now librw 8-bit
    indexed grayscale + alpha-index semantics), `compress_palette`,
    `unpalletize`, `palettize` (exact ColorQuant octree port), `convert_to32`;
    palette/tRNS resolution is recomputed from indices+palette after mutations.
  - Exported RGB565/RGB555/ARGB1555 conversion helpers
    (`rgb565_to_rgba`, `rgb555_to_rgba`, `argb1555_to_rgba`,
    `rgba_to_rgb565`, `rgba_to_argb1555`).
- **Material/object/stream**
  - `Material.ref_count` field; `parse_matlist` computes per-logical-material
    reference counts from negative/duplicate index tables (matching librw
    `addRef`/`destroy` net counts).
  - `Texture.ref_count`; stream writer edge tests cover string padding
    `(len+4)&~3` for lengths 0..8, unconditional empty plugin EXTENSION,
    plugin chunk copy, fixed strings and `ID_UNICODESTRING` header retention
    (librw has no Unicode string codec beyond the constant).  Core object
    light/camera `ClumpObjects` parse/write/old-API checks and native geometry
    with WarDrum 16-bit BinMesh + Xbox VertexFormat + PS2 NativeData plugin
    chunks are covered by the new experiment.

### Verification (commands / results)

`python3 vine-city/experiments/librw-core2/run.py` — **verification ok=true**:
- C++ `oracle/tristrip_oracle.cpp` compiled against unmodified reference
  `librw_null.a` (NULL platform) and exact line diff on 12 synthetic + 4 real
  mesh transcripts (`lines=...`, 0 diff) covering `buildTristrips`,
  `correctTristripWinding`, generated strips/expansion vs librw oracle.
- 9 PNG fixtures (Adam7 RGBA/RGB/gray4/gray1/LA/pal8/pal4/RGB16 + APNG) hashes /
  metadata match independent expected pixels; 17 image-helper checks match
  independent Python formulas including octree `palettize`.
- 4 DXT2/3/4/5 fixtures: default hashes match premultiplied aliases; explicit
  `unpremultiply_rgba` hashes match Python formula.
- 32 TXD fixtures: D3D8/9 palette/alpha/format edge cases, D3D9 rejects /
  support matrix, GL3 RGBA/BGRA/RGBA5551/row-flip/DXT1, PS2 PSMCT32 new+old,
  PSMCT24, C1555/C555, PAL8 new+old swizzle+CSM1, PAL4 new swizzle, Xbox
  DXT1 alpha/no-alpha/DXT5/swizzled C8888/C1555/P8 and rejects all match
  expected hashes/ok flags; texture raw extension/ref_count checks pass.
- Object/stream checks: material duplicate refcounts, light/camera objects,
  native geometry BinMesh/VertexFormat/NativeData writer roundtrip, writer edge
  cases all true; `fails=0`.
- Existing regressions re-run on this branch:
  - `experiments/librw-port/run.py`: `verification ok`, all checks incl
    `oracle_compare: ok`.
  - `experiments/librw-wire/run.py`: 89 passed / 0 failed.
  - `experiments/librw-plugins/run.py`: 97 passed / 0 failed.
  - `experiments/librw-scene/run.py`: 43/43 checks pass.
  - `python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-render
    --report /tmp/opencode/librw-core2/parity_report.json`: `ok=True`,
    Infernus+wheels 3673/3673 and corpus 20317/20317 data checks.

### Alternatives considered / rejected / deferred (core2)

1. **Graph via struct pointers/linked lists like `tristrip.cpp`** — rejected:
   Vine has no interior pointers/stable pointer-to-array-element; flat
   `Array[N32]` with helper getters/setters mirrors the algorithm exactly and
   matched oracle line-for-line.  Trade-off: more verbose field offsets.
2. **Skip C++ oracle and only test strip invariants in Vine/Python** —
   rejected: task required comparison on real/synthetic meshes; compiling a
   small harness against the existing reference null library gives exact
   index/winding/correction/expansion parity (including real Infernus/wheels).
3. **Include `tunnel()` optimization** — deferred: reference `buildTristrips`
   comments it out (`// TODO: make this work`), so implementing it would
   diverge from oracle output; kept out and documented.
4. **Reject empty-material meshes like librw `verifyMesh`** — rejected:
   librw's zero-index loop underflows; Vine handles empty meshes without
   corrupting output while matching non-empty oracle cases.
5. **Replace `triangles_from_meshes` in place with exact `generate_triangles`
   order** — rejected after regression check showed one-pixel scene smoke
   change from odd-window vertex rotation; kept legacy alias order for
   existing renderers and added exact `generate_triangles` for parity/tests.
6. **Implement DXT2/4 un-premultiply by default** — rejected: librw never
   un-premultiplies and does not expose DXT2/4 to `Image`; default stays raw
   block values, explicit `unpremultiply_rgba` helper available.
7. **Decode unknown/depth/float D3D9 formats to magenta/approximate RGBA** —
   rejected: librw rejects image conversion (`ERR_INVRASTER`); `decode_level`
   now returns `ok=false` and `d3d9_format_image_support` exposes the policy.
8. **Pretend PS2/Xbox rasters are linear D3D formats** — rejected: implemented
   reference header parsing, swizzle/unswizzle, byte/bit order, alpha scaling
   and palette swaps.  PSMZ depth rasters and PS2 non-C8888 palette pixel
   formats remain unsupported because reference conversion rejects/does not
   implement them; Xbox PAL4 rejected due broken reference aliasing.
9. **Preserve PNG 16-bit raw samples** — rejected/deferred: canonical `Image`
   is 8-bit RGBA and reference `readPNG` via lodepng does not handle raw
   16-bit output; high-byte downscale is documented and tested.
10. **Owned/copying image helper storage vs canonical `Array[N32]`** — kept
    canonical pixels + `palette`/`indices`; mutating helpers recompute resolved
    pixels from palette/indices, including tRNS updated into palette.  This
    makes unpalletize/compress/apply consistent; unused palettize slots are
    deterministically zero instead of librw stack garbage.
11. **Add typed light/camera/plugin fields to core structs** — rejected (same
    ABI compatibility reason as wire); only `ref_count` fields were added
    (`Material`, `Texture`) with proper defaults in core constructors.
12. **Commit extracted/generated fixtures** — rejected: fixtures generated
    under `/tmp/opencode/librw-core2`; oracle binary built outside repo; only
    source/tests/README/notes tracked.

### Remaining limitations (core2)

- PS2 multi-level offsets follow reference alignment formulas but fixtures are
  single-level; PSMZ/depth and PS2 palette pixel formats other than C8888 are
  rejected; PS2/Xbox TXD writers remain unsupported in core/wire (parser only).
- Xbox native palette references are parsed/decoded best-effort (P8 works in
  Vine; `xbox::readNativeTexture` reference misclassifies non-zero palette
  format bytes as DXT); C888 raw 4-byte slots are decoded by 4-byte swizzle
  (reference `rasterToImage` mixes bpp 3 image with 4-byte raster stride).
- GL3 compressed native data assumes standard S3TC blocks with bottom-up row
  order; GL3 `rasterToImage` itself rejects compressed rasters.
- D3D9 depth/float/cube/volume formats reject conversion; no volume/cube RW
  object model in librw.
- Image 16-bit PNG precision not preserved; APNG extra frames ignored; octree
  palettize unused palette slots zero; no TGA/BMP RLE encoding (decoders still
  superset of librw).

---

## Core3 parity addendum — branch `exp/librw-core3` (base `c58abe3b`)

Status: **implemented and verified** on branch `exp/librw-core3` (owned
`vine-city/librw/{base,stream,geometry,clump,material,texture,raster,image}`
plus new experiment `vine-city/experiments/librw-core3/**`; tiny documented
fix in `plugins/wire.vi` for PS2/Xbox writer dispatch and D3D writer
normalization; core2 fixtures/expectations updated for corrected semantics).
New C++ oracle `experiments/librw-core3/oracle/format_oracle.cpp` links the
unmodified reference NULL build and validates TXD decode/writer bytes, PNG
`readPNG` semantics, and native geometry uninstance output.

### Closed gaps / added APIs

- **PS2/Xbox native writers** (`texture/texture.vi`, dispatch in
  `plugins/wire.vi`):
  `ps2_texture_native_stream_size`, `write_ps2_texture_native_stream_at`,
  `xbox_texture_native_stream_size`, `write_xbox_texture_native_stream_at`.
  Port `ps2::writeNativeTexture`/`getSizeNativeTexture` (nested
  STRUCT/STRING stream, 64-byte `StreamRasterExt`, masked tex0 address bits,
  `Ps2Raster::Flags` version selection, raw pixel+palette region) and
  `xbox::writeNativeTexture`/`getSizeNativeTexture` (header fields,
  effective format/depth/hasAlpha, 32/256 BGRA palettes, contiguous levels,
  `align4` totalSize).  `wire::write_texture_native_at` /
  `texture_native_chunk_size` dispatch PS2/Xbox; D3D8/D3D9 writers emit
  reference-normalized format/depth/d3dformat/flags (D3D9 drops cube flag).
  Writer bytes match reference writer byte-for-byte for core3 fixtures and
  selected core2 fixtures.
- **PS2 native formats** (`texture/texture.vi`, `raster/raster.vi`):
  type bits retained (`tex_type`), `ps2_raster_flags`/`ps2_is_newstyle`/
  `ps2_swizzle_flags3` port rasterCreateTexture/readNativeTexture NEWSTYLE,
  SWIZZLED8/SWIZZLED4/version rules; corrected v0 unswizzled PSMT8;
  PAL4/PAL8 C8888 new/oldstyle; multi-level newstyle levels with GIF header
  offsets; C1555 2-byte palette parser; `ps2_format_image_support`
  classification.  Depth/PSMZ, C555, palette C1555 reject; oldstyle
  multi-level level>0 rejects (reference rasterLock OOB bug); C888/C1555/
  C8888/PAL4/PAL8 C8888 decode and match oracle.
- **Xbox native formats**: `xbox_rw_to_d3dfmt`, `xbox_effective_d3dfmt`,
  `xbox_d3dfmt_level_size`, `xbox_format_image_support`: header byte 0 =
  uncompressed (C8888/C888/C1555/C555/PAL4/PAL8; C888 rejected as reference
  bpp-mismatch bug, C565/C4444/LUM8 rejected), non-zero = custom compression
  (only DXT1 0x0C / DXT3 0x0E / DXT5 0x0F; others rejected); 32-entry PAL4
  file palette offset; effective hasAlpha/depth writer rules.
- **D3D9/GL3 rules**: D16/D24/D32 RW format rejects; cube (`flags&2`) reject
  metadata (reference read crashes); `flags&8` non-DXT custom rejects; GL3
  palette reject metadata; exotic d3dformat/depth-float divergences
  documented (reference ignores d3dformat for uncompressed; Vine keeps safe
  direct decoders where core2 expected).
- **Native instance / vertex format decode**
  (`geometry/geometry.vi`): `NativeInstance`,
  `uninstance_native_geometry` decodes Xbox NativeData+VertexFormat, D3D8
  fixed native data, and D3D9 header/declarations/index/vertex streams to
  canonical positions/normals/colors/UV/index/triangle arrays matching
  `xbox/d3d8/d3d9::defaultUninstanceCB` (oracle exact hashes). PS2 NativeData
  is VU1/DMA + PDS-pipeline dependent (`ps2::objUninstance`/`collectData`);
  returns `ok=false`, platform=4 retained.
- **PNG reference semantics** (`image/image.vi`): added `png_ihdr`,
  `png_librw_read_supported`, `decode_png_librw` matching `png.cpp::readPNG`
  (lodepng `color_convert=0` source-mode semantics): 16-bit and gray 1/2/4
  non-palette return nil (not downscaled); 8-bit gray/LA second decode
  RGBA32; palette tRNS; palette depth4 for <=16 entries; APNG default image;
  odd-width pal4 reference `expandPal4_BE` bug documented, even-width pal4
  matches. Extended `decode_png` retained for existing callers/tests.

### Reference evidence / limitations (core3)

- `ps2/pds.cpp` only registers PDS pipeline IDs (plugin rights callbacks),
  not raster layouts; native PS2 raster writing is `ps2raster.cpp`.
- `ps2raster.cpp`: `getRasterFormat` rejects C555/24-bit assertions disabled
  in NDEBUG; ZBUFFER rasterCreate DONTALLOCATE nil pixels -> read crash;
  `rasterLock` adds `ALIGN16+0x50` for oldstyle levels with packed ALIGN64
  allocation -> level>0 OOB; `convertPalette` C1555 branch typo (`C8888`
  twice) + `rasterToImage` `memcpy(pallength*2)` into 4-byte palette ->
  broken C1555 palette; read masks tex0 TBP0/CBP bits.
- `xbox.cpp`: non-zero header byte treated as customFormat; `rasterToImage`
  custom switch only DXT1/3/5; uncompressed `rasterSetFormat` overrides
  depth/hasAlpha; C888 image bpp3 vs raster bpp4; C565/C4444/LUM8 assert
  unsupported (UB in NDEBUG); PAL8/4 one byte/pixel; writer writes
  `ras->format` into compression byte -> uncompressed write/re-read
  asymmetry (reference limitation tested).
- `d3d9.cpp`/`d3d.cpp`: cube assert/UB; uncompressed raster uses RW
  `formatInfoRW` and ignores header d3dformat; palette `rasterToImage` conv
  writes 4 bytes into bpp1 buffers; no volume support in Texture/header.
- `png.cpp`: `color_convert=0`; only bitdepth4 palette and bitdepth8
  branches; second lodepng decode for gray8/LA; 16-bit falls through nil;
  `expandPal4_BE` w/2 bug for odd widths; APNG chunks ignored by lodepng.
- `geoplg.cpp`/backends: Xbox uses VertexFormat plugin + defaultUninstanceCB
  (only FLOAT3/COMPNORM/UINT8 color/FLOAT2 UV meaningful; other selectors
  assert/no-op in release); D3D8 fixed FVF layout ignores stored
  vertexShader; D3D9 declaration map supports FLOAT2/FLOAT3/FLOAT4/ARGB/RGBA
  but uninstance supports only FLOAT3/ARGB/FLOAT2; PS2 requires VU1
  pipelines/PDS rights and `RW_PS2` DMA address fixing.

### Alternatives considered / rejected / deferred (core3)

1. **Synthesize PS2/Xbox native raster bytes from decoded canonical pixels
   instead of retaining source raw ranges** — rejected: writer needs to
   reproduce reference byte streams including GIF headers, alignment/padding,
   tex0 metadata and palette order; copying retained raw source regions
   (same zero-copy policy as wire TXD writer) gives byte-exact oracle parity.
   Downside: writer requires source Buffer like existing wire writers.
2. **Emulate PS2 C1555 palette reference broken output** — rejected:
   reference copies 2-byte entries into 4-byte palette and leaves remainder
   uninitialized; not deterministic semantics. Parse metadata correctly and
   reject conversion with support matrix documenting source evidence.
3. **Decode oldstyle PS2 multi-level using packed ALIGN64 layout** — rejected
   for parity: reference produces OOB/undefined for level>0; Vine rejects
   level>0 (level0 works), preserving metadata offsets matching reference
   rasterLock. A future non-reference extension could expose true packed
   layout if real assets need it.
4. **Decode D3D9 depth/float/exotic formats by ignoring header RW format like
   reference** — rejected: reference returns raw/garbage or nil depending on
   RW format field; Vine keeps safe direct decoders for core2 supported
   formats (G16R16/A16B16G16R16/L16/A8P8) and rejects depth/float/cube as
   documented divergences rather than copying corrupt bytes.
5. **Remove extended PNG 16-bit/gray1-4 decoding to match reference nil** —
   rejected: existing core2/port tests/callers use extended decoder as a
   documented superset; added exact `decode_png_librw` subset and oracle tests
   instead; core2/port expectations unchanged.
6. **Mutate Geometry in place for native uninstance output / add typed plugin
   fields** — rejected: kept `NativeInstance` side-car with canonical arrays
   (same side-car pattern as `ClumpedObjects`/`ResolvedClump`) so core
   `Geometry` structs/constructors remain compatible.
7. **Implement PS2 native instance conversion using guessed default VU1
   layout** — rejected: reference `objUninstance` depends on PS2
   PDS/VU1 pipeline state, `collectData` UNPACK tags, skin/ADC flags and
   `fixDmaOffsets` only under `RW_PS2`; without pipeline metadata/real PS2
   runtime conversion is not portable. Metadata parse tested; `ok=false`.
8. **Keep core2 fixtures as-is and only add core3 duplicates** — rejected:
   core2 fixtures lacked required ID_EXTENSION chunks (librw TexDictionary
   parse failed), PS2 fixtures omitted TEXTURE type bits, PS2 v0 fixture was
   wrongly swizzled, and Xbox uncompressed fixtures encoded format in the
   compression byte. Updated core2 fixture generation + expectations
   (`ps2_c555` reject, Xbox header0) so both experiments share valid streams.
9. **Always run oracle writer after decoding levels** — rejected: reference
   `rasterToImage` mutates swizzled PS2 mip bytes during decode in some
   fixtures; oracle writes raw parsed texture state before conversion for
   fair writer byte parity.
10. **Normalize all parser depths to reference effective Raster::depth** —
    deferred: parser retains header depth as stream metadata (core2 tests
    expect it); writers emit effective depth matching reference; oracle
    tests compare hash/effective fields rather than header depth for PAL.

### Verification (core3)

Commands run from worktree root (`/var/home/boris/Projects/worktrees/vine-city/exp-librw-core3`):

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-core3/run.py
python3 vine-city/experiments/librw-core2/run.py
python3 vine-city/experiments/librw-port/run.py
python3 vine-city/experiments/librw-plugins/run.py
python3 vine-city/experiments/librw-wire/run.py
python3 vine-city/experiments/librw-scene/run.py
python3 vine-city/experiments/librw-engine/run_tests.py
```

Results:
- core3: `verification.json ok=true`, all 9 checks, `fails=0`:
  - C++ oracle TXD hash parity across core3 fixtures + selected core2
    fixtures; crash-fixture evidence (ps2_c555/ps2_depth_d16/d3d9_cube_flags/
    gl3_pal8 oracle rc nonzero); writer byte parity for 13 core3 + 16 core2
    fixtures (PS2/Xbox/D3D9 depth/unknown).
  - PNG: extended hashes vs meta + oracle exact reference subset (16-bit/
    gray1-4 rejection, gray/LA conversion, tRNS, palette depths, APNG,
    even-width pal4, odd-width pal4 reference bug documented).
  - Native geometry: Xbox/D3D8/D3D9 exact oracle hashes for positions/
    normals/colors/UV/indices/triangles; PS2 metadata parse + Vine reject.
  - Format support matrices PS2/XBOX assert reject/accept classifications.
- core2: verification ok=true (10 checks), fails=0 after fixture updates.
- port: verification ok=true incl `oracle_compare: ok`.
- plugins: 97 passed / 0 failed.
- wire: 89 passed / 0 failed.
- scene: 66/66; engine: 61/61.
