# REVC_RASTER_FAST — opt-in fast software raster mode in Vine

Status: **prototype implemented, tested and benchmarked** on branch
`exp/revc-raster-fast` (based on `exp/revc-perf-raster` @ `777bbe21`, which
already has single-thread RenderWare rasterizer fast paths).  Worktree:
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-raster-fast`.

Cross-links: `slop/REVC_RENDER_PERF.md` (experiment matrix),
`slop/REVC_RENDER_PERF_RASTER.md` (prior canonical fast paths / parity),
`slop/REVC_RENDER_PERF_MEMORY.md` / `slop/REVC_MEMORY_ARCH.md` (heap and
Buffer/Blob constraints), `slop/TILED.md`, `slop/VINE_TILED.md` (future
worker/tiling path, orthogonal), `slop/LIBRW_RENDER.md` (renderer API).

## Goal / outcome

Goal: prototype an **opt-in** fast mode for the hot per-fragment/per-span hot
path of the software rasterizer (currently perspective divide + per-pixel
derivative/LOD `sqrt`/`ln` + 8-tap trilinear mip lookup + F32 modulate/blend).
Canonical mode remains the default and unchanged so parity tests still pass.

Implemented on `#librw::render` (`vine-city/librw/render/render.vi`):

- `Device` gained a `fast_raster: Bool` field (default **false**), plus
  `.with_fast_raster(enabled)`, `.set_fast_raster(enabled)`,
  `.is_fast_raster()`; `with_rgba_target` preserves the flag.
  `PassSetup` carries `fast_raster` into rasterization.  Only the existing
  textured 3D world fast-path dispatch (`rasterize_fast_world`, non-RGBA target,
  no MatFX/fog/stencil/UV-anim/GS-alpha, `LINEARMIPLINEAR` texture, fast
  blend/alpha-test states) switches to the new
  `rasterize_fast_world_fast`; every other state/path still runs canonical
  code unchanged (including RGBA targets, which fall back byte-identically).
- Fast path (`rasterize_fast_world_fast`) includes:
  1. **Per-triangle mip LOD computed once** at the triangle's screen-space
     centroid using the existing perspective-correct derivative formula and
     `compute_lod` (`sqrt`/`ln` once per triangle, not per fragment), then
     `select_mip_level` picks one mip level for the triangle.
  2. **Nearest / mip-nearest sampling**: one texel load per fragment from the
     selected mip level, with power-of-two WRAP bitmask fast path and
     `fetch_texel_level` fallback preserving CLAMP/MIRROR/BORDER addressing.
  3. **Perspective-correct setup then chunked affine stepping**: `iw/uw/vw`
     (and color `rw/gw/bw/aw`) are exactly interpolated per span; every 8-pixel
     chunk evaluates one reciprocal `1/iw` and perspective-correct UV/color
     values + derivatives at the chunk start, then steps UV/color/z linearly
     across the 8 pixels.  One reciprocal per 8 pixels instead of 3 divisions
     per pixel; UV/color tangent approximation inside the chunk.
  4. **Early-Z**: depth is clamped/quantized, loaded and compared **before**
     texture fetch, color modulate, alpha test and blend; failed fragments skip
     all texture/color work and depth writes.  (Stats attribution changes:
     `fragments_depth_failed` now counts fragments that might previously have
     been counted as `fragments_alpha_failed`; passed/written/coverage semantics
     preserved.)
  5. **Integer/SWAR fragment math**: `mul255_round` integer modulate for
     vertex/texture RGB and alpha (exact round(a*b/255) for all 0..255 inputs),
     and `swar_blend_rgb` packed 16-bit-lane RGB alpha blend on legacy
     `0x00RRGGBB` target words (R/B in two packed lanes, G in a second lane;
     divides both lanes by 255 with shifts, no F32 math).  RGB888 target format
     and depth 24-bit quantization are unchanged.  `const_*` and opaque-material
     shortcuts from the canonical fast world path are retained.
- Intentional quality differences vs canonical trilinear/bilinear mode:
  single-texel nearest sampling (aliasing at magnification), one mip level per
  triangle (mip banding/blockiness, especially on large perspective surfaces
  where LOD varies across the triangle), and chunk-local affine UV/color
  stepping.  See measured deltas below.  Depth coverage rules, alpha test
  thresholds, blend factors/order, addressing modes and target pixel layout are
  preserved (except cutout coverage changes naturally follow from nearest
  texture sampling near alpha edges); blend is integer-rounded within 1 LSB of
  canonical on tested colors.

## Files changed / added

- `vine-city/librw/render/render.vi` (+~338 lines): Device/PassSetup option
  wiring and `rasterize_fast_world_fast` + integer/SWAR/sampling helpers.
- `vine-city/experiments/revc-raster-fast/`:
  - `README.md`, `run_fast_bench.py`, `run_toggle.py`, `run_tests_fast.py`
  - `bench_scene.vi` / `bench_scene_fast.vi`, `bench_quick.vi` /
    `bench_quick_fast.vi` (copies of existing real-asset harness scripts with
    fast flag on the `_fast` side)
  - `bench_scene_toggle.vi`, `bench_quick_toggle.vi` (same-process alternating
    canonical/fast per frame for clean timing)
  - `tests_fast.vi` (synthetic fast-mode semantics test)
  - `out/` selected small summary/raw/log files from the final runs.
- `slop/REVC_RASTER_FAST.md` (this note; also copied to the main workspace
  `slop/`).

## Correctness / tests

All canonical tests still pass (default `fast_raster=false`, canonical code
path unchanged; canonical benchmark PPMs keep their prior SHA-256 hashes):

- `python3 vine-city/experiments/librw-render/run_tests.py`: **64/64 PASS**.
- `python3 vine-city/experiments/librw-render2/run_tests.py`: **40/40 PASS**.
- `python3 vine-city/experiments/librw-render/run_bench.py`: canonical
  verification **True**, `tris=108 clipped=12 frags=111174 passed=98946
  wrote=98946`, median 276.81 ms/frame.
- `python3 vine-city/experiments/librw-scene/run.py`: **84/84 PASS**.
- `revc-slice/tests_core.vi`: `ALL_REVC_CORE_TESTS ok=true`.
- `revc-slice/tests_hud.vi`: `ALL_REVC_HUD_TESTS ok=true`.
- `revc-slice/tests_assets.vi`: `ALL_REVC_ASSET_TESTS ok=true`.
- `revc-slice/slice.vi`: `ALL_REVC_SLICE ok=true`, state hash `1848565296`,
  bounded run 2m6.6s; `revc-slice/verify.py`: **45/45 PASS** (golden hash
  `1848565296`).
- `cargo test --release --workspace`: all workspace tests/doctests PASS.
- New synthetic fast-mode test `run_tests_fast.py` / `tests_fast.vi`: **PASS**
  (`ALL_FAST_RASTER_TESTS ok=true`), covering: default off/on/set toggle;
  RGB888 high byte zero; nearest quadrant/primary sampling + depth equality
  with canonical on a 2x2 texture; WRAP repetition and CLAMP edges; early-Z
  far-then-near then rejected-far-again color/depth correctness; alpha test
  cutout (background left, green right, matches canonical); smooth-alpha SWAR
  blend `(50,0,100)` vs canonical `(50,0,100)`; RGBA-target canonical fallback
  byte-identical with alpha 255 preserved.
- Benchmark PPMs are deterministic across repeated runs:
  - canonical benchmark scene `2fe44227ab4cf6c5789f31e25496778b8d5a0c66c117779a29b1c42989083f92`
    (matches previously checked-in reference)
  - fast benchmark scene `f94e11e340245647ac47a6f3badecd5d4ac72043eb63b555e1950bee0c035cb7`
    (also identical to the toggle script's final fast frame)
  - canonical quick `0023c2c40fe88ce570b1a3412a44871db0f58e58e9bc376b2dd50aed58a33a32`
  - fast quick `67cc20d3039e06ab44432a36ed73105e95275e087591180f887fc1ba662fbd0e`
- Fast-mode stats delta on `bench_scene` (3 timed frames + warm-up still same
  geometry coverage): canonical
  `tris=40062 ... frags=196590 passed=151890 depth_fail=18660 alpha_fail=26040
  wrote=151890 blend=23712`; fast
  `tris=40062 ... frags=196590 passed=148767 depth_fail=18873 alpha_fail=28950
  wrote=148767 blend=20142`.  Depth-first ordering reattributes some
  depth+alpha failures to depth; nearest sampling changes cutout/smooth alpha
  edge coverage slightly (`wrote` -1.0%).

## Benchmarks (320x180, release `hivm`, same host)

`bench_quick` = 3 Littleha instances (718 tris, ~4.13k fragments/frame);
`bench_scene` = 61-instance Littleha exterior (13,092 tris, ~65.5k
fragments/frame) + real HUD sprites/fonts.  Same session, release host binary
built private via `cargo build -q --release --bin hivm`.

Primary frame timings use **same-process alternating frames**
(`bench_*_toggle.vi`, canonical even frame ids, fast odd ids) to remove
cross-process host-load drift.  Repeated separate-process runs showed ±5–10%
host variance (e.g. scene canonical frames 4.4–5.7 s depending on host load),
so separate-process medians are not reliable alone.

| workload (320x180) | canonical median ms/frame | fast median ms/frame | speedup (median / mean) |
|---|---:|---:|---:|
| `bench_quick` (toggle, 4 frames/mode) | 311.107 | 294.044 | **1.058x / 1.053x** |
| `bench_scene` (toggle, 3 frames/mode) | 4617.670 | 4305.299 | **1.073x / 1.066x** |

Toggle raw frame lists:
- quick canon `[312.257, 300.463, 326.221, 309.957]`, fast
  `[282.317, 315.475, 293.446, 294.643]`.
- scene canon `[4555.166, 4617.670, 4695.829]`, fast
  `[4297.383, 4405.993, 4305.299]`.

Separate-process interaction/heap metrics (same loaded world, 3 timed frames +
warm-up in scene / 5 timed frames + warm-up in quick; loader-only probe
numbers from a local ad-hoc early-exit copy of the same scripts):

| workload | canonical interactions_total | fast interactions_total | frame interactions canonical → fast | extrinsic/frame canonical → fast | heap peak |
|---|---:|---:|---:|---:|---:|
| `bench_quick` | 248,291,495 | 243,746,462 | 8.164M → 7.407M (**-9.3%**) | 1.525M → 1.196M (**-21.6%**) | 23,435,744 B both |
| `bench_scene` | 1,852,474,034 | 1,792,233,025 | 120.72M → 105.66M (**-12.5%**) | 25.21M → 18.68M (**-25.9%**) | 1,757,457,168 B both |

Per-frame interaction numbers subtract the constant loader probe totals
(quick loader 199,306,312 / extrinsic 55,128,768; scene loader 1,369,581,246 /
extrinsic 397,540,247) and divide by rendered frames (warm-up + timed, 6 for
quick / 4 for scene).  Interaction savings are real but wall speedup is lower
because a large share of saved interactions are cheap reduction steps
(annihilate/copy/erase/graft) and because vertex/triangle setup + other work
now dominates the remaining frame; on quick the saved fragment work is a
larger fraction of frame interaction time.

## Quality delta vs canonical (320x180, PPM P6 RGB)

| workload | differing pixels | % pixels differing | mean abs diff (all channels) | mean abs diff (differing pixels) | max channel diff | PSNR |
|---|---:|---:|---:|---:|---:|---:|
| `bench_quick` | 2,507 / 57,600 | 4.352% | 0.164 | 4.435 | 66 | **45.399 dB** |
| `bench_scene` | 32,902 / 57,600 | 57.122% | 3.808 | 7.514 | 209 | **26.921 dB** |

Interpretation: quick textures are all single-level, so nearest vs bilinear
only changes high-frequency texture detail (small mean diff / high PSNR).
Scene includes 18 multi-level textures used on large perspective surfaces;
one mip level per triangle + nearest texel causes visible aliasing/mip banding
(large per-pixel differences especially near mip/texel boundaries).  This is
an **opt-in quality/perf mode**, not the default; a bilinear-on-chosen-mip
quality variant would cost 4 texel loads and improve scene PSNR substantially
(deferred follow-up).

## Alternatives considered (including rejected/deferred)

1. **Per-pixel LOD/trilinear (keep canonical)** — exact quality but requires
   `sqrt`/`ln` + 8 texel loads per fragment; this experiment's target cost.
   Rejected for fast mode; retained as default canonical path.
2. **Per-triangle LOD with bilinear texture fetch** (not selected):
   improves texture minification/magnification quality versus nearest (4
   loads vs 1), but leaves 4x texel traffic.  Deferred as a quality-preset
   between canonical and fast.
3. **True per-fragment perspective EWA/anisotropic LOD** — best quality but
   far more ops; out of scope.
4. **Affine UV across whole triangle** (rejected): only one divide per
   triangle, but strong perspective distortion on large ground/wall triangles
   and changes UV semantics more than chunked stepping.  Chunked 8px stepping
   keeps perspective-correct chunk anchors.
5. **Per-pixel perspective-correct UV stepping** (canonical/rejected): keeps
   exact UVs but needs divide/reciprocal per pixel; no interaction savings.
6. **16px vs 8px chunk size** (deferred): larger chunks halve per-chunk
   reciprocal count but increase affine UV/color error; 8 was chosen as a
   conservative initial value.  Parameterizing and measuring 4/8/16 is a cheap
   next experiment.
7. **Fixed-point UV/fixed-point color stepping** (not selected): could replace
   F32 adds with integer adds/casts, but risks subtle UV rounding / span edge
   differences and only modest further ops savings; chunked F32 stepping was
   simpler and kept outputs within quality budget.
8. **Early-Z before texture/color** (selected): safe for covered state set
   (no stencil/rgba/gs-alpha/fog); rejected ordering change for canonical mode
   because stats/ordering differences and canonical tests expect exact canonical
   stats/behavior.  Coarse front-to-back world ordering not implemented
   (deferred; instance order is scene/loader level and depth-fail fraction at
   320x180 is ~9.5% of fragments, so limited upside here; more valuable in
   tiled/fill-heavy renderers).
9. **SWAR packed RGB modulate** (considered): texture modulates each channel
   by a different per-vertex color; two-lane SWAR multiply needs different
   factors per lane and loses its advantage.  Used integer `mul255_round`
   per channel instead; SWAR packed blend selected because alpha is common
   across RGB.  SWAR fog/blend variants deferred (fast path currently excludes
   fog; fog-enabled world still uses canonical general path).
10. **Lookup-table modulate/blend** (rejected): would need extra immutable
    Buffer/Blob table and indexed loads per channel; not clearly cheaper than
    integer mul/shift and adds memory footprint.
11. **Put the flag in `RenderState`** (rejected): it is a device/rasterizer
    mode, not a RenderWare render-state enum; `Device` keeps public RW state
    API and tests unchanged.  A convenience `scene::RenderOptions` field could
    be added later, not needed for opt-in benchmark path.
12. **Apply fast mode to all paths immediately** (deferred): fast path is
    specialized to the common textured non-RGBA LINEARMIPLINEAR world path.
    Untextured/screen-space HUD, MatFX/dual/UV transforms, fog, stencil,
    RGBA target, anisotropic textures, non-default blend factors and general
    fallback still use canonical code.  Extending fast sampling to MatFX
    actors / general path is a natural follow-up.
13. **Per-fragment bulk Buffer span reads/writes** (deferred): could batch
    depth/color words per 8-16px chunk via generic Buffer list read/write to
    cut extrinsic count further, but changes Buffer access patterns and needs
    careful masking of failed depth/alpha pixels; separate experiment.
14. **Tile/worker parallelism** (out of scope): owned by `VINE_TILED.md`
    workstream; fast mode is single-threaded and orthogonal.

## Limits / caveats / next steps

- Fast mode intentionally trades image quality for speed; scene quality is
  visibly 26.9 dB PSNR vs canonical at 320x180.  Use only when opted in; keep
  canonical for screenshots/parity/golden references.
- Fast path covers ~85% of scene fragments (the remaining ~15% are HUD
  screen-space and other non-matching states) and ~76% of quick fragments
  (remaining are untextured / non-fast-world triangles).  Extending the same
  primitives to screen/HUD or general/MatFX paths could capture the rest.
- At 320x180 the world workload is largely triangle-setup/vertex-shading
  bound after prior raster fast paths; fast fragment mode saves 9–13% of frame
  interactions and 25–26% of frame extrinsics, yielding 1.05–1.07x wall
  speedup.  Fill-heavy/higher-resolution/tiled workloads should benefit more
  proportionally; triangle setup/lighting/clip fast paths are the next
  bottleneck to attack.
- Early-Z reorders depth vs alpha-test accounting; `fragments_depth_failed` /
  `fragments_alpha_failed` counts differ from canonical under fast mode
  (coverage/color/depth outcomes preserved), so don't compare those stats
  strictly across modes.
- Mip selection LOD is evaluated at the triangle centroid; large triangles
  spanning a big depth range can pick a mip that is too coarse near the camera
  or too fine far away.  A per-vertex/edge min/max LOD or screen-space
  derivative heuristic could improve quality cheaply (follow-up).
- Fast mode assumes RGB888 legacy target (RGBA target falls back to canonical);
  fast mode also requires the existing `rasterize_fast_world` state gate.
- Host timing variance is substantial on a shared multi-agent machine; use
  `run_toggle.py` or repeated paired runs.  Separate-process wall times include
  large fixed asset parsing/streaming; per-frame medians are the raster metric.
- No host/native rasterizer or GPU used; all fast logic is Vine over generic
  linear Buffer/Blob memory; references were read-only.

## Exact commands used

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm

python3 vine-city/experiments/revc-raster-fast/run_tests_fast.py

python3 vine-city/experiments/revc-raster-fast/run_fast_bench.py \
  --tag canon2 --mode canon --only bench_scene
python3 vine-city/experiments/revc-raster-fast/run_fast_bench.py \
  --tag fast4 --mode fast --only bench_scene --compare canon2
python3 vine-city/experiments/revc-raster-fast/run_fast_bench.py \
  --tag canon3 --mode canon --only bench_quick
python3 vine-city/experiments/revc-raster-fast/run_fast_bench.py \
  --tag fast3 --mode fast --only bench_quick --compare canon3

python3 vine-city/experiments/revc-raster-fast/run_toggle.py \
  --only bench_quick --tag toggle_quick
python3 vine-city/experiments/revc-raster-fast/run_toggle.py \
  --only bench_scene --tag toggle_scene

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
