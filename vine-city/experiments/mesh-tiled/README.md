# Tiled/paged textured Infernus renderer (`exp/mesh-tiled`)

Renders the real GTA Vice City `infernus.dff` + `infernus.txd` loaded and DXT
decoded in Vine into a **tiled/paged render target** (32x32 color+depth tiles,
per-surface page table, shared tile pool, explicit triangle binning per tile)
instead of the single flat screen buffer used by `mesh-base`.  Reuses the Vine
DFF/TXD parser and DXT1/DXT3 decoder from `mesh-base/mesh_lib.vi`.

The single-car views are **pixel-for-pixel identical** to the verified
flat-buffer `mesh-base` screenshots (`front34`, `rear34`, `top`), and a
3-instance 480x360 scene shares the same parsed mesh + atlas.

## Files

- `mesh_lib.vi` — Vine RenderWare DFF/TXD chunk parser, DXT1/3/5 decoder,
  frame hierarchy/bounds/camera helpers and flat-buffer renderer copied from
  `mesh-base`. Parser/decoder logic is unchanged; only the public struct
  contents were made `pub` (`pub struct* X(pub { ... })`) so `tiled_lib.vi`
  can reuse the types across modules.
- `tiled_lib.vi` — **Vine** tiled renderer:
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
  - `run_mesh_tiled` parses/decodes assets, renders `rear34`/`top`/`front34`
    single-car views on one reused 320x240 tiled surface, composites/presents
    `front34` through the existing `Surface` + `Display` path (`hero.tga`), then
    renders a 3-instance 480x360 scene (`multi3`) and writes `views_stats.json`.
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
- `run.py` — runs `hivm` with the exact flags, merges `views_stats.json`,
  `host_metrics.json` and `tiled_host_stats.json` into `stats.json`, runs
  `verify.py`.
- `verify.py` — independent Python DFF/TXD parser and DXT decoder, checks
  textures pixel-for-pixel, compares the three single-car tiled screenshots
  pixel-for-pixel against `../mesh-base/screenshots/*.ppm`, checks `multi3`,
  PPM==TGA, `hero.tga` == `front34.ppm` and Surface FNV checksum
  `979205580`, and cross-checks every Vine per-view bin/fragment/tile counter
  against host tiled stats. Writes `verification.json` + PNG previews.
- `stats.json`, `verification.json`, `run.log`, `host_metrics.json`,
  `tiled_host_stats.json`, `views_stats.json` — final run artifacts.
- `screenshots/` — `rear34`, `top`, `front34`, `multi3` as P6 PPM + TGA +
  PNG preview, plus `hero.tga` written through `Display::present`.
- `textures/` — Vine-decoded raw RGB PPM/PNG and alpha-composited
  checkerboard `_alpha.ppm/png` previews for all 5 TXD textures.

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

- Independent DFF/TXD parse matches Vine stats: 12 atomics, 27 frames,
  12 geometries, 41 materials, 2,429 vertices, 1,915 triangles, same bounds
  `(-1.359,-2.714,-0.712)..(1.359,2.818,0.707)`, 5 textures, same texture
  metadata/references.  Independent DXT1/DXT3 decode matches every exported
  texture PPM raw and alpha-preview pixel-for-pixel.
- `rear34`, `top`, `front34` 320x240 are **0 differing pixels** vs the verified
  `mesh-base` flat-buffer screenshots (same non-background counts 11,798 /
  18,394 / 12,848 and unique colour counts 771 / 983 / 1,096).
- `multi3` 480x360: 15,079 non-background pixels, 1,354 unique colours, 11,913
  greenish pixels, bbox `[64,137,397,244]`; visibly three texture-mapped cars
  at different yaw/translation sharing one mesh+atlas.
- Every screenshot's tile-composited PPM equals its TGA. `hero.tga` from
  `Surface` + `Display::present` equals `front34.ppm`; Surface FNV checksum is
  `979205580`, matching `mesh-base`.
- Host/Vine counters agree exactly: 206,597 fragment tests = 185,390
  `tile_frag` + 21,207 `tile_blend`; 125,403 passes; 81,194 depth rejects;
  420 tile clears = 3*80 + 180; 129 tile binds = 27+32+34+36 nonempty bin
  tiles; 76,800 `tb:get` readbacks for the hero composite; 4 saves; all tiles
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
- Indirection: **129 page-table binds for 206,597 fragment tests = 0.062%**
  (one bind per nonempty tile amortized over all fragments in that tile).

## Per-view render stats (`stats.json`, `views_stats.json`)

| view | size | instances | tris (opaque+blend) | bin entries | max/tile | bin nonempty / fragment nonempty tiles | fragments tested | passed | depth rejected | blend tested/passed | checksum |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rear34 | 320x240 | 1 | 887+56 | 1,672 | 273 | 27 / 22 | 37,612 | 23,443 | 14,169 | 1,796 / 917 | 1470281981 |
| top | 320x240 | 1 | 885+91 | 1,927 | 103 | 32 / 32 | 65,360 | 38,420 | 26,940 | 7,787 / 6,292 | 625418600 |
| front34 | 320x240 | 1 | 957+86 | 1,969 | 196 | 34 / 23 | 48,946 | 29,953 | 18,993 | 5,713 / 5,002 | 1903148260 |
| multi3 | 480x360 | 3 | 2,860+263 | 4,620 | 342 | 36 / 32 | 54,679 | 33,587 | 21,092 | 5,911 / 4,902 | 2137029126 |
| **total** | — | — | — | 10,188 | — | 129 / — | **206,597** | **125,403** | **81,194** | **21,207 / 17,113** | — |

Cutout-diamond discards were 0 for these views (referenced textures are DXT1
opaque or DXT3 smooth-alpha); smooth-alpha-zero fragments discarded before the
host call: 189/69/496/493; blend depth rejects: 879/1,495/711/1,009.

## Timing / interactions / heap (`host_metrics.json`)

Host `Instant` marks bracket tile clear + vertex transform/prepare + binning +
per-tile rasterization on the four views (parse, DXT decode/previews,
checksum/composite/save, hero readback/Surface flush/Display present are
outside per-view render_ms):

| view id | view | render_ms |
|---:|---|---:|
| 0 | rear34 320x240 1 car | 2,477.9 |
| 1 | top 320x240 1 car | 3,883.6 |
| 2 | front34 320x240 1 car | 4,153.1 |
| 3 | multi3 480x360 3 cars | 11,571.9 |

- Process wall **23.58 s** (compile+backend 0.41 s, normalize/runtime 23.16 s).
- IVM interactions **456,725,354**, extrinsic interactions **120,006,672**;
  heap high-water **450,859,040 B** (allocated words == freed words
  1,251,611,570/1,251,611,570).
- Total host tile operations across all views: 420 `clear_tile`, 129 binds,
  185,390 `tile_frag` + 21,207 `tile_blend` tests, 108,290 + 17,113 writes,
  76,800 `tb:get` readbacks, 4 checksums, 4 saves.

## Comparison with mesh-base (flat-buffer)

- **Correctness**: the tiled renderer reproduces `mesh-base`'s three 320x240
  views pixel-for-pixel (0 differing pixels), including perspective-correct
  textured body panels, flat-lit material modulation and two-pass glass/scratch
  alpha; the same `979205580` Surface checksum and `hero.tga` output come from
  the tile-by-tile composite.
- **Performance**: `mesh-base` did parse+DXT decode/previews + 3 single-car
  flat-buffer views in ~5.2 s wall with 103.6 M interactions / 25.2 M extrinsic
  interactions / ~153.8 MB heap.  The tiled experiment does the same parse/DXT
  work + 3 pixel-identical single-car views (sum 10.51 s render_ms) + the extra
  3-instance 480x360 view (11.57 s), 23.58 s wall, 456.7 M interactions /
  120.0 M extrinsic interactions / 450.9 MB heap.  Single-car tiled views are
  ~2-3x slower per view than mesh-base at 320x240: per-pixel host work is fused
  (`tile_frag`/`tile_blend` + one atlas sample instead of depth load + color
  load/store/atlas sample), but triangle preparation into `TiledTri` values,
  explicit per-tile binning, per-tile token dependencies and extra allocation in
  single-threaded IVM dominate at this scene size.  Tiling is not a speed win
  on the host simulation; it is a structural/parallelism experiment.
- **Memory**: flat surface payload 614,400 B vs 655,360 B tiled (+6.67%
  padding) at 320x240, and 1,382,400 B vs 1,474,560 B at 480x360; page table
  adds only 0.05%.  In exchange tiles are 8 KiB independently allocatable/
  writable/clearable units (lazy allocation, sparse clearing and retargeting
  possible) and no single huge contiguous render-target allocation is needed.
- **Tile independence / parallelism**: after `clear_tile` each tile's fragments
  depend only on its own bound handle and in-tile token; tiles share no mutable
  state.  A real parallel/HIVM scheduler could rasterize tiles concurrently
  (opaque depth merge order is already atomic; smooth-alpha order within a tile
  is preserved by the token chain and tiles are disjoint).  Single-threaded IVM
  executes the per-tile loop sequentially, so the experiment measures
  independence structurally, not speedup.
- **Texture sampling from shared atlas**: all instances/views read the same
  immutable-in-practice atlas `Buffer` (one `load_u32` per tested fragment,
  including fragments later rejected by depth because sampling happens before
  the fused host depth test).  A depth pre-pass / local texel cache / hardware
  sampler could cut rejected-fragment samples; shared read-only `Blob`/
  `Shared<T>` would be the capability-safe way to fan the atlas out to parallel
  tile workers (`slop/MEMORY.md`).
- **Compositing cost**: host `tb:save_as` walks the page table tile-by-tile
  (4 saves, 260 tile composites total) into a flat image and writes PPM+TGA;
  hero `Surface` present additionally reads 76,800 pixels through `tb:get` into
  a linear `Buffer`, uploads with 16-pixel `write_span` calls and presents via
  `Display`.  The readback path is acceptable for verification but a real
  compositor/presenter wants bulk tile DMA or `Buffer -> Surface` blit/join.

## Design findings / gotchas

- **Side-effecting plain-N32 extrinsics are unordered in Vine/IVM.** The first
  version let tile fragments execute out of order across the opaque and blend
  passes: blend fragments raced opaque writes and alpha layers, producing
  nondeterministic stats and wrong colours (diffs concentrated in glass/scratch
  windows).  Fixed with explicit dependency tokens: `tile_frag`/`tile_blend`
  take a `dep` token and return `(dep+2 masked)|passed`, so the low bit is the
  depth-test result and the upper bits chain the next in-tile operation.  Each
  tile starts from its `tile_handle` (which depends on clear+bind); views are
  chained into the next view's clear salt and `bench_begin_dep`; save/checksum/
  destroy depend on fragment/tile counters.  Result: deterministic, pixel-exact
  output matching mesh-base.
- **Avoid copying flexible `struct*` values across module boundaries in hot
  paths.** Passing `Clump`/`GeometryInfo`/`TextureInfo` by value (or using
  `.get()` on arrays of them) forks their contained arrays/strings and caused
  huge interaction counts/heap churn (even OOM in an early version).  Use
  `&T` parameters, `.at(i).assume()` references and local scalar extraction in
  the per-fragment loop.
- **Timing gates need data dependencies too.** Pure triangle preparation was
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
