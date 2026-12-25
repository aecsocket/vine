# VINE_TILED — tiling as Vine program logic over generic linear memory

Status: **implemented, verified, benchmarked** on branch `exp/mesh-vine-tiled`
(based on `exp/mesh-bench-flat` @ 62dbd97c).

Cross-links: `slop/TILED.md` (old host TiledRuntime + design history),
`slop/RENDER_BENCH.md` (controlled flat vs tiled numbers), `slop/MEMORY.md`
(linear Buffer/Blob design), `slop/MESH.md` (loader/preprocessing).

## Decision

Tiling is a **Vine-side algorithm and data layout**, not a host renderer.
The host exposes only generic linear memory (`Buffer` mutable linear extents,
`Blob` immutable read-only slices) plus Display/Bench/IVM workers.  Host
`TiledRuntime`, tile keys, page table/pool, fused `tile_frag`/`tile_blend`,
host compositing and `--tiled-stats` were removed from this branch.

## Implementation

- `hivm/src/buffer.rs`:
  - fixed slot table + linear `BufferHandle` (`COPY=false`) with generation
    checks; per-slot `UnsafeCell<SlotData>`; no global `Arc<Mutex<BufferState>>`
    on the hot path.  Safety invariant: linear ownership => one active access
    chain per slot; disjoint buffers access disjoint slots concurrently.
    Read methods use immutable shared access (no counter mutation race).
  - `BufferRuntime` is borrowed (`&'ivm`) by ExtFn closures instead of
    `Arc<Mutex<...>>`.
  - immutable copyable `Blob` (`COPY=true`): `Blob::freeze(buffer)` moves a
    consumed linear Buffer's words into a `OnceLock` slot; `blob_load_u32`
    reads it lock-free concurrently. Blobs pinned to runtime lifetime.
- `vine-city/experiments/mesh-vine-tiled/vine_tiled_lib.vi`:
  - decode atlas Buffer -> `Blob`;
  - pack prepared screen triangles (29 words each) into `Blob`;
  - bin into per-tile index lists (`bin_offsets`, `bin_indices` `Blob`s);
  - `Array::from_fn` tile ids + `Array::map_unordered` creates disjoint
    per-tile tasks.  Each task owns a linear `Buffer` (color+depth+stats) and
    reads the immutable triangle/bin/atlas `Blob`s; depth test, cutout alpha,
    smooth blend and shading are Vine code using Buffer loads/stores;
  - composite tiles sequentially into final row-major color `Buffer` (actual
    surface output) and free tile Buffers; all inside the timed view.

## Benchmark (16 workers, release, fresh process per resolution)

Flat side = `mesh-bench-flat/flat_lib.vi` (`render_view_bands`). Tiled side =
`mesh-vine-tiled/main.vi` (includes triangle pack/binning, tile raster and
row-major composite). Both same corrected Infernus+wheels workload, 3 views.

| res | flat wall | tiled wall | speedup | flat render total | tiled render total | flat heap peak | tiled heap peak | flat rss | tiled rss |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 320×240 | 10.90 s | 2.50 s | 4.36× | 10,032 ms | 2,057 ms | 144.7 MiB | 277.6 MiB | 275.5 MiB | 422.6 MiB |
| 480×360 | 16.42 s | 3.19 s | 5.15× | 15,716 ms | 2,754 ms | 144.3 MiB | 538.7 MiB | 276.6 MiB | 686.7 MiB |
| 960×540 | 24.27 s | 5.44 s | 4.46× | 23,549 ms | 4,959 ms | 188.7 MiB | 1,332.9 MiB | 323.4 MiB | 1,492.1 MiB |

- Tiled interactions/extrinsics: `196.1M/48.6M`, `348.2M/87.9M`,
  `793.4M/204.3M`. Flat: `331.3M/72.8M`, `498.6M/110.4M`, `736.9M/164.9M`.
- Flat 16w user/wall ≈1.3 cores; tiled ≈3.3/4.4/5.8 cores (real parallelism
  from disjoint linear tile Buffers + lock-free Blob reads).
- Versus old host TiledRuntime 16w: wall `3.12/4.76/9.23 s` -> new
  `2.50/3.19/5.44 s`; maxrss `411/613/1238 MiB` -> `423/687/1492 MiB`.
- Verification: 320/480/960 all 3 views byte-identical tiled vs flat
  (`verification.json`); 320 also matches corrected mesh-tiled references.

## Alternatives considered

1. **Keep host TiledRuntime + fused tile ops** (rejected): tile semantics in
   host; single global `Arc<Mutex<TiledState>>` around every fragment capped
   16-worker scaling and violated the layering goal.  Removed.
2. **Vine tiles over one shared linear Buffer with tile offsets** (rejected):
   a single linear Buffer handle access chain serializes mutation across
   workers; no safe concurrent mutable access.  Per-tile linear Buffers (or a
   future generic disjoint split/join view API) give independent ownership.
3. **Host shared tile pool with locks/lock-free pooled tiles** (rejected):
   re-introduces host tile bookkeeping and synchronized allocator.  Generic
   per-buffer allocation keeps host ignorant of tiles.
4. **Per-buffer `Mutex<Vec<u32>>` instead of UnsafeCell + linear invariant**
   (considered; not selected): uncontended per-tile mutex would work but adds
   lock ops on every pixel word; linear ownership already gives exclusivity,
   so the hot path uses UnsafeCell with documented linearity invariant.  If
   debugging/robustness needs it, per-buffer mutex is a safe fallback.
5. **`Shared<T>` explicit refcount / VM-hook shared handles for atlas/tri
   blobs** (deferred): benchmark pins immutable `Blob` for runtime lifetime;
   no refcount/atomic VM semantics needed.  `shared-explicit` can later add
   lifetime/release around frozen Blobs if assets must be evicted.
6. **Arc/Mutex table for Blob lookup** (rejected): `OnceLock` per fixed slot
   publishes once and `get()` is lock-free concurrent read; no global mutex.
7. **Host fused `tile_frag`/`tile_blend`** (rejected): moved depth test and
   blend back into Vine.  Cost: more per-word ExtFn interactions in rasterizer
   (`~196M/348M/793M` total vs flat's lower count at low res), but 16-worker
   scaling and correctness are much better and semantics are in Vine.
8. **Jobs for all tiles including empty** (selected for simplicity):
   empty tile task allocates 0-word Buffer; future job list can include only
   non-empty bins to reduce task count/memory.
9. **Tile-major final surface / display tiled descriptor** (deferred): current
   implementation composites to row-major linear Buffer inside timed view so
   output is immediately presentable/verifiable.  Future generic tile-layout
   descriptor/DMA could avoid composite cost.
10. **16×16/64×64 tile sizes, SoA bins, depth prepass** (deferred): current
    32×32 runs are pixel-exact; size/perf tuning after architecture validated.
11. **Composite only in verification** (rejected): measured workload includes
    composite because final row-major surface is part of real tiled output.

## Rejected host leftovers

`hivm/src/tiled.rs`, `hivm/hivm/tiled/tiled.vi`, `--tiled-stats` and the
`TiledRuntime` registration are deleted on this branch.  Old `exp/mesh-tiled`
remains the historical host-tile experiment.
