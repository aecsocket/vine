# TILED / tiled/paged render target experiments

Experiment branch: `exp/mesh-tiled` (merged `exp/mesh-base` @ `6687386d`,
including `b77b3f39` tile-band/IVM fixes and corrected vehicle preprocessing).
Status: **implemented and verified** — renders the corrected real textured
Infernus (hidden `_dam`/`_vlo`/`_lo` atomics + scaled `wheel_rim_l0` geometry +
16-texture merged atlas) with 32x32 color+depth tiles, page table, tile pool,
per-tile triangle binning and rasterization; single-car 320x240 views are
pixel-identical to the corrected flat-buffer `mesh-base` output, plus a
3-instance 480x360 scene sharing one mesh/atlas.
Artifacts/README: `vine-city/experiments/mesh-tiled/README.md`.
Related: `slop/MESH.md` (DFF/TXD/DXT loader + flat renderer), `slop/MEMORY.md`
(Buffer/Blob/tile memory), `slop/DISPLAY.md` (Surface/Display split,
tile-binned direction), prior `exp/tiled-buffer` (32x32 tile model + canonical
benchmark).

## Result summary

- Host binary `hivm` now registers `hivm:bench:begin_dep` and tiled extrinsics
  (`hivm/src/tiled.rs`, `hivm/hivm/tiled/tiled.vi`), plus `--tiled-stats PATH`.
- Vine `tiled_lib.vi` reuses `mesh_lib.vi`'s RenderWare DFF/TXD parser and
  DXT1/3/5 decode (including NodeName frame plugin parsing), performs the
  corrected vehicle preprocessing (hide 6 `_dam`/`_vlo`/`_lo` atomics, merge
  5 Infernus + 11 wheel textures = 16, decode wheel textures from `wheels.TXD`,
  append `wheel_rim_l0` geometry 12 scaled 0.74 and attach to four wheel dummy
  frames), then:
  - prepares projected triangles (same transform, backface cull, near `w`
    reject, flat directional lighting/material fold as `mesh-base`);
  - bins each triangle bbox into covering 32x32 tiles (flat per-tile bin lists
    and counts);
  - rasterizes each nonempty tile independently: one `bind_tile` page-table
    lookup per tile, scanline spans clipped to the tile rect, plane gradients
    for depth and perspective-correct `u/w,v/w,1/w`, nearest wrap sampling from
    the shared linear atlas `Buffer`, material RGB multiply, opaque/cutout and
    smooth-alpha handling;
  - uses fused host `tile_frag` (atomic depth test+write) and `tile_blend`
    (depth test + alpha blend, no depth write).
- Tiles: 32x32 color (4096 B) + depth (4096 B) = **8192 B/tile**; page table
  4 B/tile; pool lazy-allocates slots with free list.
- Screenshots: `rear34`, `top`, `front34` 320x240 (PPM/TGA/PNG) and `multi3`
  480x360 (3 transformed instances), plus `hero.tga` via the existing
  `Surface`+`Display` present path.
- Verification: `verify.py` independently parses Infernus + wheels DFF/TXD,
  redoes the vehicle preprocessing (corrected counts/bounds/wheel refs), checks
  all 16 decoded textures from the right TXD buffer, 0 differing pixels vs
  corrected `mesh-base` for all three single-car views, `hero.tga ==
  front34.ppm`, Surface FNV `2574759398` (matches corrected
  `mesh-base/mesh_info.json`), PPM==TGA, multi-scene coverage, and
  host-vs-Vine tile/fragment/tile-pool counters.

## Metrics (final run, 32x32 tiles)

Tile layout / padding:
- 320x240 -> 10x8 = **80 tiles**; payload 655,360 B vs flat 614,400 B ->
  padding **40,960 B (6.6667%)**; page table 320 B (0.049% of payload).
- 480x360 -> 15x12 = **180 tiles**; payload 1,474,560 B vs flat 1,382,400 B ->
  padding **92,160 B (6.6667%)**; page table 720 B (0.049%).
- Pool peak live **180 tiles = 1,474,560 B**; total allocs/frees 260/260
  (80 slots freed by the 320x240 surface reused by the 480x360 surface); final
  live 0; total entries over both surfaces 260 = 1040 B.
- Page-table indirection: **112 binds for 116,970 fragment tests = 0.0958%**
  (one bind per nonempty bin tile; amortized over all fragments in the tile).

Per-view (prepared tris = opaque+blend; bin entries = tile-triangle pairs):
- rear34 320x240 1 car: 879+48, bins 1,524, max/tile 253, bin-nonempty 21 /
  fragment-nonempty 20, tested 22,837, passed 16,884, rejected 5,953, blend
  1,392/1,355, checksum 3646248861.
- top 320x240 1 car: 957+72, bins 1,812, max/tile 91, 32/32, tested 34,840,
  passed 25,928, rejected 8,912, blend 4,984/4,978, checksum 915369764.
- front34 320x240 1 car: 1,104+65, bins 1,874, max/tile 221, 26/23, tested
  28,425, passed 21,736, rejected 6,689, blend 3,375/3,369, checksum
  1662832654.
- multi3 480x360 3 instances: 3,349+202, bins 4,766, max/tile 370, 33/32,
  tested 30,868, passed 23,543, rejected 7,325, blend 3,426/3,408, checksum
  2124109131.
- Totals: 116,970 tested / 88,091 passed / 28,879 rejected; 103,793 `tile_frag`
  + 13,177 `tile_blend`; 420 tile clears; 112 binds; 76,800 `tb:get` hero
  readbacks; 4 checksums; 4 saves.  Blend rejects 37/6/6/18; cutout and
  smooth-alpha-zero discards 0.  Hiding damaged/VLO duplicates cut overdraw
  substantially vs the pre-fix scene (front34 48,946 -> 28,425 tested).

Timing / interactions / heap (host marks around clear+prepare+bin+raster only):
- render_ms: rear34 2,052.1; top 3,148.4; front34 3,574.4; multi3 12,066.8
  (sum 20,841.7 ms). Process wall 23.06 s (compile 0.53 s, normalize 22.52 s);
  setup (parse+DXT decode/previews+stats/save/present outside view marks) ~1.7 s.
- IVM interactions 484,735,644; extrinsic 128,464,461; heap high-water
  514,361,888 B; allocated == freed words 1,318,079,788.

Comparison with corrected `mesh-base`:
- Corrected `mesh-base` @ `6687386d` (band renderer + merged wheels): 14.90 s
  wall (14.41 s normalize), 345,452,760 interactions, 78,773,939 extrinsic,
  163,439,696 B heap; same checksum 2574759398.
- Pixel-exact match on all 3 single-car views; same Surface checksum 2574759398.
- Tiled: same setup + 3 views (sum 8.77 s render_ms) + extra 3-car 480x360 view
  (12.07 s) + hero readback => 23.06 s wall, 484.7 M interactions, 128.5 M
  extrinsic, 514.4 MB heap.  With the extra view included wall is ~1.55x base
  and interactions ~1.40x; tiled single-car views are 2.05-3.57 s each
  (corrected base's band renderer re-runs triangle setup per 32-row band, while
  tiled prepares once and bins).  Tiling is a structural / parallelism
  experiment, not a host speedup claim.
- Atlas grew from 5 textures/57,344 texels (229,376 B) to 16 textures/102,400
  texels (409,600 B); wheel geometry adds 113 verts/110 tris and 4 atomics;
  `_dam`/`_vlo`/`_lo` filtering removes 6 of 12 original atomics.
- Tiling costs +6.67% payload padding +0.05% page table; saves contiguous
  whole-framebuffer allocation and gives 8 KiB independent tiles.

## Findings / gotchas

- **Corrected vehicle preprocessing came first.**  Raw Infernus drew damaged
  `_dam` + VLO duplicates over `_ok` parts and had no wheels; parsing NodeName
  frame chunks, hiding `_dam`/`_vlo`/`_lo` atomics, merging wheels.TXD textures
  and attaching scaled `wheel_rim_l0` at the four wheel dummies fixed
  misaligned windows/doors/hood and missing wheel rims.  Tiled output is now
  pixel-identical to corrected mesh-base (checksum 2574759398); wheel textures
  decode from `wheels.TXD` while sharing merged index/atlas space.
- **Side-effecting plain-N32 ExtFns are unordered in Vine/IVM.**  First version
  had tile fragments executing out of opaque/blend order: blend read-modify-
  write raced opaque writes and alpha layers, giving nondeterministic stats and
  wrong glass/scratch colours.  Fixed by threading an explicit dependency token
  through `tile_frag`/`tile_blend`: `dep -> (dep+2 masked | passed)`, low bit
  is pass/fail, upper bits next token.  Each tile starts its token at its
  `tile_handle` (depends on clear+bind); views chain clear salt from previous
  stats/save; save/checksum/destroy depend on counters; `bench_begin_dep` chains
  timing.  Output became deterministic and pixel-exact vs base.  This matches
  the prior `exp/tiled-buffer` lesson (explicit dependency salts / atomic
  depth-test merge), extended to ordered blend RMW per tile.
- **Flexible `struct*` value copies are expensive.**  Passing `Clump`,
  `GeometryInfo`, `TextureInfo` by value (or `.get()` on arrays of them) forks
  contained arrays/strings per call; an early `make_tiled_tri(geo: GeometryInfo)`
  caused OOM/heap blowup.  Use `&T` params, `.at().assume()` references and
  local scalar extraction in the pixel loop.  Public struct contents needed
  `pub` visible (`pub struct* X(pub { ... })`) to share `mesh_lib` types across
  modules.
- **Timing gates are unordered too.**  Pure triangle preparation was initially
  scheduled before `bench_begin`, so render_ms only timed rasterization.  Add
  `begin_dep` and a data-dependent zero (`(gate&1)-(gate&1)`) tying prepared
  triangle size to the gate; then prepare+binning are inside the timed window.
- **Surface creation order** is evaluation order for unordered `tb:new` calls
  (multi3 surface got id 0, 320x240 id 1); pool peak/reuse unaffected; verify
  maps surfaces by dimensions.
- **Texture sampling**: shared atlas read via one `load_u32` per tested
  fragment; sampling happens before fused host depth test, so rejected
  fragments still pay a sample.  Reads are immutable-in-practice (atlas built
  once in Vine from DXT decode) and safe to share across instances; for
  parallel workers this wants a frozen shared `Blob`/`Shared<T>` (MEMORY.md).
- **Compositing**: host save walks page table tile-by-tile into a flat image
  and writes PPM+TGA; hero present reads 76,800 pixels via `tb:get` into a
  linear `Buffer`, flushes with 16-pixel `write_span` calls and calls
  `Display::present`; checksum matches base.  Readback cost is acceptable for
  verification; long-term wants bulk tile DMA or `Buffer -> Surface` blit/join.
- **Tile independence**: after clear/bind each tile touches only its own
  color/depth slot and in-tile token; tiles share no mutable state.  Opaque
  depth updates are atomic min-order-independent; smooth-alpha ordering within
  a tile is serialized by the token; a parallel scheduler could run tiles
  concurrently (texture reads shared read-only; per-tile writes disjoint).
  Single-threaded IVM does not measure actual parallel speedup.

## Alternatives considered

### Tile layout / size / storage
- **32x32 tiles (selected)**: fits existing key bit layout (8-bit tile index,
  5-bit lx/ly), 8 KiB tile = 4 KiB color + 4 KiB depth, simple shifts; 80/180
  tiles for 320x240/480x360; 6.67% padding for both 16:9 test sizes.
- **16x16 tiles (deferred/alternative)**: 0% padding at 320x240 (20x15=300
  tiles), 2.22% at 480x360 (30x23=690 tiles); quadruples tile count, clears,
  binds, page-table entries (1.2 KiB/2.76 KiB) and compositing iterations;
  would need wider tile-index/local bits or different key packing.  Worth
  measuring if tile count overhead becomes cheap on hardware.
- **64x64 tiles (rejected for now)**: fewer tiles/binds/composite work, but
  32 KiB/tile granularity, larger padding and worse sparse/lazy allocation;
  key layout local x/y needs 6 bits and 8-bit tile index still fits 5x4/8x6.
- **One flat linear Buffer for whole framebuffer (base)**: simplest, fastest on
  host, no page table/padding/composite; rejected for this experiment because
  goal is tiled/paged render target with independent tiles; retained as
  verified reference and present back-end.
- **Tile-major flat Buffer/page table (selected host backing)**: `Vec<u32>`
  color + `Vec<u32>` depth per pool slot; linear pool slots, page table maps
  tile index -> slot, lazy alloc/free list; simple and gives pool/padding
  stats.  Host Rust only owns storage/indirection/readback; Vine does all
  raster work.  (Task allows host Rust backing; future HIVM wants tile memory as
  linear Buffer regions / disjoint split handles, see MEMORY.md.)
- **One linear `Buffer` capability per tile (deferred)**: fits `Buffer` regions
  theory but storing many linear handles in a Vine Array/List and threading
  each handle through fragment loops is cumbersome; needs region/split/join
  hardware primitive; current `Buffer` is whole-extent linear.
- **Interleaved color+depth words per pixel (rejected)**: single 64-bit write
  per fragment could be cache/DMA friendly, but depth/color separate arrays
  simplify clear/mask and match 32-bit handle/ext ops; deferred.
- **Separate heaps vs shared tile pool (selected shared pool)**: single pool of
  8 KiB tiles reused across surfaces; avoids per-surface heaps and lets
  different resolution surfaces share slots (80 freed slots reused by 180-tile
  surface); static per-process split rejected.

### Rasterization / binning
- **Explicit per-tile bin lists from bbox overlap (selected)**: build flat
  index lists + counts in prepared order; O(tiles*tris) scan per view (75k-562k
  checks) but simple, deterministic, preserves opaque-before-blend order, and
  yields exact bin_entries/max_tris_tile/nonempty stats.
- **Per-tile triangle bitmask like `exp/tiled-buffer`** (rejected for car):
  worked for <=32 tris/draw; car has 943-3,123 prepared tris/tile max 342, so
  would need multi-word bitsets or lists anyway.
- **Per-triangle tile-range append (deferred optimization)**: iterate each
  triangle's bbox tile range once and push into per-tile lists/Array; would cut
  O(tiles*tris) bin scan but needs mutable per-tile lists or two-pass prefix
  sums; current flat list is simpler.  Could measure if binning dominates.
- **Edge-function barycentric raster per tile (rejected)**: standard and
  tile-local, but more per-pixel edge/gradient math than base scanline spans;
  scanline spans clipped to tile rect with plane gradients chosen to mirror
  mesh-base and achieve pixel-exact parity.
- **Tile-local span extraction / scanline clipping (selected)**: compute
  screen-space row span from sorted vertices, intersect with tile x range,
  advance attributes from global row start (same incremental F32 steps as
  base) then process the tile's segment; clipping only viewport/tile rect.
- **Near-plane clipping**: keep base's simple reject-if-any `w <= 0.001`
  (selected for parity; auto-framed cameras keep car in front); full
  Sutherland-Hodgman against near plane with attribute interpolation and 1-2
  output triangles rejected/deferred as extra complexity; frustum clipping
  deferred (bbox clamp covers screen).
- **Full-frame rasterization with per-pixel tile lookup (rejected)**: would
  rasterize once then map x/y to tile slot; per-pixel page-table walk and
  doesn't test tile-local independence; only sensible if using bound handles
  per scanline segment, which is essentially chosen approach.
- **Host-side rasterization or fragment shader (rejected)**: violates goal;
  rasterization/UV/alpha/texture sampling must stay in Vine; host only tile
  memory/fused fragment update/composite.

### Fragment update / ordering
- **Separate read-depth + write-color ext calls per pixel (rejected)**: 2-4
  host calls per test, and side-effecting calls unordered/racy unless chained;
  fused ops reduce crossings.
- **Fused `tile_frag` atomic depth-test+write (selected)**: host does
  compare `depth < tile.depth[idx]`, writes masked color+depth, returns pass;
  order-independent for opaque depth/color (min depth wins).
- **Fused `tile_blend` depth-test + RMW blend, no depth write (selected)**:
  matches base smooth-alpha pass; depth test only; alpha-pack in color high
  byte; order within tile enforced by token chain.  Alternative: Vine reads
  depth/color and writes back via get/put (rejected: more calls + races);
  writing depth in blend pass (rejected: breaks two-pass ordering / base
  parity); sorted per-tile transparency lists (deferred: needed for correct
  non-commutative overlapping translucent colours; this car's glass/scratch
  are white so alpha compositing commutes, but general assets need sorting).
- **Explicit dependency token threading (selected)**: required because IVM does
  not order side-effecting plain-N32 ExtFns.  Token low bit encodes pass/fail
  and upper bits sequence; per-tile token initialized from bind handle keeps
  tiles independent while serializing within-tile order.  Alternative: thread a
  global token across all tiles (rejected: unnecessarily serializes independent
  tiles; per-tile is enough for determinism and parallel potential);
  alternative: encode salts in high key bits (used by prior tiled-buffer for
  clear/bind/save dependencies) alone insufficient for blend RMW ordering,
  so both are used together.
- **Opaque before blend in same prepared list (selected)**: prepare pass0
  opaque/cutout then pass1 smooth alpha into one list; per-tile bin filter
  preserves order so each tile does opaque-before-blend independently without a
  second global pass.  Alternative global two-pass over tiles rejected (needs
  double binning/clears, loosens tile independence).  Cutout discard done in
  Vine before host call (rejected host alpha-test including policy in Rust).

### Texture / alpha / material
- **Shared linear atlas Buffer from Vine DXT decode (selected)**: reuses
  `mesh_lib` decode; one `load_u32` per tested fragment; nearest wrap level 0;
  same UV wrap/cull/material/lighting as base.  Alternative per-texture
  separate Buffers rejected (handle proliferation); pre-shaded/texture-baked
  pixels rejected (fakes shading / breaks material modulation); tile-local
  texel cache and bilinear/mip deferred; hardware/bulk sampler deferred.
- **Sampling before fused host depth test (selected, with waste)**: allows one
  host call per tested fragment; rejected depth pre-pass because extra pass /
  depth-only call per fragment; would save atlas loads on 81k/206k rejects
  (39.3%) at cost of another pass — candidate experiment.
- **Two-pass alpha same as base (selected)**: opaque/cutout depth write then
  smooth-alpha depth test only; alpha arithmetic `>>8`, cutout threshold 128,
  alpha>=250 opaque blend shortcut; matches base pixel-exact.
- **Unlit / per-pixel lighting / specular (deferred)**: flat directional light
  folded into material RGB per triangle same base; surfaceProps parsed but not
  used; deferred while validating tiling structure.

### Multi-instance / scene / presentation
- **Shared parsed Clump + atlas, multiple instance matrices (selected)**: one
  prepare/bin/raster pass includes 3 instances at different yaw/translation/
  scale (third scaled 0.95), 480x360; reuses mesh/geometry/atlas with no
  reparsing or extra copies; tests larger tile grid and shared texture reads.
- **Separate parsed copies / separate renders per instance (rejected)**:
  duplicates parse/decode, doesn't test sharing, slower.
- **Single car only (base)**: sufficient for first proof but doesn't exercise
  shared asset multi-instance; multi3 added as second screenshot scene.
- **Display present**: hero front34 tile surface composited via Vine `tb:get`
  rows into flat `Buffer`, flushed to `Surface` via `write_span`, presented via
  `Display` (`hero.tga`) — exercises existing capability path and matches base
  checksum.  Alternative only host PPM/TGA rejected as missing present test;
  direct tile-to-Surface DMA/blit deferred (would avoid 76,800 readback calls).
- **Compositing in host Rust tile-by-tile (selected)**: follows page table,
  reads tile color, skips padding outside width/height, writes flat PPM+TGA;
  simple, deterministic, no reference pixels faked.  Alternative composite in
  Vine via Buffer rejected (slower/ext); PNG writer deferred to Pillow verify.

### Tooling / verification
- **Pixel-exact comparison vs mesh-base screenshots (selected)**: stronger than
  coverage/colour stats; achieved 0 differing pixels for all 3 views after
  ordering fix; tolerance comparison rejected as unnecessary.  Independent
  Python DFF/TXD parse + DXT decode reused to keep parser/decode honest; host
  vs Vine tile counters cross-checked; all checks must pass in `verify.py`.
- **Standalone runner vs integrated `hivm` binary**: integrated into `hivm`
  (buffer/display/bench/tiled extrinsics) chosen to reuse `mesh_lib`, `Buffer`,
  `Surface`/`Display` and existing `--bench-raw` metrics; prior
  `exp/tiled-buffer` runner separate rejected for this experiment.
- **Stats output**: Vine writes `views_stats.json` (per-view bin/fragment/tile
  counts, checksums, mesh/texture stats); host writes `tiled_host_stats.json`
  (pool/page-table/padding/fragment/tile ops) and `host_metrics.json`
  (interactions/heap/per-view render_ms); `run.py` merges into `stats.json`.
  Direct host stdout parsing rejected as brittle.

### Corrected vehicle asset preprocessing (ported from exp/mesh-base)
- **Name-suffix filtering of atomics (`_dam`, `_vlo`, `_lo`) (selected)**:
  parses frame NodeName plugin chunks (`0x0253F2FE`) and hides damaged/VLO
  duplicates, matching reVC `HideDamagedAtomicCB` behavior.  Alternative
  deleting hidden geometries from parsed arrays rejected (geometry/material
  indices and JSON stats get more invasive; atomics keep original geometry
  table intact).  Hardcoding atomic indices rejected (rename/order fragile).
- **Wheel model merge into one Clump (selected)**: load `wheels.DFF`/`wheels.TXD`,
  select frame `wheel_rim_l0` -> its atomic geometry, scale positions/bounds by
  0.74 (hardcoded model ID 237 from `default.ide` per mesh-base), append as
  geometry 12 and attach four atomics to `wheel_rf/rb/lf/lb_dummy`.  Alternative
  parsing `default.ide` dynamically deferred; alternative rendering wheel model
  as a separate instance transform per wheel rejected (needs per-wheel matrices
  and separate draw calls, doesn't share Clump/atlas stats).  Four wheel atomics
  reuse one shared wheel geometry (no geometry duplication).
- **Merged texture dictionary/atlas with per-source decode (selected)**: append
  wheel TXD textures after the 5 Infernus textures (indices 0..15), decode
  Infernus textures from the `infernus.txd` Buffer and wheel textures from the
  `wheels.TXD` Buffer into one linear atlas `Buffer` (offsets 0..98304+4096,
  102,400 texels).  Alternative separate wheel atlas rejected (two atlas
  handles/sampling paths); decoding wheel textures from infernus buffer
  rejected (wrong file/offsets).  Verify independently checks all 16 decoded
  pixels and each `source`.
- **Kept tiled renderer independent of mesh-base band renderer**: picked up
  `b77b3f39` band renderer in copied `mesh_lib.vi` and IVM allocator/heap fixes
  via merge, but tiled scenes still use `tiled_lib.vi`'s 32x32 tile binning/fused
  ops and only reuse corrected parser/preprocessing helpers.  Alternative
  switching to mesh-base flat bands rejected (would abandon experiment goal).

## Open questions / next experiments

1. Tile-parallel execution: split per-tile work across disjoint tile groups /
   workers (needs read-only shared Blob/Shared<T> for atlas/geometry and
   per-tile linear Buffer regions or host sharded tile locks); measure actual
   speedup vs single-threaded IVM.  Current per-tile token makes tiles
   independent; confirm concurrent opaque fragments remain atomic and smooth
   alpha per tile deterministic.
2. 16x16 tiles vs 32x32 vs 64x64: compare padding (0%/2.2% vs 6.67%), tile
   count/bind/clear/composite overhead, cache/layout effect; expose tile size
   as host runtime param + Vine key shift/mask constants.
3. Reduce simulation overhead: flatten prepared triangles into SoA linear
   Buffer streams (avoid `TiledTri` struct per triangle and Array at/get);
   per-triangle tile-range binning (avoid O(tiles*tris) scan); profile
   prepare vs bin vs raster interactions separately.
4. Depth pre-pass / early depth test to avoid atlas loads on rejected fragments
   (39% rejects); tile-local texel cache or hardware sampler; bilinear/mip.
5. Transparency: sort smooth-alpha triangles per tile by depth or per-pixel
   sorted lists for non-commutative overlapping translucent materials; test
   with other car/world assets containing cutout textures and two-sided mats.
6. Hardware/long-term backing: replace host tile pool/page table with HIVM
   linear Buffer regions (`split`/`join`, tile-major backing or 2D page walk),
   frozen shared atlas `Blob`/`Shared<T>`, bulk tile DMA to Surface/compositor,
   page-table walk/bind unit; measure tile padding vs flat scanout on FPGA.
7. Full renderer integration: preserve tile target as offscreen RenderWare
   raster for multiple viewports/cameras/texture render targets; near-plane
   polygon clipping, animation/skinning plugin data.

## Rejected / questionable ideas (summary)

- Parsing/DXT decoding/rasterization/UV/texture sampling in host Rust (violates
  goal; only tile backing/fused fragment ops/composite/stats in Rust).
- Copying flexible `struct*` (`Clump`/`GeometryInfo`/`TextureInfo`/`TiledTri`)
  by value in hot loops (OOM/heap blowup; use refs and `.at()`).
- Relying on Vine source order for side-effecting plain-N32 ExtFns (fragments
  and timing gates reorder; use explicit dependency tokens/salts).
- Per-tile 32-bit bitmask binning for 1.9k-3.1k triangle car (needs lists).
- Blend pass writing depth, unsorted depth-write transparency, alpha-test-only
  glass, host alpha test (rejected for visual/correctness/parity).
- Whole-framebuffer flat buffer for this experiment (kept as verified reference
  and display back-end; host tiled-buffer already showed flat 107.8 ms vs tiled
  123.3 ms canonical bench in `exp/tiled-buffer`).
- 64x64 tiles up front (padding/granularity); 16x16 deferred pending tile-count
  overhead measurement.
- Faking pixels / reference screenshots (all pixels from parsed DFF + Vine DXT
  decode + Vine rasterization into tiles).

## Superseded path: Vine-native tiling (Dec 2026, `exp/mesh-vine-tiled`)

The host `TiledRuntime` described above was a prototype shortcut.  Proper
layering puts tiling in Vine over generic linear memory: host only provides
mutable linear `Buffer`s and immutable read-only `Blob`s (no TiledRuntime,
no tile keys/page table/pool, no fused fragment ops, no host save/composite).
`Array::map_unordered` fans independent tile tasks over disjoint per-tile
Buffers; triangle/bin/atlas data is packed into frozen Blobs; depth/blend
runs in Vine.  At 16 workers: 2.50/3.19/5.44 s vs flat 10.90/16.42/24.27 s
(4.36×/5.15×/4.46×), pixel-identical at 320/480/960; heap/RSS is higher for
tiled (1.33 GiB heap / 1.49 GiB RSS at 960×540).  Details and alternatives:
`slop/VINE_TILED.md`.  The old host-tile branch remains historical only.
