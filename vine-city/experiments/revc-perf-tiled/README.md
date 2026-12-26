# revc-perf-tiled — Vine-native tiled/parallel revC renderer benchmark

Experiment for workstream #3 (`slop/REVC_RENDER_PERF_TILED.md`).  Loads the
real Littleha world + Infernus/wheels from the revC V0 slice assets, runs the
deterministic 120-tick vehicle timeline and renders 3 frames (ticks 0/60/120)
at `--width` x `--height` (default benchmark 320x180, also measured 480x270).

- `bench_lib.vi` — asset setup, flat (`Device`) and tiled (`TiledBatch`)
  frame rendering, `hivm:bench:begin_dep`/`end` gating and per-frame stats.
- `flat.vi` — sequential flat baseline entrypoint.
- `tiled.vi` / `tiled_ts32.vi` / `tiled_ts48.vi` / `tiled_ts64.vi` /
  `tiled_ts128.vi` — tiled entrypoints (64x64 default; tile sweep wrappers).
- `verify_flat.vi` / `verify_tiled.vi` — PPM export entrypoints.
- `run_bench.py` — runs the benchmark matrix into `results/raw/*` and
  `results/summary.json`.
- `verify.py` — runs verify entrypoints, byte-compares PPMs and writes
  `results/verification.json` (`--remove-ppm` optional).

Run from the worktree root (needs `target/release/hivm`, built with
`cargo build --release --bin hivm` if absent):

```sh
python3 vine-city/experiments/revc-perf-tiled/run_bench.py
python3 vine-city/experiments/revc-perf-tiled/verify.py \
  --width 320 --height 180 --flat-workers 1 --tiled-workers 16
```

The tiled implementation lives in `vine-city/librw/render/render.vi`
(`TiledBatch`/`tiled_batch_*`) with a scene hook in
`vine-city/librw/scene/draw.vi`.  See
`slop/REVC_RENDER_PERF_TILED.md` for design, numbers, parity, alternatives and
limitations.
