# Vine-native tiled Infernus renderer over generic linear memory

Proper tiling implementation on branch `exp/mesh-vine-tiled` (based on
`exp/mesh-bench-flat` @ 62dbd97c + generic linear-memory refactor).  The host
no longer knows about tiles, page tables, fragment tests or alpha blending:
it exposes only mutable linear `Buffer`s and immutable read-only `Blob`s.
All tiling policy and rendering semantics live in Vine.

## Files

- `vine_tiled_lib.vi` — Vine implementation:
  - vehicle setup reuses `mesh-tiled/mesh_lib.vi` DFF/TXD parser + corrected
    Infernus/wheels preprocessing; decodes all 16 textures into a linear
    `Buffer` then `Blob::freeze`s it into an immutable read-only blob;
  - prepares screen-space triangles (same math as corrected flat renderer),
    packs each triangle into **29 words** in a frozen `Blob`;
  - bins triangles into 32×32 tile lists (`bin_offsets` + `bin_indices`
    frozen `Blob`s);
  - creates `Array[N32]` tile ids and fans out tile rasterization with
    `Array::map_unordered`: each task gets its own mutable linear tile
    `Buffer` (2056 words: 1024 color, 1024 depth, 8 stats) and reads scene/
    triangle/bin/atlas data from copyable immutable `Blob`s;
  - performs depth test, cutout alpha, smooth-alpha blending and shading in
    Vine against its owned tile `Buffer` (no host `tile_frag`/`tile_blend`);
  - composites tile results in order into the final row-major linear color
    `Buffer` (the actual surface output), frees each tile Buffer, and returns
    Vine-computed view/raster stats.
- `main.vi` — timed benchmark entrypoint (`run_bench`).
- `verify.vi` — untimed verification entrypoint (`run_verify`) exporting
  `results/verify_{rear34,top,front34}.ppm`.
- `run_bench.py` — runs flat (`../mesh-bench-flat`) and Vine-tiled (`main.vi`)
  at 320x240, 480x360, 960x540 with `--workers 16`; writes `summary.json` and
  `results/{flat,tiled}_w16/*`.
- `verify.py` — runs both verification entrypoints at all 3 resolutions and
  compares PPMs byte-for-byte; writes `verification.json`.
- `summary.json`, `verification.json`, `results/` — measured artifacts.

## Host changes (generic memory only)

`hivm/src/buffer.rs`, `hivm/hivm/buffer/buffer.vi`:

- Removed `Arc<Mutex<BufferState>>` from the buffer hot path.  `BufferRuntime`
  is owned by the runner and borrowed by ExtFns; `Buffer` handles are linear
  (`COPY=false`) and point into a fixed slot table.  Each slot owns its
  `Vec<u32>`; linear ownership means at most one live handle refers to a slot,
  so disjoint Buffers (per-tile scratch) run concurrently with **no global
  lock**.  Read operations use immutable shared access.
- Added immutable copyable `Blob`: `Blob::freeze(buffer)` consumes a linear
  Buffer and publishes its words once into a `OnceLock` slot; `Blob::load_u32`
  is a lock-free read safe to fan out to many workers.  Blobs are pinned for
  the runtime lifetime (no refcount/atomic VM hooks; scene assets are created
  before rendering and are immutable during it).
- Unit tests cover linear lifetime/generation checks and freeze/read-only Blob.

`hivm/src/tiled.rs`, `hivm/hivm/tiled/tiled.vi`, `--tiled-stats`,
`TiledRuntime` were **deleted** from this branch.  No host tile key, pool, page
table, compositing, depth test or alpha blend remains.

## Controlled benchmark (16 IVM workers, release build)

Same corrected vehicle workload, same cameras/views (`rear34`, `top`,
`front34`), same asset parse/decode outside view timings, no previews or
present.  Each resolution is a fresh `hivm` process with `/usr/bin/time`
maxrss; flat renders bands into a flat color/depth Buffer; tiled prepares
triangles/bin Blobs and renders each tile in Vine, then composites to the
final flat Buffer (compositing is included in tiled view timing).

| resolution | flat wall | tiled wall | tiled speedup | flat render total | tiled render total | flat heap peak | tiled heap peak | flat maxrss | tiled maxrss |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 320×240 | 10.90 s | **2.50 s** | **4.36×** | 10,032 ms | 2,057 ms | 144.7 MiB | 277.6 MiB | 275.5 MiB | 422.6 MiB |
| 480×360 | 16.42 s | **3.19 s** | **5.15×** | 15,716 ms | 2,754 ms | 144.3 MiB | 538.7 MiB | 276.6 MiB | 686.7 MiB |
| 960×540 | 24.27 s | **5.44 s** | **4.46×** | 23,549 ms | 4,959 ms | 188.7 MiB | 1,332.9 MiB | 323.4 MiB | 1,492.1 MiB |

Per-view tiled render ms (`rear/top/front`): 320 `829/597/631`; 480
`1051/781/922`; 960 `1639/1477/1843`.  Flat 16-worker user/wall ≈1.3 cores;
tiled 16-worker user/wall ≈3.3/4.4/5.8 cores.  Tiled interactions/extrinsics:
320 `196.1M/48.6M`; 480 `348.2M/87.9M`; 960 `793.4M/204.3M`.

Comparison with the old host `TiledRuntime` 16-worker run (previous branch):
old wall `3.12 / 4.76 / 9.23 s`, maxrss `411 / 613 / 1238 MiB`; new Vine
tiled is `2.50 / 3.19 / 5.44 s` and maxrss `423 / 687 / 1492 MiB`.  Moving
tiling to Vine and off the host global mutex makes it faster, at some extra
interaction-heap/RSS cost from per-tile tasks/buffers.

## Verification

`verify.py --workers 16`: **all 3 resolutions pixel-identical** between flat
and Vine-tiled for all three views (`verification.json`, 9/9 identical).
320×240 also matches the corrected `mesh-tiled` reference checksums/images.
Pixel-identical holds even though tiling performs depth/blend in Vine using
direct linear Buffer accesses.

## Reproduce

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-mesh-vine-tiled
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/mesh-vine-tiled/run_bench.py --workers 16
python3 vine-city/experiments/mesh-vine-tiled/verify.py --workers 16
```

## Caveats / future work

- Per-tile tasks are fanned out with `Array::map_unordered` over all tiles
  (empty tiles allocate a 0-word Buffer).  Future: job list of non-empty tiles
  only; reduce binning O(tiles×tris) scan; dedupe per-tile stats words.
- Each tile is its own linear Buffer; a true single-surface `Buffer::split`/
  `join` into disjoint views is a future generic memory API that could avoid
  separate host slot allocations while preserving linear concurrency.
- `Blob` freezes are pinned for runtime lifetime (no free/refcount); explicit
  shared lifetime/refcount can be layered later without VM atomic refcounts.
- Tiled memory high-water is higher than flat (per-worker task graphs, tile
  buffers, packed triangle/bin blobs).  Tile counts/alloc work could be
  reduced; current numbers are honest measured totals.
- Depth/blend/texture sampling now go through generic Buffer/Blob ExtFns in
  Vine; future generic bulk/span/mapped-linear memory ops can cut per-word
  interaction overhead without moving rendering semantics into the host.

## Tile-size sweep (960×540, 16 workers)

Tile size is now parameterized in `vine_tiled_lib.vi`; `main_ts{1,2,4,8,16,32,64,128,256}.vi`
drive `run_bench_ts`.  `bench_tiles.py --workers 16` runs a fresh process per
size and records raw/log/summary under `results/tiles_w16/960x540/`.

| tile | grid | wall | render total | heap peak | maxrss | avg active workers | result |
|---:|---|---:|---:|---:|---:|---:|---|
| 256×256 | 4×3 = 12 | 5.53 s | 4,978.5 ms | 395.6 MiB | 578.5 MiB | 2.49 | OK (2.5× less parallelism, padding) |
| 128×128 | 8×5 = 40 | 4.34 s | 3,797.3 ms | 404.5 MiB | 569.2 MiB | 3.50 | **best wall/heap tradeoff** |
| 64×64 | 15×9 = 135 | **4.33 s** | 3,909.5 ms | 474.7 MiB | 633.6 MiB | 4.32 | **fastest** |
| 32×32 | 30×17 = 510 | 6.18 s | 5,714.4 ms | 1,328.1 MiB | 1,483.4 MiB | 5.58 | baseline; more task/bin overhead |
| 16×16 | 60×34 = 2,040 | — | — | — | — | — | OOM panic (per-worker heap) / timeout |
| 8×8 | 120×68 = 8,160 | — | — | — | — | — | OOM / timeout |
| 4×4 | 240×135 = 32,400 | — | — | — | — | — | OOM / timeout |
| 2×2 | 480×270 = 129,600 | — | — | — | — | — | OOM / timeout |
| 1×1 | 960×540 = 518,400 | — | — | — | — | — | OOM / timeout |

- 64×64 and 128×128 beat 32×32 by ~30% at 960×540 and use 3× less heap/RSS.
- 128×128 has slightly fewer active workers but lower memory; 256×256 loses to
  reduced parallelism + tile padding.
- Sizes ≤16×16 panic OOM inside IVM worker heaps (8 GiB / 16 = 512 MiB per
  worker; a panicked worker leaves the process hung until timeout).  With the
  current per-tile Buffer + `Array::map_unordered` architecture, **1×1 tiles
  mean 518,400 tile tasks and Buffers**: per-task/bin/tree overhead dominates
  and the design is infeasible.  Pixel-level parallelism would need a
  different design (e.g. direct pixel/row-band tasks with shared read-only
  scene data and disjoint output regions), not 1×1 per-tile Buffers.
- 64×64 verification at 320×240 is pixel-identical to the corrected flat
  reference for all 3 views.
