# librw core2 parity experiment

Closes remaining RenderWare core/format parity gaps against the reference
`librw` clone without touching host/renderer code.  Public library additions
live under `vine-city/librw/{geometry,raster,texture,image,material}` and one
new field each on `Texture`/`Material`; all parsing/decoding/encoding/quantizing
is Vine over generic linear `Buffer`/`Array` values (no host assets, no
`Arc`/`Mutex`, no VM atomics, no `&IO`).

## Run

From the worktree root:

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-core2/run.py
```

`run.py` generates synthetic fixtures under `/tmp/opencode/librw-core2`
(no game assets committed), compiles `oracle/tristrip_oracle.cpp` against the
read-only reference `librw` NULL build (`/tmp/opencode/librw-oracle-build`,
building it via `testbench/librw/build.sh dump` if missing), runs
`main.vi`, and invokes `verify.py`.  Latest result: `verification.json ok=true`
(all 11 checks pass, 4-case real DFF transcript exact, 12 synthetic cases exact).

## Coverage

- **Geometry/tristrips** (`geometry/geometry.vi`): `build_tristrips`,
  `verify_tristrip_mesh`, `correct_tristrip_winding`, `generate_triangles`,
  `build_meshes` ported from `tristrip.cpp`/`geometry.cpp`.  Exact transcript
  comparison against reference `Geometry::buildTristrips`,
  `correctTristripWinding` and `generateTriangles` on 12 synthetic cases
  (single/pair/chain/fan/disconnected/same-directed/multi-material/split/quad
  grid/72-ish grid6) plus real Infernus (multi-material geometries) and wheels
  meshes; `triangles_from_meshes` kept backwards-compatible old ordering for
  existing scene/render outputs, while `generate_triangles` is exact librw
  ordering (degenerate strip windows skipped).  Empty-material meshes are
  handled robustly (librw's `verifyMesh` underflows on zero-index meshes).
- **Raster/texture formats** (`raster/raster.vi`, `texture/texture.vi`):
  - DXT2/DXT4 decode with DXT3/DXT5 block layouts, left premultiplied like
    librw (which never un-premultiplies and does not expose DXT2/4 via
    `rasterToImage`); explicit `unpremultiply_rgba` helper tested.
  - Xbox native TXD header parse + Xbox swizzle `unswizzle` and `rasterToImage`
    paths: DXT1/3/5 custom formats (DXT1 `hasAlpha=false` removeMask),
    C8888/C888/C1555/C555, P8 palette (BGRA -> RGBA conversion), non-power-of-2
    swizzle dimensions; C565/C4444/LUM8/PAL4 reject like librw.
  - PS2 native TXD nested header (`StreamRasterExt`, tex0/mip fields) parse +
    decode: PSMCT32 (RGBA bytes, alpha /128), PSMCT24 (4-byte slots), PSMCT16S
    C1555/C555 (ABGR1555 byte order), PSMT8/PSMT4 palette textures with GS
    swizzle (`swizzle`/`unswizzleRaster`), CSM1 palette swap, palette alpha
    /128; oldstyle (version 0) and newstyle (version >=2 GIF-packet) data
    offsets.  PS2 PSMZ/depth and unsupported PS2 pixel formats reject.
  - GL3 native layouts: C8888 RGBA bytes, C888 RGB888 bytes, C1555 RGBA5551
    (different bit order from D3D ARGB1555), bottom-up row order for
    uncompressed and compressed (vertical flip via decoded rows), DXT1 fixture.
  - D3D9 additional formats A8P8, G16R16, A16B16G16R16, L16; D3D9 depth/float/
    packed-normal formats reject (`ok=false`) and `d3d9_format_image_support`
    exposes the 0 supported / 1 raw-only / 2 unknown matrix.  D3D9 cube flag
    `flags & 2` rejects decode (librw "Can't have cube maps yet").
  - Palette byte order/alpha edge fixtures: D3D8 PAL8 `has_alpha=false` forces
    palette alpha 255; D3D8 PAL4 `has_alpha=true` keeps alpha and low-nibble
    ordering; D3D9 P8; Xbox BGRA palette; PS2 CSM1/alpha scaling.
  - Texture objects carry `ref_count` and retained raw plugin/extension chunks
    (`plugins`); synthetic extension fixture verifies raw retention.
- **Image parity** (`image/image.vi`): PNG Adam7 interlace for all 7 passes with
  color types 0/2/3/4/6, bit depths 1/2/4/8/16, palette/tRNS (tRNS now updates
  palette alpha as well as canonical pixels), APNG default-image decode (acTL/
  fdAT ignored); 16-bit samples downscaled to high byte (librw lodepng path
  does not handle raw 16-bit output; documented).  librw image.cpp helpers:
  `make_mask`, `apply_mask` (including 16/24-bit mask rejection and indexed
  palette masks), `remove_mask`, `extract_mask` (8-bit indexed grayscale +
  alpha indices), `compress_palette`, `unpalletize`, `palettize` (octree
  ColorQuant port verified against an independent Python port), `convert_to32`,
  and RGB565/RGB555/ARGB1555 conversion helpers.  `with_mask`,
  `apply_mask`, `with_alpha_removed`, `extract_mask` methods stay available;
  `extract_mask` now matches librw semantics.
- **Object/core + stream** (`material/material.vi`, tests): material list
  duplicate references preserve `ref_count` counts matching librw addRef/
  destroy pairs; light/camera core `ClumpObjects` parse/write/old-API checked;
  native geometry with WarDrum 16-bit BinMesh + Xbox VertexFormat + PS2
  NativeData plugin chunks parse/write roundtrip; stream writer padding
  lengths 0..8, unconditional empty plugin extension, plugin chunk copy,
  fixed string and `ID_UNICODESTRING` header retention (librw has no Unicode
  string codec beyond the ID constant).

## Verified commands

```sh
python3 vine-city/experiments/librw-core2/run.py
python3 vine-city/experiments/librw-port/run.py
python3 vine-city/experiments/librw-wire/run.py
python3 vine-city/experiments/librw-plugins/run.py
python3 vine-city/experiments/librw-scene/run.py
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-render \
  --report /tmp/opencode/librw-core2/parity_report.json
```

Latest results: core2 `verification.json ok=true`; port `verification ok`
(all checks incl oracle); wire 89 passed; plugins 97 passed; scene 43/43;
oracle parity `ok=True` data 3673/3673 Infernus+wheels checks and
20317/20317 corpus checks.

## Limitations / documented gaps

- PS2 mip chains beyond level 0 follow reference offset formulas but are only
  fixture-tested at level 0; PS2 PSMZ depth rasters and palette pixel formats
  other than C8888 (`PAL8+C1555`) are not converted (librw conversion itself
  rejects/does not implement them).
- PS2/Xbox writers remain outside core; core writes parsed objects with
  retained raw extensions only where existing writers support platforms
  (D3D8/D3D9/GL3 in `plugins/wire.vi`).
- GL3 DXT raw layout is flipped to top-down canonical decode; no GL3 palette
  format (GL3 native header has no palette read path in librw).
- DXT2/DXT4 un-premultiply is opt-in helper only; default matches librw's lack
  of un-premultiply.  D3D9 depth/float/cube/volume formats are classified and
  rejected, not converted to RGBA.
- `palettize` leaves unused palette entries zero (deterministic; librw copies
  uninitialized stack entries there).
- PNG 16-bit samples are not preserved at 16-bit precision; APNG extra frames
  are ignored (librw uses same lodepng default-image behavior).
- `triangles_from_meshes` keeps legacy odd-window vertex order for existing
  scene determinism; use `generate_triangles` for librw-exact order.
- `tristrip.cpp` `tunnel()` is disabled/commented out in reference
  `buildTristrips`; not ported.
