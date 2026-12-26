# REVC_RASTER_PARALLEL — persistent atlas cache, parallel geometry prep, split-tile targets

Status: **implemented, benchmarked, pixel-parity verified** on branch
`exp/revc-raster-parallel` (based on `exp/revc-perf-tiled` @ `360ffe8a`).
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-raster-parallel`.

Cross-links: `slop/REVC_RENDER_PERF_TILED.md` (baseline Vine-native tiled
renderer + benchmark), `slop/REVC_RENDER_PERF.md` (perf workstream plan),
`slop/VINE_TILED.md` (prior Vine tiled proof), `slop/MEMORY.md` (linear
`Buffer`/`Blob` + split/join direction), `slop/REVC_FREEROAM.md`.

## Goal / hypothesis

The baseline tiled renderer (`librw/render/render.vi`,
`experiments/revc-perf-tiled`) recorded every draw call serially into a
`TiledBatch`, rebuilt the texture atlas/metadata `Blob`s every frame
(per-word `Blob.load_u32`/`Buffer.store_u32`), allocated fresh per-tile
`Buffer`s each frame, and composited tiles sequentially into row-major
color/depth/stencil buffers.  This experiment prototypes three follow-ups:

1. **Persistent immutable atlas cache** across frames keyed by texture
   identity, with generic bulk `Blob -> Buffer` copy; clear ownership/lifetime
   (`TiledCache` held by caller, immutable pinned `Blob`s; miss rebuilds).
2. **Parallel per-draw geometry recording** across IVM workers
   (`Array::map_unordered`) into independent chunk `TiledBatch`es, merged in
   deterministic draw order with O(1) list concat + compact pass fixups.
3. **Zero-composite persistent tile-major target** over generic
   `Buffer::split` disjoint regions: one preallocated framebuffer split into
   per-tile linear regions; workers write directly into their tile region each
   frame (no per-frame tile alloc/free, no row-major composite in frame path);
   optional composite helper for verification/present; tile-major scanout model
   for FPGA discussed below.

Also fixed an obvious benchmark/prep overhead while touching the path: the
fast path reads world/car atomics by index/reference and applies the car
transform matrix per draw instead of copying `ModelAtomic`/`Atomic`/`Geometry`
via `.get()` and building a transformed `World` with copied atomics each frame.

## Implementation

### Generic linear memory (`hivm/src/buffer.rs`, `hivm/hivm/buffer/buffer.vi`)

- `Buffer::split(self, at) -> Result[(Buffer, Buffer), Buffer]`:
  consumes a linear buffer and splits it into two linear regions sharing one
  `Arc`-backed allocation (`RegionBacking` of `UnsafeCell<u32>` words).
  `at` clamps to `[0, len]`; children own disjoint `[offset, offset+len)`
  ranges and may be read/mutated concurrently by IVM workers with no lock.
  The backing allocation is freed when the last region is freed (or frozen).
  Stale/generation checks remain per child handle.  `SlotData` caches a raw
  base pointer + word length for the hot `load_u32`/`store_u32`/`fill`/
  `copy`/`read_u32s`/`write_u32s` paths (both owned `Vec<u32>` and split
  regions) so split regions do not pay an enum/Arc indirection per pixel.
- `Buffer::join(left, right)` host ExtFn + unit tests join adjacent regions of
  the same allocation (consumes both; frees both on error to preserve
  linearity).  Not needed by the renderer yet; the Vine wrapper is deferred
  (multi-linear-argument ExtFn ergonomics); split is used end-to-end.
- `Buffer::copy_from_blob(dst, &blob, src, len)` generic bulk copy from an
  immutable `Blob` into a (owned or split) `Buffer`, used for atlas packing.
- Semantics/constraints: overlapping aliasing is impossible through the safe
  API (split consumes parent; each child is linear; ranges disjoint); arbitrary
  overlapping writes would require explicit dependency tokens as in the tiled
  renderer's baseline blend ordering.  `freeze` on a split region copies its
  range into an owned Blob slice.  Unit tests cover disjoint mutation, overlap
  copy, `copy_from_blob`, join success/failure cleanup, stale/bounds checks.

### Parallel geometry prep chunks (`render.vi`, `bench_lib.vi`)

- `TiledBatch` now stores per-triangle `tri_passes: List[N32]` (pass id out of
  the 58-word triangle stream; index 52 remains reserved/zero) and
  `tri_bounds: List[N32]`, plus `pass_fixups: Array[N32]`.  Binning reads
  min/max bounds from the final triangle `Blob` (fixed offsets 48..51) instead
  of an `Array` bounds mirror.
- The benchmark/revc fast path builds a flat `Array[TiledJobDesc]` of scalar
  descriptors `{ kind, pass_filter, index }` in exact draw order (opaque world
  instances, blend-capable world instances, then car atomics opaque/blend in
  baseline order), then fans them over `Array::map_unordered`; each worker
  creates its own `TiledBatch` chunk and calls the existing
  `tiled_batch_draw_geometry_instance_pass` (shader/clip/Project math
  unchanged; pixels bit-identical).
- `tiled_batch_merge_prep`/`tiled_batch_merge_preps` consume chunks in
  descriptor order:
  - textures deduped/remapped into the batch table (identical metadata key
    including `Blob.id`);
  - `tri_words`/`tri_bounds`/`pass_words` appended with O(1) `List::concat`;
  - pass texture-slot words (2,3,23 per pass) fixed up in bulk on the final
    pass `Buffer` via compact `pass_fixups` metadata (avoids ~17k serial
    list pushes/frame); per-triangle pass ids remapped (`local -> pass_base +
    local`) and stats summed deterministically.
- Gotchas found: (a) storing shared `&Geometry`/`&Skin`/`&MatFX` references in
  an `Array` of job structs and mapping it over >2 array leaves caused IVM
  "vicious circle" net errors in the prototype; using scalar descriptors and
  fetching read-only scene entries inside each worker avoids this.  (b) More
  importantly, synthetic tests (`120` independent leaf tasks doing pure List
  pushes/arithmetic with `--workers 1` vs `16`) showed **no scaling** for pure
  Vine graph work: IVM worker sharing (`ivm/src/runtime/parallel.rs`) only
  steals `active_slow` pairs created by host ExtFn interactions; geometry prep
  is mostly pure shading/clipping/clip-array math with very few ExtFn calls, so
  `map_unordered` prep is not effectively parallel on this runtime.  Adding
  frequent dummy ExtFn calls to pure loops starts to distribute workers but is
  not free; the real fix is SoA geometry/material data in immutable `Blob`s
  with bulk/Intrinsic reads (MEMORY.md) and/or IVM pure-pair scheduling work.
  The parallel path is kept behind `TILED_OPT_PARALLEL` and measured honestly
  (it currently costs more than it saves because of merge/overhead).

### Persistent atlas cache (`TiledCache` in `render.vi`)

- `TiledCache` holds `meta_blob`, `atlas_blob`, `atlas_words`, a 13-word
  per-texture identity signature (`Blob.id`, dims, levels, filter, address
  modes, alpha flags/kind, border, anisotropy, kind, depth), build/hit counts.
- `tiled_cache_atlas` compares the current batch's interned texture table
  against the signature; on hit returns forked immutable Blob handles (no
  pixel copy, no metadata rewrite).  On miss it builds meta/atlas once and
  uses `Buffer.copy_from_blob` per texture (one bulk ExtFn per texture instead
  of per-word load/store).  Cache is owned by the caller/bench across frames;
  textures changing (new blob id/metadata/order) force rebuild.
- Ownership/lifetime caveat: `Blob`s are currently pinned for host runtime
  lifetime (`OnceLock` slots, no refcount/free); a cache miss retires the old
  Blob until runtime teardown (bounded by `MAX_BLOBS=4096`).  A future
  `Shared<T>`/refcounted Blob hook would release evicted atlases.

### Persistent split tile-major target (`TiledTarget`)

- `tiled_target_new(width, height, ts)` allocates one `Buffer` of
  `total_tiles * tile_words` words in tile-major layout (`tile_words =
  3*ts*ts + 12`: color, depth, reserved stencil, 8 fragment stats + 4 more
  stats words), then splits it once with `Buffer.split` into
  `Array[TiledTile] { id, buf }` linear regions.  Tile grid/padding is the same
  64x64 grid as baseline (320x180 -> 5x3=15 tiles, 6.67% row padding;
  480x270 -> 8x5=40 tiles, 6.67% padding).
- `tiled_batch_finish_target(..., composite: Bool, ...)` reuses the pre-split
  regions: `tiles.map_unordered` renders each tile directly into its own
  region buffer (`tiled_render_tile_into`), clears only tile regions, writes
  stats into the tile; no per-frame tile allocation/free and no row-major
  composite when `composite=false`.  A fixed 3*area layout always reserves
  stencil space (extra 16 KiB/tile at 64x64) so the target layout does not
  depend on per-frame `has_stencil`; empty tiles are cleared and zero-statted.
- `tiled_target_composite` copies tile-major output into row-major
  color/depth/stencil buffers for PPM verification/present; not part of the
  zero-composite frame path.  `tiled_target_sync` XORs each tile's first word
  for the bench dependency gate.
- Tile-major scanout model for FPGA/HIVM: each tile is one contiguous extent
  (color+depth+stencil+stats); a display/DMA engine can walk a tile
  descriptor/page table (or accept the root allocation + tile geometry) and
  emit scanlines as 64-pixel bursts from tile rows into a small on-chip line
  buffer, avoiding row-major composite and allowing per-tile memory placement.
  Compared with a linear row-major framebuffer, scanout needs a tile
  descriptor walker/scatter-gather (or 2D page table) instead of one linear
  stride counter; memory bandwidth/bytes are unchanged (aside from 6.67%
  padding and reserved stencil in this prototype).  A host-side linear
  framebuffer can still be produced by `tiled_target_composite` or a hardware
  tile blit; no generic `Surface` tile-layout descriptor exists yet.

### Fast benchmark path (`bench_lib.vi`, scripts)

- Kept the original `tiled_render_frame` / `tiled_batch_finish` path intact as
  baseline (shared changes only: pass-id blob, bounds-from-tri-blob, compact
  fixups empty for direct path).
- Added flags in `TILED_OPT_*`: bit 1 `PARALLEL` (descriptor chunk prep +
  merge), bit 2 `CACHE` (persistent `TiledCache`), bit 4 `TILES` (use
  persistent target with `composite=false`; otherwise composite row-major).
- Entrypoints: `tiled_fast.vi` (flags 7 = all), `tiled_fast_serial.vi` (6 =
  serial prep + cache + tiles), `tiled_fast_nocache.vi` (5 = parallel prep +
  tiles, atlas rebuilt each frame), `tiled_fast_comp.vi` (3 = parallel prep +
  cache + row-major composite), `verify_tiled_fast.vi` (flags 7 + PPM export
  via `tiled_target_composite`).  `verify.py` gained `--tiled-script`.

## Measurements

Host: AMD Ryzen AI Max+ 395 (32 threads), 62 GiB RAM, Linux; release `hivm`
built privately at `target/release/hivm` (`export PATH="$HOME/.cargo/bin:$PATH";
cargo build --release --bin hivm`).  Workload: Littleha/Infernus 3-frame
benchmark (ticks 0/60/120; 48 instances, 38 models, 16 TXDs, 8,497 source
tris/frame), fresh process per row, 16 workers, 64x64 tiles.  Times are
`hivm` benchmark spans (`render` = frame0+1+2; `prep` = nested frame+100
recording span; `finish = render - prep`); `wall` is `/usr/bin/time` process
wall including Vine compile + scene load + 120 ticks; `norm` is in-process
normalize wall; RSS/heap from `/usr/bin/time` and hivm raw JSON.  Note: host is
shared with other agent builds/tests so absolute wall times vary a few percent
between runs; comparisons below are from one back-to-back matrix on the final
binary (and original committed baseline numbers from
`REVC_RENDER_PERF_TILED.md` are quoted where useful).

| run | workers | tile | frame0/1/2 ms | render total ms | prep ms | finish ms | norm wall ms | load+sim ms | process wall ms | maxrss MiB | heap MiB | interactions M (extrinsic M) |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline 320 (current code) | 16 | 64 | 3313 / 3816 / 3722 | 10850 | 5929 | 4922 | 25852 | 15002 | 28600 | 1491.9 | 697.0 | 2338.3 (590.4) |
| fast serial (cache+tiles, no parallel) | 16 | 64 | 3138 / 4042 / 3767 | 10947 | 6212 | 4735 | 26411 | 15464 | 29060 | 1527.9 | 750.4 | 2281.6 (573.5) |
| fast nocache (parallel+tiles) | 16 | 64 | 3358 / 3998 / 3811 | 11168 | 6070 | 5098 | 26439 | 15271 | 29040 | 1483.6 | 700.7 | 2281.6 (573.7) |
| fast composite (parallel+cache, row-major) | 16 | 64 | 3507 / 4127 / 4061 | 11695 | 6064 | 5631 | 27010 | 15315 | 29740 | 1510.8 | 727.6 | 2304.3 (581.5) |
| fast all (parallel+cache+tiles) | 16 | 64 | 3435 / 3980 / 3870 | 11285 | 6054 | 5232 | 26514 | 15229 | 29160 | 1431.8 | 653.8 | 2281.6 (573.7) |
| baseline 480 (current code) | 16 | 64 | 4967 / 5062 / 5349 | 15378 | 6147 | 9231 | 30679 | 15300 | 33360 | 1944.5 | 1119.4 | 3543.1 (902.6) |
| fast all 480 | 16 | 64 | 4806 / 4977 / 5558 | 15341 | 5760 | 9580 | 30789 | 15449 | 33460 | 1846.3 | 1042.2 | 3461.3 (878.5) |

Original committed baseline (`REVC_RENDER_PERF_TILED.md`, same host class,
before this branch's shared improvements): 320x180 render 15,486 ms (prep
6,542 / finish 8,944), norm 30,938 ms, wall 33,515 ms, RSS 1,477.5 MiB, heap
706.1 MiB, interactions 2,500.9M (639.8M); 480x270 render 28,540 ms (prep
6,659 / finish 21,881), norm 44,335 ms, wall 46,805 ms, RSS 1,606.9 MiB, heap
816.8 MiB, interactions 3,983.0M.  Shared improvements made on this branch
also affect the preserved baseline path (triangle bounds read from the packed
Blob instead of an `Array` mirror, raw-pointer `Buffer` hot path, etc.), so the
same-binary table above is the honest baseline-vs-new comparison; absolute
times are also affected by host contention (±3-5%).

### Breakdown / findings

- Tile rasterization and pure geometry shading/clipping still dominate total
  render time.  On this same-binary matrix the new fast path is **within host
  noise on wall/render time** (fast all 320 11,285 ms vs baseline 10,850 ms,
  +4%; fast all 480 15,341 ms vs baseline 15,378 ms, -0.2%; per-frame variance
  is ±3-5% on the shared host).  Deterministic work/accounting improves:
  interactions drop 2.4% at 320 (2,338.3M -> 2,281.6M) and 2.3% at 480
  (3,543.1M -> 3,461.3M), extrinsic interactions drop similarly, and at 480
  heap drops 6.9% (1,119.4 -> 1,042.2 MiB) and RSS 5.0% (1,944.5 -> 1,846.3
  MiB); at 320 fast-all heap drops 6.2% (697.0 -> 653.8 MiB) and RSS 4.0%.
  The honest conclusion: these three overheads were not the dominant fraction
  of total frame work on the benchmark scene, and parallel prep is blocked by
  IVM scheduling; see findings below.
- Prepared triangle stream/source stats match exactly between baseline and new
  path on every frame (e.g. 320x180: 2,702/2,728/2,316 emitted screen tris,
  269 passes, 81 textures, 249,235 atlas words, 3,375/3,374/2,914 bin entries,
  15 non-empty tiles, 106,559/106,261/93,137 tested fragments; 480x270 grid
  8x5=40 non-empty tiles).
- Atlas cache: `CACHE builds=1 hits=2` for the 3-frame sequence; removes
  per-frame per-word atlas copy and meta writes (miss now uses one
  `copy_from_blob` per texture).  Atlas packing was ~1.5M ext calls over 3
  frames vs hundreds of millions total, so measured savings are small
  (nocache vs cache affects finish by O(0.1 s) within noise); the cache still
  eliminates repeated immutable repacking and simplifies the miss path.
- Split tile target / zero composite: removes per-frame tile Buffer
  allocations/frees and row-major composite; after caching tile base pointers
  in `SlotData`, split-region tile pixel access matches owned-vector speed.
  Composite + row-major buffer allocation/clear ablation: `fast_comp` 11,695 ms
  vs `fast all` 11,285 ms (~410 ms / 3.6% render at 320) but note also
  +22.7M interactions vs fast all for row-major clear/composite.  Persistent
  target memory at 320x180 with fixed stencil reserve: 15 tiles *
  (3*4096+12) words = 738,000 B (~721 KiB) vs old per-frame tiles
  15*(2*4096+12) words = 492,240 B (~481 KiB) (extra stencil slot reserved;
  6.67% tile row padding either way; at 480x270 40 tiles -> 1,968,000 B vs
  1,312,640 B).
- Parallel prep: as noted above, `map_unordered` over pure geometry-prep
  chunks does not scale on current IVM (pure graph work is not distributed
  across workers; synthetic pure List/arithmetic task test wall ~3.30 s at 1w
  vs ~3.26 s at 16w, while a tile-raster-like ExtFn-heavy task scales ~1.8x
  before compile overhead).  In the final matrix fast all (parallel) 320
  render 11,285 ms vs fast serial 10,947 ms (+3% slower, within/near noise
  plus merge overhead), and interactions are identical (2,281.6M).  Kept as
  an explicit option/ablation and the key negative result: parallelizing
  pure Vine geometry prep needs SoA Blob/Intrinsic accesses or IVM pure-pair
  work stealing, not just `map_unordered` over descriptors.
- `.at()` references + avoiding `transform_scene_world` geometry/atomic
  copies in the fast benchmark path remove flexible-struct `.get()` copy
  overhead in the prep loop; interactions drop ~2.4% vs current baseline;
  prep/finish wall split is noisy because the shared `tiled_batch_sync`
  gate only forces lengths/counts (some value work lands in finish packing).
- Shared fix to the old path/bin packing (read bounds from packed tri Blob
  instead of `Array.get` mirror; pass-id parallel list/blob; raw-pointer
  Buffer hot path) accounts for part of the absolute baseline speedup between
  the original committed note (render 15,486 ms) and the current baseline row
  (10,850 ms) alongside host conditions; relative new-vs-baseline comparison
  above uses the same binary and back-to-back runs.

## Parity / verification

- `verify_tiled_fast.vi` (flags 7, 64x64, 16 workers) produced PPMs for ticks
  0/60/120 that are **byte-identical** to the flat baseline frames at:
  - 320x180: SHA256 `eca5d3c8…79a3a` (tick0), `ae4e6db1…82115` (tick60),
    `71a6aa58…1388c` (tick120) — same hashes as committed
    `results/verification.json` flat/tiled; recorded as
    `320x180:verify_tiled_fast`.
  - 480x270: `d8a57acb…9bd` / `44d3d2e5…3ec9` / `ebf30a9d…bfb4`; recorded as
    `480x270:verify_tiled_fast`.
  - 64x36 smoke run also 0 differing bytes on all 3 frames.
  - Preserved baseline `verify_tiled.vi` (320x180, 16w) re-checked after shared
    tri-bounds/pass-id/fixup changes: all 3 frames still match flat hashes.
- Tiled vs flat `RenderStats`/per-frame stats match on the benchmark frames
  (same tri/clip/cull/fragment/pixel counters, pass/texture/atlas counts and
  checksums via PPM).
- Generic memory unit tests (`cargo test -p hivm -p ivm --release`): 13
  hivm tests pass including new `split_regions_are_disjoint_and_joinable`
  (disjoint mutation, bounds, overlap copy, `copy_from_blob`, join success and
  error cleanup); IVM tests pass.  Vine-level split/copy smoke test
  (`/tmp/opencode/buf_split_test.vi` during experiment, not committed)
  printed expected values.

## Alternatives considered (selected / deferred / rejected)

### Persistent cache / atlas representation
1. **`TiledCache` signature keyed by texture `Blob.id` + metadata (selected)**:
   O(1) identity checks avoid pixel content hashing; stable across frames when
   asset table unchanged; miss rebuilds and updates cache.  Alternative key by
   texture name/path rejected (renderer Texture has no names; same Blob can be
   wrapped multiple ways); content hash rejected (costly, unnecessary because
   `Blob` immutable host identity is unique).
2. **Cache full packed triangle stream / geometry prep across frames
   (deferred/rejected for now)**: camera, world transforms, lighting eye and
   clipping change every frame, so projected triangles are not invariant.
   Static model-space reordering/SoA packing (vertices/triangles/materials
   into immutable Blobs once per load) is attractive to reduce per-frame
   flexible `Array` reads/copies and to give workers Blob/Ext accesses for
   parallel scaling, but is a larger loader/renderer refactor; left as next
   step.  Per-instance `Geometry` copy into jobs rejected (forks arrays and
   bloats heap; experiment copy_geo showed no speedup).
3. **Cache eviction via host Blob release/refcount (deferred)**: current
   runtime pins Blobs; acceptable for 3-frame/benchmark and one atlas per
   scene, but long-lived multi-scene play needs `Shared`/refcounted Blob
   release.  Rejected static global cache (violates pure library/no globals).
4. **Per-frame cache object vs caller-owned cache (selected caller-owned)**:
   `TiledCache` passed through `tiled_batch_finish_target`; caller owns
   lifetime; explicit and generic, no hidden globals.  Alternative keyed cache
   inside `TiledBatch`/Device rejected (Device shared value/files not linear
   state).

### Parallel geometry prep
5. **Descriptor chunks + `Array::map_unordered` + ordered merge (selected
   prototype)**: preserves draw order exactly; per-chunk independent
   `TiledBatch`; merge via O(1) list concat and pass fixups; no shared mutable
   state; simple deterministic stats sum.  Measured limited by IVM pure-graph
   scheduling; see findings.
6. **Array of `TiledDrawJob` with shared references (rejected)**: closure
   mapping over job array with repeated `&Geometry`/`&Lights` refs produced
   IVM "vicious circle" net errors on >2 leaves; scalar descriptors fetching
   read-only scene arrays inside workers avoid it.
7. **Per-instance `Atomic`/`Geometry` copies in jobs (rejected)**: huge heap
   and fork overhead; copy_geo ablation gave no speedup and increased RSS.
8. **Parallel prefix assembly / disjoint `Buffer` triangle streams (deferred)**:
   each worker could write packed triangle words into its own linear `Buffer`
   or split region and finish could bin/freeze from those without merging
   lists; needs a two-pass count pass (source upper bound or dynamic chunks)
   and Buffer-based triangle consumption in rasterizer (currently Blob).  This
   is the natural way to combine SoA Blob geometry caching with real parallel
   prep once IVM can distribute the math.
9. **Sort/balance descriptors by triangle count (deferred)**: map_unordered
   preserves input order; current merge order is draw order.  Would require
   `(original_index, chunk)` permutation/reorder after merge; deferred while
   parallel prep is not scaling anyway.

### Framebuffer / composite / scanout
10. **Generic `Buffer::split` disjoint tile regions inside one preallocated
    tile-major framebuffer (selected)**: clean linear ownership, no unsafe
    aliasing, one allocation per target, workers mutate own regions directly;
    split/join semantics documented and unit-tested; raw-pointer hot path
    avoids region indirection cost.  Alternative host tile pool/page table
    (old `TiledRuntime`) rejected as host tiling semantics and locks;
    separate per-tile `Buffer` allocations per frame (baseline) rejected due
    alloc/free churn + extra handles; sharing one mutable Buffer with offsets
    rejected (linear handle serializes workers/needs unsafe aliasing).
11. **Row-band split of row-major framebuffer (deferred alternative)**:
    row-major rows are contiguous, so `Buffer::split` could hand each worker a
    row-band slice (no tile padding, no composite, directly presentable);
    at 64px bands a 180px frame has only 3 bands (less parallelism than 15/40
    tiles), and tile binning/tri rasterizer would need band-local tile index
    mapping or row-band binning; hybrid small bands (e.g., 16 rows) add task
    count/bind overhead.  Deferred pending measurements on IVM/tile raster
    scaling; tile-major target chosen to fit existing tile bins and FPGA
    scanout direction.
12. **Always composite inside frame (baseline)**: rejected for the fast path
    because it forces serial per-pixel load/store copy and row-major buffer
    alloc/clear; retained for flat/legacy present.  Verification/present still
    uses `tiled_target_composite` outside the zero-composite frame path.
13. **Fixed 3*area layout with reserved stencil vs dynamic stencil layout
    (selected fixed)**: target allocation is independent of per-frame
    `has_stencil`; costs 16 KiB/tile at 64x64; dynamic layout would require
    rebuilding/splitting target when stencil toggles (deferred).
14. **Tile-major scanout descriptor / DMA (discussed, deferred in hardware)**:
    host/Display has no tile-layout Surface descriptor yet; would add a
    scanout walker or tile blit in HIVM/display.  Alternative framebuffer
    composite at end of frame (current optional helper) simple but pays serial
    copy; on FPGA tile-major scanout with small line buffer/tile fetch engine
    is the intended path; padding 6.67% at 320x180/480x270 vs 0% if tile size
    divides dimensions.

### Other
15. **Bench `.at()` refs / draw car from original `Scene` + `M4` transform
    (selected)**: avoids per-frame flexible struct copies in fast path while
    preserving exact matrix multiplication order; old baseline kept for
    comparison.
16. **`tiled_geometry_into` deep refactor to `.at()` vertices/materials /
    batch list building (deferred)**: possible further serial prep savings
    (flexible `Vertex`/`Material`/`MatFX` copies, per-triangle 58-word list
    pushes); not done here to keep shader/clip math parity untouched and
    because profiling suggests list/math cost is spread across many small
    allocations; follow-up with SoA packing.
17. **Tiny-tile/row-band/hybrid tile sizes (deferred)**: baseline sweep found
    64x64 best at 320x180/480x270; unchanged.

## Limits / caveats / failure modes

- Parallel geometry prep is a correctness/deterministic prototype, not
  currently a speedup on this IVM: pure Vine graph work is not distributed by
  `normalize_parallel` (only slow/ExtFn active pairs are stolen; synthetic
  proof above).  `TILED_OPT_PARALLEL` remains opt-in; next step is SoA Blob
  geometry/material data + intrinsic/bulk reads or IVM pure-pair scheduling.
- Fast path zero-composite output is tile-major; presenting to existing
  `Surface`/`Display` requires `tiled_target_composite` (serial copy) or a new
  tile-layout scanout/DMA path (not implemented).  HUD/immediate 2D still
  serial on row-major targets as in baseline.
- `TiledTarget` reserves stencil space for every tile and assumes full-screen
  clear/same-scissor semantics like baseline tiled clear; partial-scissor
  clears would need per-tile clear rect/scissor handling.  Target layout tied
  to resolution/ts; resolution/tile-size changes need a new target.
- `TiledCache` holds pinned Blobs until runtime lifetime (no Blob release);
  cache miss leaks the old pinned atlas into host slot table (bounded
  `MAX_BLOBS`); multi-scene long runs need Shared/refcounted Blob lifetime.
- Old baseline `tiled_batch_finish` and new `tiled_batch_finish_target`
  duplicate pack/bin glue (~180 lines) to keep baseline benchmark untouched;
  unify once experiment lands.
- Host shared-machine timing variance ±3-5%; interaction counts/counters and
  pixel hashes are deterministic.  Prep/finish span split uses the existing
  data-dependent `tiled_batch_sync` length semantics; some triangle-value
  evaluation may be forced during packing in finish, so prep/finish fractions
  are approximate; total render/wall and parity are authoritative.
- `Buffer::join` Vine wrapper not exposed yet (host ExtFn + Rust test only);
  split used by target; generic tile/row slices still need careful overlap
  semantics if future callers want overlapping writes (linear handle threads
  serialize, but blend order would need explicit tokens as baseline).
- Benchmark does not include player/HUD/full free-roam scenario; scene/tris/
  fragments match profile scale; tile size sweep not repeated (64 best from
  baseline).

## Next steps

1. SoA immutable geometry/material Blobs + chunked Buffer writes for prep
   (parallel prefix assembly), or investigate IVM pure-pair scheduling; measure
   16w vs 1w on heavy geometry-only synthetic/scene without tile raster.
2. Cache static model-space geometry packings / pass descriptors by immutable
   geometry identity (beyond atlas), and add `Shared`/refcounted Blob release
   for cache eviction.
3. Tile-major scanout path: `Surface` tile-layout descriptor + Display/HIVM
   walker/tile blit (avoid verification composite), compare hardware line
   buffer/DMA bandwidth vs linear row-major.
4. Row-band split prototype using `Buffer::split` into contiguous row slices
   (e.g. 16/32-row bands) to compare against tile-major on parallelism,
   padding, and hardware scanout friendliness.
5. Unify finish/pack/binning code between baseline and fast paths; add tests
   for stale/invalid `split`/`join`, zero-length regions, and cache rebuild on
   texture change.
