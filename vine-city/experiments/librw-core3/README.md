# librw core3 parity experiment

Closes remaining core/native-format parity gaps from `exp/librw-core2`,
matching the reference `librw` clone where it implements conversion and
documenting/testing exact reference rejections/limitations where it does not.
All parsing/decoding/encoding/writing is Vine over generic linear
`Buffer`/`Array` values; the C++ oracle uses the unmodified reference clone's
NULL build in `/tmp/opencode/librw-oracle-build` (never committed).

## Run

From the worktree root:

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-core3/run.py
```

`run.py` generates core2 + core3 fixtures under `/tmp/opencode/librw-core3`
(and regenerates core2 fixtures under `/tmp/opencode/librw-core2`), builds
`oracle/format_oracle.cpp` against `librw_null.a`, runs `main.vi`, runs the
oracle on TXD/native-geometry/PNG fixtures, and runs `verify.py`.
Latest result: `verification.json ok=true` (all 9 checks) and `fails=0`.

## Coverage / closed gaps

- **PS2/Xbox native writers** (`texture/texture.vi`, dispatch in
  `plugins/wire.vi`): `ps2_texture_native_stream_size` /
  `write_ps2_texture_native_stream_at` and
  `xbox_texture_native_stream_size` / `write_xbox_texture_native_stream_at`
  port `ps2::writeNativeTexture`/`getSizeNativeTexture` and
  `xbox::writeNativeTexture`/`getSizeNativeTexture`:
  - PS2 nested STRUCT/STRING layout, 64-byte `StreamRasterExt`, hidden
    tex0 address masking (`TBP0`/`CBP`), version selection from
    `Ps2Raster::Flags` (old v0/v1, newstyle v2), raw pixel/palette region.
  - Xbox ID_STRUCT header fields, effective format/depth/hasAlpha from
    `formatInfoRW`, 32/256-entry BGRA palettes, contiguous levels with
    `totalSize = align4(sum)`.
  - Writer bytes are compared byte-for-byte against librw's writer for all
    safe core3 fixtures and selected core2 fixtures (`writer_byte_parity`).
- **PS2 multi-level / PAL4 / palette pixel formats**:
  - `ps2_multi_new` (16x16 C8888 2-level newstyle, GIF headers + ALIGN16
    stride, miptbp/kl metadata) and `ps2_multi_pal8` (2-level PSMT8 swizzled
    with SWIZZLED8 min width 16) compare level pixel/palette hashes and bytes
    against the oracle.
  - `ps2_pal8_v1` (oldstyle v1 swizzled), oldstyle v0 unswizzled fixed
    (previous core2 fixture wrongly expected swizzled v0), `ps2_pal4_v0`
    (oldstyle packed nibbles) and core2 `ps2_pal8_new`/`ps2_pal4_new`
    (newstyle GS swizzle + CSM1/alpha) match the oracle.
  - PS2 palette C1555 (`ps2_pal8_c1555`) parses 2-byte ABGR1555 palette
    entries without OOB; conversion is rejected (`ok=false`) because
    `ps2raster.cpp` `rasterToImage` copies `pallength*2` raw palette bytes
    into 4-byte RGBA palette buffers and `convertPalette`'s C1555 branch is
    dead due a duplicated `C8888` check. Oracle returns a
    palette-corrupted indexed image; documented divergence.
  - `ps2_c555` rejected (ps2 `getRasterFormat` rejects C555 for textures);
    oracle crashes with "Invalid raster format".
  - `ps2_depth_d16` (type ZBUFFER / format D16): metadata retained,
    conversion rejected; reference `readNativeTexture` crashes because
    `rasterCreate` leaves `DONTALLOCATE` with nil pixels (oracle rc != 0).
  - Oldstyle multi-level (`ps2_multi_old`): level 0 decodes; level >0
    rejected because reference `rasterLock` advances by
    `ALIGN16(...) + 0x50` while oldstyle allocation packs ALIGN64 levels
    without GIF headers (OOB/undefined; oracle marked `ok=2`).
- **Xbox native raster semantics**:
  - Header byte 0 = uncompressed: C8888/C888/C1555/C555/C565/GREY and
    PAL4/PAL8 (one byte per pixel, 32/256-entry BGRA file palette) follow
    `xbox::rasterToImage`; uncompressed C888 rejection documented (reference
    asserts image bpp 3 == raster bpp 4 then unswizzles 3-byte).
  - Non-zero header byte = compression/custom format: only DXT1 (0x0C),
    DXT3/DXT2 alias (0x0E), DXT5/DXT4 alias (0x0F) convert; other
    non-zero bytes (e.g. `xbox_custom_bad` byte 6) reject matching
    `rasterToImage` default nil.
  - Writer asymmetry documented: `xbox::writeNativeTexture` writes
    `ras->format` into the header compression byte; for uncompressed inputs
    (byte 0) this becomes effective D3D format code (6/2/3/7/11...), so a
    re-read enters customFormat (rejected unless DXT) and PAL depth becomes 8.
    `main.vi` verifies raw level bytes and metadata allowing exactly this
    reference rewrite; writer bytes match oracle.
  - Xbox effective depth/hasAlpha quirks matched in writer; PAL4 32-entry
    file palette offset fixed.
- **D3D9 depth/cube/float/custom/volume rules**:
  - RW format D16/D24/D32 (`d3d9_depth_d32`) rejects conversion; oracle
    `rasterToImage` returns nil.
  - Cube flag (`flags & 2`, `d3d9_cube_flags`): metadata retained, decode
    rejected; reference `readNativeTexture` leaves raster uninitialized /
    crashes with "Can't have cube maps yet" (oracle rc != 0). D3D9 writer
    also drops the cube flag like reference ("no cube supported yet").
  - `flags & 8` customFormat with non-DXT d3d_format
    (`d3d9_custom_unknown`) rejects conversion; oracle returns nil.
  - Depth/float formats whose RW format is C8888 (`d3d9_depth_reject`,
    `d3d9_float_reject`) and exotic d3d formats (`A8P8`, `G16R16`,
    `A16B16G16R16`, `L16`) are documented divergences: reference
    `rasterToImage` switches on the RW format and ignores `d3dformat`, so it
    copies raw bytes / corrupts palette buffers; Vine rejects depth/float and
    decodes exotic formats directly as safe extensions (core2 expectations
    preserved).
  - No D3D9 volume format/object model exists in librw core (`Texture` has no
    volume fields; native header has no volume flag); renderer2's volume
    textures are an independent extension. Documented as no reference support.
- **GL3**: palette native format metadata parses but conversion rejects
  (`gl3 rasterCreateTexture` rejects palettes; oracle crashes/invalid format).
  Existing GL3 C8888/C888/C1555/DXT bottom-up behavior retained.
- **Native instance data / vertex format decode**
  (`geometry/geometry.vi::uninstance_native_geometry`):
  - Xbox: parses NativeData header (struct version >=0x35000, size/meshes/
    primType/stride/indexBuffer offsets) + VertexFormat plugin; decodes
    FLOAT3/COMPNORM positions/normals, D3DCOLOR BGRA->canonical, FLOAT2 UV
    sets, u16 indices, strip/list triangulation matching
    `xbox::defaultUninstanceCB`.
  - D3D8: parses fixed 43-byte mesh records + per-mesh index/vertex blocks;
    decodes fixed pos/normals/color/UV layout with `minVert` bias/bases.
  - D3D9: parses header/mesh table, vertex declarations including sentinel,
    global index buffer and two vertex stream descriptors/buffers; decodes
    POSITION/NORMAL FLOAT3, COLOR D3DCOLOR, TEXCOORD FLOAT2 (same map as
    `d3d9::defaultUninstanceCB`), strips/lists from BinMesh flags.
  - Oracle comparison on `xbox_strip`, `d3d8_strip`, `d3d9_strip` matches all
    vertex/normal/color/UV/index/triangle hashes exactly.
  - PS2: NativeData is per-mesh VU1/DMA raw blobs whose reference conversion
    (`ps2::objUninstance` + `MatPipeline::collectData` + PDS pipeline
    registry/VU1 programs) depends on PS2 pipeline state and DMA fixups only
    compiled under `RW_PS2`; `uninstance_native_geometry` reports `ok=false`
    with `platform=4` metadata retained (oracle `readNativeData` parse ok).
- **PNG reference semantics**: added `png_ihdr`, `png_librw_read_supported`,
  `decode_png_librw` matching `png.cpp::readPNG` exactly on top of the
  extended `decode_png`:
  - lodepng `color_convert=0` keeps PNG source bitdepth/color; `readPNG`
    only handles `4-bit PALETTE` and `8-bit` raw formats. 16-bit PNGs
    (gray/RGB/RGBA) return nil in reference (NOT downscaled); gray 1/2/4
    non-palette also nil. Vine's extended decoder still supports them;
    `decode_png_librw` returns empty/not-ok matching oracle.
  - 8-bit gray/LA go through second lodepng decode -> RGBA32; tRNS key
    applied for gray/RGB; palette tRNS applied to palette alpha; palette
    8-bit with <=16 entries reports reference depth 4 (one byte per index);
    APNG animation chunks ignored, default IDAT image decoded.
  - `adam7_pal4.png` width 9 exposes reference `expandPal4_BE` bug (only
    `w/2` pairs; final pixel per odd row left uninitialized); even-width
    `pal4_8.png` matches oracle exactly. Documented as reference limitation.
- **Core2 fixture updates** (expectations fixed): valid empty ID_EXTENSION
  chunks added for librw `PluginList::streamRead`; PS2 fixture rformats
  include type=TEXTURE (4); `ps2_pal8_old` v0 unswizzled data; `ps2_c555`
  now rejects; Xbox uncompressed fixtures use header compression byte 0
  (proper uncompressed); Xbox P8 still decodes with 32-entry/256-entry palette
  handling.

## Reference limitations / divergences (not bugs in Vine)

- Reference `ps2raster.cpp` oldstyle multi-level `rasterLock` offset bug;
  PSMZ/ZBUFFER/D16-D32 read crashes; C555 rejected; palette C1555 broken;
  previous fixtures lacked type bits.
- Reference Xbox uncompressed writer writes effective format into compression
  byte (lossy re-read), uncompressed C888 bpp mismatch, `rasterToImage`
  asserts on C565/C4444/LUM8 (UB in NDEBUG).
- Reference D3D9 cube unsupported/crash, D3D depth/float/exotic formats
  ignored by `rasterToImage` (RW format driven), palette conversion buffer
  overflow, volume absent.
- Reference PNG 16-bit/gray1/2/4 nil, odd-width pal4 last pixel uninitialized.
- PS2 native instance decode depends on VU1/PDS pipeline context; not
  portably convertible from core NativeData metadata alone.
- Reference PS2 `StreamRasterExt` `version<2` oldstyle layout/pixel bounds
  assumptions; `tex0` address bits are masked on read.
- GL3 native palette rejected; compressed GL3 `rasterToImage` rejects
  (Vine decode is a documented extension).

## Verified commands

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

Latest results:
- core3: `verification.json ok=true`, all 9 checks, `fails=0` (oracle
  TXD hash parity, writer byte parity, PNG reference/extended, native instance
  oracle, support matrix, crash-fixture evidence).
- core2: `verification ok`, all 10 checks (fixtures regenerated with valid
  extensions and corrected PS2/Xbox headers, expectations updated).
- port: `verification ok`, all checks incl `oracle_compare: ok`.
- plugins: 97 passed / 0 failed.
- wire: 89 passed / 0 failed.
- scene: 66/66 checks pass.
- engine: 61/61 checks pass.
