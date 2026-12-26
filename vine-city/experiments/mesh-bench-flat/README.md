# Flat/no-tiling Infernus benchmark (`exp/mesh-bench-flat`)

Controlled **flat renderer** side of the mesh benchmark: loads the corrected
Infernus + wheels vehicle (same preprocessing as `exp/mesh-tiled`), decodes all
16 merged textures into one linear atlas, and renders exactly three views
(`rear34`, `top`, `front34`) with `mesh_lib.vi`'s `render_view_bands` into one
flat color `Buffer` + one flat depth `Buffer`. There are **no** texture preview
exports, mesh/stats JSON, extra scenes, Surface/Display present, or
screenshot/present work during the timed benchmark. No existing `mesh-tiled`
file was modified; `mesh_lib.vi` is reused via `--lib`.

## Files

- `flat_lib.vi` — shared Vine setup + renderer entrypoints:
  - loads/parses `infernus.dff`, `infernus.txd`, `models/generic/wheels.DFF`,
    `models/generic/wheels.TXD` via `../mesh-tiled/mesh_lib.vi`;
  - merges 5 Infernus + 11 wheel textures = 16 textures, hides `_dam`/`_vlo`/
    `_lo` atomics, attaches `wheel_rim_l0` scaled 0.74 to the four wheel dummy
    frames, computes bounds;
  - decodes all 16 textures into one linear atlas `Buffer` +
    `tex_offsets`/`tex_alpha_kinds` (no preview PPMs);
  - renders `rear34` (side eye / `up_z`), `top` (top eye / `up_y`),
    `front34` (front eye / `up_z`) in order using `render_view_bands`, one
    reused flat color/depth pair, clear `0x1b222c`, cameras from
    `bounds.center`/`bounds.radius * 2.15`;
  - `run_bench` = timed path (no present/export); `run_verify` = separate
    verification path that exports PPMs for pixel comparison;
  - frees the atlas, color, depth and all four source Buffers and releases
    `Display` at the end.
- `main.vi` — timed benchmark entrypoint (`run_bench`).
- `verify.vi` — separate verification entrypoint (`run_verify`); writes
  `results/verify_<view>.ppm`, compared by `run_bench.py` and then removed.
- `run_bench.py` — builds release `hivm` (unless `--skip-build`), runs each
  resolution as a separate process with the exact command recorded in
  `summary.json`, writes raw JSONs/logs under `results/`, runs the separate
  320x240 verification process, writes `results/verification.json` and
  `summary.json`.
- `results/<W>x<H>_bench_raw.json` — raw `hivm --bench-raw` output per
  resolution; `results/<W>x<H>.log` — stdout with setup/view stats;
  `results/verify.log` + `results/verification.json` — verification run.
- `summary.json` — merged metrics, exact commands, workload spec, verification.

## Reproduce

From the worktree root:

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-mesh-bench-flat
export PATH="$HOME/.cargo/bin:$PATH"
python3 vine-city/experiments/mesh-bench-flat/run_bench.py
```

Equivalent direct timed command for one resolution (no `--screenshot`; the
Display is only taken to read `params()` and released, never presented):

```sh
cargo build -q --release --bin hivm
./target/release/hivm \
  vine-city/experiments/mesh-bench-flat/main.vi \
  --lib vine-city/experiments/mesh-tiled/mesh_lib.vi \
  --lib vine-city/experiments/mesh-bench-flat/flat_lib.vi \
  --lib hivm/hivm \
  --headless --width 320 --height 240 \
  --bench-raw vine-city/experiments/mesh-bench-flat/results/320x240_bench_raw.json
```

Repeat with `480 360`, `960 540`; each is a separate process. Verification:

```sh
./target/release/hivm \
  vine-city/experiments/mesh-bench-flat/verify.vi \
  --lib vine-city/experiments/mesh-tiled/mesh_lib.vi \
  --lib vine-city/experiments/mesh-bench-flat/flat_lib.vi \
  --lib hivm/hivm \
  --headless --width 320 --height 240
```

## Results (release `hivm`, one process per resolution)

| resolution | wall ms | normalize ms | compile ms | rear34 ms | top ms | front34 ms | 3-view sum ms | interactions_total | extrinsic_interactions | heap_peak_bytes | heap allocated = freed words |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 320x240 | 16,605.1 | 16,145.6 | 454.4 | 4,020.6 | 5,335.8 | 5,388.6 | 14,745.0 | 331,327,849 | 72,822,643 | 96,896,912 | 867,505,734 |
| 480x360 | 26,452.6 | 26,106.3 | 341.6 | 6,563.6 | 9,359.2 | 8,753.1 | 24,676.0 | 498,639,428 | 110,393,386 | 119,312,880 | 1,309,043,048 |
| 960x540 | 41,739.9 | 41,390.6 | 344.6 | 9,932.9 | 15,169.7 | 14,922.2 | 40,024.7 | 736,856,743 | 164,942,937 | 196,817,792 | 1,941,160,806 |

`wall`/`normalize`/`compile` come from `hivm --bench-raw`
(`process_wall_ms`/`normalize_wall_ms`/`setup_or_compile_ms`); per-view ms are
host `frame_durations_ms` (`frame` 0/1/2 = `rear34`/`top`/`front34`). All
values are single-run and timing varies slightly run-to-run.

Per-view raster stats from stdout (flat band renderer, so `tris` counts include
per-band triangle re-setup): 320x240 `rear34` 1090 tris/4923 rows, `top`
1357/7696, `front34` 1383/6811; 480x360 1178/7843, 1489/12807, 1564/10939;
960x540 1343/12162, 1749/20634, 1748/17473.

## Verification

Separate 320x240 `verify.vi` process wrote temporary PPMs; all three views
were **pixel-identical (0 differing pixels/channels)** to the verified
`../mesh-tiled/screenshots/{rear34,top,front34}.ppm` references (which are
pixel-identical to corrected `mesh-base`). Pixel SHA-256:
`rear34 0901e5df…97099`, `top 231a07de…517ac`,
`front34 236069a6…8c7df`. Temporary PPMs are removed; hashes/diffs are in
`results/verification.json`.

## Caveats / notes

- **In-order timing gates**: Vine/IVM side-effecting work is unordered. Without
  gating, all three views could overlap/reorder, frame 0 absorbed nearly all
  work, and heap peak rose to 191 MB; the spec requires views in order. The
  timed path gates each view on `hivm:bench:begin_dep` by deriving zero
  (`dep_zero(gate) = gate / (gate + 1)` with `0xFFFFFFFF -> 0`) and feeding it
  into the render width/height and clear, so all view work waits for its gate;
  `bench_end` waits on `color.load_u32(0) ^ depth.load_u32(0)` plus stats after
  `render_view_bands` returns. This adds two one-word buffer loads and a few
  integer/control interactions per view (96 interactions total at 320x240 vs
  an ungated/incorrect timing probe: 331,327,849 vs 331,327,753) and keeps
  per-view timings honest. A `>> 31` derived-zero variant was rejected because
  depth background `0xFFFFFFFF` set the high bit and corrupted view 1/2 size
  by one pixel.
- **No `--screenshot` needed**: `Display::take`/`params`/`release` work in
  headless mode without a screenshot path when nothing is presented. No
  Surface, present, or PPM/TGA export occurs in the timed path.
- **960x540** completed in 41.7 s and is included. `1920x1080` was not run:
  the optional criterion was <120 s, and extrapolating the 960x540 pixel/band
  scaling (~4x) gives >120 s. Not measured.
- `heap_peak_bytes` is the IVM interaction-heap high-water; the flat color/
  depth/atlas `Buffer` backing allocations live in the host buffer table and
  are not counted in that IVM value.
- `mesh_lib.vi`'s `render_view_bands` processes 32-row bands; triangles are
  re-transformed per band overlapping them, which is why `tris` rasterized
  exceeds tiled's prepared-triangle count.
- Verification is a separate process and not part of any timed benchmark.

## 16-worker parallel benchmark (Dec 2026)

`hivm/src/main.rs` now accepts `--workers N` and passes it to
`Runner::normalize(false, N, StdHooks)`. The flat workload was re-run with
`--workers 16`:

| resolution | 1-worker wall ms | 16-worker wall ms | wall speedup | 1→16 render-total ms | render speedup | 16w heap peak B | 16w maxrss | 16w user/wall cores |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 320x240 | 16,605.1 | **11,142.6** | 1.49x | 14,745.0 → **10,297.7** | 1.43x | 134,335,936 | 266,356 kB | 1.3 |
| 480x360 | 26,452.6 | **16,823.3** | 1.57x | 24,676.0 → **16,142.8** | 1.53x | 139,295,872 | 272,048 kB | 1.3 |
| 960x540 | 41,739.9 | **25,082.4** | 1.66x | 40,024.7 → **24,380.0** | 1.64x | 154,288,160 | 288,712 kB | 1.3 |

- Only ~1.5–1.66x speedup: flat mode uses one reused linear color/depth
  `Buffer` pair; linear handles and the global `BufferRuntime` mutex serialize
  most cold work. Interactions are unchanged; `heap_peak_bytes` is worker-sum
  IVM heap high-water, maxrss from `/usr/bin/time`.
- Separate 16-worker 320x240 `verify.vi` run produced PPMs byte-identical to
  `mesh-tiled` references for all three views.
- Artifacts: `summary_workers16.json`, `results/workers16/*`; runner accepts
  `--workers 16`.
