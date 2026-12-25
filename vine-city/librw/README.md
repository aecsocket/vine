# Vine port of librw

Goal: port librw (RenderWare Graphics reimplementation) to Vine with feature
parity, validated against librw as an oracle. Architecture constraints are in
`slop/HANDOFF.md` and repeated in `librw.vi`.

## Subsystems / file ownership

- `base/` — core types, errors, math/matrices, memory helpers.
- `stream/` — RwStream/chunk IO, serialization.
- `geometry/`, `clump/`, `material/`, `texture/`, `raster/`, `image/` —
  geometry, atomic/clump/frame, material, texture/raster, image codecs
  (DFF/TXD/BMP/TGA/PNG etc.).
- `world/`, `camera/`, `light/` — World sectors/streaming, camera, lights.
- `animation/`, `plugins/` — Anim, HAnim, Skin, MatFX, UVAnim, UserData,
  collision/geoplg, 2dfx/extra colors etc.
- `render/` — RenderWare pipeline/device abstraction, states, lighting,
  clipping, material rendering, software Device/rasterizer.
- `immediate/` — im2d/im3d, charset/fonts, primitives.
- `vine-city/testbench/librw/` — librw oracle harnesses (data dump + GL3
  offscreen rendering) and comparison scripts. Do not edit
  `vine-city/references/librw`; keep harness outside it.

## Milestones

1. Oracle harness: NULL-platform librw dump + JSON compare; GL3 offscreen
   render oracle.
2. Data parity: parse DFF/TXD/World/plugins matching librw data/hashes.
3. Render parity: material states, mipmaps/filtering/addressing, lighting,
   fog, clipping, default/skin/matfx pipelines vs oracle.
4. Full subsystem parity: world streaming, animation/skinning, plugins,
   im2d/im3d/fonts, image codecs, primitives, matrices.
5. Regression corpus + oracle comparison artifacts in testbench.
