# ORACLE_PARITY_STATUS — integrated librw oracle/parity baseline

Branch: `exp/librw-oracle3` (base `fd48cb6e`, all subsystems + second-wave
merges).  This is the current regression baseline and reproduction checklist
for the integrated Vine `#librw` core + `#librw::scene` + `#librw::render`
oracle loop.  No files under `vine-city/librw/**`, references, or game assets
were changed/committed; all temp builds/assets live under `/tmp/opencode`.

Cross-links: `slop/ORACLE.md`, `slop/ORACLE_CORPUS.md`,
`vine-city/testbench/librw/README.md`,
`vine-city/experiments/librw-oracle/README.md`.

## Artifacts

- Oracle harnesses/fixtures: `vine-city/testbench/librw/**`
  - scene parity: `scene_render.vi`, `run_scene_parity.py`
  - data dumper/comparator: `vine_librw_dump.vi`, `compare_librw_core.py`
  - render harness: `src/render_capture.cpp`, 3 new fixtures
  - runner/docs: `run_parity.py`, `Makefile`, `README.md`
- Experiment reports: `vine-city/experiments/librw-oracle/`
  - `results/parity_report.json` (full run)
  - `results/scene_parity_report.json` (scene parity detail)
  - `README.md`
- Notes: `slop/ORACLE.md`, `slop/ORACLE_CORPUS.md`, this file.

## Reproduction commands / observed results

Run from worktree root (`/var/home/boris/Projects/worktrees/vine-city/exp-librw-oracle3`):

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
./vine-city/testbench/librw/build.sh all        # or `render`/`dump`
python3 vine-city/testbench/librw/run_parity.py --skip-build
```

Latest full run (`run_parity.py --skip-build`, using the temp build in
`/tmp/opencode/librw-oracle-build`): **exit 0, `summary.ok=true`**.

- **Infernus+wheels data (new `#librw` core dumper)**: **5250/5250 checks**,
  0 mismatches; 12 known-gap fields.  Includes decoded RGBA hashes for all 49
  mip levels, MatFX resolved texture metadata (21 env materials), HAnim frame
  fields, high-level plugin inventory, and exact raw-extension payload hashes
  (135/135 Infernus + 20/20 wheels entries match type/length/version/build/
  FNV-1a64 hash).
- **VC corpus (16 manifest assets → 14 TXD + 12 clump records)**: **27917/27917
  checks**, 0 mismatches; 14 known-gap field names.  All mip levels decoded
  pixel hashes match (Vine core already uses librw `v*255/(31|63)` RGB565
  expansion).  `LODbuildws07` oracle pair dummy-texture artifact remains
  validated and documented.
- **GL3 render oracle scenarios**: **10/10 deterministic + fixture hash
  match** (two runs each; existing 7 fixture hashes unchanged).  New fixtures:
  - `player_skinned_front34`: `0043c702e3704834` (320x240, nonbg 4865)
  - `wmyri_skinned_front34`: `f5e2625bf7755f39` (320x240, nonbg 5119)
  - `synthetic_matfx_env`: `fb6270b9b4cd7797` (160x120, nonbg 8004)
- **`#librw::scene` render parity**: `ok=true`
  - Infernus+wheels vs `librw_render_infernus_wheels_front34.ppm`: scene
    nonbg 12359 / oracle 12359, **IoU 1.0**, **MAE 1.007/channel**,
    **pct>8 5.182%**; passes IoU≥0.99, MAE≤2, pct>8≤8.  Expected known diff:
    GL3 (llvmpipe) vs Vine software filtering/mip/lighting/blend shading.
  - Infernus no-wheels (filtered scene subset) vs raw
    `librw_render_infernus_front34.ppm`: scene nonbg 11983 / oracle 12875,
    **IoU 0.9148**, **MAE 4.8415/channel**, **pct>8 13.534%**; passes IoU≥0.90,
    MAE≤6, pct>8≤16.  Expected known diff: oracle raw includes 6 hidden
    `_dam/_vlo/_lo` atomics + raw unfiltered bounds/camera, while scene applies
    corrected preprocessing/filtered bounds; plus GL3 vs software shading.
  - Scene metadata vs oracle NULL dump: **10/10 checks** (16 textures / 49 mip
    levels dims/sizes/alpha/decoded RGBA hashes, 13 geometries / 2542 verts /
    2025 tris / 44 materials, 6 filtered base + 4 attached wheel atomics,
    21 MatFX env resolutions, 2 default lights, 0 cameras).
  - Scene output hashes:
    - wheels: `fnv1a64=e426810dac0dd8a4`,
      `sha256=8c8d5bc40b64d8b20e0ddf50a35757cd5c6cab2b547bd2c86903296ea0d52b63`
    - no-wheels: `fnv1a64=2fe0caf80c52955e`,
      `sha256=5e87915f5affd8c0d6b092907f2d6a3ff0df773db1c144a3d04200c13440c041`
    - determinism verified separately with
      `python3 vine-city/testbench/librw/run_scene_parity.py --runs 2`
      (~64s; two runs produced identical sha256 for both PPMs + metadata).

Useful fast subsets:

```sh
# No 2.5min corpus (data Infernus + scene + GL3 scenarios; ~40s):
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus
# Scene parity only (~32s; --runs 2 for determinism):
python3 vine-city/testbench/librw/run_scene_parity.py
# Data only:
python3 vine-city/testbench/librw/run_corpus.py --summary-out /tmp/opencode/corpus_summary.json
```

`make parity-fast` wraps `run_parity.py --skip-build --skip-corpus`;
`make scene-parity` wraps the scene runner.

## Fixture hashes (committed GL3 render fixtures)

| fixture | size | fnv1a64 | non-bg / colors | sha256 |
| --- | --- | --- | --- | --- |
| `librw_render_infernus_front34` | 320x240 | `66b46821bd33b6de` | 12875 / 3748 | `e1e3e5b9c3649538d1c8448070ddda37dd19a49725d9e8fe8723c99b4189a4eb` |
| `librw_render_infernus_wheels_front34` | 320x240 | `5214576c650defba` | 12359 / 3164 | `8163fdd13e798d0e365b09a1cc291eb9e7e9fb8bb7150c0d64d0efad378af636` |
| `librw_render_synthetic_alpha` | 160x120 | `96bbf3b4990fb90a` | 5247 / 5 | `cada3b224f15685eb0895627934f50753cd6914f7ba9a1ed06160adaa892c6ab` |
| `librw_render_synthetic_lighting` | 160x120 | `8bf0435cf3fa7889` | 7434 / 4 | `3ca4c673f17b69126aa5220ce444b92e918714d551bcc2c35baaf828ede696d6` |
| `librw_render_synthetic_fog` | 160x120 | `19566968cdf50690` | 6745 / 5 | `2c14e3e01bf5fdabebd265b201dbaa00ef3b312a38b74f15b4564f40eb1440f8` |
| `librw_render_synthetic_mip` | 160x120 | `0fe1c95e256f5b0b` | 9604 / 598 | `ab023f7b1f4a2056b59d390c7105d5c7793942f003fdafbac63c1c51b07c1bef` |
| `librw_render_synthetic_im2d_charset` | 160x120 | `bb842d8a3c057cab` | 5765 / 6 | `1d8c329f7d9502c16c1951aeb1fc8f42e1b0b1e34444245872448c22b7d07b9b` |
| `librw_render_synthetic_matfx_env` (new) | 160x120 | `fb6270b9b4cd7797` | 8004 / 4 | `b28aa30ca73725e225713f45c7d5eb3ca74d0970b85218d192f607f091a08ba6` |
| `librw_render_player_skinned_front34` (new) | 320x240 | `0043c702e3704834` | 4865 / 4097 | `4773ce8371c3040d1976c203d95ade2a8dde72cca5798bcb627e8a486266ae5d` |
| `librw_render_wmyri_skinned_front34` (new) | 320x240 | `f5e2625bf7755f39` | 5119 / 3374 | `1790bbe66787599741b69d554b55782e864a69f7f4637219915f143d6a051370` |

Synthetic MatFX env panel expected RGB values are in its fixture JSON:
ENVMAP `(128,96,64)`; DUAL `(40,80,40)` and UVTRANSFORM `(80,40,80)` are the
documented librw GL3 default-shader fallbacks (GL3 matfx implements ENVMAP
only).

## Known dumper gaps (14 corpus / 12 Infernus fields)

`atomic.bounding_spheres`, `atomic.pipeline`, `cameras`, `lights`,
`decoded.unique_rgba`, `frame.children_object_list`,
`geometry.mesh.serial_num` (librw runtime counter, not stream data),
`material.ref_count`, `skin.rle_data` (present for peds),
`texture.raw_stride`, `texture.ref_count`, `texture.user_data`,
`texture.raw_extensions`, and `txd.pair_dummy_textures` (LODbuildws07 oracle
pair artifact).  UVAnim/UserData/2dfx/extra-color/collision payloads are not
present in the selected VC corpus; the comparator records them as gaps if
encountered, and core/wire parse/write paths are covered by
`librw-plugins`/`librw-wire` tests.

## Limitations / caveats

- Cross-backend pixel parity is not byte-exact (GL3 llvmpipe vs Vine software
  rasterizer); scene parity is tolerance-based with exact coverage for
  corrected wheels and documented raw-vs-filtered known diff for no-wheels.
- Skinned ped fixtures render bind pose (identity bone matrices); no HAnim
  animation is applied in GL3 or scene renders.  HAnim hierarchy data parity
  is checked in the data oracle.
- librw GL3 MatFX supports ENVMAP only; DUAL/UVTRANSFORM semantics are tested
  against expected Vine renderer pixels in `experiments/librw-render2`, while
  the GL3 fixture documents fallback behavior.
- Scene render costs ~32s for the two 320x240 renders (single default run);
  full corpus dump ~2.5min.  No host acceleration or shared mutable state was
  added; `vine-city/librw/**` untouched.
