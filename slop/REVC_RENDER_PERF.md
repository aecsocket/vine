# REVC_RENDER_PERF — speeding up free-roam rendering / frame time

Goal: make the reVC free-roam slice interactive/fast enough for real gameplay
evidence and set up parallel experiments toward HIVM.  Current software
rasterizer is prototype-level: V0 clip 26 frames @240x135 took ~199 s
(~7.7 s/frame avg including sim); free-roam 320x180 scenario 216 ticks + 4
frames took ~387-400 s total including ~2 min full-city parse/load.  Need to
separate fixed load/streaming time from actual raster/frame cost before
optimizing the right bottleneck.

## Constraints / non-negotiables

- References (`vine-city/references/`) read-only; never commit assets.
- Host memory: generic linear `Buffer` + immutable copyable `Blob`; no host
  rasterizer/GPU/locks/tile/depth/blend/sampler semantics; only generic
  Buffer memcpy/fill acceleration allowed.
- No shared mutable aliasing; refs allowed; linear ownership; explicit lifetimes
  (Blob/Shared via linear types; no VM atomic refcount hooks).
- Vine language assumes nothing about workers/parallelism; tiling/parallelism
  must be Vine program logic over generic linear buffers/immutable blobs (see
  `slop/VINE_TILED.md`, `slop/RENDER_BENCH.md` for prior proof: Vine-native
  tiled renderer 4.36x/5.15x/4.46x wall speedup over flat at 16 workers at
  320x240/480x360/960x540 with byte-identical output; currently on separate
  `exp/mesh-vine-tiled` branch, not integrated into `librw::render`).
- Keep all modules under `vine-city/revc/` pure library (no &IO/host paths/
  kernel coupling/threads/globals).
- Don't break existing tests/golden hashes; pixel changes must be intentional
  and documented (parity preferred, tolerance only if algorithm changes).

## Existing performance evidence / prior art

- `slop/RENDER_BENCH.md`: flat vs tiled Infernus 3-view bench; 16-worker flat
  only ~1.5-1.7x due global BufferRuntime mutex and single linear color/depth.
- `slop/VINE_TILED.md`: Vine-native tiled + Blob reads + per-tile linear
  Buffers + `Array::map_unordered`; 3 views 320x240 flat 16w 10.90s -> tiled
  2.50s, 480x360 16.42s -> 3.19s, 960x540 24.27s -> 5.44s; 64x64/128x128 tiles
  best at 960x540; documented OOM for tiny tiles.
- Current revc renderer uses `librw/render/render.vi` immediate/software path
  on single linear color/depth buffers; HUD via `librw/immediate`; scene
  world streaming parsed via Asset/IMG and `librw/scene`.
- `exp-revc-port` baseline fixes: `tests_assets.vi`; free-roam scenario
  state hash `249653925`; V0 slice golden hash `1848565296`.

## Experiment workstreams (parallel worktrees; each commits its own branch)

| # | Worktree / branch | Hypothesis / scope | Owned scope | Note |
|---|---|---|---|---|
| 1 | `exp-revc-perf-profile` / `exp/revc-perf-profile` | Build repeatable phase+frame benchmark (parse/load/stream/tick/render; per-frame time) and profile hotspots (rasterizer, clipping, texturing, HUD, transforms, interpreter). No production behavior change. | `vine-city/experiments/revc-perf/**` (+ text logs/json; minimal read-only hooks) | `slop/REVC_RENDER_PERF_PROFILE.md` |
| 2 | `exp-revc-perf-raster` / `exp/revc-perf-raster` | Single-thread software raster fast paths in `librw/render`: edge/span incremental rasterization, avoid per-pixel recomputation/divisions, fast opaque untextured/textured paths, culling/mip/fast-texture sampling, reduce allocations in triangle setup; preserve pixels or document deltas. | `librw/render/**`, `librw/immediate/**`, perf experiment dir | `slop/REVC_RENDER_PERF_RASTER.md` |
| 3 | `exp-revc-perf-tiled` / `exp/revc-perf-tiled` | Bring Vine-native tiled/parallel rasterization (Blob scene/triangles + per-tile linear buffers + `Array::map_unordered` workers) to revc frames; benchmark 1 vs 16 workers, tile sizes, parity; runnable `--workers` path. | `librw/render/**`, `librw/scene/draw.vi`, `hivm/**` (if worker/API port needed), perf dir | `slop/REVC_RENDER_PERF_TILED.md` |
| 4 | `exp-revc-perf-assets` / `exp/revc-perf-assets` | Cut full-city load/stream/frame setup: faster IDE/IPL/dat parse, texture decode/mip/cache, avoid redundant TXD/model decode, culling/streaming budgets, scene assembly; measure end-to-end load + frame. | `librw/gta/**`, `librw/scene/**`, `revc/core/streaming.vi`, perf dir | `slop/REVC_RENDER_PERF_ASSETS.md` |
| 5 | `exp-revc-perf-runtime` / `exp/revc-perf-runtime` | Measure interpreter/VM vs algorithm: hivm compiler/runtime hot loops, benchmark/worker scheduling, native builtins or AOT/HIVM feasibility; quantify ceiling and propose next steps. | `hivm/**`, perf benchmarks/scripts | `slop/REVC_RENDER_PERF_RUNTIME.md` |
| 6 | (deferred / optional follow-up) | Resolution scaling / LOD/draw-distance quality modes, incremental/cached frames, HUD layer caching, present/vsync path; decide after 1-5 data. | — | — |

## Shared experiment protocol (all workstreams)

1. Work only in your own worktree/branch; do not edit main `exp-revc-port`
   dirty tree or run `git push` without instruction; commit experiment +
   note in your branch (or leave diff if commit impossible, report clearly).
2. Baseline first: measure current `freeroam.vi` scenario phases and isolated
   frame render; include exact command, host CPU, resolution, frame count,
   visible instances/triangles, wall/CPU time, RSS, and output hash/parity vs
   baseline where applicable.
3. Separate fixed costs (full-city parse/asset decode/streaming) from
   per-frame/tick costs; report both.
4. Keep an honest note in `slop/REVC_RENDER_PERF_<AREA>.md` with all options
   considered, rejected/deferred ones, failure modes, measurements, limits.
5. Return summary: branch/worktree, files changed, benchmark tables before/
   after, parity/test results, limitations, recommended integration order.

## Status

Worktrees created from `exp/revc-port` commit `ec2ce4cb` (screenshot/pose/TXD
fix pass) and 5 experiment subagents launched in parallel (2026-12-26):

| Workstream | Worktree | Branch | Session |
|---|---|---|---|
| PROFILE | `/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-profile` | `exp/revc-perf-profile` | `ses_d4d5505bbffeOuf5Bv34u4q9wZ` |
| RASTER | `/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-raster` | `exp/revc-perf-raster` | `ses_d4d5505b7ffexEpuMpC1QFa1zq` |
| TILED | `/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-tiled` | `exp/revc-perf-tiled` | `ses_d4d5505b7ffdJJQPRoryMFmWPH` |
| ASSETS | `/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-assets` | `exp/revc-perf-assets` | `ses_d4d5505b6ffe6ogjgEdzJ3x5Bj` |
| RUNTIME | `/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-runtime` | `exp/revc-perf-runtime` | `ses_d4d5505b4ffegiMbua3U2NCGu5` |

All five have `vine-city/references/*` symlinks set up; PROFILE/RASTER/TILED/
ASSETS share the prebuilt `target` symlink for Vine-only runs, RUNTIME builds a
private `target` because it may modify `hivm/` Rust. Each commits its own
branch and writes `slop/REVC_RENDER_PERF_<AREA>.md`; no agent pushes. Optional
#6 (quality/LOD/HUD caching/frame pipeline) deferred until these report.


## Experiment results (all 5 branches completed)

All branches are local (not pushed) commits on top of `ec2ce4cb`; none are
merged into `exp/revc-port` yet. Exact notes live in each branch's
`slop/REVC_RENDER_PERF_<AREA>.md` and worktree experiment dirs.

| Area | Branch / commit | Main result | Parity / tests | Key limits |
|---|---|---|---|---|
| PROFILE | `exp/revc-perf-profile` `174659d5` | Free-roam 320x180 wall ~446s: fixed startup 199s (load_city 138s incl sector_grid_build 82s, placement_db 36.5s, COL 17.7s; HUD decode 11.1s; initial stream 37.2s), ticks 157.7s, 4 frames 86.5s = 21.63s/frame (world_opaque 14.65s, car 4.49s, blend 1.05s, player 0.92s, HUD 0.45s) | Byte-identical PPM SHA256s, state hash 249653925 | phase interaction counts estimated; tick sub-phases not split |
| RUNTIME | `exp/revc-perf-runtime` `1d3f7daa` | Single-thread non-atomic wire/pair fast path, raw Blob 1-ext reads, raw Buffer load/store API, worker fixes. Full `run_freeroam.py` 60/60 in ~5:48 vs ~10.5min (1.8x); freeroam 402.4->224.0s; tests_assets 12.1->6.9s; tests_hud 42.2->26.4s; flat 320x240 1w 17.1->11.0s norm | 60/60 PASS, state hash 249653925, exact heap balance 1w | JIT/AOT/native arithmetic fast path still big lever; parallel scaling workload dependent; raw Buffer API needs adoption |
| RASTER | `exp/revc-perf-raster` `777bbe21` | Single-thread fast paths in `librw/render/render.vi` + immediate HUD: bench_scene 13.93->4.80s/frame (2.90x), bench_actors 8.21->3.66s (2.25x), bench_hud 352->94.7ms (3.72x), bench_quick 617->280ms (2.21x); V0 slice wall 188.2->124.5s (1.51x) | Byte-identical all benchmark/parity PPMs; librw-render 64/64, render2 40/40, scene 84/84, V0 45/45, slice hashes unchanged | Big fast path covers default LINEARMIPLINEAR; MatFX/dual/UV/fog/stencil/anisotropic fall back to improved general path; MatFX car fast path next |
| TILED | `exp/revc-perf-tiled` `360ffe8a` | Vine-native TiledBatch + immutable Blob triangle/atlas packing + per-tile linear Buffers + Array::map_unordered: real Littleha+Infernus 320x180 3 frames render flat1 62.25s -> tiled16 15.49s (4.02x), wall 106.6->33.5s (3.26x); 480x270 flat16 44.62s -> tiled64 28.54s (1.56x) | Byte-identical PPMs flat1 vs tiled16 at 320x180 and 480x270; full V0 45/45; freeroam 60/60 on branch | Prep ~42% of 16w render and mostly serial; not wired into freeroam/HUD; atlas not cached across frames; hivm Blob.id addition + private local build |
| ASSETS | `exp/revc-perf-assets` `0a10ff97` | O(1) sector bucket index, byte-cursor fast IDE/IPL/text parse (verified 69,193 unique F32 tokens bit-exact), bulk IMG dir parse, lazy palette texture_fast, damaged atomic filter, local-cell streaming candidate sort: load_city full 146.1->31.6s (new provider)/37.4s (old), sector_grid_build 82.4->0.73s, parse_ipl 33.6->14.3s, full freeroam 402.38->254.78s (-36.7%); full run_freeroam 386.51s all PASS | Strict verify 60/60, all 4 freeroam PPM SHA256 byte-identical, state hash 249653925, stats JSON 0 diffs | Needs new 4-byte pop_front adapter in experiments/revc-perf-assets/asset_source.vi (or backport); HUD TXD decode ~11.1s & ifp ~5.3s remain; remaining IPL tokenization 12-16s |

## Recommended integration order (next pass)

1. **RUNTIME** first: broad 1.8x across startup/ticks/frames, clean tests;
   includes hivm/ivm/buffer changes. (Commit also has extra raw Buffer/Blob
   APIs used by later fast paths.)
2. **ASSETS**: huge fixed-load win (load_city 146->32s, sector_grid 82->0.7s,
   e2e 402->255s standalone); bring the optimized `asset_source.vi` packer
   into `experiments/librw-world/asset_source.vi` or point run_freeroam at it.
3. **RASTER**: independent single-thread wins on render.vi/immediate with
   byte-identical outputs; easiest gameplay speedup (scene 2.9x, HUD 3.7x).
4. **TILED**: highest render ceiling (~4x at 16w) but conflicts with RASTER in
   render.vi and adds hivm Blob.id + prep costs; integrate after raster as an
   optional/parallel path, wire into freeroam world+car+player+HUD, cache atlas.
   Consider combining raster fast paths with tiled tile tasks; measure RSS.
5. Follow-ups: lazy/selective HUD TXD decode (7/50 textures used), faster IFP
   parse, MatFX env car fast path, parallel prep/atlas caching, JIT/native
   arithmetic ceiling work; then rerun full `run_freeroam.py`, V0 `run.py`,
   and regenerate free-roam evidence (and a multi-district streaming demo).

Estimated combined effect (not yet measured): runtime 1.8x * raster ~2.9x on
frames plus assets startup/tick reductions could bring the 446s scenario to
roughly ~120-160s (and further with tiled 16w + parallel prep), but only
measure after merging.

## Memory measurement workstream (FPGA 256 MB DDR3 target)

User wants eventual FPGA deployment with only **256 MB DDR3**; spawned a
dedicated memory-profiling subagent/worktree to produce per-phase and
per-subsystem peak/live/churn/RSS tables (IVM interaction heap vs host
Buffer/assets), tick sub-phase and frame sub-phase breakdown, retained
full-city/streaming/scene/HUD/collision memory, and a 256 MB budget analysis
with reduction levers.

- Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-memory`
- Branch: `exp/revc-perf-memory` (based on `exp/revc-perf-profile` @ `174659d5`)
- Session: `ses_d4ce5aa9cffeBKt6ktgcdZxcF4`
- Note to be written: `slop/REVC_RENDER_PERF_MEMORY.md`

### Memory measurement result (`exp/revc-perf-memory` @ `cee4847e`)

Full note: `slop/REVC_RENDER_PERF_MEMORY.md`. 320x180 run: IVM heap peak
**1.915 GB (1.784 GiB)**; host Buffer peak active **7.4 MB** (8.2 MB incl.
frozen blobs, 4.76 MB retained); RSS **2.782 GB** = ~824 MB host program
baseline + 1.915 GB IVM heap. Peak growth happens entirely in startup/stream:
HUD/font TXD decode **+850.8 MB (44.4%)**, IPL parse **+521.6 MB (27.2%;
paths.ipl +281.2 MB)**, Player TXD decode **+194.3 MB (10.1%)**, initial
streaming **+179.9 MB (9.4%)**, COL parse +99.0 MB, IDE +59.1 MB. Ticks and
frames add **0 B** to peak; steady-state live IVM heap is **~130 MB**
(ticks 129-135 MB, frames 131-137 MB, frame sub-markers up to 184.2 MB).
Churn: ticks 72.1 GB (vehicle_physics 61.7 GB / 85.6%), frames 34.2 GB
(world_opaque 22.4 GB); framebuffers 691,200 B/frame. 256 MB target: current
peak does not fit (7.5x), but live ~130 MB + buffers + ~5 MB blobs is
plausible once decode-parse transient peaks are fixed; <64 MB needs compact
static/HIVM memory layout/streaming as well.
