# Tiled/paged textured Infernus renderer (`exp/mesh-tiled`)

Renders the real GTA Vice City `infernus.dff` + `infernus.txd` (plus the
vehicle's separate `models/generic/wheels.DFF` / `wheels.TXD`) loaded and DXT
decoded in Vine into a **tiled/paged render target** (32x32 color+depth tiles,
per-surface page table, shared tile pool, explicit triangle binning per tile)
instead of a single flat screen buffer. Reuses the Vine DFF/TXD parser and
DXT1/3/5 decoder from `mesh-base`, including its corrected vehicle
preprocessing.

The single-car views are **pixel-for-pixel identical** to the corrected
`mesh-base` screenshots (`front34`, `rear34`, `top`), and a 3-instance
480x360 scene shares the same parsed mesh + merged atlas. The corrected car has
intact `_ok` windows/doors/hood/bumpers, no damaged/VLO duplicates, and wheel
rims/tyres attached at the four wheel dummy frames.

## Corrected vehicle preprocessing (ported from `exp/mesh-base` @ `6687386d`)

Raw `infernus.dff` is not a ready-to-draw car: it includes `*_dam` damaged
variants and `chassis_vlo`, and the wheels are a separate model. `mesh_lib.vi`
(and `tiled_lib.vi`'s scene setup) now does the same static preprocessing as
`mesh-base`/reVC:

- Parses DFF frame `EXTENSION` chunks and their NodeName plugin
  (`0x0253F2FE`) into `frame_names`.
- Hides atomics whose frame name ends `_dam`, `_vlo`, or `_lo` (6 hidden here:
  `windscreen_hi_dam`, `door_rf_hi_dam`, `door_lf_hi_dam`, `bump_front_hi_dam`,
  `bonnet_hi_dam`, `chassis_vlo`; 6 high/detail atomics remain).
- Loads `wheels.DFF` + `wheels.TXD` and merges their texture dictionary into
  one decode atlas (5 Infernus + 11 wheel textures = **16 textures**, 102,400
  texels, 409,600 B atlas). Wheel textures decode from the `wheels.TXD` buffer,
  Infernus textures from `infernus.txd`.
- Selects `wheel_rim_l0` geometry from `wheels.DFF` (model ID 237 = wheel_rim,
  scale 0.74 from `default.ide`; 113 vertices / 110 triangles, material texture
  refs `whee_rim64` + `tyre64a`), scales its positions/center/radius by 0.74,
  appends it as geometry 12, and adds four atomics at `wheel_rf_dummy`,
  `wheel_rb_dummy`, `wheel_lf_dummy`, `wheel_lb_dummy` (frame indices 2..5).

Branch history also merged `exp/mesh-base` (`b77b3f39` tile-chunk/band renderer
and IVM allocator/heap fixes + `6687386d` vehicle fix), so the copied
`mesh_lib.vi` includes the corrected loader and its flat band renderer; the
tiled renderer still does its own 32x32 tile binning/rasterization.

## Files

- `mesh_lib.vi` — Vine RenderWare DFF/TXD chunk parser, NodeName frame plugin
  parsing, vehicle preprocessing helpers, DXT1/3/5 decoder, frame
  hierarchy/bounds/camera helpers and flat band renderer copied from corrected
  `mesh-base`. Parser/decoder logic is unchanged; only struct contents were made
  `pub` (`pub struct* X(pub { ... })`) and the wheel helper functions made `pub`
  so `tiled_lib.vi` can reuse them across modules.
- `tiled_lib.vi` — **Vine** tiled renderer:
  - loads/parses infernus + wheels TXD/DFF, merges texture dictionary and does
    the reVC-style static vehicle preprocessing (hide `_dam`/`_vlo`/`_lo`,
    attach scaled `wheel_rim_l0` geometry to wheel dummy frames), decodes all 16
    textures into one linear atlas `Buffer` from the correct source TXD buffer;
  - prepares projected triangles (same transform/winding/near `w` reject/flat
    directional lighting/material setup as `mesh-base`), sorted by screen y;
  - explicit binning: each triangle bbox is tested against every 32x32 tile and
    indices are appended to flat per-tile bin lists (tile counts + index list);
  - per-tile independent rasterization: one `bind_tile` page-table lookup per
    nonempty tile, scanline spans clipped to the tile rect, affine screen-space
    plane gradients for depth and perspective-correct `u/w, v/w, 1/w`, nearest
    wrap sampling from the shared linear atlas `Buffer`, material RGB multiply,
    opaque/cutout and smooth-alpha handling;
  - passes map to the host `tb:tile_frag` (depth test+write) and
    `tb:tile_blend` (depth test + alpha blend, no depth write) fused ops;
    opaque/cutout triangles are prepared before smooth-alpha triangles so each
    tile can run independently in order;
  - `run_mesh_tiled` renders `rear34`/`top`/`front34` single-car views on one
    reused 320x240 tiled surface, composites/presents `front34` through the
    existing `Surface` + `Display` path (`hero.tga`), renders a 3-instance
    480x360 scene (`multi3`), and writes `views_stats.json`.
- `main.vi` — entrypoint calling `run_mesh_tiled`.
- Host Rust plumbing:
  - `hivm/src/tiled.rs` + `hivm/hivm/tiled/tiled.vi` — 32x32 tile pool
    (32*32 u32 color + 32*32 u32 depth = 8192 B/tile), per-surface page table
    (4 B/tile, lazy allocation), bound-tile handles, fused fragment extrinsics,
    tile-by-tile composite to PPM/TGA, host stats JSON. Only backing storage,
    page table, compositing/readback and timing stats are in Rust; no parsing,
    triangle setup, binning, edge/scanline/UV logic or texture decode.
  - `hivm/src/bench.rs` — added `hivm:bench:begin_dep(frame, dep)` so the
    per-view timer can be ordered after upload/decode and previous views;
    existing `begin`/`end` unchanged.
  - `hivm/src/main.rs` — registers tiled extrinsics and `--tiled-stats PATH`.
  - IVM `allocator.rs`/`heap.rs` fixes from `b77b3f39` were picked up via the
    `exp/mesh-base` merge.
- `run.py` — runs `hivm` with the exact flags, merges `views_stats.json`,
  `host_metrics.json` and `tiled_host_stats.json` into `stats.json`, runs
  `verify.py`.
- `verify.py` — independent Python DFF/TXD parser (including NodeName frames and
  `wheels.DFF`/`wheels.TXD`) and DXT decoder, independently redoes the
  vehicle preprocessing (hidden atomics, wheel geometry scaling/attachment,
  corrected bounds/counts), checks all 16 textures pixel-for-pixel from the
  right source TXD, compares the three single-car tiled screenshots
  pixel-for-pixel against the corrected `../mesh-base/screenshots/*.ppm`, checks
  `multi3`, PPM==TGA, `hero.tga` == `front34.ppm` and corrected Surface FNV
  checksum `2574759398` (matches corrected `mesh-base/mesh_info.json`), and
  cross-checks every Vine per-view bin/fragment/tile counter against host tiled
  stats. Writes `verification.json` + PNG previews.
- `stats.json`, `verification.json`, `run.log`, `host_metrics.json`,
  `tiled_host_stats.json`, `views_stats.json` — final run artifacts.
- `screenshots/` — `rear34`, `top`, `front34`, `multi3` as P6 PPM + TGA + PNG
  preview, plus `hero.tga` written through `Display::present`.
- `textures/` — Vine-decoded raw RGB PPM/PNG and alpha-composited checkerboard
  `_alpha.ppm/png` previews for all 16 textures (5 Infernus + 11 wheels).

## Reproduce

Run from the worktree root:

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-mesh-tiled
export PATH="$HOME/.cargo/bin:$PATH"

cargo build -q --release --bin hivm
python3 vine-city/experiments/mesh-tiled/run.py
```

`run.py` runs the equivalent direct command (from the worktree root, ~23 s in
release, dominated by Vine software rasterization/prepare/interaction overhead):

```sh
./target/release/hivm \
  vine-city/experiments/mesh-tiled/main.vi \
  --lib vine-city/experiments/mesh-tiled/mesh_lib.vi \
  --lib vine-city/experiments/mesh-tiled/tiled_lib.vi \
  --lib hivm/hivm \
  --headless --width 320 --height 240 \
  --screenshot vine-city/experiments/mesh-tiled/screenshots/hero.tga \
  --bench-raw vine-city/experiments/mesh-tiled/host_metrics.json \
  --tiled-stats vine-city/experiments/mesh-tiled/tiled_host_stats.json
python3 vine-city/experiments/mesh-tiled/verify.py
```

`run.py` merges the raw JSONs into `stats.json`; `verify.py` takes ~0.2 s.

## Verification (`verification.json`, all ok)

- Independent corrected DFF/preprocessing parse matches Vine stats:
  27 frames, **13 geometries** (12 Infernus + wheel geometry 12: 113 vertices /
  110 triangles), **10 visible atomics** (12 requested - 6 hidden +
  4 wheel atomics), 41 Infernus materials, **2,542 vertices**, **2,025
  triangles**, corrected bounds
  `(-1.359, -2.684, -0.620)..(1.359, 2.818, 0.686)`, radius `3.13730359`.
  Hidden names: `bonnet_hi_dam`, `bump_front_hi_dam`, `chassis_vlo`,
  `door_lf_hi_dam`, `door_rf_hi_dam`, `windscreen_hi_dam`.
- Wheel enrichment: `wheel_rim_l0` frame index 24 in wheels.DFF, geometry
  index 7; scaled 0.74 to 113 vertices/110 triangles with texture refs
  `whee_rim64` and `tyre64a`; attached at frames 2/3/4/5
  (`wheel_rf/rb/lf/lb_dummy`).
- Merged TXD: 5 Infernus + 11 wheel textures = 16 textures; independent DXT1/3
  decode matches every exported texture PPM raw and alpha-preview pixel-for-
  pixel, including wheel textures decoded from `wheels.TXD`.
- `rear34`, `top`, `front34` 320x240 are **0 differing pixels** vs the corrected
  `mesh-base` flat renderer screenshots.  Updated stats:
  - `front34`: non-background 12,359 px, 1,130 unique colours, 9,230 greenish,
    bbox `[91,82,268,201]`;
  - `rear34`: 10,905 px, 888 unique, 8,461 greenish, bbox `[83,93,277,186]`;
  - `top`: 17,906 px, 898 unique, 13,190 greenish, bbox `[107,21,212,230]`;
  - `multi3` 480x360: 14,255 non-background pixels, 1,489 unique colours,
    10,472 greenish, bbox `[65,139,397,243]`; three intact texture-mapped cars
    with visible silver wheel rims/tyres sharing one mesh+atlas.
- Every screenshot's tile-composited PPM equals its TGA. `hero.tga` from
  `Surface` + `Display::present` equals `front34.ppm`; Surface FNV checksum is
  **`2574759398`**, matching corrected `mesh-base/mesh_info.json`.
- Host/Vine counters agree exactly: 116,970 fragment tests = 103,793
  `tile_frag` + 13,177 `tile_blend`; 88,091 passes; 28,879 depth rejects;
  420 tile clears = 3*80 + 180; 112 tile binds = 21+32+26+33 nonempty bin
  tiles; 76,800 `tb:get` readbacks for hero composite; 4 saves; all tiles
  allocated/cleared/composited; final pool live 0.

## Tiled layout / pool / padding (`tiled_host_stats.json`, `stats.json`)

- Tile: 32x32, color 4096 B + depth 4096 B = **8192 B/tile**; page table
  4 B/tile.
- 320x240: 10x8 = **80 tiles**, payload 655,360 B vs flat 614,400 B ->
  padding **40,960 B (6.67%)** (bottom 8 half-used rows), page table 320 B
  (0.049% of payload).
- 480x360: 15x12 = **180 tiles**, payload 1,474,560 B vs flat 1,382,400 B ->
  padding **92,160 B (6.67%)** (bottom 24 partially used rows), page table
  720 B (0.049%).
- Pool: 180 slots, peak live **180 tiles = 1,474,560 B**, total allocs/frees
  260/260 (80 slots freed by the 320x240 surface were reused for the 480x360
  surface), final live 0.  Total page-table entries over both surfaces 260 =
  1040 B.
- Indirection: **112 page-table binds for 116,970 fragment tests = 0.0958%**
  (one bind per nonempty tile amortized over all fragments in that tile).

## Per-view render stats (`stats.json`, `views_stats.json`)

| view | size | instances | tris (opaque+blend) | bin entries | max/tile | bin nonempty / fragment nonempty tiles | fragments tested | passed | depth rejected | blend tested/passed | checksum |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rear34 | 320x240 | 1 | 879+48 | 1,524 | 253 | 21 / 20 | 22,837 | 16,884 | 5,953 | 1,392 / 1,355 | 3646248861 |
| top | 320x240 | 1 | 957+72 | 1,812 | 91 | 32 / 32 | 34,840 | 25,928 | 8,912 | 4,984 / 4,978 | 915369764 |
| front34 | 320x240 | 1 | 1,104+65 | 1,874 | 221 | 26 / 23 | 28,425 | 21,736 | 6,689 | 3,375 / 3,369 | 1662832654 |
| multi3 | 480x360 | 3 | 3,349+202 | 4,766 | 370 | 33 / 32 | 30,868 | 23,543 | 7,325 | 3,426 / 3,408 | 2124109131 |
| **total** | — | — | — | 9,976 | — | 112 / — | **116,970** | **88,091** | **28,879** | **13,177 / 13,110** | — |

Cutout-diamond discards were 0 for these views (referenced textures are DXT1
opaque or DXT3 smooth-alpha); smooth-alpha-zero discards were 0; blend depth
rejects: 37/6/6/18.  Compared with the pre-fix scene, hiding damaged/VLO parts
removed overlapping overdraw (e.g. front34 tested 48,946 -> 28,425 fragments,
prepared 957+86 -> 1,104+65; wheels add 4 atomics/geometry and the merged atlas
adds 11 textures).

## Timing / interactions / heap (`host_metrics.json`)

Host `Instant` marks bracket tile clear + vertex transform/prepare + binning +
per-tile rasterization on the four views (parse, DXT decode/previews,
checksum/composite/save, hero readback/Surface flush/Display present are
outside per-view render_ms):

| view id | view | render_ms |
|---:|---|---:|
| 0 | rear34 320x240 1 car | 2,052.1 |
| 1 | top 320x240 1 car | 3,148.4 |
| 2 | front34 320x240 1 car | 3,574.4 |
| 3 | multi3 480x360 3 cars | 12,066.8 |

- Process wall **23.06 s** (compile+backend 0.53 s, normalize/runtime 22.52 s).
- IVM interactions **484,735,644**, extrinsic interactions **128,464,461**;
  heap high-water **514,361,888 B** (allocated == freed words
  1,318,079,788/1,318,079,788).
- Total host tile operations across all views: 420 `clear_tile`, 112 binds,
  103,793 `tile_frag` + 13,177 `tile_blend` tests, 74,981 + 13,110 writes,
  76,800 `tb:get` readbacks, 4 checksums, 4 saves.

## Comparison with corrected mesh-base (flat-buffer, tile-band)

Corrected `mesh-base` @ `6687386d` (using its `b77b3f39` 32-row/32-pixel band
renderer and merged wheels textures) runs setup+DXT decode+3 single-car views
at 320x240 in **14.90 s wall** (14.41 s normalize), **345,452,760
interactions**, **78,773,939 extrinsic interactions**, **163,439,696 B heap
high-water**, producing the same checksum `2574759398`.

- **Correctness**: tiled reproduces corrected `mesh-base`'s three 320x240 views
  **pixel-for-pixel (0 differing pixels)** including intact windows/doors/hood,
  wheel geometry/rims, material lighting and alpha glass; same Surface checksum
  `2574759398`.
- **Performance**: tiled run includes setup/decode + the same 3 views (render_ms
  sum 8.77 s) + the extra 3-instance 480x360 view (12.07 s) + hero readback
  present, totaling **23.06 s wall**, 484.7 M interactions, 128.5 M extrinsic
  interactions, 514.4 MB heap.  Thus with the extra 3-car view and present
  readback included, wall is ~1.55x corrected base and interactions ~1.40x;
  per single-car tiled view is 2.05-3.57 s.  Tiling is a structural /
  parallelism experiment, not a host speedup claim (note corrected base's band
  renderer re-runs triangle setup per 32-row band, while tiled prepares once
  and bins).
- **Memory**: flat surface payload 614,400 B vs 655,360 B tiled (+6.67%
  padding) at 320x240, and 1,382,400 B vs 1,474,560 B at 480x360; page table
  adds only 0.05%.  In exchange tiles are 8 KiB independently allocatable/
  writable/clearable units and no single huge contiguous render-target
  allocation is needed.
- **Tile independence / parallelism**: after `clear_tile` each tile's fragments
  depend only on its own bound handle and in-tile token; tiles share no mutable
  state.  A real parallel/HIVM scheduler could rasterize tiles concurrently
  (opaque depth merge order is already atomic; smooth-alpha order within a tile
  is preserved by the token chain and tiles are disjoint).  Single-threaded IVM
  executes the per-tile loop sequentially, so structural independence only.
- **Texture sampling from shared atlas**: all instances/views and the attached
  wheel geometry read the same merged 16-texture atlas `Buffer` (one `load_u32`
  per tested fragment, including fragments later rejected by depth because
  sampling happens before the fused host depth test).  A depth pre-pass / local
  texel cache / hardware sampler could cut rejected-fragment samples; shared
  read-only `Blob`/`Shared<T>` would be the capability-safe way to fan the
  atlas out to parallel tile workers (`slop/MEMORY.md`).
- **Compositing cost**: host `tb:save_as` walks the page table tile-by-tile
  (4 saves, 260 tile composites total) into a flat image and writes PPM+TGA;
  hero `Surface` present additionally reads 76,800 pixels through `tb:get` into
  a linear `Buffer`, uploads with 16-pixel `write_span` calls and presents via
  `Display`.  The readback path is verification-only; long-term wants bulk tile
  DMA or `Buffer -> Surface` blit/join.

## Design findings / gotchas

- **Side-effecting plain-N32 extrinsics are unordered in Vine/IVM.** The first
  version let tile fragments execute out of order across the opaque and blend
  passes: blend fragments raced opaque writes and alpha layers, producing
  nondeterministic stats and wrong colours.  Fixed with explicit dependency
  tokens: `tile_frag`/`tile_blend` take a `dep` token and return
  `(dep+2 masked)|passed`, so the low bit is the depth-test result and the
  upper bits chain the next in-tile operation.  Each tile starts from its
  `tile_handle` (which depends on clear+bind); views are chained into the next
  view's clear salt and `bench_begin_dep`; save/checksum/destroy depend on
  fragment/tile counters.  Result: deterministic, pixel-exact output matching
  corrected mesh-base.
- **Vehicle asset correctness matters before rendering questions**: raw
  Infernus DFF draws damaged/VLO duplicates over the okay parts and has no
  wheels; merged wheels TXD+DFF and filtering `_dam`/`_vlo`/`_lo` via parsed
  NodeName chunks fixed misaligned windows/doors/hood and missing rims.  Wheel
  textures must decode from the `wheels.TXD` buffer while sharing the merged
  texture-index namespace/atlas.  The atlas grew from 5 textures (57,344
  texels) to 16 textures (102,400 texels, 409,600 B); the wheel geometry adds
  113 vertices/110 triangles and four atomics.
- **Avoid copying flexible `struct*` values across module boundaries in hot
  paths.**  Passing `Clump`/`GeometryInfo`/`TextureInfo` by value (or `.get()`
  on arrays of them) forks contained arrays/strings and caused huge interaction
  counts/heap churn (even OOM in an early version).  Use `&T` parameters,
  `.at(i).assume()` references and local scalar extraction in the per-fragment
  loop.
- **Timing gates need data dependencies too.**  Pure triangle preparation was
  scheduled before `bench_begin`, underreporting render time; `begin_dep` plus a
  data-dependent zero tying preparation to the gate keeps prepare/binning in
  the timed window.  Also `tb:new` calls are unordered, so host surface ids can
  be assigned in evaluation order (here 480x360 got id 0); stats verification
  maps surfaces by dimensions.
- **Tile size 32x32** uses the existing key bit layout (8-bit tile index fits
  10x8=80 and 15x12=180 grids, 5-bit local x/y); both tested resolutions are
  16:9 and get 6.67% bottom-row padding.  16x16 would remove padding at 320x240
  and drop it to 2.22% at 480x360 but quadruple tile count/binds/clears.

## Known limitations

- 32x32 tiles only (tile size is host+Vine constant); no 16x16/64x64 variant.
- Vehicle preprocessing is a static Infernus/wheel_rim_l0 scene step (no
  generic wheel-model table/`default.ide` parser; wheel model ID 237 and scale
  0.74 are hardcoded as in `mesh-base`).  Name-suffix filtering
  (`_dam`/`_vlo`/`_lo`) is heuristic reVC behavior.
- Near-plane clipping remains reject-if-any-`w <= 0.001` (auto-framed cameras);
  no Sutherland-Hodgman polygon clipping.
- Single-threaded IVM; tiles are structurally independent but not executed on
  parallel workers, and smooth-alpha layers within a tile are intentionally
  serialized to reproduce flat-buffer ordering.
- Depth test happens in fused host tile ops, so texture sampling occurs before
  depth rejection (wasted samples on rejected fragments).  No bilinear/mip
  filtering, no depth pre-pass, no tile-local texture cache.
- Tile pool/page table/composite are host Rust backing (allowed for this
  experiment); no hardware tile scheduler/DMA or page-table walk unit.
- `views_stats.json`/`stats.json` reflect a single deterministic run; timing
  varies slightly run-to-run.

See `slop/TILED.md` for all alternatives considered and rejected, plus
cross-links from `slop/MESH.md`, `slop/MEMORY.md`, and `slop/DISPLAY.md`.
