# REVC_RENDER_PERF_RASTER — single-thread rasterizer fast paths (workstream #2)

Status: **implemented, parity-verified, benchmarked** on branch
`exp/revc-perf-raster` (base `exp/revc-port` @ `ec2ce4cb`).  Worktree:
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-raster`.

Cross-links: `slop/REVC_RENDER_PERF.md` (experiment matrix),
`slop/REVC_RENDER_PERF_PROFILE.md` (phase/frame baseline from agent #1),
`slop/LIBRW_RENDER.md` (renderer architecture/API),
`slop/REVC_FREEROAM.md` (slice scenario), `slop/VINE_TILED.md` (agent #3
scope: workers/tiling, intentionally not done here).

## Hypothesis

`librw::render` is evaluated on IVM where every arithmetic/compare op and
every `Buffer`/`Blob` access is an interaction/extrinsic.  The prototype
software rasterizer is single-threaded and dominated by per-fragment work in
the default textured 3D path: per-pixel `1/w` and UV divisions, per-pixel
LOD (`sqrt`+`ln`) and mip sampling, per-pixel feature branches (MatFX, fog,
stencil, alpha, blend), un-hoisted `addr_index` `%` and repeated level/dims
lookups, plus per-triangle setup wasted on fully culled/clipped triangles and
per-draw all-triangle material scans.  All of these can be specialized in
Vine with **byte-identical output** (no new host semantics, no tiling/threads)
and should give a large single-thread speedup for world, actor and HUD paths.

## What changed (only `vine-city/librw/render/render.vi` + experiment dir)

### Fragment fast paths (`rasterize_screen_triangle` dispatch)

- **Derivatives/LOD gating**: `need_deriv` now only true when the bound texture
  has `levels > 1` with a mip filter, or `anisotropy > 1`.  Single-level
  textures previously computed UV derivatives + `compute_lod` (`sqrt`/`ln`)
  every fragment even though `sample_texture` ignores LOD for them.
- **Single reciprocal**: one `1.0/iwc` per fragment reused by perspective
  color, texture, MatFX env and dual stages; `raw_u`/`raw_v` and alpha multiply
  skipped when no stage consumes them.
- **Blend fast path**: for `SRCALPHA`/`INVSRCALPHA` compute alpha factors once
  instead of six `blend_factor` `when` chains; opaque source (`a8==255`)
  stores the source directly (no destination load/blend math), `a8==0` leaves
  the destination unchanged.  Exact same F32 expressions/rounding for
  intermediate alpha.
- **Opaque RGB shortcut** in textured world path: when texture
  `alpha_kind == 0` and all triangle vertex alphas are exactly 255 (checked
  via `aw == iw * 255.0`) and alpha test cannot fail, skip alpha channel
  sampling/interpolation, alpha test and blend branches; RGB-only bilinear
  samplers are used for both level-0 and mip-linear paths.
- **Specialized screen-space rasterizers** (`rasterize_fast_solid_screen`,
  `rasterize_fast_tex_screen`) for im2d/HUD constant-color triangles with no
  depth/stencil/fog/MatFX and no/standard-fast blend: hoisted flags, no
  per-pixel depth quantize/load/store when ztest+zwrite are off, whole-span
  stats updates, untextured opaque spans written with `Buffer.fill`, textured
  path checks alpha test before multiplying/packing RGB.  Uses specialized
  nearest/linear clamp samplers for HUD (`radardisc`, `font1/2`, sprites).
- **Textured world fast path** (`rasterize_fast_world`) for the common world
  state: textured, `LINEARMIPLINEAR`, default pipeline, no MatFX/dual/UV/fog/
  stencil/RGBA target/GS alpha, `z_bias==0`, anisotropy 1, depth `LESS`/
  `LEQUAL`, alpha test `GREATEREQUAL` or off, blend off or
  `SRCALPHA/INVSRCALPHA`, ztest on, zwrite on/off (covers world opaque and
  world blend pass).  Hoists all inactive feature branches; supports per-vertex
  and constant colors, cutout/smooth blend, opaque shortcut, linear level-0
  and trilinear mip sampling with cached level 0/1 dims/offsets/masks.
- **Sampling fast paths** (also used by general path): power-of-two
  `WRAP`/`MIRROR` address via signed bitmask instead of `%`; `BORDER`-only
  bounds check; level dims/offset fetched once per sample; direct
  4-tap bilinear samplers for power-of-two wrap and clamp (4-channel and
  3-channel RGB), cached mip-level 0/1 sampling, RGB-only mip blend, and
  clamp nearest/linear samplers for immediate textures.

### Per-triangle setup / lighting / clipping / batching

- **Early classification and culling before shading**: clip-space plane
  classification (`v4_plane_in`) once per triangle; fully rejected triangles
  skip shading/clipping; all-in triangles are projected and tested for
  degenerate area, backface cull, scissor y-range and x-bbox *before* shading,
  world position/normal/fbx work or ClipVertex construction.  The old
  redundant 18-check classifier inside `draw_into_setup_triangle` is removed.
- **Clipping allocation reduction**: `draw_into_setup_triangle` only rebuilds
  the polygon for planes where at least one vertex is outside; most clipped
  triangles cross 1–2 planes, avoiding 4–5 `Array` allocations/copies per
  clipped triangle.
- **Unused work elision**: face/world normals and world positions are only
  computed when lighting/MatFX actually needs them; fog visibility only when
  fog enabled; MatFX env only when active.
- **Prefab combined draw**: `shade_vertex` reuses one negated light direction
  per light, no longer re-normalizes already-normalized triangle normals, and
  a specialized `shade_vertex_simple_prelit` computes ambient + directional
  lighting once per triangle for world's `GEOM_LIGHT|GEOM_PRELIT` (no
  normals/modulate/specular) instead of running the full lighting loop three
  times.  Exact same arithmetic order/clamps.
- **Geometry caching/batching** (new public fields on `Geometry`, built in
  `Geometry::new`; `with_flags` preserves them):
  - `vertex_alpha_any` removes per-draw vertex scans for `GEOM_PRELIT`;
  - `batch_starts`/`batch_order` group triangles by material once at geometry
    construction, so `draw_geometry_into` iterates only each batch's triangles
    (profile measured ~6x triangle scan iterations) instead of rescanning all
    triangles per batch/pass;
  - `has_blend_tri`/`has_opaque_tri` let `draw_geometry_into` return
    immediately for `PASS_BLEND`/`PASS_OPAQUE` when the geometry has no
    triangles in that pass (e.g. player/all-opaque atomics).
  Geometry caches assume the existing recipe model: vertices/triangles/
  materials are not mutated after `Geometry::new` (all in-tree callers build
  geometry once; tests use `Geometry::new`).

### HUD/immediate

- `draw_screen_triangle` now passes `screen_space=true` in `PassSetup`,
  enabling the screen-space fast rasterizers.  `PassSetup` gained
  `screen_space: Bool`.
- HUD state quirk documented: `hud_draw` sets `RS_VERTEXALPHA=1` after
  `RS_ALPHATESTENABLE=0`, and `RenderState.set` turns alpha test back on
  because `texture_alpha` is false; fast path handles that `GREATEREQUAL`
  alpha test (whole-triangle for solid, early-before-color for textured)
  rather than requiring alpha test off.

## Benchmarks (same machine/run conditions, release `hivm`)

Harness lives in `vine-city/experiments/revc-perf-raster/` (README has
commands).  `bench_quick` = 3 real Littleha placements (718 tris, ~4.1k
frags/frame at 320x180); `bench_scene` = full 61-instance Littleha exterior
(13,092 tris, ~49k frags/frame) + real HUD sprites/fonts; `bench_actors` =
real Infernus+wheels (MatFX/default) + skinned player at 320x180;
`bench_hud` = real HUD only; `parity_littleha` = 640x360 single Littleha
exterior frame matching `librw-world/render_scene.vi`.  Frame timing uses
`hivm:bench:begin_dep`/`end` with the phase gate salt fed into pass filters,
loop start indices, clear color and HUD width and `stats()` values as end
dependency (stats dependency discovered crucial: earlier color-load-only sync
let IVM defer most work outside the timed span).  Medians over 3–5 frames.

| workload | baseline median ms/frame | final median ms/frame | speedup | interactions baseline → final |
|---|---:|---:|---:|---:|
| bench_quick | 616.969 | 279.676 | **2.21x** | 301,659,280 → 248,191,123 |
| bench_scene (world + HUD) | 13,934.198 | 4,796.878 | **2.90x** | 2,627,535,760 → 1,851,701,058 |
| bench_actors (car + player) | 8,213.991 | 3,659.464 | **2.25x** | 930,933,917 → 536,919,459 |
| bench_hud (HUD only) | 351.962 | 94.661 | **3.72x** | 378,835,204 → 339,847,824 |
| parity_littleha 640x360 wall (incl. shared load) | 76.0 s | 57.2 s | 1.33x | 1,770,952,526 → 1,301,154,786 |
| V0 `slice.vi` wall (incl. load, 3×480x270 frames) | 188.2 s (checked-in timings) | 124.5 s | ~1.51x | — |

- All benchmark PPM outputs are **byte-identical** (same SHA-256) baseline
  vs final: quick `0023c2c4…`, scene `2fe44227…`, actors `075106be…`, HUD
  `8250cd64…`, parity_littleha `b855e2db…` (equal to checked-in
  `librw-world/out/scene_littleha.ppm`).
- V0 slice: state hash unchanged `1848565296`, `ALL_REVC_SLICE ok=true`,
  all 3 `slice_tick_*.ppm` SHA-256 unchanged, `verify.py` 45/45 PASS.
- `bench_scene` stats also unchanged after final run vs baseline:
  tris=53416 clipped=17952 culled=17068 rejected=16 frags=262120
  passed=202520 depth_fail=24880 alpha_fail=34720 wrote=202520 blend=31616
  (accumulated over warm-up+3 frames; parity proves identical coverage).

### Exact commands

```sh
# benchmark / parity (from worktree root; uses shared ./target/release/hivm)
python3 vine-city/experiments/revc-perf-raster/run_bench.py \
  --tag final --only bench_quick,bench_hud,bench_actors
python3 vine-city/experiments/revc-perf-raster/run_bench.py \
  --tag final --only bench_scene
python3 vine-city/experiments/revc-perf-raster/run_bench.py \
  --tag final --only parity_littleha --parity
# baseline tag was run the same way with HEAD render.vi restored temporarily
# (tag base_fixed); artifacts under out/base_fixed, out/final, out/summary.json

# tests run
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
time ./target/release/hivm vine-city/experiments/revc-slice/slice.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless
python3 vine-city/experiments/revc-slice/verify.py
```

No `cargo build` was run; the shared release `hivm` binary from
`exp-revc-port/target/release/hivm` was used (Vine compiles at runtime).

## Tests / parity evidence

- `librw-render/run_tests.py`: **64/64 PASS**.
- `librw-render2/run_tests.py`: **40/40 PASS**.
- `librw-render/run_bench.py`: canonical golden **verification=True**
  (`tris=108 clipped=12 frags=111174 passed=98946 wrote=98946`).
- `librw-scene/run.py`: **84/84 PASS** (scene/mip/infernus/smoke/per-material/
  MatFX/UV/skin tests).
- `revc-slice/tests_core.vi`: `ALL_REVC_CORE_TESTS ok=true`.
- `revc-slice/tests_hud.vi`: `ALL_REVC_HUD_TESTS ok=true` (all HUD images;
  deterministic hash check).
- `revc-slice/tests_assets.vi`: `ALL_REVC_ASSET_TESTS ok=true`.
- `revc-slice/slice.vi`: `ALL_REVC_SLICE ok=true`, state hash
  `1848565296`, 3/3 slice PPM SHA-256 unchanged; `verify.py` 45/45 PASS.
- New benchmark: all five PPMs byte-identical baseline vs final, plus
  parity_littleha equals the pre-existing `librw-world` reference PPM.

## Alternatives considered / rejected / deferred

1. **Replace `raw_u`/`raw_v` division with `uwc * (1/iwc)`** (rejected): tested
   on `bench_quick`; changed 1 pixel (1-ulp UV rounding shifted a bilinear
   fetch) and gave no measurable speed gain because both ops are one IVM
   extrinsic interaction.  Reverted to exact `/ iwc`.
2. **Replace `(vr * texel) / 255.0` with `(vr / 255.0) * texel` / reciprocal
   multiply** (rejected/reverted): quick-scene parity happened to stay exact
   for reorder but no speed gain (same op count); avoided hidden-scene
   rounding risk.
3. **Constant / per-triangle LOD or cheap polynomial LOD** (deferred): would
   avoid per-fragment `compute_lod` for multi-level textures, but profile
   mip/texture math is only part of the cost and changing LOD selection risks
   mip-edge pixels; exact parity preferred.  Potential next experiment after
   measuring pixel deltas/tolerance policy.
4. **Fixed-point/incremental edge+attribute stepping** (deferred): could cut
   per-pixel adds/divisions more, but screen coverage/bilinear weights depend
   on exact `floor`/`ceil`/F32 rounding; risky for exact-hash parity.
5. **Span bulk `Buffer::read_u32s`/`write_u32s` (process depth/color spans as
   lists)** (deferred): promising generic-Buffer acceleration (4 ExtFns per
   span vs 3 per pixel) but needs List/Array conversion and careful handling
   of failed depth/alpha pixels; separate experiment/measurement.
6. **Full-frame checksum sync in benchmark** (rejected for harness): a
   57,600-iteration load loop overflowed hivm's stack; phase gating via
   `dep_zero` salt into pass-filter/loop indices/width plus `stats()` end
   dependencies (same pattern as profile agent) gave reliable frame timings.
7. **Rewrite all fast paths for every filter/state combination** (deferred):
   fast world is specialized for `LINEARMIPLINEAR` world textures and
   default-pipeline state; mip/nearest/linear filter variants, anisotropic
   textures, MatFX/dual/UV, fog, stencil, RGBA target, GS alpha, non-default
   blend factors, `DEPTH_GREATER/EQUAL/ALWAYS`, and alpha funcs other than
   `GREATEREQUAL` still use the improved general path (which also benefits
   from sampler/addr/blend/early-cull/batching changes; actors improved 2.25x
   without a MatFX fast path).
8. **MatFX env / untextured car dedicated fast path** (deferred): car MatFX
   env is ~933 triangles / up to 21k fragments/frame (profile); general path
   improvements already give car+player 2.25x, but a dedicated MatFX env loop
   is the next likely car win.
9. **Material batching via cached fields in `Geometry`** (selected) vs
   per-draw counting sort (rejected): sorting at draw time allocates each
   call for shared instanced geometry; caching at `Geometry::new` costs once
   at load and is amortized across instances/draws.
10. **Skip blend pass at callers** (deferred): adding `has_blend_tri` and
    early return inside `draw_geometry_into` avoids triangle work while
    preserving existing caller API/tests; caller-side `has_blend` gating in
    `draw_atomic_pass` loops could remove the call overhead later.
11. **Tiling/workers/parallel raster** (out of scope): owned by agent #3
    (`slop/VINE_TILED.md`); orthogonal multiplicative next step.
12. **HUD batching / glyph atlas / cache layer** (deferred): HUD is 2.1% of
    baseline frame; immediate fast path already 3.7x faster, but
    `render_indexed_primitive_textured` still builds temporary vertex/index
    arrays per glyph/sprite call.
13. **Bulk omission of alpha channel in mip RGB sampler for non-opaque
    textures** (not done): opaque RGB shortcut covers `alpha_kind==0`; cutout
    and smooth textures still sample alpha (needed for alpha test/blend).

## Limits / caveats

- World opaque fast path relies on `Texture.alpha_kind == 0` meaning opaque
  (all texels alpha 255, per decoder `classify_alpha`/fast DXT contract) plus
  exact vertex alpha 255 check; any ambiguous synthetic
  `from_rgba_blob(..., has_alpha=false, alpha_kind=0)` texture with non-255
  alpha data would not be alpha-tested in the fast path.  Existing tests and
  all in-tree callers satisfy the opaque contract; if a caller needs
  contradictory data, use `alpha_kind 1/2`.
- Simple world lighting path requires directional-only lights, no specular,
  `GEOM_LIGHT|GEOM_PRELIT`, no normals/modulate/MatFX; other geometry uses
  general `shade_vertex` (still has negated-dir reuse and removed redundant
  renormalize).
- Removing the redundant `V3::normalize(world_normal)` inside `shade_vertex`
  was parity-exact on all tested worlds/actors/materials/tests, but is a
  floating-point identity assumption for callers that pass a non-normalized
  `world_normal` through `draw_geometry_into`; all internal callers pass
  normalized normals/face normals.  Documented for future external geometry
  code (can restore normalization if needed).
- Frame timings are host `hivm:bench` wall ms under a busy multi-agent host
  (parallel experiments), so ±5–10% run-to-run variance was observed; all
  comparisons above use same-script baseline/final runs and stable medians.
- Full-scene/actor wall totals include large fixed asset decode (~60–100 s
  world load, ~15 s HUD, ~10–25 s player/car TXD decode) so end-to-end wall
  speedups are lower than frame speedups; per-frame medians are the relevant
  raster metric.
- No pixel tolerance was needed: every benchmark/scene/slice output is
  byte-identical to baseline.
