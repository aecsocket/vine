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
     im2d+charset), and explicit GL3 Skin pipeline attachment for skinned peds.
   - **10 deterministic fixtures** committed under
     `vine-city/testbench/librw/fixtures/` at 320x240 (model) or 160x120
     (synthetic), including `player` and `wmyri` skinned peds extracted at run
     time (`skinned_atomics=1`, `skin_pipeline=gl3_skin`, bind-pose identity
     bone matrices since no HAnim animation is applied) and
     `synthetic_matfx_env` (`fnv1a64=fb6270b9b4cd7797`, ENVMAP panel pixels
     `(128,96,64)`; DUAL/UVTRANSFORM fallback panels documented because librw
     GL3 `gl3matfx` implements ENVMAP only).
   - Corrected wheels oracle render coverage matches the existing Vine corrected
     render exactly (non-bg 12359, IoU 1.0, MAE 0.5227/channel, 1.689% pixels
     diff > 8); residual pixel differences are expected GL3-vs-Vine
     shading/alpha backend differences.

4. **`#librw::scene` render parity (`scene_render.vi` + `run_scene_parity.py`)**
   - Renders Infernus+wheels and filtered Infernus no-wheels through the new
     `#librw::scene`/`#librw::render` modules with the oracle camera/lights/
     render options (320x240 front34, clear `0x1b222c`, cull none, depth
     LEQUAL, single pass, alpha test GE/10, default ambient 0.4 + directional
     0.7 rotated 150 degrees).
   - Compared with tolerance metrics against committed GL3 fixtures:
     - Infernus+wheels: non-bg **12359 vs 12359**, IoU **1.0**, MAE
       **1.007/channel**, **5.182%** pixels diff >8 (expected GL3 vs software
       shading/filter/mip differences; passes IoU>=0.99, MAE<=2, pct>8<=8).
     - Infernus no-wheels: non-bg **11983 vs 12875**, IoU **0.9148**, MAE
       **4.8415/channel**, **13.534%** diff >8 (expected raw/unfiltered oracle
       with 6 hidden `_dam/_vlo/_lo` atomics and raw bounds camera vs corrected
       filtered scene; passes IoU>=0.90, MAE<=6, pct>8<=16).
   - Scene metadata matches oracle: 16 textures / 49 mip levels all decoded
     RGBA hashes, dims, sizes and alpha kinds; 13 geometries / 2542 vertices /
     2025 triangles / 44 materials; 6 filtered base + 4 attached wheel
     atomics; 21 MatFX env materials resolved; 2 default lights, no cameras
     (10/10 metadata checks).
   - Scene output hashes: wheels `fnv1a64=e426810dac0dd8a4`,
     `sha256=8c8d5bc40b64d8b20e0ddf50a35757cd5c6cab2b547bd2c86903296ea0d52b63`;
     no-wheels `fnv1a64=2fe0caf80c52955e`,
     `sha256=5e87915f5affd8c0d6b092907f2d6a3ff0df773db1c144a3d04200c13440c041`.
     Determinism verified with `--runs 2` (identical hashes across two runs).

## Commands

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-oracle3
export PATH="$HOME/.cargo/bin:$PATH"

# Build hivm once (run_parity/run_vine_librw_dump do it if missing).
cargo build -q --release --bin hivm

# Full parity run (builds oracle binaries, data + corpus + GL3 render + scene
# parity; writes results/parity_report.json and scene_parity_report.json).
# ~3 min for the full corpus; ~35 s with --skip-corpus.
python3 vine-city/testbench/librw/run_parity.py

# Fast subsets:
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus --skip-render
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus --skip-scene
python3 vine-city/testbench/librw/run_scene_parity.py             # scene only (~32s)
python3 vine-city/testbench/librw/run_scene_parity.py --runs 2    # determinism check
python3 vine-city/testbench/librw/run_corpus.py \
    --summary-out /tmp/opencode/corpus_summary.json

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
- GL3 render: **10/10** scenarios deterministic + fixture hash match.
- Scene parity: **ok=true**, wheels IoU 1.0 / MAE 1.007, no-wheels IoU 0.9148 /
  MAE 4.8415, metadata **10/10** checks.
- Known differences recorded:
  - renderer backend shading differences (expected GL3 vs Vine software);
  - raw/unfiltered oracle vs corrected filtered no-wheels scene camera/atomics;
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
  details; scene parity uses tolerance metrics plus exact coverage for
  corrected wheels and documented known diffs for raw no-wheels.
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
- Corpus data run currently takes ~2 min (Vine decodes all mip levels of all
  corpus textures); scene parity is ~32 s for two 320x240 renders.
