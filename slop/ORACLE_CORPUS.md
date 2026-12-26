# ORACLE_CORPUS — VC asset corpus for librw oracle/parity

Status: **implemented and verified** on branch `exp/librw-oracle2` (base
`d7c283bc`).  Owned artifacts: `vine-city/testbench/librw/corpus_manifest.json`,
`run_corpus.py`, `compare_librw_core.py`, `vine_librw_dump.vi`,
`run_vine_librw_dump.py`, the new render scenarios in
`src/render_capture.cpp` + `fixtures/librw_render_*`, and
`vine-city/experiments/librw-oracle/`.  Cross-links: `slop/ORACLE.md`,
`slop/LIBRW_CORPUS.md` (initial asset notes), `slop/LIBRW_CORE.md`,
`slop/LIBRW_PLUGINS.md`, `slop/HANDOFF.md`.

## Goal

Cover the *new* Vine `#librw` core library (not only the legacy `mesh_lib`
parser) against the unmodified librw NULL oracle over a representative VC
asset corpus, keep the corpus manifest stable and game-bytes-free, and add
GL3 render oracle scenarios (corrected Infernus+wheels, synthetic states/fog/
lighting/mip/im2d+charset) with deterministic committed fixtures.

## Corpus manifest and extraction

`vine-city/testbench/librw/corpus_manifest.json` (`schema:
librw-oracle-corpus/1`) lists 16 representative assets with relative
`source` paths under the read-only VC install
(`vine-city/references/gtavc`) or `archive: models/gta3.dir` + `entry` names,
plus `category` and `features` tags:

- **Vehicles**: `infernus` (loose extracted), `admiral`, `banshee`, `taxi`
  (`taxi.DFF` uppercase entry); `features` include dxt1/dxt3, mipmaps, MatFX
  env map, BinMesh, morphs, NodeName.
- **Generic wheels**: `models/generic/wheels.DFF/TXD`.
- **Skinned peds**: `player` and `wmyri` (clothing) with Skin + HAnim
  hierarchy + AtomicRights/MaterialRights + BinMesh/morph.
- **World/building/LOD**:
  - `lh_haiblockc1.dff/txd` (`lh_*` building; 1 geometry/51 materials,
    SKYMIPMAP plugin chunks);
  - `gf_clubhouse1.dff` paired with `golf_clubhouse1.txd` (`gf_*` building;
    TXD base name differs; 11 materials, all textures resolved);
  - `LODbuildws07.dff/txd` (`LOD*`); exposes the pair dummy-texture artifact
    below.
- **Loose TXDs**: `models/generic.txd`, `models/hud.txd`, `models/MISC.TXD`,
  `models/particle.txd` (DXT1/DXT3, many mips/textures; `particle.txd` alone
  exercises 3k+ texture/level checks).
- **Standalone generic DFFs**: `models/generic/arrow.DFF`, `zonecylb.DFF`
  (unpaired material texture names).

`run_corpus.py` reads the manifest, extracts needed `gta3.dir`/`gta3.img`
entries into the work dir (default `/tmp/opencode/librw-oracle-corpus`,
override `--work-dir` or `LIBRW_CORPUS_DIR`; never committed), runs
`librw_dump` and `run_vine_librw_dump.py` on the identical ordered jobs, and
invokes `compare_librw_core.py`.

## New Vine dumper and comparator

- `vine_librw_dump.vi` uses `#librw` core modules (`clump`, `geometry`,
  `material`, `texture`, `raster`, `animation/hanim+skin`,
  `plugins/matfx`).  It emits `vine-librw-dump/1` JSON with `txds[]` and
  `clumps[]` mirroring oracle field names and FNV-1a 64 canonical hashes.
- `run_vine_librw_dump.py` generates a temporary entrypoint under
  `/tmp/opencode/librw-oracle-build/vine/` (Vine programs take no CLI args),
  passes the dumper module as `--lib`, validates JSON, and normalizes a latent
  post-flush hivm warning only if the file is valid JSON.
- Hash parity notes:
  - TXD levels hash raw level bytes and decoded pixels in `R,G,B,A` order;
    Vine core uses librw `v*255/(31|63)` RGB565 expansion, so decoded hashes
    match across all levels (no DXT1 divergence anymore).
  - Skin hash: old-format (`<0x34000`) skins have a `0xdeaddead` 4-byte prefix
    before each 64-byte inverse matrix; the dumper replicates the oracle hash
    over those bytes.  `indices_hash`/`weights_hash`/`used_bones_hash` match
    exactly for `player`/`wmyri`; all four hashes now compared.
  - Frame local/LTM hashes, geometry positions/normals/UVs/colors/triangles,
    mesh split indices, MatFX effect types/coefficients/blends, bounding
    spheres/bounds/totals match.
  - Plugin chunk IDs captured from frame/atomic/geometry/material/texture-ref/
    clump extensions match oracle `raw_extensions` counts by type.
- `compare_librw_core.py` reports per-asset `checks/matched/mismatches`,
  `known_gaps`, and a summary; failures are real mismatches, gaps are
  documented fields not modeled/emitted yet.

## Verified results (exp/librw-oracle2)

`python3 vine-city/testbench/librw/run_parity.py` (full run ~2.5 min,
rebuilds oracle + hivm dumper):

- Infernus+wheels: **3673/3673 checks match**, 0 mismatches, 21 known-gap
  field names.
- Corpus: **20317/20317 checks match**, 0 mismatches across 16 manifest
  assets (14 TXD entries + 12 clump entries = 26 oracle/vine records), 24
  known-gap field names.
- Notable corpus specifics:
  - `LODbuildws07.txd` contains 29 textures in its header/stream; the paired
    DFF references 3 absent names, and librw `--pair` (createDummies path)
    appends 3 raster-less dummy textures to `txd->textures`, giving 32 in the
    oracle dump.  Vine core parses the file dictionary as 29 and does not
    mutate it.  Comparator detects the trailing raster-less oracle extras and
    verifies all 29 real textures + all 792 level checks; records
    `txd.pair_dummy_textures` as a known oracle artifact.  Standalone
    `--txd LODbuildws07.txd` oracle also reports 29.
  - `lh_haiblockc1`/`gf_clubhouse1`/`LODbuildws07` geometries have prelit
    colors (`flags=47`); Vine colors hash now matches after fixing a Vine
    dumper shadowing bug in `hash_colors`.
  - Ped `player`/`wmyri`: Skin counts, inverse-matrix/indices/weights/
    used-bones hashes, per-frame HAnim id/has_hierarchy flags, and all mat/
    geometry checks match.  `hanim_hierarchies` table (nodes/matrices/
    interpolator) is not emitted by Vine dumper yet (known gap).

## Known gaps / feature status (skin/matfx/world/2dfx etc.)

Recorded in `parity_report.json` (`summary.known_diffs`):

- **Textures/TXD**: `decoded.unique_rgba` (not computed in Vine), raw_stride,
  ref_count, user_data, TXD texture raw_extensions; `txd.pair_dummy_textures`
  oracle mutation behavior (above).
- **Geometry/world**: `triangles.material_counts` histogram,
  mesh `serial_num`, texture-ref raster metadata on materials, ref_count,
  pipeline, UVAnim/UserData, raw extension payload hashes/paths,
  light/camera objects (none in chosen corpus).
- **Skin**: split/RLE data (`rle_size` value compared; remap/rle arrays not);
  inverse/indices/weights/used_bones hashes are compared and match.
- **HAnim**: per-frame id/has_hierarchy compared; hierarchy node table/
  matrices/interpolator not emitted (`hanim_hierarchies`).
- **MatFX**: material/atomic effect types and env/bump/dual coefficients/
  blends compared; embedded MatFX `ID_TEXTURE` references (names/masks/raw
  chunk metadata) not parsed by dumper's MatFX summary.
- **2dfx / extra colors / collision (raw plugins)**: not present in the
  selected VC corpus; archive scan over all 4617 DFF entries in
  `models/gta3.img` for plugin signatures `0x0253F2F8/F9/FA` found none.
  Vine dumper/raw extension scanner payload preservation remains untested for
  these; core plugin payload APIs exist in `#librw::plugins::gta`.
- **Rendering**: cross-backend pixel differences between librw GL3
  (llvmpipe) and Vine software renderer are expected; corrected wheels
  coverage matches exactly (IoU 1.0), shading/filter/blend pixels differ.

## Alternatives considered (including rejected/deferred)

1. **Commit extracted corpus assets** — rejected: game bytes must not be
   committed; manifest + temp extraction keeps repo clean/Nix-friendly.
2. **Hard-code corpus paths in a committed Vine exporter (like legacy
   `vine_dump_body.vi`)** — rejected for new dumper because it couples
   testbench to one asset set; generated temp entrypoint uses the same
   `vine_librw_dump.vi` module for Infernus+wheels, corpus, and any ad-hoc
   jobs.
3. **Add CLI argument parsing to Vine dumper** — deferred/rejected: Vine/hivm
   entrypoints currently take no argv; generated job list is simpler and
   deterministic. Could revisit if hivm gains a capability/arg mechanism.
4. **Compare only level0 pixel hashes to reduce corpus runtime** — rejected:
   full mip-level raw+decoded checks caught nothing now but provide complete
   parity evidence; runtime (~2 min) acceptable.  Level0 recomputation was
   removed by returning level0 hash alongside levels string.
5. **Compute `unique_rgba` in Vine dumper with linear scans / set** —
   deferred: expensive per pixel in Vine and not needed for structural/pixel
   hash parity; reported as known gap.
6. **Scan/emit full raw chunk tree in Vine dumper** — deferred: core exposes
   plugin chunks per object but not a raw tree; plugin ID inventory covers
   presence/count parity.  Adding a Vine raw scanner is future work for
   payload-hash/2dfx/collision parity.
7. **Fail on oracle pair dummy textures** — rejected after verifying oracle
   standalone TXD has 29 and pair mode adds 3 raster-less dummies; treated as
   documented oracle pair-loading artifact with explicit validation that
   extras are raster-less and all real textures match.
8. **Filter hidden atomics in Vine library or modify core for pair dummy
   textures** — rejected: ownership constraint and oracle-side behavior, not
   core parse bugs; preprocessing filtering/attachment lives in render
   harness/model experiment.
9. **Only render Infernus+wheels as separate DFFs overlaid at origin** —
   rejected in favor of raw NodeName frame mapping + attaching four scaled
   `wheel_rim_l0` atomics to Infernus wheel dummy frames, matching reVC/Vine
   corrected preprocessing and giving exact coverage match with Vine.

## Reproduce

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/testbench/librw/run_corpus.py \
  --summary-out /tmp/opencode/corpus_summary.json
python3 vine-city/testbench/librw/run_parity.py
```

Requires VC install at `vine-city/references/gtavc` (override
`GTAVC_ASSET_DIR`), librw reference clone (`LIBRW_REF` or main checkout path),
and SDL2 runtime for GL3 scenarios.  Temp outputs:
`/tmp/opencode/librw-oracle-build`, `/tmp/opencode/librw-oracle-parity`.
