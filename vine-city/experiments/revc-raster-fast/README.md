# revc-raster-fast — opt-in fast software raster mode experiment

Prototype of `Device::with_fast_raster(true)` / `Device::set_fast_raster(true)`
in `#librw::render` (default **false**; canonical rasterizer unchanged).
See `slop/REVC_RASTER_FAST.md` for design, alternatives, measurements and
limits.

## Workloads / scripts

- `bench_scene.vi` / `bench_scene_fast.vi` — real Littleha exterior (61
  instances, 13,092 triangles) + real HUD sprites/fonts at 320x180; same
  workload as `experiments/revc-perf-raster/bench_scene.vi`, canonical vs fast
  device flag, 3 timed frames + warm-up.
- `bench_quick.vi` / `bench_quick_fast.vi` — 3-instance Littleha cluster
  (718 triangles) at 320x180; canonical vs fast, 5 timed frames + warm-up.
- `bench_scene_toggle.vi` / `bench_quick_toggle.vi` — same-process alternating
  canonical/fast timed frames (`set_fast_raster` toggled each frame, even ids
  canonical, odd ids fast) to remove cross-process host-load drift from the
  timing comparison.
- `tests_fast.vi` — synthetic semantics checks for the fast flag, RGB888 target
  format, WRAP/CLAMP sampling, early-Z depth ordering, alpha test, SWAR blend,
  and RGBA-target canonical fallback.
- `run_fast_bench.py` — separate-process runner with PPM quality diff
  (diff pixels, mean abs diff, max diff, PSNR).
- `run_toggle.py` — same-process alternating-mode timing runner.
- `run_tests_fast.py` — runs `tests_fast.vi` and exits nonzero on failure.
- `out/` — selected small summary/raw/log JSONs from the runs in the note.

## Commands

```sh
# fast semantics tests (synthetic, no assets)
python3 vine-city/experiments/revc-raster-fast/run_tests_fast.py

# separate-process canonical/fast runs (quality + interactions + hashes)
python3 vine-city/experiments/revc-raster-fast/run_fast_bench.py \
  --tag canon --mode canon --only bench_scene
python3 vine-city/experiments/revc-raster-fast/run_fast_bench.py \
  --tag fast --mode fast --only bench_scene --compare canon
python3 vine-city/experiments/revc-raster-fast/run_fast_bench.py \
  --tag canon --mode canon --only bench_quick
python3 vine-city/experiments/revc-raster-fast/run_fast_bench.py \
  --tag fast --mode fast --only bench_quick --compare canon

# same-process A/B timing (preferred over cross-process wall for frame ms)
python3 vine-city/experiments/revc-raster-fast/run_toggle.py \
  --only bench_quick --tag toggle_quick
python3 vine-city/experiments/revc-raster-fast/run_toggle.py \
  --only bench_scene --tag toggle_scene
```

Canonical regression tests (run from the worktree root with
`./target/release/hivm` built via `cargo build --release --bin hivm`):

```sh
python3 vine-city/experiments/librw-render/run_tests.py
python3 vine-city/experiments/librw-render2/run_tests.py
python3 vine-city/experiments/librw-render/run_bench.py
python3 vine-city/experiments/librw-scene/run.py
./target/release/hivm vine-city/experiments/revc-slice/tests_core.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
./target/release/hivm vine-city/experiments/revc-slice/tests_hud.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
./target/release/hivm vine-city/experiments/revc-slice/tests_assets.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless
./target/release/hivm vine-city/experiments/revc-slice/slice.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless
python3 vine-city/experiments/revc-slice/verify.py
cargo test --release --workspace
```
