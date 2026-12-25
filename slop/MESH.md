# MESH / RenderWare asset loading + textured Vine renderer

Experiment branch: `exp/mesh-base` (based on `exp/surface-display` @ `140ae255`).
Status: **base implementation works and is independently verified** on real GTA
Vice City `infernus.dff` + `infernus.txd`. See
`vine-city/experiments/mesh-base/README.md` for run commands, exact outputs and
stats. Related notes: `slop/DISPLAY.md` (Surface/Display capability split),
`slop/MEMORY.md` (flat `Buffer`/`Blob` storage, future `Shared<T>`).

## Goal

Stand up the RenderWare data layer for Vine City in Vine itself: read real
`Clump`/`Geometry`/`Material`/`TexDictionary` streams, decode DXT textures, and
draw the real car with textures through a linear pixel buffer and the existing
`Surface` + `Display` split. No faked/pre-rendered pixels, no DFF/TXD parsing
or rasterization in host Rust.

## What was built (Vine unless noted)

- `hivm/hivm/buffer/buffer.vi` + host `hivm/src/buffer.rs`: flat linear
  `Buffer` (copied/adapted from `exp/flat-buffer`) plus `from_file`,
  `byte_len`, `load_u8`, `load_u16_le`, `load_u32_le`. `store_u32`/load_u32/
  bulk read-write/fill/export_ppm came from flat-buffer.
- `mesh_lib.vi`:
  - **Stream/chunk reader**: 12-byte header `(type, length, libraryID)`,
    `libraryIDUnpackVersion` / `libraryIDUnpackBuild` ported from librw
    `rwbase.h`; `read_chunk_hdr` + `find_chunk` scan with skip-length, stop at
    `ID_NAOBJECT`, and strict payload bounds checks. PC assets are
    little-endian (library ID `0x1003ffff` -> version `0x34003`, build
    `0xffff`). All reads go through bounds-checked `Buffer` loads (default 0 on
    short read).
  - **DFF/Clump parser**: clump `STRUCT` (numAtomics, numLights/numCameras if
    version > `0x33000`), `FRAMELIST` (27 frames, 56-byte record:
    right/up/at/pos + parent + matflag), `GEOMETRYLIST` count + `GEOMETRY`
    chunks, `ATOMIC` chunks (frame/geometry/flags). Geometry parser follows
    librw `Geometry::streamRead`: flags + 8-bit texcoord-set count, old
    `<0x34000` surface props skip, `PRELIT` colours if set, all texcoord sets,
    16-bit packed triangle indices + matId, morph targets (bounding sphere,
    hasVertices/hasNormals, positions/normals). `MATLIST` supports negative
    new-material indices and non-negative duplicate indices; `MATERIAL`
    parses colour, textured flag, surface props (`<0x30400` defaults), and a
    `TEXTURE` child (`STRUCT` filter/addressing + two `STRING` chunks
    name/mask), resolving name (or mask fallback) against the TXD names.
    Trailing geometry/material/atomic plugin chunks are skipped by chunk
    bounds.
  - **TXD parser + DXT decoder**: `TEXDICTIONARY` `STRUCT` (`numTex: u16`,
    `device: u16`), `TEXTURENATIVE` D3D8 header inside its `STRUCT` chunk
    (platform 8, filter/addressing, 32-byte name, 32-byte mask, format,
    hasAlpha, width/height, depth/numLevels/type/compression), palette skip
    for PAL4/PAL8, then level sizes/data. Level-0 data offsets are used by the
    Vine DXT decoder: DXT1 (4-colour + 1-bit cutout mode), DXT3 (4-bit
    explicit alpha + always 4-colour), DXT5 (8-alpha palette + 16-bit index
    colours; implemented per spec but not exercised by this TXD), and basic
    uncompressed C8888/C565/C888 fallbacks (also not exercised here).
    Decoded RGBA words go to a linear atlas `Buffer`; alpha classification is
    computed while decoding (0 opaque, 1 cutout, 2 smooth).
  - **Renderer**: frame LTM hierarchy (`right/up/at/pos` columns, parent
    multiply), model bounds from transformed vertices, camera auto-fit based
    on bounding radius. Per-view: `Mat4::look_at` + perspective; per-atomic
    `mvp = proj * view * ltm`; per-triangle clip projection, near `w` reject,
    signed screen-area backface cull (right-handed CCW front => negative area
    with screen y down), scanline spans per row (sorted-y edges, horizontal
    span), plane gradients for depth and `1/w`, `u/w`, `v/w` in screen space
    (perspective-correct), depth test/write in a linear depth `Buffer`,
    nearest sampling from the atlas `Buffer` with wrap (`filterAddressing`
    `0x1106` => WRAP/WRAP), material RGB tint multiply, flat directional light
    folded into material RGB, two-pass alpha: pass 0 opaque + cutout (depth
    test/write, discard alpha < 128 for cutout), pass 1 smooth alpha (depth
    test only, blend with clear colour). Colour Buffer is 0x00RRGGBB words.
    Hero view flushed to `Surface` with 16-pixel `write_span` calls and
    presented via `Display::present` (headless `--screenshot`).
- Host Rust changes: only `hivm/src/buffer.rs` (flat Buffer ExtFns),
  `hivm/hivm/buffer/buffer.vi`, module wiring in `hivm/src/lib.rs`,
  `hivm/src/main.rs`, `hivm/hivm/hivm.vi`. No parsing/rendering Rust.

## Verified results

Independent Python parser/decoder (`verify.py`) confirms:
- DFF: 12 atomics, 27 frames, 12 geometries, 41 materials, 2,429 vertices,
  1,915 triangles, 25 textured materials referencing 4 TXD names; bounds
  `(-1.359..,-2.714..,-0.712..) .. (1.359..,2.818..,0.707..)`, radius
  3.1628. Counts/bounds match Vine `mesh_info.json`.
- TXD: 5 textures `white64a`/`white128a` (DXT3, 0x8300, alpha masks),
  `infernus86speca`/`infernus86body128a`/`infernus868bit128` (DXT1, 0x8200).
  Independent DXT decode equals Vine raw RGB and alpha-checker previews
  pixel-for-pixel. `crackedglass128a`/`scratcha64` are masks of `white128a`/
  `white64a`, not separate texture names.
- Screenshots (`front34`, `rear34`, `top`, 320x240) all non-blank with
  11,798-18,394 non-background pixels, 771-1,096 unique colours; `hero.tga`
  equals `front34.ppm`; FNV checksum `979205580` matches Surface checksum.
  Visual inspection of the images shows a complete green Infernus with body
  texture seams, wheels, lights, grille/trim, and cracked-glass/scratch masks.
- Release run ~5.3 s total (including parse, DXT decode/previews, 3 renders,
  Surface flush/present), 19.4M extrinsic interactions across an earlier
  3-view run with 80.99M total interactions.

## Alternatives considered

### Data loading / stream access
- **Per-byte host callbacks / `IO` File reads in the parser** (`read_byte`
  per field): rejected. Each is an extrinsic round-trip; parsing would be
  slow and mixes file authority with pure parsing. Chosen: host `from_file`
  reads bytes once into one linear `Buffer`; all parsing uses bounded
  `load_u8/u16/u32_le` ExtFns from Vine. This is setup cost only, not a hot
  per-pixel loop.
- **`List[N32]`/`Array[N32]` of bytes**: rejected. List indexing is O(n), Array
  is O(log n) with tree-node memory overhead for 122 KiB/53 KiB blobs;
  flat Buffer is dense with O(1) host extent indexing.
- **Faithful mutable `Stream` cursor object vs offset-window functions**:
  chose functional chunk windows (`ChunkHdr { payload, end }` + `find_chunk`
  scanning a bounded slice) because `Buffer` is linear and cannot sit inside a
  copyable struct; same skip/NAOBJECT semantics, simpler bounds safety.
- **Native-endian vs explicit little-endian**: these PC assets are
  little-endian; explicit LE helpers keep byte order documented. Big-endian
  console RW streams would need a swap layer (deferred).
- **Parsing in Rust for speed**: explicitly rejected by task; only file load
  and Buffer plumbing in Rust.

### Parsed data representation / lifetime
- **List-based structures** (like surface-display renderer): O(n) random
  vertex access; rejected for geometry arrays.
- **`struct*` + persistent `Array[T]` fields** (chosen base): ergonomic Vine
  types, O(log n) access, cheap copy/drop via Fork/Drop, easy to freeze later.
  Cost: tree nodes per collection and per-access ext arithmetic; acceptable
  at 2.4k verts / 1.9k tris but a known hot-path limit. Alternative deferred:
  flatten geometry into custom `Buffer` vertex/index streams (SoA words) for
  O(1) load and hardware-friendly layout.
- **`Shared<T>` frozen parsed Clump/textures now**: deliberately deferred;
  task says base can use clear Vine structs/Buffers; current structs use only
  fork/drop `Array`/String primitives and the atlas is one linear Buffer, so
  they are structured for later freezing (`Shared<Clump>`, shared immutable
  atlas `Blob` vs linear mutable render targets).
- **Texture storage per texture as `Array[N32]`/Buffer**: rejected multiple
  linear handles inside structs; chose one linear atlas `Buffer` with
  `(offset,width,height,alpha_kind)` metadata arrays so sampling is one
  `load_u32` and lifetime stays single-owner.

### Texturing / codec / sampling
- **Host-side DXT decode / PNG libs**: rejected by task; DXT1/3/5 and basic
  uncompressed decode are Vine code. Pillow only converts exported PPMs to
  PNG for verification/preview.
- **Palette-per-pixel vs palette-per-block**: chose per-block palette
  precompute with per-pixel index lookup and branchless-ish channel packing;
  DXT3 color block is always 4-colour so reuse DXT1 4-colour palette.
- **Mipmaps/trilinear/bilinear**: deferred. Level 0 + nearest wrap is enough
  to prove real textured rendering; bilinear costs 4 atlas loads + blends per
  pixel and mip selection needs LOD. Note `white64a`/`white128a` white RGB is
  expected; their alpha masks are visible in `_alpha` previews and on glass.
- **Alpha handling**: alpha-test-only would make cracked glass opaque / lose
  soft alpha; single-pass blending has depth-write/order issues. Chosen
  two-pass opaque/cutout then depth-tested smooth blend. Deferred: sort
  transparent triangles or per-pixel depth peeling/sorted RGBA layers.
- **Material lighting**: unlit was considered (simplest, fastest); added a
  flat directional light from transformed face normals folded into material
  RGB at triangle setup only (no per-pixel lighting cost). Gouraud/specular/
  world lights deferred; surfaceProps are parsed/stored but not used for
  shading/specular.

### Rasterization / framebuffer
- **Local `Array[N32]`/`Array[F32]` framebuffer** (surface-display style):
  rejected for this base because per-pixel tree indexing adds ext arithmetic
  and memory overhead; instead color and depth are linear `Buffer`s with
  per-pixel `load_u32`/`store_u32` extents. That trades host ext call cost
  (~0.5 µs/load-store) for dense O(1) access and one `fill` clear.
- **Dual Buffer home for color/depth (chosen)** vs writing directly into
  `Surface` through `write_span`: Surface is a presenter/render-target
  capability, not the rasterizer's mutable pixel loop; Buffer also enables
  offline PPM export and FNV verification, then a 16-pixel span flush to
  Surface and `Display::present`. Future: bulk `Buffer -> Surface` upload or
  split disjoint band buffers for parallel fragment work.
- **Per-pixel edge-function bbox loop** (existing renderer): rejected as
  primary path; scanline spans with affine plane gradients cut edge tests and
  barycentric math per pixel (only 4 F32 increments/pixel for z, iw, uw, vw
  plus 2 divisions for UV). Tile-binned parallel rasterization remains the
  long-term HIVM direction (`slop/DISPLAY.md`).
- **Affine UV interpolation** rejected: UVs range outside [0,1] (v up to
  ~2.97) and perspective distortion is visible on large body panels; `u/w`,
  `v/w`, `1/w` plane interpolation gives perspective-correct UVs. Depth is
  linear in screen space for planar triangles under perspective, so depth is
  interpolated affinely without per-pixel divide. Integer fixed-point depth
  (24-bit) avoids F32 bit conversion in the depth buffer.
- **Near-plane clipping**: full Sutherland-Hodgman polygon clipping deferred;
  auto-framed cameras guarantee all model vertices have positive `w`, and
  triangles with `w <= 0.001` are rejected defensively.
- **Backface culling**: initial two-sided rendering considered; verified
  geometry winding matches vertex normals (CCW outward) and screen signed area
  is negative for front faces, so culling `area >= 0` halves work and is
  enabled. Per-material two-sided flag not needed for this car; disable line
  is one condition if a future asset needs it.
- **Camera**: fixed hand-picked origins rejected in favor of auto-fit from
  transformed model bounds (works for arbitrary clumps, independent of model
  scale/offset); three dirs chosen: front-right/up 3/4, rear-left/up 3/4, top
  view (up +Y).

## Open questions / next experiments

1. Flatten geometry/UV/index arrays into linear `Buffer` streams (SoA) and
   measure vertex-setup cost; compare `Array` vs Buffer vs persistent packed
   mesh for textured rendering.
2. Measure full-resolution benchmark (480x360) per-stage timings cleanly
   (serialize host timers or instrument stages without reordering) and check
   whether per-pixel Buffer extents are the bottleneck vs F32 arithmetic.
3. Shared immutable asset `Blob`/`Shared<Clump>` for read-only parallel
   fragment workers; split color Buffer into disjoint row/tile regions for
   concurrent bands + join before present; bulk `Buffer -> Surface` upload.
4. Bilinear + mip level selection with texture LOD; compare nearest/bilinear
   quality and cost; support palettes/other RW formats and older clump
   versions; add plugin parsing (matfx/skin) and animation/skinning later.
5. Alpha-correct transparency: sort transparent triangles by view depth or
   per-pixel alpha compositing order; test with additional car models/world
   dff/txd assets; validate coordinate conventions across models.
6. Integrate into a real RenderWare-style object/device seam
   (`Atomic`/`Geometry`/`Texture` API matching `reVC`/`librw` call sites) so
   game code can use the Vine loader directly instead of the experiment
   `run_mesh_base` entrypoint.

## Rejected / questionable ideas (summary)

- Parsing or DXT decoding in host Rust (violates goal; only plumbing allowed).
- Per-byte file/IO reads or per-texel sampling through host callbacks in hot
  loops (interaction/extrinsic cost dominates; flat Buffer / bulk ops first).
- Per-pixel edge tests + barycentric recomputation and `Array` framebuffers
  (verified slower/complex; scanline + Buffer chosen for base).
- Affine UVs, alpha-test-only glass, blended pass writing depth, unsorted
  depth-write transparency (rejected for visual/correctness reasons).
- Faking texture output or using pre-rendered car images (explicitly not
  done; every pixel comes from parsed DFF geometry + decoded TXD pixels).
- Treating texture mask names (`crackedglass128a`, `scratcha64`) as texture
  dictionary names; they are masks on `white128a`/`white64a` and are resolved
  via the DFF `TEXTURE` name string.

## 1080p OOM diagnosis and fixes (Dec 2026)

- The 1080p failure was IVM internal heap exhaustion (`allocator.rs` OOM),
  not host pixel-buffer memory (~16 MB for color+depth). The largest graph
  contributor is the per-pixel raster loop (depth/atlas/color Buffer ExtFns
  over all pixels/overdraw), plus the full-frame `flush_color_to_surface`
  16-pixel `write_span` loop (~130k spans / ~2M loads at 1080p).
- Fixed `Allocator::fork` off-by-one (`len / (count - index)`); `workers=1`
  previously received only half the 4 GiB heap.
- Bumped 64-bit `HEAP_SIZE_BYTES` to 8 GiB (`1 << 33`), automatic fallback.
- Added 32-row-band + 32-pixel-chunk rendering (`render_view_bands`); at
  1920x1080 single front view: 43.3 s, heap peak 110 MB, 630.6M interactions
  (144.5M extrinsic). Skipped the full-frame 16px span flush in the high-res
  path and exported the linear Buffer PPM directly from Vine.

## Misaligned windows/doors/wheels fix (Dec 2026)

Raw vehicle DFF is not a single ready-to-draw car:
- It contains `*_dam` and `*_ok` pairs (`windscreen_hi_dam/ok`,
  `door_*_hi_dam/ok`, `bonnet_hi_dam/ok`, `bump_front_hi_dam/ok`) plus
  `chassis_hi` and `chassis_vlo`. reVC's `HideDamagedAtomicCB` hides `_dam`,
  and normal rendering uses the `_hi`/`_ok` parts, not `chassis_vlo`.
  Our first renderer drew all of them, causing overlapping/doubled cracked
  windscreen and misaligned doors/hood/bumpers.
- Wheels are separate: DFF only has `wheel_*_dummy` frames; `wheels.DFF` +
  `wheels.TXD` provide `wheel_rim_l0` (model ID 237, scale 0.74 from
  `default.ide`), attached to the four dummy frames. We parse NodeName frame
  plugin chunks, filter `_dam`/`_vlo`/`_lo` atomics, append scaled wheel
  geometry and atomics, and merge wheel textures into the decode atlas.
- Corrected renders show the intact tinted windscreen, dark interior, correct
  doors/hood/bumpers and silver wheel rims.

## Mesh-tiled experiment (32x32 tiles) — Dec 2026 (updated with corrected vehicle)

Branch `exp/mesh-tiled` (merged `exp/mesh-base` @ `6687386d`, including
`b77b3f39`); see `slop/TILED.md` and
`vine-city/experiments/mesh-tiled/README.md`.

- Ported the corrected vehicle preprocessing into
  `vine-city/experiments/mesh-tiled/mesh_lib.vi` + `tiled_lib.vi`: NodeName
  frame plugin parsing, hide `_dam`/`_vlo`/`_lo` atomics (6 of 12 hidden:
  `windscreen_hi_dam`, `door_rf_hi_dam`, `door_lf_hi_dam`,
  `bump_front_hi_dam`, `bonnet_hi_dam`, `chassis_vlo`), merge Infernus (5) +
  wheels (11) TXD textures into a 16-texture atlas decoded from the correct
  source buffer, load `wheel_rim_l0` geometry (113 verts/110 tris, model 237,
  scale 0.74) from `wheels.DFF`, append geometry 12 and attach atomics at
  `wheel_rf/rb/lf/lb_dummy`.  Corrected DFF stats: 13 geometries, 10 visible
  atomics (12 requested), 2,542 vertices, 2,025 triangles, bounds
  `(-1.359,-2.684,-0.620)..(1.359,2.818,0.686)`, radius `3.13730359`.
- Kept the 32x32 tiled renderer (tile pool/page table/binning/fused tokens,
  `hivm/src/tiled.rs`, `hivm/hivm/tiled/tiled.vi`, `tiled_lib.vi`); picked up
  `b77b3f39` IVM allocator/heap fixes + copied band renderer via merge.
- Verified: all three 320x240 views (`rear34`,`top`,`front34`) are **0
  differing pixels** vs corrected `mesh-base` screenshots (intact windows,
  doors, hood, wheel rims/tyres); `front34` Surface FNV is **`2574759398`**
  (matches corrected `mesh-base/mesh_info.json`); independent DFF/TXD/DXT
  parse/decode matches all 16 textures; `multi3` 480x360 renders 3 instances
  sharing the mesh/merged atlas.
- Tiling costs 6.67% padding (80 tiles = 655,360 B vs 614,400 B flat at
  320x240; 180 tiles = 1,474,560 B vs 1,382,400 B at 480x360) + 4 B/tile page
  table; pool peak 180 tiles, 260 allocs/frees with slot reuse; 112 binds for
  116,970 fragment tests (0.0958%).  Per-view render_ms: rear34 2,052;
  top 3,148; front34 3,574; multi3 12,067; process wall 23.06 s, 484.7 M
  interactions, 128.5 M extrinsic, 514.4 MB heap.  Corrected mesh-base runs
  setup+DXT+3 views in 14.90 s / 345.5 M interactions / 78.8 M extrinsic /
  163.4 MB heap; with the extra 3-instance view tiled is ~1.55x wall.  Tiles
  remain 8 KiB independent units for future sparse/parallel/HIVM execution.
- Gotchas in TILED.md: plain-N32 side-effecting extrinsics are unordered
  (needed per-tile dependency token chain for deterministic blend ordering and
  opaque-before-blend order); flexible `struct*` copies cause OOM/heap blowup;
  benchmark begin gate needs a data dependency (`hivm:bench:begin_dep`);
  merged wheel textures must decode from `wheels.TXD`, not Infernus TXD.
- Alternatives (32 vs 16 vs 64 tile size, host vs Buffer tile backing, fused
  fragment ops vs separate get/put, binning lists vs bitmask, scanline vs edge
  raster, full near-plane clipping, alpha ordering/sorting, texture sampling
  before vs after depth, compositing/present paths, wheel-model merge vs separate
  instance, name-suffix filtering vs geometry deletion) are in `slop/TILED.md`.
