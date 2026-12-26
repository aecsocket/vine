# Renderer / immediate-mode parity extension (`exp/librw-render2`)

Second-wave experiment for `vine-city/librw/render` and
`vine-city/librw/immediate` (branch `exp/librw-render2`, base `d7c283bc`).
All new semantics live in Vine over generic linear `Buffer`/immutable `Blob`
memory (no host rasterizer/shared state).  Architecture and full API notes are
in [`slop/LIBRW_RENDER.md`](../../../slop/LIBRW_RENDER.md); integration status
is in [`slop/LIBRW_INTEGRATION.md`](../../../slop/LIBRW_INTEGRATION.md).

## Added coverage (tests.vi)

- **RGBA render target / destination alpha** — `Device::with_rgba_target(true)`
  stores native RenderWare RGBA words (`0xAABBGGRR`); blending reads real
  destination alpha (`DESTALPHA`/`INVDESTALPHA`, alpha preservation, alpha
  writes).  `export_rgba_target_to_rgb888` converts to the legacy RGB888 PPM
  path; legacy RGB888 targets keep high byte zero.
- **Texture/raster extras** — border color sampling, LOD helpers and given
  rounding, anisotropic footprint sampling (direct + rasterizer panel),
  volume/cube texture representations/samplers, bind hooks, and an RGBA
  render-target-to-texture freeze path.
- **MatFX / pipeline** — `MatFX::dual` texture stage with RenderWare blend
  factors, UV transform matrices for base/dual textures, and a generic
  `PipelineRegistry` on `Device` (built-ins default/skin/matfx plus custom IDs
  carrying `plugin_id`/`plugin_data`).
- **World visibility / LOD** — `VisibilityFilter` frustum/distance/list
  culling and `WorldLod` per-atomic geometry selection in
  `draw_world_visible`, returning `VisibilityStats`.
- **Immediate mode / font** — im2d wide lines, sized points, two-sided
  line/point/triangle paths under culling, textured primitive binding;
  im3d textured primitives, line width, two-sided lines; VGA font extended
  bytes 128..255 embedded and verified against librw `vgafont.inc`.

## Files / reproduce

- `tests.vi` — new parity tests writing `out/*.ppm`.
- `run_tests.py` — runs hivm, validates stdout tokens and PPM pixels, exact
  extended-font bitmap against reference `vgafont.inc`, writes
  `out/test_report.json`.

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-render2
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-render2/run_tests.py
python3 vine-city/experiments/librw-render/run_tests.py
python3 vine-city/experiments/librw-render/run_bench.py
```
