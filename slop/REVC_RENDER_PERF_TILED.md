# REVC_RENDER_PERF_TILED — Vine-native tiled/parallel rasterization for revC frames

Status: **implemented, measured, pixel-parity verified** on branch
`exp/revc-perf-tiled` (based on `exp/revc-port` @ `ec2ce4cb`).
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-tiled`.

Cross-links: `slop/REVC_RENDER_PERF.md` (experiment plan),
`slop/REVC_RENDER_PERF_PROFILE.md` (frame phase profile from workstream #1),
`slop/VINE_TILED.md` (prior Vine-native tiled Infernus proof + tile sweep),
`slop/RENDER_BENCH.md` (flat vs tiled Infernus bench), `slop/TILED.md`
(earlier host-tiled history, superseded), `slop/MEMORY.md` (generic linear
Buffer/Blob design), `slop/REVC_FREEROAM.md` (free-roam scenario).

## Hypothesis

The revC renderer (`librw/render/render.vi`) rasterizes every draw call
sequentially into one row-major linear color/depth Buffer.  On the profile
workload, 3D world/car/player rasterization dominates steady-state frame time
(`REVC_RENDER_PERF_PROFILE.md`: world opaque 67.7%, car 20.8%, blend 4.9%,
player 4.3%, HUD 2.1% of a 320x180 free-roam frame).  If the same draw
sequence is recorded into packed screen-triangle/pass/texture Blobs, binned by
screen tile, rasterized in-existing depth/blend/state semantics in Vine over
disjoint per-tile linear Buffers via `Array::map_unordered`, and composited
back to the linear target, then 16 IVM workers should give a real parallel
speedup while preserving exact pixels.  The host remains generic linear
memory only (linear `Buffer`, immutable copyable `Blob`); no host rasterizer,
GPU, fused tile ops, locks or tile semantics are added.

## Design / implementation

### Generic memory (`hivm/**`)

The base branch already had the Vine-native memory model needed by
`exp/mesh-vine-tiled`: lock-free fixed-slot linear `Buffer` + copyable
immutable `Blob` (`OnceLock` publication), `Buffer::freeze`, `Blob::load_u32`,
and `hivm --workers N` (`normalize_parallel`).  Only one tiny generic API was
added:

- `hivm/src/buffer.rs`: `hivm:buffer:blob_id` ExtFn returning the opaque blob
  slot handle id (generic identity for dedupe/caching, no rendering
  semantics).
- `hivm/hivm/buffer/buffer.vi`: `Blob.id() -> N32` wrapper.
- Unit tests pass (`cargo test -p hivm -p ivm --release`: 12 passed).

Because `hivm` Rust was touched, the shared `target` symlink was removed first
and a private local `./target` was built with
`cargo build --release --bin hivm` (PATH=`$HOME/.cargo/bin:$PATH`), so the
shared `exp-revc-port/target` binary was never overwritten.  Other worktrees
still use their own targets; this worktree uses its local binary.

### Tiled renderer (`vine-city/librw/render/render.vi`, new section)

All code is appended to `render.vi` so it reuses the exact existing shading,
clipping, projection, sampling, blend/depth/stencil helper math (and stays in
the owned `librw/render/**` scope):

1. **`TiledBatch` / recording** (`tiled_batch_new`,
   `tiled_batch_draw_geometry_instance_pass`, `tiled_batch_draw_atomic_pass`,
   `tiled_batch_draw_geometry`, `tiled_batch_draw_world`):
   - Prep mirrors `draw_geometry_into` line-for-line for material state
     application, skinning, lighting/shading, flat/varying color, fog,
     perspective attributes, all 6 clip planes and polygon clipping.
   - Instead of rasterizing, each surviving screen triangle is packed into 58
     words: sorted `p0` attributes, `p1/p2` xy, 14 attribute gradients
     (`z`, `iw`, `uw`, `vw`, `rgba`, `fog`, MatFX env uv/rgb), clip bounds,
     pass id and per-triangle constant color/varying flag.
   - Each material batch emits a 64-word pass descriptor (state bits: cull
     already applied, texture/filter/address/aniso, fog, alpha test, depth,
     blend, stencil, MatFX env/dual/uv matrices, scissor).  Textures are
     interned per batch by `Blob.id` + wrapper metadata (dedupes shared TXD
     textures without scanning pixels).
   - Draw calls are recorded in exact call order (including opaque/blend
     sub-calls and world/car/player interleaving); no reordering or global
     pass split is assumed.

2. **Finish / packing / binning** (`tiled_batch_finish`):
   - Clears the final target through the existing `Device.clear` path.
   - Packs pass words, triangle words, a deduped texture atlas `Blob` and
     48-word/tex metadata table (`levels ≤ 12`, per-level dimensions and
     absolute atlas offsets) into immutable `Blob`s.
   - Bins triangle indices into per-tile `bin_offsets`/`bin_indices` lists in
     prepared order (order-preserving within each tile; conservative bbox
     with ±1 px margin).
   - Creates tile ids and fans out `Array::map_unordered` tile tasks.

3. **Per-tile raster** (`tiled_render_tile`):
   - Each non-empty tile allocates its own linear `Buffer`:
     `3*ts*ts + 12` words (color, depth, optional stencil, 8 stats); cleared
     with bulk `Buffer::fill`.
   - Reads immutable triangle/pass/meta/atlas `Blob`s (pass descriptor cached
     per tile when unchanged).  Row spans, half-pixel sampling, attribute
     stepping (including sequential stepping from the global scissor-clamped
     row start for bit-identical F32 values), texture sampling
     (nearest/linear/mip/trilinear/aniso, addressing/border), MatFX env/dual,
     fog, alpha test, stencil/depth/blend, RGBA/RGB888 targets and stats are
     all Vine code copying `rasterize_screen_triangle` arithmetic.
   - Empty-bin tiles allocate nothing and are skipped.

4. **Composite / stats**: rows `for_each` tile Buffers in order into the
   final row-major color/depth(/stencil) Buffers, frees each tile Buffer,
   sums per-tile fragment/blend/pixel counters and returns
   `(RenderStats, TiledStats)`.  `RenderStats` prep counters and tile sums
   match the flat path in the verified frames (triangles, clipped, culled,
   fragments tested/passed, pixels written).

5. **Scene integration hook** (`vine-city/librw/scene/draw.vi`):
   `render_world_to_target_tiled(dev, color, depth, stencil, world, camera,
   opts, tile_size)` mirrors `render_world_to_target` using
   `TiledBatch`/`tiled_batch_finish`.  It is not yet re-exported from
   `scene.vi` (out of this workstream's file scope); the revC benchmark calls
   the `render::tiled_batch_*` API directly.

### Benchmark (`vine-city/experiments/revc-perf-tiled/**`)

- `bench_lib.vi`: loads the real Littleha world + real Infernus/wheels scene
  from the same assets as the revC V0 slice, builds the IC/IDE/IPL/IMG/TXD
  cache at `STREAM_DISTANCE=160`, `DRAW_DISTANCE_SCALE=1.0` (48 visible
  instances, 38 loaded models, 16 TXDs), runs the deterministic 120-tick
  vehicle timeline and renders **3 frames (ticks 0, 60, 120)** at the headless
  display resolution.  This workload renders 8,497 source triangles/frame
  (269 pass descriptors, 81 unique texture wrappers, 249,235-word atlas),
  106.6k/106.3k/93.1k tested fragments and 73.1k/71.2k/66.1k pixels/frame —
  matching the free-roam profile range (4.3–6.9k world tris, 64–93k fragments;
  26–45 visible instances, 8–10.8k triangles).  Benchmark includes world +
  Infernus (not player/HUD; slice has no player/HUD; skinned prep path exists
  and is exercised by the renderer implementation but not in this bench).
- `flat.vi` / `verify_flat.vi`: existing sequential `Device` draw path.
- `tiled.vi`, `tiled_ts32.vi`, `tiled_ts48.vi`, `tiled_ts64.vi`,
  `tiled_ts128.vi`, `verify_tiled.vi`: tiled path with selectable tile size.
- `run_bench.py`: runs each configuration in a fresh process with
  `/usr/bin/time -f '%e %M'` + `--bench-raw`, writes `results/raw/*.json`,
  `results/*.log`, `results/*.time`, and `results/summary.json`.
- `verify.py`: runs flat and tiled verify processes, compares PPMs
  byte-for-byte, writes `results/verification.json`.

Timing gating: every frame starts with `hivm:bench:begin_dep(frame_id, dep)`
and ends with `hivm:bench:end` after a data-dependent read of the final color
Buffer.  The returned gate drives `dep_zero` (`0` for all N32 values) into the
camera width/height and clear color so all camera/geometry/raster work depends
on the begin marker.  The first frame's dep is seeded from loaded scene values
so asset load/parse/streaming completes before the frame timer starts; load +
120 ticks are therefore outside frame spans and reported as
`normalize_wall - sum(frame durations)`.  Tiled frames additionally emit a
nested `frame_id+100` span around prep (`tiled_batch_sync`) to separate prep
from finish (pack/atlas/bin/tiles/composite).  Frame ids `<100` are render
frames; ids `>=100` are tiled prep spans.

## Measurements

Host: AMD Ryzen AI Max+ 395 (32 threads), 62 GiB RAM, Linux.  Release `hivm`,
fresh process per row, three frames (ticks 0/60/120).  `render` = sum of gated
frame spans; `prep`/`finish` are tiled sub-spans (`finish = render - prep`);
`norm` = normalize wall (includes in-process load+tick); `load+sim = norm -
render`; `wall` = external process wall including Vine compile; RSS = maxrss
from `/usr/bin/time`; heap = IVM interaction heap high-water.

### 320x180 (free-roam resolution; 48 instances, 38 models, 16 TXDs, 8,497 tris/frame)

| run | workers | tile | frame0/1/2 ms | render total ms | prep ms | finish ms | norm wall ms | load+sim ms | process wall ms | maxrss MiB | heap MiB | interactions M (extrinsic M) |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| flat baseline | 1 | — | 20,210 / 21,619 / 20,423 | 62,252 | — | — | 106,613 | 44,361 | 109,243 | 971.4 | 243.3 | 2,250.4 (543.4) |
| flat baseline | 16 | — | 7,360 / 7,249 / 6,277 | 20,887 | — | — | 36,738 | 15,851 | 39,206 | 1,733.9 | 984.4 | 2,250.4 (543.4) |
| tiled | 1 | 64 | 23,336 / 26,414 / 24,329 | 74,078 | 22,265 | 51,813 | 115,025 | 40,947 | 117,498 | 981.0 | 243.3 | 2,500.9 (639.8) |
| tiled | 16 | 64 | 4,740 / 5,243 / 5,503 | **15,486** | 6,542 | 8,944 | **30,938** | 15,452 | **33,515** | 1,477.5 | 706.1 | 2,500.9 (639.8) |

Speedups (320x180):

| comparison | render total | process wall | norm wall |
|---|---:|---:|---:|
| tiled 16w vs flat 1w | **4.02x** | 3.26x | 3.45x |
| tiled 16w vs flat 16w | **1.35x** | 1.17x | 1.19x |
| tiled 16w vs tiled 1w | 4.78x | 3.51x | 3.72x |
| flat 16w vs flat 1w | 2.98x | 2.79x | 2.90x |

- Flat 16w already scales ~3x on this base because `Buffer` is the current
  lock-free linear memory layer and IVM work-shares pure graph work (unlike
  the older host-mutex branch where flat 16w was only ~1.5x).  Tiled's
  advantage over flat 16w is a further **1.35x** at 320x180 and **1.56x** at
  480x270, and **4.02x** vs the single-worker flat baseline.
- Tiled 1w is **0.84x** of flat 1w at 320x180 (25.7% slower): it does ~11%
  more interactions (packing/pass/tile/atlas/composite) and repacks the atlas
  and triangle Blobs per frame.  Parallelism is required to pay that cost.
- Tiled 16w worker avg/max = 156.3M / 220.5M interactions (imbalance from the
  15 non-empty tiles: 5x3 grid for 320x180).  Tiled prep is ~42% of the 16w
  render total (6.54s of 15.49s) and is the main remaining bottleneck.
- Heap/RSS: at 320x180 tiled 16w uses less interaction heap than flat 16w
  (706 vs 984 MiB) and less RSS (1,478 vs 1,734 MiB); at 1 worker both are
  similar (~980 MiB RSS, 243 MiB heap).  Per-tile linear Buffers are small;
  the high 16w RSS is mostly IVM worker heaps plus loaded scene assets.

### Tile-size sweep at 320x180 (16 workers, same workload)

| tile | grid (nonempty) | render total ms | prep ms | finish ms | frame0/1/2 ms | maxrss MiB | heap MiB | interactions M |
|---:|---|---:|---:|---:|---|---:|---:|---:|
| 32 | 10x6 (60) | 28,879 | 6,355 | 22,523 | 9,058 / 10,091 / 9,730 | 1,468.8 | 700.8 | 3,055.4 |
| 48 | 7x4 (28) | 18,906 | 6,540 | 12,366 | 6,180 / 5,964 / 6,763 | 1,439.2 | 670.1 | 2,668.8 |
| **64** | **5x3 (15)** | **15,486** | 6,542 | **8,944** | **4,740 / 5,243 / 5,503** | 1,477.5 | 706.1 | 2,500.9 |
| 128 | 3x2 (6) | 16,356 | 6,244 | 10,112 | 5,135 / 5,638 / 5,583 | 1,454.4 | 680.3 | 2,381.0 |

- 64x64 is best at 320x180: 15 tiles ≈ 16 workers (one wave) and low
  per-tile interaction overhead.  32x32 multiplies tile tasks/interactions
  and slows ~1.86x (still no OOM at this resolution).  48x48 (28 tiles) needs
  two waves and is slower than 64.  128x128 (6 tiles) underutilizes workers.
- This matches the earlier `VINE_TILED.md` finding that 64/128 are the sweet
  spot at modest resolutions and tiny tiles hurt; 16x16 and below were not
  attempted here (prior 960x540 sweep OOMed in per-worker heap slices).

### 480x270 (slice native resolution, 16 workers)

| run | tile | render total ms | prep ms | finish ms | norm wall ms | process wall ms | maxrss MiB | heap MiB | interactions M |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| flat 16w | — | 44,625 | — | — | 59,692 | 62,158 | 2,602.8 | 1,851.7 | 3,406.6 |
| tiled 16w | 64 | **28,540** | 6,659 | 21,881 | **44,335** | **46,805** | **1,606.9** | **816.8** | 3,983.0 |

Tiled 16w is 1.56x faster in render total, 1.35x in norm wall, 1.33x in
process wall, and uses substantially less memory at 480x270 (heap 0.44x,
RSS 0.62x of flat 16w).  Grid is 8x5 = 40 non-empty tiles; 164.4k/160.2k/148.8k
pixels/frame.

### Per-frame tiled stats (320x180, ts64)

| tick | source tris | emitted screen tris | clipped | culled | bin entries | fragment tested | passed = pixels | frame16w ms |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 8,497 | 2,702 | 2,953 | 3,067 | 3,375 | 106,559 | 73,070 | 4,740 |
| 60 | 8,497 | 2,728 | 2,984 | 3,057 | 3,374 | 106,261 | 71,206 | 5,243 |
| 120 | 8,497 | 2,316 | 3,773 | 2,638 | 2,914 | 93,137 | 66,088 | 5,503 |

## Parity / verification

`verify.py --width 320 --height 180 --flat-workers 1 --tiled-workers 16`
(flat sequential vs tiled 16 worker, 64x64 tiles) and
`verify.py --width 480 --height 270 --flat-workers 16 --tiled-workers 16`:
**all 3 frames at both resolutions are byte-identical (0 differing bytes)**.
Hashes (also in `results/verification.json`):

- 320x180 tick0 `eca5d3c8b58aaee8aa7f35b8d94d7cbfdca3e40913e0a127f7f0a9cbb2179a3a`
- 320x180 tick60 `ae4e6db10cf6f9c461eaccad2cef41a99ceff4e9223b6c26133fb2cba5182115`
- 320x180 tick120 `71a6aa58ddab4722d047a22466622f5465e07369b6e0a58e7ce6a2a11271388c`
- 480x270 tick0 `d8a57acbeb8508dc86a5e76af213151dd5ae255a81885e4cb5b41fa3672d39bd`
- 480x270 tick60 `44d3d2e53f6ba406494565d480f95b5499462c21ffef2d38ee6c448cf3a43ec9`
- 480x270 tick120 `ebf30a9d45d87427512a888ca69c8e1e3f0bccab464d7ecec1072b0538abbfb4`

In addition to pixels, tiled/flat `RenderStats` counters match exactly on all
verified frames (source triangles, clipped/culled, fragments tested/passed,
pixels written, alpha/depth rejects), and PPMs show identical pixel content
(73k/71k/66k non-clear pixels at 320x180; 164k/160k/149k at 480x270).
Flat sequential and flat 16w outputs also match on the same workload.

Existing tests run (flat path unchanged; new code only additive):

- `cargo test -p hivm -p ivm --release`: 12/12 pass.
- `vine-city/experiments/revc-slice/tests_core.vi`: `ALL_REVC_CORE_TESTS ok=true`.
- `python3 vine-city/experiments/revc-slice/run.py`: exit 0; all unit suites
  pass; `verify.py` 45/45 PASS; slice `state_hash=1848565296`; golden hash
  unchanged; 480x270 slice frames unchanged.
- `python3 vine-city/experiments/revc-slice/run_freeroam.py`: exit 0; all
  unit suites pass; freeroam scenario `ALL_REVC_FREEROAM ok=true`;
  `verify_freeroam.py` 60/60 PASS, golden state hash `249653925`, streaming /
  frames / HUD unchanged (320x180 4 frames, frames distinct).
- Verification PPMs are generated into `results/verify_{flat,tiled}_tick*.ppm`
  by `verify.py` and are not committed; hashes/diff counts are recorded in
  `results/verification.json`.

## Alternatives considered (selected / deferred / rejected)

1. **Reuse host `TiledRuntime` + fused `tile_frag`/`tile_blend`** (rejected):
   puts tile keys/page table/pool/fragment semantics in host and violated the
   generic-memory layering; already removed on `exp/mesh-vine-tiled`.  This
   work reuses only generic `Buffer`/`Blob`, no host tile code.
2. **Render each draw call through tiles immediately, composite between
   draws** (rejected): would copy color/depth/stencil between every atomic and
   make blend/depth ordering across draws expensive.  Chosen: record all draws
   in exact call order into one batch, then one tile raster + one composite.
3. **Global opaque pass then global blend pass over all draws** (rejected):
   would reorder world/car/player if a caller interleaves blend/opaque draws
   differently; chosen call-order triangle stream preserves exact order for
   all current callers and pixel parity.
4. **Shared single linear color/depth Buffer with tile offsets** (rejected):
   concurrent workers would alias one linear handle; per-tile linear Buffers +
   ordered composite preserve linear ownership and avoid mutable sharing.
5. **Host rasterizer / GPU / host texture cache** (rejected): violates the
   Vine-only rendering constraint; all sampling, depth/blend and tiling are in
   Vine over generic memory.
6. **Patch existing `rasterize_screen_triangle` with a tile mode flag**
   (rejected for now): would thread tile state through the sequential hot
   path and risk parity/performance changes to baseline; copy-adapting the
   exact arithmetic into tiled prep/raster keeps baseline untouched and
   verifies the same math independently.
7. **Copy all textures packed per material into the atlas** (rejected):
   world/car materials repeat shared TXD textures; full copy would be ~4-8x
   more atlas words per frame.  Selected: intern/dedupe textures by `Blob.id`
   + wrapper metadata (`Blob.id` generic host API) into one atlas Blob;
   pixel-by-pixel equality this frame is guaranteed by blob identity.
8. **Cache atlas/tri/pass Blobs across frames** (deferred): geometry/camera
   transforms change each frame, so triangle/pass data must repack; texture
   atlas is invariant across frames but currently rebuilt per frame
   (~249k-word copy; small vs render, but future persistent atlas/cache keyed
   by Blob id can remove it and simplify prep).  Rejected for first
   implementation to keep frame API stateless/linear.
9. **Tile-major final surface / scanout descriptor / avoid composite**
   (deferred): current API composites to row-major linear color/depth(/stencil)
   so existing PPM/Surface/HUD/verification paths need no change; includes
   composite cost honestly.  Future generic split/join or tile-layout
   descriptor could avoid this serial composite (currently ~1-2% of frame).
10. **Only non-empty tiles as tasks** (selected): empty-bin tiles return a
    0-word Buffer and are skipped in composite; all 15/40 tiles are non-empty
    in the bench, but sparse scenes benefit.
11. **Tile sizes 16/32/48/64/128/256** (measured 32/48/64/128): 64 selected at
    320x180; 32 adds interaction overhead, 48 two waves, 128 underutilizes
    workers; 256 likely worse here.  Prior 960x540 sweep already showed 64/128
    best and ≤16 OOM in per-worker heap slices; not re-run here.
12. **Parallelize geometry prep / bin packing / composite** (deferred):
    prep is ~42% of 16w frame time and bounded speedup; splitting per-instance
    or per-atomic prep into independent chunks and merging sorted packed
    chunks, or parallelizing atlas copy/bin counts, is the obvious next step.
13. **Split prep across workers / build atlas once in an asset cache**
    (deferred): would need a shared immutable scene cache or Caller-owned
    batch; texturing/geometry prep would need per-chunk Blob concatenation
    (generic memory op) and stable ordering.
14. **Skip clear of final target and only composite tiles** (considered):
    final target still needs cleared pixels outside non-empty tiles; current
    `Device.clear` + tile clears is exact and cheap bulk fills.
15. **Fallback unsupported passes to flat rasterization** (considered,
    rejected for implemented state set): all revC slice features (mipmapped
    linear textures, lighting/prelit, MatFX env, alpha test/blend, clipping)
    are implemented in the tiled path and pixel-verified; stencil/dual/uv/
    anisotropy paths are implemented by faithful porting but not exercised by
    this asset set.
16. **Explicit Shared/refcount lifetime for atlas/tri Blobs** (deferred):
    Blobs stay pinned for runtime lifetime like prior proof; no VM atomic
    hooks.  Scene asset teardown/eviction will need Shared-style lifetime
    later.
17. **Host-side transcription of scene instancing into `render::World`
    copies** (rejected): benchmark/revc call the shared-geometry instanced
    draw API directly; no per-frame Geometry copies.

## Limits / caveats / failure modes

- `tiled_batch_finish` currently assumes the normal clear pattern
  (`CLEAR_IMAGE | CLEAR_Z | CLEAR_STENCIL`) and a device scissor that is the
  same at clear and draw time.  Non-image clear modes or mid-frame clears
  would need recording clear ops / copying existing target into tile starts;
  they are not supported by this first implementation (revC
  `default_render_options` and benchmark use the supported pattern).
- HUD/immediate 2D (`librw::immediate`) is not tiled; it stays sequential on
  the final target after world/car/player raster (profile: 2.1% of frame).
  Free-roam integration should draw world/player/car through `TiledBatch`
  (player skinning prep is implemented) and leave HUD flat, or tile 2D later.
- Benchmark covers world + Infernus (3-frame slice timeline at 320x180 and
  480x270); it does not include the player/HUD or full 216-tick free-roam
  scenario, though instance/triangle/fragment counts match the profile range.
- Stencil, dual-texture, UV-transform and anisotropy >1 code paths were ported
  from the baseline but not covered by the verified Littleha/Infernus frames;
  add targeted unit/parity fixtures before relying on them.
- Single-worker tiled is slower than flat (0.84x at 320x180) due to blob
  packing, atlas copy, binning, extra interactions and composite.  Benefits
  require workers; 16w gives 1.35x over flat 16w / 4.02x over flat 1w.
- Prep pass descriptors/tri words are loaded via `Blob.load_u32` per word;
  total interactions are ~11% above flat at 320x180 and ~17% above flat at
  480x270.  Tile raster also has worker imbalance (15 tiles/16 workers at
  320; one dense tile).
- Atlas is repacked every frame; Blob memory is pinned for runtime lifetime;
  RSS/heap is higher than single-worker flat at 16w (1.48 GiB RSS at 320,
  1.61 GiB at 480) though lower than flat 16w at 480.
- `target` in this worktree is a local build (not the shared symlink) because
  `hivm` Rust gained `blob_id`; rebuild/private binary as documented above.

## Next steps

1. Integrate `tiled_batch_*` into the actual revC free-roam frame function
   (world instances + player skinned atomics + car atomics recorded in one
   batch; HUD immediate drawn afterward on the composited targets), re-export
   `render_world_to_target_tiled` via `scene.vi`, and re-run
   `run_freeroam.py` / parity PPMs (target state hash `249653925`).
2. Parallelize geometry prep (per-instance/atomic chunks -> merged packed
   triangle stream) and cache the immutable texture atlas across frames to
   attack the ~42% prep share and the single-worker overhead.
3. Balance tile work (non-empty tile job order/dynamic chunking, e.g. split
   dense tiles or 64x64+small tile hybrid) and reduce per-tile interaction
   overhead (SoA triangle words, pass-level cached fields, fewer `Blob.load`
   per triangle), while keeping 1.35x+ over flat 16w and parity.
4. Add generic bulk memory operations (Blob read-to-Buffer / Buffer split/join
   views) for faster atlas packing, tile clear/copy and composite without host
   raster semantics.
5. Extend parity fixtures for stencil, dual texture, UV transforms, anisotropy,
   RGBA targets, scissor/clear edge modes; then measure full 320x180 and
   480x270 free-roam frame timings and update this note.
