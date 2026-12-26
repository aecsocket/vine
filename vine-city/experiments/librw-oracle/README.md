# Vine City librw oracle parity experiment (`vine-city/experiments/librw-oracle`)

End-to-end oracle/parity evidence for the new Vine `librw` port.  Harnesses,
manifest and fixtures live in `vine-city/testbench/librw/`; this experiment
holds the generated parity reports and summary notes.  No reference clone,
game assets, extracted corpus entries, or build outputs are committed; all
temporary work lives under `/tmp/opencode`.

## Files

- `results/parity_report.json` — full machine-readable parity report from
  `python3 vine-city/testbench/librw/run_parity.py` (data + corpus + GL3
  scenarios + `#librw::scene` render parity).
- `results/scene_parity_report.json` — `#librw::scene` integrated render
  comparison report from `vine-city/testbench/librw/run_scene_parity.py`
  (also embedded/summarized in `parity_report.json`).
- `README.md` — this file.

## Coverage

1. **Data oracle (new Vine librw core)**
   - Generic dumper `vine-city/testbench/librw/vine_librw_dump.vi` uses
     `#librw` core modules (not `mesh_lib`) plus plugin parsing/wire
     resolution and emits the same FNV-1a 64 canonical hashes as `librw_dump`
     (`librw-oracle-dump/1`).
   - Comparator `compare_librw_core.py` checks frames/atomics/geometries,
     morph/skin/mesh/MatFX (including embedded texture metadata), materials
     and resolved texture raster metadata, triangle material histograms, all
     mip raw + decoded RGBA hashes, HAnim frame metadata **and hierarchy
     tables**, atomic MatFX flags, plugin inventory and full raw-extension
     payload hashes, bounds/totals.
   - Infernus+wheels: **5250/5250 checks match** (0 mismatches; all decoded
     level hashes match because Vine core uses librw's `v*255/(31|63)`
     RGB565 expansion).
   - Old `mesh_lib` parser compare (`compare.py` / `run_oracle.py`) remains
     available.

2. **VC corpus** (`corpus_manifest.json`, `run_corpus.py`)
   - 16 stable manifest assets: 4 vehicles + generic wheels, 2 skinned peds
     (`player`, `wmyri`), 3 world/LOD samples (`lh_haiblockc1`,
     `gf_clubhouse1`+`golf_clubhouse1.txd`, `LODbuildws07`), 4 loose TXDs
     (`generic.txd`, `hud.txd`, `MISC.TXD`, `particle.txd`), 2 standalone
     generic DFFs.
   - Extracted from `models/gta3.dir` into a temp work dir; no game bytes
     committed.
   - **27917/27917 checks match** across 14 TXDs + 12 clumps, 0 mismatches;
     known gaps are documented in `results/parity_report.json` and
     `slop/ORACLE_CORPUS.md`.
   - Observed oracle pair artifact: `LODbuildws07.dff` references 3 textures
     absent from `LODbuildws07.txd`; librw `--pair` appends 3 raster-less dummy
     textures to the dumped dictionary (29 -> 32), while Vine core leaves the
     parsed dictionary at 29.  Comparator verifies all 29 real textures and
     treats the 3 trailing raster-less entries as an oracle pair-loading
     artifact.

3. **GL3 render oracle scenarios**
   - `render_capture.cpp` extends the model capture with configurable
     camera/FOV/lights/fog/render states, corrected Infernus+wheels assembly
     (raw NodeName frame mapping, `wheel_rim_l0` scaled 0.74 attached to the
     four wheel dummy frames, optional `_dam/_vlo/_lo` filtering), synthetic
     scenes (alpha/blend + texture cutout, lighting, fog, texture filter/mip,
     MatFX ENVMAP expected pixels + DUAL/UVTRANSFORM fallback panels, and
     im2d+charset), explicit GL3 Skin pipeline attachment for skinned peds,
     and model metadata for atomics/filter/hidden counts, unique geometry/
     material/vertex/triangle totals, TXD vs raster-less dummy texture counts,
     missing/dummy material refs, bounds and `--label`.
   - **17 deterministic fixtures** committed under
     `vine-city/testbench/librw/fixtures/` at 320x240 (model) or 160x120
     (synthetic): original 10 (Infernus+wheels/raw, peds `player`/`wmyri`,
     `synthetic_matfx_env`, five synthetic state scenarios) plus 7 new VC
     corpus fixtures extracted at run time:
     - `admiral_front34` (`b3ef9ea47fcfbe1b`, non-bg 11997) / `admiral_raw_front34`
       (`eff6c5fa092161e8`, 12982), filtered hides 12 `_dam/_vlo/_lo` atomics;
     - `banshee_front34` (`db1e48dff85cd5d4`, 11036) / `banshee_raw_front34`
       (`2228102487e65513`, 11440), filtered hides 8 atomics;
     - `lh_haiblockc1_front34` (`0818416aeba0f202`, 5482, 11 textures/51 mats);
     - `gf_clubhouse1_front34` (`6c77c60fb1399826`, 9460, paired with
       `golf_clubhouse1.txd`, 19 textures/11 mats);
     - `LODbuildws07_front34` (`356207fd114cbeb7`, 26100, 2 colors): 3 missing
       TXD refs -> librw dummy textures (metadata `txd_textures=32`,
       `txd_dummy_textures=3`, `material_dummy_texture_refs=3`), GL3 renders
       those materials black; documented missing-texture known diff.
   - Existing 10 fixture PPM hashes unchanged; only JSON metadata gained the
     new accounting fields (regenerated with `--update-fixtures`).
   - Corrected wheels oracle render coverage matches the existing Vine corrected
     render exactly (non-bg 12359, IoU 1.0, MAE 0.5227/channel, 1.689% pixels
     diff > 8); residual pixel differences are expected GL3-vs-Vine
     shading/alpha backend differences.

4. **`#librw::scene` render parity (`scene_render.vi` + `run_scene_parity.py`)**
   - Renders through `#librw::scene`/`#librw::render` with oracle camera/lights/
     render options (320x240 front34, clear `0x1b222c`, cull none, depth
     LEQUAL, single pass, alpha test GE/10, ambient 0.4 + directional 0.7
     rotated 150 degrees).  `render_scene_asset` loads generic DFF/TXD pairs
     with explicit `hide_damaged`; `render_infernus_mode` handles vehicle
     wheels/no-wheels subsets.  Independent tasks run in parallel
     (`--workers`, default 4) via temporary entrypoints under the external
     build dir.
   - Coverage: Infernus+wheels, Infernus no-wheels (raw oracle vs filtered
     scene known diff), `admiral`/`banshee` filtered **and** raw, skinned peds
     `player`/`wmyri` bind pose, buildings `lh_haiblockc1`/`gf_clubhouse1`,
     and `LODbuildws07` missing-texture case — **11 renders** total.
   - Current metrics (`scene_parity_report.json`):
     - Infernus+wheels: non-bg **12359 vs 12359**, IoU **1.0**, MAE
       **1.007/channel**, **5.182%** diff >8.
     - Infernus no-wheels: non-bg **11983 vs 12875**, IoU **0.9148**, MAE
       **4.8415**, **13.534%** >8 (expected raw/unfiltered oracle vs filtered
       scene).
     - `admiral` filtered IoU 1.0 / MAE 0.7926 / 3.016% >8; raw IoU 1.0 /
       MAE 0.2976 / 1.064%.
     - `banshee` filtered IoU 1.0 / MAE 0.2171 / 0.961% >8; raw IoU 1.0 /
       MAE 0.1496 / 0.444%.
     - `player` IoU 0.9973 / MAE 0.0945 / 0.094% >8; `wmyri` IoU 0.9979 /
       MAE 0.0725 / 0.055% (skinning per-vertex/weight-quantization known diff).
     - `lh_haiblockc1` IoU 1.0 / MAE 2.4939 / 6.314% >8; `gf_clubhouse1`
       IoU 1.0 / MAE 7.8485 / 12.227% >8.
     - `LODbuildws07` coverage IoU 1.0 / non-bg 26100 both, MAE 67.8238 /
       33.984% >8 (missing/dummy texture colors intentionally not matched;
       coverage-only check).
   - Scene metadata checks vs GL3 fixture metadata: **8/8** for each non-ped
     asset and **9/9** for each ped (atomics, hidden filtering, real TXD
     textures, unresolved/dummy refs, unique used geometry/material/vertex/
     triangle totals, bounds center/radius, skin atomics/rigs, wheels); plus
     Infernus metadata vs oracle NULL dump **10/10**.
   - Scene output hashes: Infernus wheels `fnv1a64=e426810dac0dd8a4`
     `sha256=8c8d5bc40b64d8b20e0ddf50a35757cd5c6cab2b547bd2c86903296ea0d52b63`;
     no-wheels `fnv1a64=2fe0caf80c52955e`
     `sha256=5e87915f5affd8c0d6b092907f2d6a3ff0df773db1c144a3d04200c13440c041`;
     new assets listed in section 3 fixtures table / report.
   - Determinism verified with `--runs 2` across all parallel outputs (see
     `scene_parity_report.json` `deterministic` / `run_hashes`); single run
     ~40s on this host (same wall time as prior 2-render run due to parallel
     tasks).

## Commands

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-oracle4
export PATH="$HOME/.cargo/bin:$PATH"

# Build hivm once (run_parity/run_vine_librw_dump do it if missing) and
# oracle binaries (external temp build under /tmp/opencode/librw-oracle-build).
cargo build -q --release --bin hivm
./vine-city/testbench/librw/build.sh all

# Full parity run (data + corpus + 17 GL3 render scenarios + 11 scene renders;
# writes results/parity_report.json and scene_parity_report.json).
# ~3 min with the full corpus (~2.5 min corpus + ~40 s scene parity).
python3 vine-city/testbench/librw/run_parity.py

# Fast subsets:
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus --skip-render
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus --skip-scene
python3 vine-city/testbench/librw/run_scene_parity.py             # scene only (~40s, 4 workers)
python3 vine-city/testbench/librw/run_scene_parity.py --runs 2    # determinism check
python3 vine-city/testbench/librw/run_corpus.py \
    --summary-out /tmp/opencode/corpus_summary.json

# Regenerate GL3 fixtures after render_capture changes (writes fixtures/):
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus --skip-scene --update-fixtures

# Legacy parser compare + single Infernus render fixture:
python3 vine-city/testbench/librw/run_oracle.py
```

Environment overrides: `LIBRW_ORACLE_BUILD` (default
`/tmp/opencode/librw-oracle-build`), `LIBRW_PARITY_WORK` (default
`/tmp/opencode/librw-oracle-parity`), `LIBRW_SCENE_PARITY_WORK`,
`GTAVC_ASSET_DIR` (default `vine-city/references/gtavc`), `LIBRW_REF`,
`SDL2_INCLUDE`, `SDL2_LIB`.

## Current result snapshot

`results/parity_report.json`: `summary.ok = true`

- Infernus+wheels data: **5250/5250** checks, 0 mismatches, 12 known-gap field
  names.
- Corpus data: 16 manifest assets (14 TXD + 12 clump entries), **27917/27917**
  checks, 0 mismatches, 14 known-gap field names.
- GL3 render: **17/17** scenarios deterministic + fixture hash match (10
  existing + 7 new corpus vehicle/ped/building/LOD fixtures).
- Scene parity: **ok=true**, 11 renders (Infernus wheels/no-wheels + 9 corpus
  asset scenarios; `--workers 4` ~40 s single run, `--runs 2` deterministic):
  - wheels IoU 1.0 / MAE 1.007, no-wheels IoU 0.9148 / MAE 4.8415;
  - `admiral` filtered/raw IoU 1.0 / MAE 0.7926 / 0.2976;
  - `banshee` filtered/raw IoU 1.0 / MAE 0.2171 / 0.1496;
  - peds `player`/`wmyri` IoU 0.9973 / 0.9979, MAE 0.0945 / 0.0725;
  - `lh_haiblockc1` IoU 1.0 / MAE 2.4939; `gf_clubhouse1` IoU 1.0 / MAE 7.8485;
  - `LODbuildws07` coverage IoU 1.0, MAE 67.8238 (missing/dummy texture known
    diff);
  - metadata: Infernus oracle check **10/10**, per-asset GL3 metadata checks
    **8/8** (peds **9/9**).
- Known differences recorded:
  - renderer backend shading differences (expected GL3 vs Vine software);
  - raw/unfiltered oracle vs corrected filtered no-wheels scene camera/atomics;
  - filtered vs raw vehicle atomics (both captured/checked separately for
    admiral/banshee);
  - skinned ped bind-pose per-vertex/weight-quantization differences;
  - `LODbuildws07` 3 missing TXD texture refs -> librw raster-less dummy
    textures rendered black in GL3 vs scene unresolved refs/material fallback
    colors (coverage matches, colors intentionally differ); unpaired DFFs such
    as `zonecylb.DFF` similarly report dummy material refs;
  - remaining data dumper known gaps: `atomic.bounding_spheres`,
    `atomic.pipeline`, `decoded.unique_rgba`, `frame.children_object_list`,
    `geometry.mesh.serial_num` (runtime librw serial), `lights`/`cameras`
    (empty in corpus), `material.ref_count`, `skin.rle_data`,
    `texture.raw_stride/ref_count/user_data/raw_extensions`,
    `txd.pair_dummy_textures`;
  - UVAnim/UserData/2dfx/extra-color/collision plugin chunks were absent from
    the selected VC corpus/asset scan, so those preservation paths remain
    untested against oracle data.
- `librw_dump` pair dummy textures artifact (documented above).

## Limitations / next steps

- Cross-backend pixel parity is not expected byte-for-byte: GL3 (Mesa
  llvmpipe) and Vine software rendering differ in filtering/mip/lighting/blend
  details; scene parity uses tolerance metrics plus exact coverage (IoU 1.0)
  for corrected vehicles/buildings and documented known diffs for raw
  no-wheels, skinned peds, and missing/dummy textures.
- `gf_clubhouse1` has higher per-pixel shading delta (MAE 7.85/12.2% >8) than
  other buildings despite exact coverage; kept under tolerance with documented
  GL3-vs-software shading diff.
- Skinned ped fixtures render bind pose (identity bone matrices); no HAnim
  animation/clip is loaded or applied in the GL3 oracle or scene path.
- librw GL3 `gl3matfx` supports ENVMAP only; DUAL/UVTRANSFORM synthetic panels
  record the GL3 default-shader fallback, while Vine dual/UV-transform
  semantics are covered by `experiments/librw-render2` expected-pixel tests.
- Vine dumper still does not emit `unique_rgba`, texture refcounts/raw_stride/
  user_data/raw_extensions, atomic bounding spheres/pipeline, material
  refcounts, or runtime mesh serial_num; light/camera objects and typed
  UVAnim/UserData/2dfx/extra-color/collision payloads need corpus assets
  containing them.
- `LODbuildws07` missing-texture scene parity is coverage-only; GL3 renders
  dummy-textured materials black whereas the scene draws material/fallback
  colors, so MAE/pct>8 are recorded but intentionally not tightly bounded.
- Corpus data run currently takes ~2 min (Vine decodes all mip levels of all
  corpus textures); scene parity is ~40 s for 11 renders on 4 parallel hivm
  processes (deterministic with `--runs 2`).
