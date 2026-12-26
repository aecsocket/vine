# revc-perf-raster — single-thread rasterizer fast-path experiment

Benchmark + parity harness for workstream #2 (single-thread algorithmic/code
fast paths in `librw/render` and `librw/immediate`; no tiling/workers).

## Workloads

- `bench_quick.vi` — small real Littleha cluster (havanahouse02/10,
  miamiland176; 3 instances, 718 triangles, ~4.1k fragments/frame) at 320x180,
  5 timed frames + warm-up; open/close opaque world path with stats-coupled
  gate markers.
- `bench_scene.vi` — real Littleha exterior world (61 instances, 13,092
  triangles, ~49k fragments/frame) + real `hud.txd`/`fonts.txd` HUD sprites and
  glyphs at 320x180, 3 timed frames + warm-up.
- `bench_actors.vi` — real Infernus+wheels vehicle scene (MatFX/default
  pipelines) + real skinned player scene at 320x180, 3 timed frames + warm-up.
- `bench_hud.vi` — real HUD sprites/glyphs/raster only at 320x180, 3 timed
  frames + warm-up.
- `parity_littleha.vi` — exact same 640x360 Littleha camera/options as
  `librw-world/render_scene.vi`; output compared byte-for-byte with the
  checked-in `librw-world/out/scene_littleha.ppm`.

## Commands

```sh
# baseline (on original render.vi) and final tags
python3 vine-city/experiments/revc-perf-raster/run_bench.py \
  --tag final --only bench_quick,bench_hud,bench_actors
python3 vine-city/experiments/revc-perf-raster/run_bench.py \
  --tag final --only bench_scene
python3 vine-city/experiments/revc-perf-raster/run_bench.py \
  --tag final --only parity_littleha --parity
```

`--tag` writes logs, `--bench-raw` JSON and PPM output under `out/<tag>/`.
`out/summary.json` aggregates the baseline (`base_fixed`) and final (`final`)
runs, hashes and test results; `out/base_fixed/` and `out/final/` hold the
reference PPMs (all byte-identical baseline vs final).

## Result summary (320x180 unless noted)

| workload | baseline median | final median | speedup | pixel SHA-256 |
|---|---:|---:|---:|---|
| bench_quick (3 instances) | 616.969 ms | 279.676 ms | 2.21x | identical |
| bench_scene (61 instances + HUD) | 13,934.198 ms | 4,796.878 ms | 2.90x | identical |
| bench_actors (car + player) | 8,213.991 ms | 3,659.464 ms | 2.25x | identical |
| bench_hud (HUD only) | 351.962 ms | 94.661 ms | 3.72x | identical |
| parity_littleha 640x360 wall | 76.0 s | 57.2 s | 1.33x (load dominated) | identical to reference |

See `slop/REVC_RENDER_PERF_RASTER.md` for design, alternatives, limits and
full test evidence.
