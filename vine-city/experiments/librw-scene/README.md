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
- `plugins_synth.vi` — synthetic plugin/scene tests: parses/writes a synthetic
  DFF+XTD-less texture set with MatFX DUAL material + embedded dual texture,
  UVAnim dictionary/material + time sampling, extra colours fallback/prelit,
  UserData/2dfx/Breakable/Collision/NativeData/VertexFormat metadata, parsed
  DFF point light + perspective camera, RGBA target option; plus synthetic
  Skin new/old format, legacy atomic Skin, BinMesh-only fallback and HAnim
  animation pixel-change tests; plus a one-geometry/three-material mixed
  env+dual+plain DFF proving per-material MatFX batches (`plugins_mixed.ppm`).
  Writes `out/plugins_synth*.ppm/.json/.log` and `out/plugins_mixed.ppm`.
- `per_material.vi` — renderer-level per-material MatFX/UVAnim tests: one
  geometry with six material batches and conflicting atomic MatFX verifying
  per-material env applyLight/envColor/coefficient/useMatColor/dual/plain/UV
  transform, fbAlpha and env matrices; combined skin+MatFX skinned quad.
  Writes `out/per_material*.ppm/.json/.log`.
- `skin.vi` — real skinned ped (`/tmp/opencode/librw_corpus/player.*`):
  Skin 24-bone palette + HAnim 25-frame/24-node rig load, bind-pose render,
  reconstructed bind local keyframes with one bone moved, animation render
  pixel diff; writes `out/skin_player_{static,anim}.ppm` and
  `out/skin_player.json`.
- `tests.vi` — scene/mip/material/camera tests: counts/preprocessing, real
  mip chain count/dims/sizes/offsets/hash verification on the assembled
  renderer `Texture` data, mip sampling offsets, filter/address/alpha
  mapping, material/BinMesh batch metadata, missing UV/normal conversion,
  RW camera chunk parsing and explicit camera helpers.
- `run.py` — runs `tests.vi`, `infernus.vi`, `smoke.vi`, `per_material.vi`,
  `plugins_synth.vi`, `skin.vi` and calls `verify.py`; writes `run.log` and
  `out/{tests,infernus,smoke,per_material,plugins_synth,skin}.log`.
- `verify.py` — independent Python verification: scene metadata vs
  `vine-city/testbench/librw/fixtures/librw_oracle_infernus_wheels.json`
  (all 16 textures / 49 levels hashes/sizes/dims/alpha, geometry/material/
  MatFX/BinMesh batch metadata, visible-atomics/bounds), PPM comparisons
  (IoU/MAE/coverage/bbox/unique colors), smoke output checks, and import
  check confirming `infernus.vi` uses only new librw/core/scene/render
  modules; wheel/oracle bbox/IoU/MAE; plugin/skin synthetic and player skin
  anim diffs.  Writes `out/infernus_comparison.json`,
  `out/render_parity.json`, and `out/verification.json`.
- `out/` — rendered PPMs, metadata/comparison/verification JSON and logs.

## Reproduce

From the worktree root:

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-scene/run.py
```

## Results (latest run, 84/84 checks pass)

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
  front34.ppm`: non-bg IoU `0.9148`, MAE `4.7886`/channel, 16.8% pixels any
  diff (oracle is raw unprocessed clump with hidden atomics/full camera
  bounds and GL3 raster/mips; Vine side is corrected filtered clump with
  real TXD mips + per-material MatFX camera env matrix + env mip LOD).
- Wheels-only: 2,443 non-background pixels, bbox `[93,96,249,187]`; full
  coverage mask equals body ∪ wheels-only exactly.
- Smoke: admiral (7 tex/24 geom/12 atomics, 3,001 non-bg px), banshee
  (6/16/8, 2,765), player (1 texture with 9 mip levels/1/1, 1,219) all load
  and render with 0 unresolved texture refs.

Limitations: single generic renderer target/state path; per-material
MatFX/UVAnim/dual/env state is carried on `render::Material` overrides
(atomic `MatFX` remains legacy fallback; scene atomics carry neutral fallback),
env sampling keeps the direct V convention (GL3 1-v flip measured worse) while
using derivative mip LOD; skinning/animation rigs are explicit-time APIs with
combined skin+per-material-MatFX supported in draw; RGB888 destination target
has no alpha channel; TXD platforms without core decode fall back to a 1×1
placeholder (not exercised by PC assets); see `slop/LIBRW_SCENE.md` for
API/alternatives.


## Plugin / skin / UVAnim / camera-light integration (third wave)

- `#librw::scene` now parses through `plugins::wire::parse_clump_with_plugins_uv`
  / `resolve_clump_plugins`; new `scene/rig.vi` builds HAnim rigs, Skin bone
  palettes, and UVAnim bindings from typed records.  `Scene` records rigs,
  skin bindings, UVAnim bindings and plugin metadata (also in report JSON).
- Third-wave tests then: `run.py` **66/66 PASS**; current fourth-wave run
  **84/84 PASS** (`out/verification.json ok=true`):
  - synthetic MatFX DUAL outputs blue quad `(0,0,255)` for 1444 pixels while
    UVAnim linear UV translation changes 1444 pixels on the separate UV quad;
    `scene_advance_uvanim` updates atomic MatFX `uv_base/uv_dual`; parsed DFF
    point light (radius 30, color .25/.5/.75) and perspective camera
    (near .5/far 100/fog 50) are used by scene (1 light/1 camera, no default);
    extra colours populate prelit white vertices; UserData/2dfx/Breakable/
    Collision/NativeData/VertexFormat metadata exposed; RGBA target option
    renders matching 160x120 output.
  - synthetic Skin new/old geometry plugins, legacy atomic Skin and HAnim
    hierarchy render and animate (BinMesh-only triangle fallback used for the
    synthetic geometry; animation changes 1900 pixels).
  - real `player.dff` loads 1 rig, 1 skin binding, 24-bone palette, 25 HAnim
    frame entries; static render 1364 written pixels; bind-local reconstructed
    animation moving one bone changes 2374 pixels (`skin_player.json`).
  - Infernus+wheels vs corrected `librw_render_infernus_wheels_front34.ppm`:
    bbox `[91,82,268,201]` matches, non-bg 12359 vs 12359, IoU **1.0**,
    MAE **0.8856**/channel (was 1.0173); body-only oracle IoU 0.9148/MAE
    4.7886 (was 4.8423).

## Per-material MatFX / UVAnim parity (fourth wave, `exp/librw-scene4`)

- Per-material `render::Material` overrides (`matfx`, `pipeline`) replace
  first-material/atomic-global MatFX in scene draw: env
  coefficient/fbAlpha/envColor/useMatColor/applyLight/envMatrix, dual
  texture/blends and UVAnim transforms are all per triangle material batch.
  `scene_advance_uvanim` updates the bound material's UV matrices and
  `world_for_camera` refreshes camera-relative env matrices per material;
  skin pipelines combine with per-material MatFX.
- Env sampling uses derivative-based mip LOD (and anisotropy when present);
  envColor formula fixed to match gl3 (`max(preMaterialLit, clamp) * envColor`);
  V flip rejected after measurement (worse oracle MAE).
- Mixed scene test `plugins_synth.vi`: one geometry with env/dual/plain
  materials renders exact `(0,0,90)`, `(0,180,0)`, `(180,0,0)` panels.
- Renderer test `per_material.vi`: per-material env fields, dual, plain,
  UV transform, fbAlpha, env matrix, and combined skin+MatFX pass.
- Full checks: `run.py` **84/84**, render **64/64**, render2 **40/40**,
  caps-scene **26/26**, engine **61/61**, oracle scene parity `ok=true`
  (wheels IoU 1.0 / MAE 0.8753, body IoU 0.9148 / MAE 4.7881), canonical
  bench golden byte-identical.
