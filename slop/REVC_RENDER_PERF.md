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

- Worktrees/spawns pending after committing the screenshot/pose/TXD fix pass.
