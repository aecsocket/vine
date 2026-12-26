# Vine City librw oracle parity experiment (`vine-city/experiments/librw-oracle`)

End-to-end oracle/parity evidence for the new Vine `librw` port.  Harnesses,
manifest and fixtures live in `vine-city/testbench/librw/`; this experiment
holds the generated parity report and summary notes.  No reference clone,
game assets, extracted corpus entries, or build outputs are committed; all
temporary work lives under `/tmp/opencode`.

## Files

- `results/parity_report.json` — full machine-readable parity report from
  `python3 vine-city/testbench/librw/run_parity.py` (data + corpus + render).
- `README.md` — this file.

## Coverage

1. **Data oracle (new Vine librw core)**
   - Generic dumper `vine-city/testbench/librw/vine_librw_dump.vi` uses
     `#librw` core modules (not `mesh_lib`) and emits the same FNV-1a 64
     canonical hashes as `librw_dump` (`librw-oracle-dump/1`).
   - Comparator `compare_librw_core.py` checks frames/atomics/geometries,
     morph/skin/mesh/MatFX, materials/textures, all mip raw + decoded RGBA
     hashes, Hanim frame metadata, plugin inventory, bounds/totals.
   - Infernus+wheels: **3673/3673 checks match** (all decoded level hashes
     match because Vine core uses librw's `v*255/(31|63)` RGB565 expansion).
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
   - **20317/20317 checks match** across 14 TXDs + 12 clumps; known gaps are
     documented in `results/parity_report.json` and `slop/ORACLE_CORPUS.md`.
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
     four wheel dummy frames, optional `_dam/_vlo/_lo` filtering), and five
     synthetic scenes: alpha/blend + texture cutout, lighting, fog, texture
     filter/mipmap, im2d+charset.
   - Seven fixtures committed under `vine-city/testbench/librw/fixtures/`
     at 320x240 (model) or 160x120 (synthetic), deterministic across repeated
     SDL2-offscreen + Mesa llvmpipe runs.
   - Corrected wheels oracle render coverage matches the existing Vine
     corrected render exactly (non-bg 12359, IoU 1.0, MAE 0.5227/channel,
     1.689% pixels diff > 8); residual pixel differences are expected
     GL3-vs-Vine shading/alpha backend differences.

## Commands

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-oracle2
export PATH="$HOME/.cargo/bin:$PATH"

# Build hivm once (run_parity/run_vine_librw_dump do it if missing).
cargo build -q --release --bin hivm

# Full parity run (builds oracle binaries, data + corpus + render checks;
# writes results/parity_report.json).  ~2.5 min for the full corpus.
python3 vine-city/testbench/librw/run_parity.py

# Subsets:
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus
python3 vine-city/testbench/librw/run_corpus.py \
    --summary-out /tmp/opencode/corpus_summary.json

# Legacy parser compare + single Infernus render fixture:
python3 vine-city/testbench/librw/run_oracle.py
```

Environment overrides: `LIBRW_ORACLE_BUILD` (default
`/tmp/opencode/librw-oracle-build`), `LIBRW_PARITY_WORK` (default
`/tmp/opencode/librw-oracle-parity`), `GTAVC_ASSET_DIR` (default
`vine-city/references/gtavc`), `LIBRW_REF`, `SDL2_INCLUDE`, `SDL2_LIB`.

## Current result snapshot

`results/parity_report.json`: `summary.ok = true`

- Infernus+wheels data: 3673/3673 checks, 0 mismatches.
- Corpus data: 16 manifest assets (14 TXD + 12 clump entries), 20317/20317
  checks, 0 mismatches.
- Render: 7/7 scenarios deterministic + fixture hash match.
- Known differences recorded:
  - renderer backend shading differences (expected);
  - data dumper not-yet-emitted fields (unique_rgba, raw_stride/refcounts,
    texture user_data/raw_extensions, MatFX embedded texture refs, UVAnim,
    UserData, pipeline, HAnim hierarchy tables, skin RLE/split details,
    light/camera objects, raw extension payload hashes, 2dfx/extra-color/
    collision raw payloads; those plugin chunks were absent from the selected
    VC corpus — archive scan found none).
- `librw_dump` pair dummy textures artifact (documented above).

## Limitations / next steps

- GL3 render comparison is oracle-vs-fixture determinism plus informational
  metrics against existing Vine renderer output; there is no Vine renderer
  implementation of the synthetic scenario suite yet (the Vine render library
  has matching APIs/tests in `experiments/librw-render`), and cross-backend
  pixel parity is not expected byte-for-byte.
- The Vine dumper does not yet emit `.unique_rgba`, raw extension paths/
  payload hashes, typed UVAnim/UserData/MatFX embedded texture refs, or HAnim
  hierarchy tables; add those as plugins/core expose accessors.
- 2dfx/collision/extra-color/raw chunk plugins need a corpus asset containing
  them to validate; none were found in the VC `gta3.dir` DFF set scanned.
- Corpus data run currently takes ~2 min (Vine decodes all mip levels of all
  corpus textures); caching or parallelizing the dumper jobs is a possible
  optimization.
