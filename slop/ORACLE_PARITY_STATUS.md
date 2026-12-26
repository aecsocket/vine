# ORACLE_PARITY_STATUS — integrated librw oracle/parity baseline

Branch: `exp/librw-oracle4` (base `c58abe3b`, all subsystems + prior oracle
waves).  This is the current regression baseline and reproduction checklist
for the integrated Vine `#librw` core + `#librw::scene` + `#librw::render`
oracle loop.  No files under `vine-city/librw/**`, references, or game assets
were changed/committed; all temp builds/assets live under `/tmp/opencode`.

Cross-links: `slop/ORACLE.md`, `slop/ORACLE_CORPUS.md`,
`vine-city/testbench/librw/README.md`,
`vine-city/experiments/librw-oracle/README.md`.

## Artifacts

- Oracle harnesses/fixtures: `vine-city/testbench/librw/**`
  - scene parity: `scene_render.vi` (`render_scene_pair`,
    `render_infernus_mode`, `render_scene_asset`), `run_scene_parity.py`
    (11 renders, parallel `--workers`, per-asset metadata checks)
  - data dumper/comparator: `vine_librw_dump.vi`, `compare_librw_core.py`
  - render harness: `src/render_capture.cpp` (model/corpus/synthetic
    scenarios + atomics/texture-dummy/geometry/bounds metadata), 17 fixtures
  - runner/docs: `run_parity.py`, `Makefile`, `README.md`
- Experiment reports: `vine-city/experiments/librw-oracle/`
  - `results/parity_report.json` (full run)
  - `results/scene_parity_report.json` (11 scene renders + metadata detail)
  - `README.md`
- Notes: `slop/ORACLE.md`, `slop/ORACLE_CORPUS.md`, this file.

## Reproduction commands / observed results

Run from worktree root (`/var/home/boris/Projects/worktrees/vine-city/exp-librw-oracle4`):

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
./vine-city/testbench/librw/build.sh all        # or `render`/`dump`
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus
python3 vine-city/testbench/librw/run_scene_parity.py --runs 2
```

`run_parity.py --skip-build --skip-corpus` (uses temp build in
`/tmp/opencode/librw-oracle-build` and existing corpus summary) → **exit 0,
`summary.ok=true`**; scene parity ~40s with 4 parallel workers; render
scenarios 17/17 deterministic and fixture-matching.

- **Infernus+wheels data (new `#librw` core dumper)**: **5250/5250 checks**,
  0 mismatches; 12 known-gap fields.  Includes decoded RGBA hashes for all 49
  mip levels, MatFX resolved texture metadata (21 env materials), HAnim frame
  fields, high-level plugin inventory, and exact raw-extension payload hashes
  (135/135 Infernus + 20/20 wheels entries match type/length/version/build/
  FNV-1a64 hash).
- **VC corpus data (16 manifest assets → 14 TXD + 12 clump records)**:
  **27917/27917 checks**, 0 mismatches; 14 known-gap field names.  All mip
  levels decoded pixel hashes match (Vine core already uses librw
  `v*255/(31|63)` RGB565 expansion).  `LODbuildws07` oracle pair
  dummy-texture artifact remains validated and documented.
- **GL3 render oracle scenarios**: **17/17 deterministic + fixture hash
  match** (two runs each; existing 10 PPM hashes unchanged, only model JSON
  metadata expanded with new accounting fields).  New corpus fixtures from
  manifest/IMG extraction:
  - `admiral_front34` (`b3ef9ea47fcfbe1b`, 11997 non-bg, 3013 colors) and
    `admiral_raw_front34` (`eff6c5fa092161e8`, 12982 / 2753): filtered hides
    12 `_dam/_vlo/_lo` atomics (24→12);
  - `banshee_front34` (`db1e48dff85cd5d4`, 11036 / 2117) and
    `banshee_raw_front34` (`2228102487e65513`, 11440 / 2150): filtered hides
    8 atomics (16→8);
  - `lh_haiblockc1_front34` (`0818416aeba0f202`, 5482 / 3382; 11 TXD textures,
    51 materials);
  - `gf_clubhouse1_front34` (`6c77c60fb1399826`, 9460 / 3479; paired with
    `golf_clubhouse1.txd`, 19 textures/11 materials);
  - `LODbuildws07_front34` (`356207fd114cbeb7`, 26100 / 2; 29 real + 3 dummy
    TXD textures, 3 missing material refs, GL3 draws dummy materials black).
- **`#librw::scene` render parity** (`scene_parity_report.json`): **ok=true**,
  **11 renders** (Infernus pair + 9 corpus asset scenarios), deterministic
  across `--runs 2` (all render/metadata sha256 identical; parallel tasks
  deterministic):

| scene render | non-bg scene/oracle | IoU | MAE/ch | pct>8 | metadata |
| --- | --- | --- | --- | --- | --- |
| `infernus_wheels_front34` | 12359 / 12359 | 1.0 | 1.007 | 5.182% | 10/10 oracle |
| `infernus_nowheels_front34` | 11983 / 12875 | 0.9148 | 4.8415 | 13.534% | 10/10 oracle |
| `admiral_front34` (filtered) | 11997 / 11997 | 1.0 | 0.7926 | 3.016% | 8/8 GL3 |
| `admiral_raw_front34` | 12982 / 12982 | 1.0 | 0.2976 | 1.064% | 8/8 GL3 |
| `banshee_front34` (filtered) | 11036 / 11036 | 1.0 | 0.2171 | 0.961% | 8/8 GL3 |
| `banshee_raw_front34` | 11440 / 11440 | 1.0 | 0.1496 | 0.444% | 8/8 GL3 |
| `player_skinned_front34` | 4872 / 4865 | 0.9973 | 0.0945 | 0.094% | 9/9 GL3 |
| `wmyri_skinned_front34` | 5124 / 5119 | 0.9979 | 0.0725 | 0.055% | 9/9 GL3 |
| `lh_haiblockc1_front34` | 5482 / 5482 | 1.0 | 2.4939 | 6.314% | 8/8 GL3 |
| `gf_clubhouse1_front34` | 9460 / 9460 | 1.0 | 7.8485 | 12.227% | 8/8 GL3 |
| `LODbuildws07_front34` | 26100 / 26100 | 1.0 | 67.8238 | 33.984% | 8/8 GL3 |

Scene output hashes (`scene_*.ppm`):
- Infernus wheels `fnv1a64=e426810dac0dd8a4`,
  `sha256=8c8d5bc40b64d8b20e0ddf50a35757cd5c6cab2b547bd2c86903296ea0d52b63`;
  no-wheels `fnv1a64=2fe0caf80c52955e`,
  `sha256=5e87915f5affd8c0d6b092907f2d6a3ff0df773db1c144a3d04200c13440c041`.
- `admiral` `188fcfcb30b8ccc4` (filtered) / `5384759172b22866` (raw)
- `banshee` `763bb66dba7b4056` (filtered) / `48d0467c4ce0dd84` (raw)
- `player` `d8c8a8e2668994f1`, `wmyri` `a620f7bb8fdbe75d`
- `lh_haiblockc1` `78e1126ecb2e4784`, `gf_clubhouse1` `ed4ce521e25fce08`
- `LODbuildws07` `253827ae8b1e4f09`

Per-asset scene metadata checks compare against GL3 fixture metadata:
atomics rendered, hidden atomics filtered, real TXD textures (excluding dummy
textures), unresolved/dummy material texture refs, unique used geometry/
material/vertex/triangle totals, bounds center/radius, skin atomics + rigs
presence, wheels attached (8/8; 9/9 peds).  Infernus metadata against oracle
NULL dump remains 10/10 (16 textures/49 mip levels decoded RGBA hashes, 13
geometries / 2542 vertices / 2025 triangles / 44 materials, filtered base + 4
wheel atomics, 21 MatFX env resolutions, 2 default lights, no cameras).

Useful fast subsets:

```sh
# No 2.5min corpus (data Infernus + 17 GL3 captures + 11 scene renders; ~1min):
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus
# Scene parity only (~40s; --runs 2 for determinism across parallel outputs):
python3 vine-city/testbench/librw/run_scene_parity.py
python3 vine-city/testbench/librw/run_scene_parity.py --runs 2
python3 vine-city/testbench/librw/run_scene_parity.py --skip-assets  # Infernus only
# Data only:
python3 vine-city/testbench/librw/run_corpus.py --summary-out /tmp/opencode/corpus_summary.json
# Recapture GL3 fixtures (existing PPM hashes unchanged):
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus --skip-scene --update-fixtures
```

`make parity-fast` wraps `run_parity.py --skip-build --skip-corpus`;
`make scene-parity` / `make scene-parity-determinism` wrap scene parity;
`make update-fixtures` recaptures fixtures.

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
| `librw_render_synthetic_matfx_env` | 160x120 | `fb6270b9b4cd7797` | 8004 / 4 | `b28aa30ca73725e225713f45c7d5eb3ca74d0970b85218d192f607f091a08ba6` |
| `librw_render_player_skinned_front34` | 320x240 | `0043c702e3704834` | 4865 / 4097 | `4773ce8371c3040d1976c203d95ade2a8dde72cca5798bcb627e8a486266ae5d` |
| `librw_render_wmyri_skinned_front34` | 320x240 | `f5e2625bf7755f39` | 5119 / 3374 | `1790bbe66787599741b69d554b55782e864a69f7f4637219915f143d6a051370` |
| `librw_render_admiral_front34` (new) | 320x240 | `b3ef9ea47fcfbe1b` | 11997 / 3013 | `a66f6f02dadb6eacc442585cc059d7fdd5bdcb503d2b03ee00e8695c30895d6b` |
| `librw_render_admiral_raw_front34` (new) | 320x240 | `eff6c5fa092161e8` | 12982 / 2753 | `da5b9edaeb837b7c502ca1fee959b2be5012520e88dbc20f32ba9f0412fb8c40` |
| `librw_render_banshee_front34` (new) | 320x240 | `db1e48dff85cd5d4` | 11036 / 2117 | `72611fb540e1f4a1831aa4f936052c380bfb5c1e4930a2c588b0d25292cd91b8` |
| `librw_render_banshee_raw_front34` (new) | 320x240 | `2228102487e65513` | 11440 / 2150 | `87e9db9632d1df9ba2c02c542685a1625333cbcfa53c34907b4d2d4dd9d55303` |
| `librw_render_lh_haiblockc1_front34` (new) | 320x240 | `0818416aeba0f202` | 5482 / 3382 | `09bde8e9d06d4aaa29c7b2b41c436426fb0c3b6222254b2137e21969876f901f` |
| `librw_render_gf_clubhouse1_front34` (new) | 320x240 | `6c77c60fb1399826` | 9460 / 3479 | `9c3a4112a919343451f2755730112ef79a3752547d9a1fe35289d705ad61aa9e` |
| `librw_render_LODbuildws07_front34` (new) | 320x240 | `356207fd114cbeb7` | 26100 / 2 | `8f2e699a672b509ee6f39763a5fb81bb940ee2b168cfe52e0e95d717b03433b2` |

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

## Known render differences / limitations

- Cross-backend pixel parity is not byte-exact (GL3 llvmpipe vs Vine software
  rasterizer); scene parity is tolerance-based with exact coverage IoU 1.0 for
  corrected vehicles, buildings and LOD.  Largest resolved non-dummy shading
  delta is `gf_clubhouse1` (MAE 7.85, pct>8 12.2%).
- Raw/unfiltered oracle vs corrected filtered scene for Infernus no-wheels:
  IoU 0.9148, MAE 4.8415 (6 hidden `_dam/_vlo/_lo` atomics + raw bounds/
  camera).  Admiral/banshee filtered vs raw are captured and verified
  separately in both modes (filtered hides 12/8 atomics, both IoU 1.0).
- Skinned ped fixtures render bind pose (identity bone matrices); no HAnim
  animation clip is applied.  Scene software skinning vs GL3 GPU skinning/
  weight quantization gives IoU 0.9973/0.9979, tiny MAE (0.09/0.07), metadatas
  check rigs/skin atomics match.
- Missing/dummy textures: `LODbuildws07` has 3 DFF texture refs absent from
  TXD.  librw GL3 appends 3 raster-less dummy textures and renders those
  materials black (2 unique colors); `#librw::scene` records 3 unresolved refs
  and renders fallback material colors (150 colors).  Coverage matches IoU
  1.0 / non-bg 26100 both; MAE 67.82/pct>8 33.98% is an intentional documented
  known diff (coverage-only check); metadata verifies texture/dummy counts.
  Unpaired `zonecylb.DFF` reports `material_dummy_texture_refs=1` in metadata.
- librw GL3 MatFX supports ENVMAP only; DUAL/UVTRANSFORM semantics are tested
  against expected Vine renderer pixels in `experiments/librw-render2`, while
  synthetic GL3 fixture documents fallback.
- Scene parity uses harness-level parallel hivm processes (`--workers`,
  default 4; ~40s for 11 renders, same as prior 2-render sequential runtime;
  deterministic with `--runs 2`).  Resolution 160x120 barely reduces per-asset
  render cost; 320x240 kept for model fixtures.
- Full data corpus ~2.5min; fast subset excludes it.  No GPU/device
  acceleration or shared mutable state added; `vine-city/librw/**` untouched.
