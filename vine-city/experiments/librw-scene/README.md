# Vine RenderWare scene integration experiment

Connects the Vine librw **core** data subsystems (`texture`/`raster`,
`clump`/`geometry`/`material`, `plugins::matfx`, `plugins` camera/light
streams) to the Vine RenderWare **renderer** (`render::Texture/Geometry/
Material/Vertex/Tri/Atomic/World/Device`) through the new
`vine-city/librw/scene/` module.  No `mesh_lib` code is used.

## Files

- `infernus.vi` — loads real `infernus.{dff,txd}` + `models/generic/wheels.
  {DFF,TXD}` through `#librw::scene`, applies reVC-style static vehicle
  preprocessing (hide `_dam`/`_vlo`/`_lo`, scale `wheel_rim_l0` 0.74, attach
  four wheel atomics), decodes all 16 textures' 49 real TXD mip levels, builds
  the renderer scene/world and renders 320×240 front34:
  - `out/infernus_wheels_front34.ppm` (body + wheels)
  - `out/infernus_nowheels_front34.ppm` (body only)
  - `out/infernus_wheels_only_front34.ppm` (wheels only)
  - `out/infernus_metadata.json` (structured load metadata)
- `smoke.vi` — multi-asset load/render smoke at 160×120: `admiral`,
  `banshee`, `player` from `/tmp/opencode/librw_corpus` when present, else
  loose reference assets (infernus/wheels).  Writes `out/smoke_<name>.ppm`
  and `out/smoke_<name>.json`.
- `tests.vi` — scene/mip/material/camera tests: counts/preprocessing, real
  mip chain count/dims/sizes/offsets/hash verification on the assembled
  renderer `Texture` data, mip sampling offsets, filter/address/alpha
  mapping, material/BinMesh batch metadata, missing UV/normal conversion,
  RW camera chunk parsing and explicit camera helpers.
- `run.py` — builds/runs `tests.vi`, `infernus.vi`, `smoke.vi` and calls
  `verify.py`; writes `run.log` and `out/{tests,infernus,smoke}.log`.
- `verify.py` — independent Python verification: scene metadata vs
  `vine-city/testbench/librw/fixtures/librw_oracle_infernus_wheels.json`
  (all 16 textures / 49 levels hashes/sizes/dims/alpha, geometry/material/
  MatFX/BinMesh batch metadata, visible-atomics/bounds), PPM comparisons
  (IoU/MAE/coverage/bbox/unique colors), smoke output checks, and import
  check confirming `infernus.vi` uses only new librw/core/scene/render
  modules.  Writes `out/infernus_comparison.json` and
  `out/verification.json`.
- `out/` — rendered PPMs, metadata/comparison/verification JSON and logs.

## Reproduce

From the worktree root:

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-scene/run.py
```

## Results (latest run, 43/43 checks pass)

- Scene load: 16 textures / 49 real mip levels, 13 geometries, 10 rendered
  atomics (6 base + 4 wheel), 6 hidden of 12 requested, 21 MatFX materials
  with 21 resolved embedded env textures, 0 unresolved texture refs, 2
  default test lights, 0 clump cameras.  Preprocessed bounds match the
  verified `librw-port` result exactly (radius `3.13730359`).
- Mip metadata: every texture/level count, width, height, byte size,
  alpha kind and RGBA FNV-1a 64 hash matches the librw NULL oracle fixture;
  assembled renderer texture words re-hash to the same values; wheels keep
  1 level, Infernus textures keep 7/8 levels (no synthesized mips).
- Infernus+wheels 320×240 front34: coverage/bbox exactly matches corrected
  `mesh-tiled/screenshots/front34.ppm` (non-background 12,359,
  bbox `[91,82,268,201]`, non-bg IoU `1.0`; MAE `4.428`/channel because
  RenderWare byte order + MatFX env map vs legacy reference).
- Infernus body only vs librw GL3 oracle fixture `librw_render_infernus_
  front34.ppm`: non-bg IoU `0.9148`, MAE `4.8423`/channel, 16.8% pixels any
  diff (oracle is raw unprocessed clump with hidden atomics/full camera
  bounds and GL3 raster/mips; Vine side is corrected filtered clump with
  real TXD mips/MatFX camera env matrix).
- Wheels-only: 2,443 non-background pixels, bbox `[93,96,249,187]`; full
  coverage mask equals body ∪ wheels-only exactly.
- Smoke: admiral (7 tex/24 geom/12 atomics, 3,001 non-bg px), banshee
  (6/16/8, 2,765), player (1 texture with 9 mip levels/1/1, 1,219) all load
  and render with 0 unresolved texture refs.

Limitations: single generic renderer target/state path; MatFX uses a
single coefficient/fbAlpha per atomic (per-material env maps otherwise
resolved; Infernus materials share 0.3/false), environment map sampling uses
LOD 0 and camera-frame matrix computed in scene draw; skinning/animation
plugins are not wired into scene atomics (renderer supports Skin/MatFX data
hooks); RGB888 destination target has no alpha channel; TXD platforms
without core decode fall back to a 1×1 placeholder (not exercised by PC
assets); see `slop/LIBRW_SCENE.md` for API/alternatives.
