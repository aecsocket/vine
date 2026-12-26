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
