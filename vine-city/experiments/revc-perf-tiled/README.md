# revc-perf-tiled — Vine-native tiled/parallel revC renderer benchmark

Experiment for workstream #3 (`slop/REVC_RENDER_PERF_TILED.md`) and follow-up
`slop/REVC_RASTER_PARALLEL.md`.  Loads the real Littleha world + Infernus/wheels
from the revC V0 slice assets, runs the deterministic 120-tick vehicle timeline
and renders 3 frames (ticks 0/60/120) at `--width` x `--height` (default
benchmark 320x180, also measured 480x270).

- `bench_lib.vi` — asset setup, flat (`Device`), baseline tiled (`TiledBatch`
  with per-frame atlas/alloc/composite) and fast tiled mode (parallel per-draw
  geometry prep chunks, persistent atlas `TiledCache`, preallocated tile-major
  `TiledTarget` over `Buffer.split` regions) rendering, bench gating and stats.
- `flat.vi` — sequential flat baseline entrypoint.
- `tiled.vi` / `tiled_ts32.vi` / `tiled_ts48.vi` / `tiled_ts64.vi` /
  `tiled_ts128.vi` — baseline tiled entrypoints (64x64 default; tile sweep).
- `tiled_fast.vi` — fast path with all three experiment features (parallel prep
  + atlas cache + persistent zero-composite tile target).
- `tiled_fast_serial.vi` (serial prep + cache + tiles),
  `tiled_fast_nocache.vi` (parallel prep + tiles, atlas rebuilt),
  `tiled_fast_comp.vi` (parallel prep + cache, row-major composite enabled) —
  ablation entrypoints.
- `verify_flat.vi` / `verify_tiled.vi` / `verify_tiled_fast.vi` — PPM export
  entrypoints.
- `run_bench.py` — runs the benchmark matrix into `results/raw/*` and
  `results/summary.json`.
- `verify.py` — runs verify entrypoints, byte-compares PPMs and writes
  `results/verification.json` (`--tiled-script verify_tiled_fast.vi` for the
  fast path, `--remove-ppm` optional).

Run from the worktree root (needs private `target/release/hivm`, built with
`cargo build --release --bin hivm` if absent):

```sh
python3 vine-city/experiments/revc-perf-tiled/run_bench.py
python3 vine-city/experiments/revc-perf-tiled/verify.py \
  --width 320 --height 180 --flat-workers 1 --tiled-workers 16
python3 vine-city/experiments/revc-perf-tiled/verify.py \
  --width 320 --height 180 --flat-workers 1 --tiled-workers 16 \
  --tiled-script verify_tiled_fast.vi
```

The tiled implementation lives in `vine-city/librw/render/render.vi`
(`TiledBatch`/`TiledCache`/`TiledTarget`/`tiled_batch_*`) with a scene hook in
`vine-city/librw/scene/draw.vi`, plus generic `Buffer.split`/`join` and
`Blob -> Buffer` bulk copy in `hivm/src/buffer.rs`.  See
`slop/REVC_RENDER_PERF_TILED.md` for baseline design and
`slop/REVC_RASTER_PARALLEL.md` for the follow-up experiment.
