# RENDER_BENCH — controlled flat vs tiled Infernus benchmark

Status: **implemented and run** on branch `exp/mesh-bench-flat` (based on
`exp/mesh-tiled` @ `f1c0aa5a`). Flat/no-tiling side is in
`vine-city/experiments/mesh-bench-flat/`; the tiled implementation is built
separately and compared on the same workload spec.

Artifacts: `vine-city/experiments/mesh-bench-flat/README.md`,
`summary.json`, `results/<W>x<H>_bench_raw.json`, `results/<W>x<H>.log`,
`results/verification.json`.
Related notes: `slop/TILED.md` (tiled renderer + alternatives),
`slop/MESH.md` (DFF/TXD/DXT loader + flat band renderer), `slop/MEMORY.md`
(Buffer linearity/regions), `slop/DISPLAY.md` (Surface/Display split).

## Workload spec (shared with tiled side)

- Assets (read-only symlink `vine-city/references/gtavc`, never committed):
  `extracted/infernus.dff`, `extracted/infernus.txd`,
  `models/generic/wheels.DFF`, `models/generic/wheels.TXD`.
- Preprocessing (same as `mesh_tiled` setup):
  - merge 5 Infernus + 11 wheel = **16 textures**; wheel textures decode from
    `wheels.TXD` while sharing the merged texture-index namespace;
  - hide atomics whose frame name ends `_dam`, `_vlo`, or `_lo` (6 hidden of
    12 requested; **10 visible atomics**: 6 chassis + 4 wheel atomics);
  - select `wheel_rim_l0` from `wheels.DFF`, scale positions/bounds by `0.74`,
    append as geometry 12 and attach at `wheel_rf/rb/lf/lb_dummy`;
  - compute bounds (center/radius; 27 frames, 13 geometries, 2542 vertices,
    2025 triangles, radius `3.13730359`);
  - decode all 16 textures into one linear atlas `Buffer` (102,400 texels) +
    `tex_offsets`/`tex_alpha_kinds`.
- **Excluded during timed benchmark**: preview PPM exports, mesh/stats JSON,
  extra scenes, Surface/Display present, PPM/TGA screenshot export, texture
  previews. No `--screenshot` flag.
- Width/height from `Display::take` `params()` (`--headless --width W --height
  H`), Display released without present.
- Cameras/clear (same as `run_mesh_tiled`):
  `clear = 0x1b222c`, `center = bounds.center`,
  `dist = bounds.radius * 2.15`,
  `eye_side = center + dir_scaled(-0.95, -1.15, 0.48, dist)`,
  `eye_top = center + dir_scaled(0.0001, 0.0, 1.0, dist)`,
  `eye_front = center + dir_scaled(0.75, 1.25, 0.55, dist)`,
  `up_z=(0,0,1)`, `up_y=(0,1,0)`.
- Render exactly 3 views in order: `rear34` (side/up_z), `top` (top/up_y),
  `front34` (front/up_z), via `mesh-tiled/mesh_lib.vi::render_view_bands`
  into one flat color `Buffer` + one flat depth `Buffer` (allocated
  `width*height` u32 words each and reused across views). Free all Buffers and
  release Display at end.
- Runner: `run_bench.py` builds release `hivm` (`cargo build -q --release --bin
  hivm`), runs each resolution as a separate process with `--headless --width
  W --height H --bench-raw .../results/<W>x<H>_bench_raw.json` and no
  `--screenshot`, then runs a separate 320x240 verification process.
- Resolutions: **320x240, 480x360, 960x540**; `1920x1080` not run (optional
  only if <120 s; scaling from 960x540 41.7 s predicts >120 s).

## Results

Host `hivm --bench-raw` metrics, release build, one process per resolution:

| resolution | process wall ms | normalize wall ms | compile ms | rear34 ms | top ms | front34 ms | 3-view sum ms | interactions_total | extrinsic_interactions | heap_peak_bytes | heap allocated = freed words |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 320x240 | 16,605.1 | 16,145.6 | 454.4 | 4,020.6 | 5,335.8 | 5,388.6 | 14,745.0 | 331,327,849 | 72,822,643 | 96,896,912 | 867,505,734 |
| 480x360 | 26,452.6 | 26,106.3 | 341.6 | 6,563.6 | 9,359.2 | 8,753.1 | 24,676.0 | 498,639,428 | 110,393,386 | 119,312,880 | 1,309,043,048 |
| 960x540 | 41,739.9 | 41,390.6 | 344.6 | 9,932.9 | 15,169.7 | 14,922.2 | 40,024.7 | 736,856,743 | 164,942,937 | 196,817,792 | 1,941,160,806 |

`setup_or_compile_ms` in raw JSON is Vine compile/backend time. `process_wall`
includes compile; `normalize_wall` excludes compile. IVM heap values are
`stats.mem_heap * 8` (interaction heap high-water, not host Buffer backing).

Per-view raster stats (flat `render_view_bands`; 32-row bands re-run triangle
setup, so counts exceed prepared triangles):
- 320x240: rear34 tris=1090 rows=4923 opaque=1038 blend=52; top
  1357/7696/1263/94; front34 1383/6811/1304/79.
- 480x360: rear34 1178/7843/1123/55; top 1489/12807/1379/110; front34
  1564/10939/1466/98.
- 960x540: rear34 1343/12162/1277/66; top 1749/20634/1611/138; front34
  1748/17473/1641/107.

All allocated words were freed (`heap_allocated_words == heap_freed_words` in
every run).

## Verification

Separate 320x240 `verify.vi` process (not timed) renders the same three views
and exports temporary PPMs; `run_bench.py` compares them pixel-for-pixel to
`vine-city/experiments/mesh-tiled/screenshots/*.ppm` and removes the temp PPMs.
Result: all three views **0 differing pixels / 0 differing channels**
(identical pixel SHA-256):
- `rear34` `0901e5df9f6009b42d8c5422785d58de439fa0f5b71d3755305af63b36697099`
- `top` `231a07de4d01d43dd23b895f05014546f10438afed65096074d5183715f517ac`
- `front34` `236069a668d5e6d4e9c9ec159d1154d8b1f1dc0c82a5969f2b97e0fda178c7df`

This is strong sanity that flat setup/decode/preprocessing/camera/raster match
the verified reference. `results/verification.json` holds commands, hashes,
sizes and diff counts; `results/verify.log` has view stats.

## Reproduction (exact commands)

From the worktree root
`/var/home/boris/Projects/worktrees/vine-city/exp-mesh-bench-flat`:

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
./target/release/hivm \
  vine-city/experiments/mesh-bench-flat/main.vi \
  --lib vine-city/experiments/mesh-tiled/mesh_lib.vi \
  --lib vine-city/experiments/mesh-bench-flat/flat_lib.vi \
  --lib hivm/hivm \
  --headless --width 320 --height 240 \
  --bench-raw vine-city/experiments/mesh-bench-flat/results/320x240_bench_raw.json
# repeat with --width 480 --height 360 and --width 960 --height 540
# (measured process wall 26,452.6 ms and 41,739.9 ms respectively)
./target/release/hivm \
  vine-city/experiments/mesh-bench-flat/verify.vi \
  --lib vine-city/experiments/mesh-tiled/mesh_lib.vi \
  --lib vine-city/experiments/mesh-bench-flat/flat_lib.vi \
  --lib hivm/hivm \
  --headless --width 320 --height 240
```

Or simply `python3 vine-city/experiments/mesh-bench-flat/run_bench.py`
(builds release, runs the three separate processes, verification, writes
`summary.json`). Full command strings are stored verbatim in `summary.json`.

## Timing/ordering design and alternatives considered

The flat renderer uses `hivm:bench:begin_dep`/`hivm:bench:end` so host
`frame_durations_ms` gives per-view `render_view_bands` spans; primary metrics
remain process wall / normalize wall / interactions / extrinsic / heap.

- **Un-gated bench marks (rejected)**: `begin_dep` fed only into the clear
  color left most raster work unconstrained because Vine/IVM side-effecting
  ops are unordered. Observed at 320x240: frame 0 = 12.64 s, frames 1/2 =
  0.13/0.10 s, heap peak 191,326,864 B, wall 14.70 s — all three views'
  work was absorbed into frame 0/out of order. Not a valid in-order workload
  and misleading per-view ms.
- **`gate >> 31` derived zero (rejected)**: shifting the gate to get an
  always-zero salt worked for gate 0 but failed for view 1/2 because
  `depth.load_u32(0)` is background `0xFFFFFFFF`; the high bit set made
  `zero=1`, changing width/height to `width^1`/`height^1` (off-by-one) and
  changing stats/timings. Replaced with `dep_zero`.
- **`dep_zero(gate) = if gate == 0xFFFFFFFF { 0 } else { gate / (gate + 1) }`
  (selected)**: returns 0 for all `N32` values while preserving a real data
  dependency on the gate; feeds render width/height and clear color so all
  view loops/writes wait for `bench_begin_dep`, forcing strict
  `rear34 -> top -> front34` order.
- **`bench_end` dependency (selected, minimal extra buffer work)**: after
  `render_view_bands`, read `color.load_u32(0)` and `depth.load_u32(0)` and
  XOR with `RenderStats` fields into `bench_end`. This waits for both linear
  Buffer write chains without a full-frame checksum/export; cost is 2 scalar
  loads per view plus a few ops = 96 interactions at 320x240 vs ungated probe
  (331,327,849 vs 331,327,753, <0.00003%).
- **Omit per-view timing entirely (deferred alternative)**: would avoid the 2
  loads/view but still needs ordering dependencies to ensure in-order views
  (or accepts unordered overlap, which is not the spec). Kept timing because
  it is optional in the spec and now clean.
- **Separate color/depth Buffer per view (rejected)**: could gate each view
  through the allocation size, but changes memory reuse/lifetime workload vs
  tiled reusing one surface and raises allocations; reused one color/depth
  pair instead.
- **Checksum/export inside timed bench for sanity (rejected)**: adds
  substantial buffer reads/side effects; moved to separate `verify.vi`
  process (`run_verify` branch, not executed by `main.vi`).
- **Reuse `run_mesh_base` directly (rejected)**: includes 16 texture preview
  exports, verbose mesh stats JSON, PPM exports and Surface present, all
  excluded from the timed spec.
- **1920x1080 timing run (not attempted)**: optional only if comfortably
  <120 s; 960x540 took 41.7 s and scaling (~4x work) exceeds that threshold.
  Not measured, no result claimed.
- **Host-side timing vs Vine-side**: kept the existing `hivm:bench:*` host
  `Instant` recorder (same as tiled/base) rather than adding new host
  instrumentation or parsing stdout timestamps.

## Caveats / open questions

- Single-run timings vary slightly; all numbers here come from one
  `run_bench.py` invocation (separate process each).
- `heap_peak_bytes` is IVM interaction heap high-water; host Buffer table
  backing for color/depth/atlas (and source file buffers) is separate.
- The flat band renderer (`render_view_bands`, 32-row bands) is the reused
  reference renderer, not a new tiled variant; per-band triangle re-setup is
  inherent and inflates rasterized-triangle counts vs tiled's prepare-once.
- Timed stdout includes only a setup summary and three view stat lines; this
  tiny IO cost is included in wall/interactions for both sides if matched.
- Compare against the separate tiled benchmark using the same resolutions,
  no-preview/no-present timed workload, and the same `--bench-raw` metrics;
  flat numbers above are 320x240/480x360/960x540 single-process values.

## 16-worker parallel flat run (`--workers 16`)

Status: **implemented and measured**. Added `--workers N` to `hivm` (default 1)
so `--workers 16` calls IVM `normalize_parallel(16)` instead of the old
hard-coded 1 worker; flat `run_bench.py` accepts `--workers`.

| res | 1w wall ms | 16w wall ms | wall speedup | 1w render total | 16w render total | render speedup | 1w heap peak | 16w heap peak | 16w maxrss |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 320x240 | 16,605.1 | 11,142.6 | 1.49x | 14,745.0 | 10,297.7 | 1.43x | 96.9 MB | 134.3 MB | 260 MiB |
| 480x360 | 26,452.6 | 16,823.3 | 1.57x | 24,676.0 | 16,142.8 | 1.53x | 119.3 MB | 139.3 MB | 266 MiB |
| 960x540 | 41,739.9 | 25,082.4 | 1.66x | 40,024.7 | 24,380.0 | 1.64x | 196.8 MB | 154.3 MB | 282 MiB |

- Flat parallel scaling is only ~1.5–1.7x: one linear color/depth `Buffer`
  pair and the global `BufferRuntime` mutex serialize most per-pixel work.
  Interactions/extrinsics are identical; 16-worker 320x240 verification PPMs
  are byte-identical to references.
- Tiled 16-worker at the same resolutions is 3.57x / 3.54x / 2.72x faster than
  flat 16-worker, at the cost of higher parallel heap high-water and RSS.
  Artifacts: `experiments/mesh-bench-flat/summary_workers16.json`,
  `results/workers16/*`.

## 16-worker flat vs Vine-native tiled benchmark (new branch `exp/mesh-vine-tiled`)

See `slop/VINE_TILED.md` and `experiments/mesh-vine-tiled/README.md`.
Host `TiledRuntime` removed; generic lock-free linear `Buffer` + `Blob`
implemented; tiling moved into Vine (`Array::map_unordered` tile tasks,
per-tile linear Buffers, immutable tri/bin/atlas Blobs, Vine depth/blend,
row-major composite).

| res | flat 16w wall | tiled 16w wall | speedup | flat heap | tiled heap | flat maxrss | tiled maxrss |
|---|---:|---:|---:|---:|---:|---:|---:|
| 320×240 | 10.90 s | 2.50 s | 4.36× | 144.7 MiB | 277.6 MiB | 275.5 MiB | 422.6 MiB |
| 480×360 | 16.42 s | 3.19 s | 5.15× | 144.3 MiB | 538.7 MiB | 276.6 MiB | 686.7 MiB |
| 960×540 | 24.27 s | 5.44 s | 4.46× | 188.7 MiB | 1,332.9 MiB | 323.4 MiB | 1,492.1 MiB |

Verification: all 3 views x 3 resolutions byte-identical tiled vs flat at 16
workers (`verification.json`). Old host-tiled 16w was `3.12/4.76/9.23 s`.

### Tile-size sweep at 960×540 (16 workers, Vine-native tiled)

`bench_tiles.py`: 64×64 **4.33 s** (heap 475 MiB / RSS 634 MiB),
128×128 4.34 s (405 MiB / 569 MiB), 256×256 5.53 s, 32×32 6.18 s
(1,328 MiB / 1,483 MiB); 16×16 and smaller panic OOM in 512 MiB per-worker
heap slices (and 1×1 would be 518,400 tile tasks).  Details in
`slop/VINE_TILED.md`.
