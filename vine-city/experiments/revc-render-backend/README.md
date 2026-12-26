# revc-render-backend — swappable render backend + native prototype

Architecture/results note: `slop/REVC_RENDER_BACKEND.md`.

## Files

- `select_vine.vi` — compile-time selector: `VineSoftwareBackend` wrapping
  `render::Device` (pure Vine, baseline path).
- `select_native.vi` — compile-time selector: isolated `hivm` native software
  rasterizer via `#native_backend`.
- `native_backend/native_backend.vi` — opt-in Vine adapter translating the
  shared `RenderCommand`/`RenderBackend` interface into linear `NativeSession`
  ext commands; resource uploads (mesh/texture/lights/skin/matfx) + readback.
- `bench.vi` — loads real Littleha world + Infernus + skinned posed player +
  HUD, renders identical command streams through both backends to separate
  linear target Buffers, emits PPMs + `hivm:bench` frame timings.
- `run_experiment.py` — runs `bench.vi` and writes parity diffs + timing/FPS/
  speedup summary to `out/benchmark.json` (and `out/bench_raw.json`).

## Run

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release --bin hivm
python3 vine-city/experiments/revc-render-backend/run_experiment.py
```

Outputs: `out/vine.ppm`, `out/native.ppm`, `out/bench_raw.json`,
`out/benchmark.json` (`vine.ppm` = last frame of 5-frame Vine steady group;
`native.ppm` = last frame of 10-frame native steady group; `bench_raw`
markers: 10 = 5-frame Vine group, 20 = native fresh-session setup frame,
21 = 10-frame native steady group).

## Selecting a backend in game/free-roam scenarios

`slice.vi` and `freeroam.vi` use `#backend_select::new_backend(W,H)` and emit
the same generic command stream; swap the selector library (no game logic
duplicated):

```sh
# pure Vine (default in run.py / run_freeroam.py)
./target/release/hivm vine-city/experiments/revc-slice/slice.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi \
  --lib backend_select=vine-city/experiments/revc-render-backend/select_vine.vi \
  --headless

# native HIVM backend prototype
./target/release/hivm vine-city/experiments/revc-slice/slice.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi \
  --lib native_backend=vine-city/experiments/revc-render-backend/native_backend \
  --lib backend_select=vine-city/experiments/revc-render-backend/select_native.vi \
  --headless
```

## Removal / disable native backend

Rust side is behind Cargo feature `native-render` (default on):

```sh
cargo build --release --bin hivm --no-default-features
```

To remove native code completely, delete:
`hivm/src/native_render.rs`, `hivm/hivm/native_render/`,
`vine-city/experiments/revc-render-backend/native_backend/`,
`select_native.vi`, the `#[cfg(feature = "native-render")]` lines/feature in
`hivm/`, and the `native_backend` `--lib` flag from the command. `librw.vi`
does not declare or depend on any of these; `select_vine.vi` / the Vine render
path build and run unchanged.
