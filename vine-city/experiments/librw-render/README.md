# Vine RenderWare rendering / Device / immediate-mode experiment

Experiment for the `vine-city/librw/render` and `vine-city/librw/immediate`
subsystems on branch `exp/librw-render`: a RenderWare-compatible software
Device/render-state pipeline written in Vine over generic linear `Buffer`/
immutable `Blob` memory, with full state/lighting/clip/texture/mip/alpha/fog/
stencil/pipeline behavior and im2d/im3d/VGA charset support.

All rendering semantics live in `vine-city/librw/render/render.vi` and
`vine-city/librw/immediate/immediate.vi`; host provides generic linear memory
only (`memcpy`/`fill`), no GPU/host rasterizer and no shared mutable state.
Exact API, mapping to librw, limitations, alternatives and evidence are in
[`slop/LIBRW_RENDER.md`](../../../slop/LIBRW_RENDER.md).

## Files

- `scene.vi` — canonical 192×144 18-triangle scene (`vine-city/testbench/
  scene.json`) and camera/clear helpers; rendered by the Vine Device, never a
  golden blit.
- `main.vi` — canonical benchmark entry: 1 warm-up + 5 timed frames using
  `hivm:bench:begin_dep`/`end`; writes `bench/out.ppm`.
- `run_bench.py` — runs `main.vi` with `--workers 16 --headless`, captures
  `hivm --bench-raw`, verifies against `check_output.py`/`golden.ppm` if
  available, writes `bench/bench.json`.
- `tests.vi` — state/lighting/alpha/blend/depth/cull/stencil/fog/mipmap/
  bilinear/wrap/im2d/im3d/charset/skin/matfx/primitives/camera tests; writes
  `out/*.ppm`.
- `run_tests.py` — runs `tests.vi` and validates every output pixel/pattern
  (including exact VGA font comparison against reference `vgafont.inc` when
  available); writes `out/test_report.json`.
- `infernus.vi` — corrected Infernus + four wheels render at 320×240 using
  `mesh-tiled/mesh_lib.vi` temporarily for DFF/TXD/DXT parsing; converts
  geometry/materials/textures into the new RenderWare types, generates mip
  chains, uses TEXTURE filter/addressing from TXD, RW RGBA color order and
  librw-oracle lights/camera; writes `out/infernus_front34.ppm` and
  `out/infernus_nowheels_front34.ppm`.
- `compare_infernus.py` — runs `infernus.vi` and writes
  `out/infernus_comparison.json` comparing against existing
  `mesh-tiled/screenshots/front34.ppm` and the librw GL3 oracle fixture when
  located (set `LIBRW_ORACLE_FIXTURE` or use sibling `exp-librw-port`).
- `bench/` — canonical `out.ppm`, `bench.json`, `raw.json`.
- `out/` — test PPMs, `test_report.json`, Infernus renders and
  `infernus_comparison.json`.

## Reproduce

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-render
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-render/run_tests.py
python3 vine-city/experiments/librw-render/run_bench.py
python3 vine-city/experiments/librw-render/compare_infernus.py
```

Test/benchmark scripts locate `vine-city/testbench/check_output.py` and/or
reference `vgafont.inc`/oracle fixture from the repo, main checkout, sibling
worktrees, or env vars (`VINE_CITY_TESTBENCH`, `LIBRW_ORACLE_FIXTURE`,
`LIBRW_SRC`).

## Results snapshot

- Canonical 192×144: **byte-identical** to `testbench/golden.ppm`
  (`mean_abs_channel=0.0`, `max_channel_diff=0`), latest median **189 ms/frame** (run-to-run ~190–215 ms)
  single-threaded render work (16 host workers configured; canonical scene is
  one Vine draw task), ~78.7M interactions / ~110 MB heap peak for 6 frames.
- `run_tests.py`: **64/64 checks PASS**.
- Corrected Infernus+wheels: coverage/bbox identical to existing corrected
  screenshot (nonbg 12359, IoU 1.0) with corrected RenderWare material channel
  order; Infernus-only vs librw GL3 oracle fixture: IoU 0.915, MAE 4.14/channel
  (existing legacy renderer vs oracle MAE 7.02).
- Limitations: see `slop/LIBRW_RENDER.md` (RGBA8 immutable textures/mip table,
  generated mips, RGB888 target alpha fixed, per-vertex lighting, no
  plugin/callback registry, no world sector culling, VGA font ASCII 0..127,
  single-threaded per draw call).
