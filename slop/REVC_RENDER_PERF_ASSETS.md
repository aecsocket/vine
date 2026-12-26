# REVC_RENDER_PERF_ASSETS — fixed load / stream / scene setup optimization

Branch/worktree: `exp/revc-perf-assets` at
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-assets`
(based on `exp/revc-port` @ `ec2ce4cb`).  Owned scope:
`vine-city/librw/gta/**`, `vine-city/librw/scene/**` (no `scene/draw.vi` or
`librw/render` changes), `vine-city/revc/core/streaming.vi`,
`vine-city/experiments/revc-perf-assets/**`.  No reference assets edited.

## Hypothesis

Free-roam wall time is dominated by fixed per-run costs outside the raster
inner loop: full-city text/COL/IMG load, placement/sector indexing, scene/TXD
decode, streaming residency setup and per-tick spatial queries.  Profile agent
(branch `exp/revc-perf-profile`, note
`slop/REVC_RENDER_PERF_PROFILE.md`) measured free-roam external wall ~446 s:
fixed startup ~199 s (`sector_grid_build` 82.1 s, `placement_db_build` 36.5 s,
COL files 17.7 s, asset setup 23.5 s, initial streaming 37.2 s), 216 ticks
157.7 s, 4 frames 86.5 s.

Hypotheses tested:
- `sector_grid_build` was O(placements × buckets) linear bucket search (82 s);
  a direct 80×80 sector→bucket index makes it O(placements).
- `streaming_update` rescanned all 1,755 buckets every tick; querying only
  nearby 50 m grid cells removes that per-tick cost.
- Full-city text parsing (IDE/IPL) spent most time in per-byte `Buffer`
  `load_u8` calls, per-character `String` lists, per-line field arrays even in
  ignored `path`/`2dfx` sections, and big-integer `F32::parse`; word-cached
  tokenization + ignored-section skipping + fast decimal parsing cuts this.
- Asset capability reads pack bytes into `Buffer` one-by-one in the experiment
  adapter; an unrolled four-byte pop_front packer without redundant masks cuts
  host text/IMG load time ~1.5x.
- Scene/model loading re-resolved DFF plugin chunks when hidden atomics were
  filtered; filtering before a single resolve saves work without changing
  renderer state.
- World fast-TXD decode evaluated both interpolated palette colors for every
  4×4 block; evaluating only the selected center texel preserves output while
  cutting arithmetic interactions.

No changes were made to the pixel raster inner loop (`librw/render/**`) or to
scenario/collision/asset content.

## Changes (all in owned scope)

- `vine-city/librw/gta/world.vi`
  - `SectorGrid` gains `by_sector: Array[I32]` (80×80 sector id → bucket index,
    `-1` when empty).  `sector_grid_build` uses O(1) sector index lookup instead
    of linear `bucket_find`; bucket order and placement order are unchanged.
  - `placement_db_build` uses borrowing/index IDE lookups
    (`ide_find_id_index` / `ide_find_name_index`) and lowercase-prefix LOD
    check instead of copying full `IdeModel` values and lowercasing names.
  - `cache_load_model` resolves IDE metadata via the same index helpers.
- `vine-city/librw/gta/ide.vi`
  - Added `ide_find_id_index` / `ide_find_name_index`.
  - `parse_ide` now tokenizes with the shared `ByteCursor`, skips ignored
    `path`/`2dfx` sections without field arrays, and avoids `buffer_lines`
    allocation.
- `vine-city/librw/gta/ipl.vi`
  - `parse_ipl` uses `ByteCursor` line/token scanning; ignored `path`/`2dfx`
    sections (bulk of `paths.ipl`, ~25k numeric lines) only test the first
    token for `end` and skip via word-level newline scan.
- `vine-city/librw/gta/text.vi`
  - Added `ByteCursor` (bulk `read_u32s` words, word-level `skip_line`,
    fast `skip_ignored_line`, inlined token scanner) plus a fast exact
    `parse_f32` path using decimal digit accumulation into N32/F64 power-of-ten
    (falls back to `F32::parse` for edge syntax/exponents).
  - Retained `buffer_lines` with bulk word reads for the small DAT parser.
- `vine-city/librw/gta/img.vi`
  - `parse_img_dir` reads the `.dir` in bulk words and parses 8 words per
    32-byte entry (no per-byte `load_u8`).
  - `source_read_all` returns a single provider chunk directly for normal
    (<16 MiB) requests instead of copying through an intermediate List.
- `vine-city/librw/gta/texture_fast.vi`
  - Center-texel decode now evaluates only the selected palette entry
    (`p0`/`p1`/one blend) and uses constant shifts 10/15/20 instead of runtime
    `n*2`/`n*3`/`n*4`.
- `vine-city/librw/scene/clump.vi`
  - `load_clump_scene_uv` / `load_vehicle_scene_uv` parse the core clump with
    `parse_clump_with_objects`, filter hidden (`_dam`/`_vlo`/`_lo`) atomics,
    then call `resolve_clump_plugins` once instead of resolving the full clump
    and again after filtering.
- `vine-city/revc/core/streaming.vi`
  - `streaming_update` visits only grid cells intersecting `load_radius`
    (+1 cell safety margin), collects non-empty bucket indices via
    `grid.by_sector`, sorts them ascending, and processes them in the original
    bucket order (preserves deterministic load order and cache/model indices).
- `vine-city/experiments/revc-perf-assets/`
  - `asset_source.vi`: optimized `ByteSource[Asset]` experiment adapter
    (unrolled 4-byte word packing without redundant `& 0xFF`; **not** wired
    into `revc-slice/run_freeroam.py` yet — see Next Steps).
  - `bench_phases.vi` + `run_phases.py`: full-city phase marker benchmark with
    output-dependent markers; `--std-provider` uses old adapter;
    `--baseline-libs` compares against `/tmp/opencode/assets_baseline`
    generated from base `ec2ce4cb`.
  - `micro_phases.vi` + `run_micro.py`: isolated phase modes
    (`read_text`, `parse_ide`, `parse_ipl`, `parse_col`, `placements`,
    `pdb_only`, `pdb_grid`, `full`, `imgdir`, `lhsetup`, `lhstream`,
    `ipl_paths`, `ipl_rest`) timed with `--bench-raw normalize_wall_ms`.
  - `micro_models.vi`: TXD/DFF/scene decode microbenchmarks over five real
    Littleha models/TXDs (`raw`, `txd`, `dff_core`, `scene`,
    `scene_same_tex`).
  - `micro_txdhash.vi` / `micro_scenetexhash.vi`: deterministic decode hash
    oracles for fast TXD and full scene TXD paths.

## Measurements (host: same worktree host/CPU; timings vary with parallel load)

Method: each micro mode is a separate `hivm --headless --bench-raw` process;
reported value is `normalize_wall_ms` (excludes compile), collected from
`run_micro.py`.  Baseline = source/libs from base `ec2ce4cb` exported to
`/tmp/opencode/assets_baseline`.  `opt(oldp)` = optimized libraries with old
`librw-world/asset_source.vi`; `opt(newp)` = optimized libraries with
`experiments/revc-perf-assets/asset_source.vi`.

### Full-city load / parse phases

| phase / full load | base(oldp) | opt(oldp) | opt(newp) |
|---|---:|---:|---:|
| `full` = gta_vc.dat + 31 IDE + 36 IPL + 33 COL + 9,114 placements + 1,755-sector grid + 4,245 collision models | **146.08 s** | **37.37 s** | **31.63 s** |
| `pdb_only` (parse IDE+IPL + placement_db_build) | 38.25 s | — | 17.21 s |
| `pdb_grid` (`pdb_only` + `sector_grid_build`) | 120.65 s | — | 17.94 s |
| ⇒ `sector_grid_build` delta | **82.40 s** | — | **0.73 s** |
| `parse_ipl` (all 36 files, read+parse) | 33.60 s | 15.82 s | 14.31 s |
| `parse_ide` (32 files, read+parse) | 4.35 s | 2.73 s | — |
| `read_text` (all IDE/IPL/COL bytes via Asset) | 21.7 s | 19.0 s | **13.1 s** |
| `lhstream` (Littleha setup + 5 models / 5 TXD initial stream) | 12.8 s | 11.4 s | **8.77 s** |
| `txd` (4 Littleha TXDs read + fast decode) | 7.92 s | 7.70 s | — |

Notes:
- `sector_grid_build` fell from 82.4 s to ~0.73 s on 9,114 placements/1,755
  nonempty buckets (exact same buckets/max per sector: `max_per_sector=118`).
- `parse_f32` fast path validated bit-for-bit against `F32::parse` for all
  **69,193** unique numeric tokens in VC `data/**/*.{ide,ipl}` (0 mismatches;
  script `/tmp/opencode/parsecheck.vi` compared `to_bits()`).
- `texture_fast` center-texel lazy palette hash oracle:
  `micro_txdhash` = `154102583` before and after (4 TXD/232,192 output texels).
- Scene clump filter-before-resolve: `lhstream` improved ~1.4–2 s for 5 models
  (subset of the 37.2 s baseline initial streaming; 21 models/14 TXDs in
  free-roam scenario).

### End-to-end free-roam scenario (4 frames 320×180, 216 ticks, full city)

Command (new provider experiment adapter; same `freeroam.vi` and libs):

```sh
/usr/bin/time -f "wall=%e rss=%M" ./target/release/hivm \
  vine-city/experiments/revc-slice/freeroam.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/revc-perf-assets/asset_source.vi \
  --headless
```

| run | wall | max RSS | state hash | PPM SHA-256 | stats JSON |
|---|---:|---:|---:|---|---|
| baseline `exp/revc-port` (documented, old provider) | 402.38 s | 2,667,440 KB | 249653925 | 4 PPMs (baseline) | baseline |
| optimized branch + **old** provider (`run_freeroam.py`) | **264.90 s** | — | **249653925** | all 4 PPMs **byte-identical** | **0 diffs** |
| optimized branch + new provider adapter (`--lib provider=.../revc-perf-assets/asset_source.vi`) | **254.78 s** | **2,633,032 KB** | **249653925** | all 4 PPMs **byte-identical** | **0 diffs** |

Full run log: streaming initial `6 sectors/75 placements/93 instances/75 col`,
final `7 active/10 loaded/3 unloaded`, `models=34/69/0 txds=18/17/0`,
`col_added=103 col_removed=41 col_active=62 cache 34/64, 18/40`, 4/4 shots,
`ALL_REVC_FREEROAM ok=true`.  This is a **147.6 s (36.7%)** end-to-end wall
reduction with bit-identical rendering and identical deterministic state.

Old-provider `run_freeroam.py` verification on this branch:
- `python3 vine-city/experiments/revc-slice/run_freeroam.py` → **exit 0**,
  `verify_freeroam.py` **60/60 PASS** (`freeroam_verification.json ok=True`);
  whole suite shell wall **386.51 s**, per-suite:
  core 4.71, script 2.29, vehicle 5.37, collision 4.12, weapon 2.28, ped 2.50,
  HUD 41.27, camera 2.25, assets 11.00, streaming 45.38 (~149–153 s baseline),
  freeroam 264.90 s (baseline 402.38 s / profile 446 s).
  All four regenerated PPMs are byte-identical to the baseline snapshot.

## Exact commands / reproduction

From worktree root `/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-assets`:

```sh
# build-free Vine runs use existing release hivm (shared target symlink)
./target/release/hivm vine-city/experiments/revc-slice/tests_assets.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless

./target/release/hivm vine-city/experiments/revc-slice/tests_streaming.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless

# isolated phase microbenchmarks (current libs; default provider)
python3 vine-city/experiments/revc-perf-assets/run_micro.py \
  read_text parse_ide parse_ipl parse_col pdb_only pdb_grid full lhsetup lhstream
python3 vine-city/experiments/revc-perf-assets/run_micro.py \
  read_text parse_ipl full pdb_grid --fast   # new provider adapter
python3 vine-city/experiments/revc-perf-assets/run_micro.py \
  full parse_ipl pdb_only pdb_grid --baseline # base ec2ce4cb archive

# marker phase breakdown (default new provider; --std-provider old adapter)
python3 vine-city/experiments/revc-perf-assets/run_phases.py
python3 vine-city/experiments/revc-perf-assets/run_phases.py --std-provider
```

Full suite verification was run with `run_freeroam.py` (uses old
`librw-world/asset_source.vi`, all 11 suites + `verify_freeroam.py`), plus the
manual free-roam scenario command above with new provider.

## Alternatives considered (kept record, including rejected)

1. **`Map[String,N32]` lookup index in `ImgIndex`** — proposed, implemented,
   then **rejected and removed**: building/inserting 6,043 entries in the
   persistent balanced `Map` cost more than the few hundred linear name scans
   actually performed.  `micro_models dff_core` regressed 1.24 s → 1.73 s
   (~40%) with the Map build even though lookups were O(log n).  Kept word-based
   `parse_img_dir` and linear `find_in_index`.
2. **Unrolled Asset byte packing with `& 0xFF` masks and `len()` loop guard** —
   rejected/superseded: measured slightly slower than the old accumulator
   (20.5 s vs 19.0 s `read_text`); the selected experiment adapter removes
   masks and uses direct four `pop_front` unrolling (13.1 s, ~1.5x faster).
   Production wiring still needs main integration to point `provider=` at it
   (the old adapter remains in `experiments/librw-world/` for existing tests).
3. **Fully inlined/duplicated DXT block decoder with lazy blends** — explored
   with a full three-branch rewrite: reduced extrinsic interactions 78.1M →
   66.3M and total interactions 256.6M → 234.2M for the 4-TXD microbenchmark,
   but measured slightly slower wall time (~10.3 s vs 9.1 s) in Vine/IVM code
   shape; reverted.  Kept the smaller safe lazy-palette optimization in
   `texture_fast.vi` (7.92 s → 7.70 s, identical hash).
4. **Merge `decode_core_texture` conversion + 32/64-bit hashes into one bulk
   `read_u32s`/`write_u32s` pass** — proposed/implemented/rejected: hash oracle
   identical (`3248010534`), but HUD+fonts decode measured 14.9 s vs 13.1 s
   baseline (List/register pressure in IVM), so reverted to core loop.
5. **Skip mip levels or decode world TXDs at coarser/lower resolution** —
   deferred/rejected: would change pixels/visuals; level 0 is ~75% of blocks so
   max ~25% decode saving; existing fast quarter-res LOD kept.
6. **Skip unused HUD/font textures (only 7 of 50 used) or lazy TXD decode for
   HUD** — deferred: `revc/renderer/hud.vi` is outside this scope and
   `HudAssets`/tests expect full `TextureSet` counts and 512×512 font metadata;
   a selective text-name TXD decode API in `scene/texture` is the next step.
   Same for `ifp` 5.3 s parse (`librw/animation/ifp.vi` outside scope).
7. **`parse_col` / collision DB busywork** — deferred/out of scope
   (`revc/collision/collision.vi`); its runtime is now mostly Asset byte
   packing (read_text reduced 19.0 → 13.1 s via adapter) + ~2 s parse.
8. **Lazy model decode in streaming / frustum-cull before `cache_load_model` /
   tighter default stream radii or budgets** — rejected for this pass to keep
   scenario residency counts, collision sets, deterministic load order and
   tests unchanged; faster decode/indexing improves touches without altering
   when sectors/models load.  Lazy visible-only model loading is a future
   option with verifier expectations update.
9. **Parallel decode via Vine `Array::map_unordered` / workers** — deferred to
   host/HIVM runtime workstream; library remains pure single-threaded data
   pipeline, and `--workers` defaults to 1 in current harness.
10. **`sector_grid_query` / `assemble_instanced_world` bucket scans** — still
    linear over `grid.buckets` (not on free-roam hot path; freeroam uses
    `CityStreamer`).  Same `by_sector` cell iteration can be applied later if
    librw-world/streaming tests use them heavily.
11. **Fast `F32` decimal parse** — selected after checking bit-exactness on all
    VC numeric tokens; fallback retained for `NaN`/`inf`/exponents >22 and
    mantissa overflow.  This alone cut `parse_ipl` ~5 s and `parse_ide` ~1 s.
12. **Changing `read_text` chunk cap to 16 MiB** — selected for direct-return
    fast path; all existing entries ≤ 4 MiB and IMG archive is still never
    loaded whole (only requested entry/range), so memory bound preserved.

## Determinism / tests / verification

- State hash: `249653925` identical to baseline.
- Four free-roam PPM SHA-256 hashes identical to baseline:
  `freeroam_shoot` `727832b175924d4f2e7b63cd341094778dd1e35c5d4e076ad593a80e4362094c`,
  `freeroam_run` `9350d5867e08a4bb95d40ad0fa9c569cbf4e814e2bc1d2e5c5d81dc04d90ef1c`,
  `freeroam_drive` `eac591c0fad1907753dade1147dcc0e765b04580b2b4517ff8a6d8bb09ca353a`,
  `freeroam_exit` `a07f5a8783c218011e4402115255484362cd7b8944295e879ec700bba10a128f`.
- `freeroam_stats.json` diff vs baseline snapshot: **0 differing top-level
  fields** (timeline/last_hit/streaming/state hash all unchanged).
- `tests_assets.vi`: `ALL_REVC_ASSET_TESTS ok=true` (11.10 s).
- `tests_streaming.vi`: `ALL_REVC_STREAMING_TESTS ok=true` (45.02 s vs baseline
  ~153 s) — all full-city counts, Littleha sample coords, Phase A/B hysteresis,
  eviction/remap invariants and determinism snapshot (`snap1_len=11811`) match.
- `tests_hud` uses original full `scene::load_txd_textures` path (unchanged
  after rejected bulk-hash experiment; hash oracle confirmed unchanged).
- Fast TXD decode hash identical for 4 real TXDs.
- Full `run_freeroam.py` verification result: **exit 0, verify_freeroam.py
  60/60 PASS** (`out/freeroam_verification.json ok=True`), shell wall 386.51 s;
  `tests_streaming` 45.38 s vs baseline 148.77–153.20 s; `freeroam` 264.90 s
  with old provider (264.899 s) and 254.78 s with new provider;
  all unit markers passed and PPMs byte-identical.

## Limits / caveats

- Full-city text parse is still ~14–16 s for 36 IPL files (mostly per-byte
  Vine tokenization); further speed needs word-level token scanning or a
  predecoded index asset, both larger changes.
- Provider optimization lives in the experiment directory; without switching
  `revc-slice/run_freeroam.py` to it, the old provider costs ~6 s extra on
  full-city text reads + IMG reads (old-provider run still passes all tests).
- `sector_grid_build`/`streaming_update` still use persistent `Array`/`Map`
  operations in Vine; avoiding per-tick allocation in `streaming_update`
  candidate arrays / `refresh_stats` is possible but small relative to
  collision broadphase and raster/ticks.
- Remaining startup costs outside this scope: HUD/font TXD full decode
  ~11.1 s (only 7 textures used), `ifp` parse ~5.3 s, COL file reads via Asset
  ~? (old adapter 17.7 s includes packing; improved adapter reduces packing),
  initial streaming model/TXD decode (14 TXDs, 21 models) still dominates
  streaming setup, and 216 gameplay ticks/collision broadphase (~157 s) and
  4 rendered frames (~86 s) remain owned by other workstreams.
- No fixtures/assets were modified; no `librw/render` or `scene/draw` edits.

## Next steps / integration order

1. Switch `vine-city/experiments/revc-slice/run_freeroam.py` (and/or
   `librw-world/asset_source.vi`) to the optimized Asset adapter; measure
   old-vs-new provider in full suite (~+6–8 s saving on loads, plus IMG reads).
2. Add selective/lazy HUD & font TXD decoding (`hud_assets_load_from_buffers`
   only needs 7 named textures) in a follow-up touching `revc/renderer/hud.vi`
   + `librw/scene/texture.vi`; biggest remaining fixed cost (~11 s).
3. Move `parse_ipl` to a compact word-level tokenizer or predecoded placement
   cache; target <5 s; also consider lazy collision file loading (only load
   area COLs whose sectors become resident) after updating verifier counts.
4. Add a shared model/TXD decode benchmark into `revc-perf-profile` and compare
   with tiled/raster gains; consider `map_unordered` worker decode once host
   scheduling is enabled.
5. Apply the same `by_sector` cell query to `sector_grid_query` /
   `assemble_instanced_world` if used in non-free-roam paths.
