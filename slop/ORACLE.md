# Librw oracle testbench (`exp/librw-oracle`)

Status: **selected & implemented** on branch `exp/librw-oracle` (base
`9f7f34a9`).  Files live in `vine-city/testbench/librw/**` (harnesses,
fixtures, README) and this note.  No `vine-city/librw/**` library modules or
reference clones were modified.  Related notes: `slop/HANDOFF.md`,
`slop/DISPLAY.md`, `slop/MESH.md`, `librw/README.md`.

## Goal / outcome

Provide a source-of-truth librw oracle for Vine port parity work:

1. NULL-platform data oracle (`librw_dump`) loading DFF/TXD through the
   unmodified reference librw clone (`RW_NULL`), emitting deterministic JSON
   with exact values or FNV-1a 64 hashes for frames (names/parents/local+LTM
   matrices), atomics, geometry buffers/triangles/mesh splits/morphs/bounds,
   materials (colors/surface props/textures/MatFX/UVAnim/UserData), plugins
   (Mesh/NativeData/Skin/HAnim/MatFX/UVAnim/UserData/atomic/material rights),
   raw extension chunk inventory (NodeName, 2dfx, collision, extra colors,
   etc.), and TXD dictionaries/textures (mip metadata, raw level hashes,
   decoded RGBA hashes + alpha stats via librw `Raster::toImage()`).
2. Comparison wrapper (`compare.py`) against the Vine parser (`mesh-base/
   mesh_lib.vi`, via a temp appended exporter) and existing
   `mesh_info.json`/`verification.json` reference JSON; fixtures under
   `vine-city/testbench/librw/fixtures/`.
3. GL3 offscreen render oracle (`render_capture.cpp`) + reference PPM capture.

## Selected decisions

- **Direct source compilation instead of cmake/premake.**  This shell has
  `g++ 16.2.1`, `gcc`, `make`, but no `cmake` or `premake5`.  `build.sh`
  compiles `find src -name '*.cpp'` with `-DRW_NULL -DLODEPNG_NO_COMPILE_CPP`
  into `/tmp/opencode/librw-oracle-build/null/librw_null.a` (~8 s) and links
  `librw_dump`.  Reference clone remains read-only.  All platform `.cpp`
  files compile under their guards, including the CPU `d3d/d3d*.cpp` paths
  that give usable D3D8/D3D9 TXD parsers and raster level storage under
  `RW_NULL`.
- **Register exactly the clumpview plugin set** before `Engine::open/start`:
  Mesh, NativeData, AtomicRights, MaterialRights, Skin, UserData, HAnim, MatFX,
  UVAnim.  Skipped PS2 PDS/ADC and Xbox vertex-format plugins (PC VC assets).
- **Texture resolution:** call `Texture::setLoadTextures(false)` +
  `Texture::setCreateDummies(true)`.  Paired `--pair DFF,TXD` loads TXD,
  `TexDictionary::setCurrent(txd)`, then loads DFF so material `Texture*`
  resolves to the dictionary texture; standalone `--dff` retains name/mask via
  dummies without touching disk search.
- **Frame names from raw extension scan.**  librw does not implement
  NodeName (`0x0253F2FE`); `librw_dump` parses raw FrameList extensions to
  map raw index -> name, and maps raw frame indices to librw `Frame*` by
  replicating `addChild` prepend ordering.  All 27 Infernus / 31 wheels
  names/parents verified against Vine parser.
- **Raw extension reporting.**  librw has no object model for 2dfx/extra
  colors/collision/NodeName; a recursive raw chunk scanner emits
  `raw_extensions[]` with type/name/path/payload length/FNV hash for all
  extension/plugin chunks (`--raw-chunks` adds full tree).  This gives
  downstream agents visibility into coll/2dfx/extracolors chunks without
  inventing librw fields.
- **Hash definition.**  FNV-1a 64-bit over canonical little-endian bytes
  (matrix right/up/at/pos, V3d/V2d arrays, RGBA struct byte order for prelit
  colors, uint16 triangle indices/matId, uint16 mesh indices, exact raw level
  bytes, top-down RGBA decoded image bytes from librw).  Documented in
  testbench README; `--values` emits exact arrays when needed.
- **GL3 offscreen route: compiled `RW_GL3` + `LIBRW_SDL2` against tracked
  `reVC/vendor/sdl2/include` + `/lib64/libSDL2-2.0.so.0`, run with
  `SDL_VIDEODRIVER=offscreen` (EGL + Mesa llvmpipe).**  This works with no X11/
  Wayland server and no cmake.  `render_capture.cpp` converts D3D8/D3D9 rasters
  via `Raster::convertTexToCurrentPlatform`, renders with same world lights as
  clumpview, frames using Vine `compute_bounds`-equivalent world vertex bbox
  (center, half-diagonal radius, dist=radius*2.15), focal 2.1/near .5/far 200,
  clear `0x1b222c`, reads `camera->frameBuffer->toImage()` (already top-down)
  and writes P6 PPM + JSON metadata.
- **Reference render fixture captured:** `fixtures/librw_render_infernus_
  front34.ppm` 320x240, `fnv1a64=66b46821bd33b6de`,
  `non_background_pixels=12875`, `unique_colors=3748`.  Eye matches Vine
  front34 `[3.27332878, 5.50745249, 2.39808726]`; coverage close to Vine's
  12848 non-bg pixels (shading/pipeline differ; expected renderer difference).

## Alternatives considered (including rejected/deferred)

1. **cmake/premake build** — rejected only because unavailable; direct compile
   works and avoids generated reference-tree files.  Can switch later if cmake
   is installed; source list is simply all `src/**/*.cpp` + `glad.c` for GL3.
2. **GLFW + system headers** — rejected; `libglfw.so.3` exists but no
   `glfw3.h`; writing a dlopen/header shim was unnecessary because SDL2 vendor
   headers exist.  System `/usr/include/GL`/EGL/SDL headers absent.
3. **Direct EGL/GLX minimal backend** — deferred; would need EGL headers or
   vendored prototypes + a custom RW GL device backend (only SDL2 and GLFW
   backends exist in librw).  SDL2 offscreen already supplies a GL 4.6 core
   context via EGL/llvmpipe.
4. **OSMesa software context** — unavailable (`libOSMesa` not in ldconfig);
   not needed.
5. **Modifying the tracked Vine parser to add public fields** — rejected
   (ownership constraint: testbench only).  Instead `run_vine_parser_dump.py`
   concatenates `vine_dump_body.vi` to a temporary copy of `mesh_lib.vi`, so
   the exporter can read module-private fields while leaving tracked
   `mesh-base/mesh_lib.vi` untouched.
6. **Streaming JSON character-by-character through a helper `emit(&f,&io)`** —
   tried and rejected; in this Vine/hivm branch it caused latent net errors /
   truncated writes once outputs got larger.  Switched to building strings and
   writing sections once; output is complete and valid.  `hivm` still prints
   `Error: the net created a vicious circle` after flushing valid JSON; the
   runner validates JSON and normalizes success.  Needs a separate Vine/hivm
   compiler/net investigation (not a librw oracle failure).
7. **Emitting `m.tex_index` in the Vine exporter** — tried; reading that I32
   field inside the appended string builder triggered the same net-cycle
   failure (omit it for now; compare material texture names/masks instead).
   Debug loop printing `tex_index` separately works, so likely an interaction
   with the appended-module/string path; deferred.
8. **Storing full pretty oracle JSON fixtures** — chose compact JSON fixture
   (~214 KB for Infernus+wheels) and compact comparison report (~130 KB);
   `--values`/`--raw-chunks` available on demand rather than committing huge
   value arrays.  Build binaries live outside repo in `/tmp/opencode`.

## Findings / comparison results

Verified via `python3 vine-city/testbench/librw/run_oracle.py` and
`fixtures/comparison_report.json`:

- **Infernus DFF** (paired with infernus.txd): version `0x34003`, build
  `0xffff`; 27 frames, 12 atomics, 12 geometries, 41 materials, 2429 verts,
  1915 tris.  **All** frame names/parents/local+LTM matrix hashes, atomic
  records, geometry flags/counts/bounds, positions/normals/UVs/triangles
  hashes, and material color/surface/texture checks match the Vine parser
  exactly.  Oracle-only metadata now available: 12 mesh splits
  (`total_indices=3693`), MatFX plugin records on 21 materials (raw extension
  count `MATFX=32`, plus `BINMESH=12`, `HANIM=27`, `MORPH=12`, `NODENAME=27`,
  `SKYMIPMAP=25`).
- **Wheels DFF** (paired with wheels.TXD): 31 frames, 20 atomics, 20
  geometries, 50 materials, 1843 verts, 1460 tris; all frame/atomic/geometry/
  material checks exact.  Oracle-only: 20 mesh splits (`total_indices=2723`),
  raw `BINMESH=20`, `MATFX=20`, `MORPH=20`, `NODENAME=31`.
- **TXD metadata:** all 5 InferNus + 11 wheels textures match version/device/
  names/masks/format/depth/levels/filter-addressing/compression/level0 size,
  and librw's raw level0 payload hash matches Vine-reported offset/size.
- **Discovered mismatch — DXT1 RGB565 expansion:** DXT3 alpha-mask textures
  `white64a`/`white128a` decoded RGBA hashes match exactly; **all 14 DXT1
  textures differ** between librw and Vine.  Librw expands 5/6-bit channels as
  `v*255/(31|63)`; Vine uses bit replication `(v<<3)|(v>>2)` /
  `(v<<2)|(v>>4)`.  Max channel delta = 1, but it changes decoded colors,
  `unique_rgba`, and hashes.  Exact differing pixels (in report):
  Infernus `infernus86speca` 236/4096, `infernus86body128a` 13056/16384,
  `infernus868bit128` 3797/16384; wheels 11 textures 484..1996 / 4096 each.
  `unique_rgba` (librw vs Vine): 124/125, 947/965, 831/863 for InferNus.
  Existing `verification.json` used a Python decoder with the same bit
  replication as Vine, so it reported `raw_exact_match=true` and missed this
  librw divergence.  **Next action for RenderWare port:** decide whether Vine
  DXT decode matches librw (`v*255/(31|63)`) for oracle parity; likely yes
  since VP/VC D3D8 hardware did `*255/31`.
- **Existing reference JSON checks:** all top-level dff counts/bounds/
  geometry_stats/materials and texture metadata/alpha stats pass; only the
  DXT1 `unique_rgba` + decoded pixel differences above fail.
- **Generic VC assets test:** `generic.txd` (35 textures, all DXT1/DXT3,
  levels=1) and paired `arrow.DFF`, `zonecylb.DFF`, `wheels.DFF` all load and
  dump quickly (~8-15 ms), including mesh splits; useful for broader corpus.

## Verification performed

- `./vine-city/testbench/librw/build.sh all` builds both binaries cleanly
  from the reference clone to `/tmp/opencode/librw-oracle-build/bin/`.
- `python3 vine-city/testbench/librw/run_oracle.py` regenerates oracle/Vine
  fixtures, comparison report, and GL3 PPM capture (exit 0; report
  `structural_ok=true`, 34 expected DXT1 pixel-decode failures).
- Generic asset smoke tests: `--txd models/generic.txd`, `--pair` arrow/
  zonecylb/wheels; all `loaded=1`, expected counts.
- GL3 capture deterministic across 3 repeated runs (same sha256); outputs P6
  header `P6\n320 240\n255\n` and `render_capture` metadata fixture.
- `hivm` release binary built with `cargo build -q --release --bin hivm` for
  the Vine parser harness; temp mesh_lib copy lives in `/tmp`, not repo.

## Open questions / next experiments

1. Extend oracle comparison to skinned/HAnim/MatFX/UVAnim assets (none in the
   InferNus/wheels corpus; plugin dump paths implemented but only empty
   UserData/Skin/HAnim observed, MatFX material/atomic plugin records present).
2. Add DXT5 / uncompressed / PAL8/PAL4 TXD cases and compare `Raster::toImage`
   conversion + mip levels against Vine.
3. Investigate `hivm` net-cycle warning / `tex_index` field issue in appended
   exporter; improve Vine harness to emit `tex_index` and avoid post-flush
   error.
4. Build a render-diff runner comparing `render_capture` PPMs with Vine
   software renders using matching camera/material/lighting state (current
   reference shading uses librw's default lighting/pipeline; coverage matches
   framing, not pixels).
5. Decide DXT RGB565 rounding policy in Vine port and update fixtures/report
   once port matches.

---

## Expansion — new Vine librw-core oracle, corpus & GL3 scenarios (`exp/librw-oracle2`, Dec 2026)

Status: **implemented and verified** on branch `exp/librw-oracle2` (base
`d7c283bc`, all subsystems merged).  Detailed corpus note:
`slop/ORACLE_CORPUS.md`.  Experiment summary/report:
`vine-city/experiments/librw-oracle/{README.md,results/parity_report.json}`.
Owned testbench files updated/added under `vine-city/testbench/librw/**`;
`vine-city/librw/**` was **not modified**.

### What changed

- **Generic Vine core dumper (`vine_librw_dump.vi` + `run_vine_librw_dump.py`)**:
  uses `#librw` core modules (`clump`, `geometry`, `material`, `texture`,
  `raster`, `animation/hanim+skin`, `plugins/matfx`) — not `mesh_lib` — and
  emits `vine-librw-dump/1` JSON with the oracle FNV-1a 64 hashing contract.
  `run_vine_librw_dump.py` generates a temp entrypoint with asset jobs and
  runs `hivm` with `--lib vine-city/librw`.
- **New comparator (`compare_librw_core.py`)**: compares oracle vs new Vine
  dumper for all TXD texture metadata/levels (raw + decoded RGBA hashes/alpha
  stats, all mips), frame/atomic/geometry/morph/mesh/material/skin/matfx/hanim
  records, bounds/totals and plugin ID inventory; records not-yet-emitted
  fields as `known_gaps` (never silently ignores actual mismatches).  Old
  `compare.py` (legacy `mesh_lib` parser) kept available and still works.
- **Corpus (`corpus_manifest.json` + `run_corpus.py`)**: stable 16-asset
  manifest (relative sources/`gta3.dir` entries + feature tags, no game
  bytes), temp extraction under `/tmp/opencode/librw-oracle-corpus`, oracle +
  Vine dumps + comparison.  Covers vehicles (`infernus`, `admiral`, `banshee`,
  `taxi`), generic wheels, skinned peds (`player`, `wmyri`), world/LOD
  (`lh_haiblockc1`, `gf_clubhouse1`+`golf_clubhouse1.txd`, `LODbuildws07`),
  loose TXDs (`generic.txd`, `hud.txd`, `MISC.TXD`, `particle.txd`), and
  standalone generic DFFs (`arrow.DFF`, `zonecylb.DFF`).
- **GL3 render oracle scenarios (`src/render_capture.cpp` + fixtures)**:
  - model options for camera/FOV (`--fov`, `--eye/--target/--up`),
    lights (`--ambient`, `--directional`, `--dir-angle`), fog (`--fog-start`,
    `--fog-color`), states (`--cull`, `--ztest`, `--zwrite`, `--filter`), and
    `--filter-hidden`;
  - corrected wheels assembly via `--wheels-dff/--wheels-txd`: raw NodeName
    frame mapping finds `wheel_rim_l0`, scales geometry 0.74, attaches four
    atomics to Infernus `wheel_rf/rb/lf/lb_dummy` frames; `--filter-hidden`
    removes `_dam/_vlo/_lo` atomics;
  - synthetic scenarios: `synthetic_alpha` (opaque/semi-alpha/alpha-0 +
    texture checker cutout), `synthetic_lighting` (3 normals + ambient/
    directional light), `synthetic_fog` (4 depths, fog start/far/color),
    `synthetic_mip` (64x64 autogen-mip checker with nearest/linear/
    mipnearest/miplinear + wrap/clamp), `synthetic_im2d_charset` (im2d rects/
    line + VGA Charset text);
  - 7 deterministic PPM+JSON fixtures committed under `fixtures/`:
    Infernus raw no-wheels, corrected Infernus+wheels, and the five synthetic
    scenarios (model 320x240; synthetic 160x120).
- **End-to-end runner (`run_parity.py`)**: builds oracle binaries (outside
  repo in `/tmp/opencode/librw-oracle-build`), runs Infernus+wheels + corpus
  data comparisons, runs each render scenario twice for determinism and
  compares to committed fixtures, records informational Vine-vs-oracle render
  diffs, writes `vine-city/experiments/librw-oracle/results/parity_report.json`.
  `--update-fixtures` writes committed fixtures; temp work dir default
  `/tmp/opencode/librw-oracle-parity`.

### Findings / verification

- `python3 vine-city/testbench/librw/run_parity.py` → **`summary.ok=true`**:
  - Infernus+wheels data: **3673/3673 checks match**, 0 mismatches; all
    decoded mip pixel hashes match (new core already uses librw
    `v*255/(31|63)` RGB565 expansion).
  - Corpus data: **20317/20317 checks match**, 0 mismatches across 16
    manifest assets (14 TXD + 12 clump records).
  - Render: 7/7 scenarios deterministic + fixture hash match.  Corrected
    Infernus+wheels oracle fixture `fnv1a64=5214576c650defba`, non-bg 12359,
    matches existing Vine corrected render coverage exactly (non-bg 12359,
    IoU 1.0, MAE 0.5227/channel, 1.689% pixels diff >8 — expected backend
    shading difference).  Raw no-wheels oracle fixture unchanged
    (`66b46821bd33b6de`); vs Vine filtered no-wheels known diff IoU 0.9148.
- Bugs/issues found and handled without editing `librw`:
  - Vine/hivm linear ordering: calling `b.byte_len()` inline while also
    borrowing `&b` in the same call creates latent net-cycle runtime failure
    (`Error: the net did not return its IO handle / vicious circle`).  Compute
    `len` in a local first.
  - Vine shadowing inside a loop (`let h = h8(h,...)` then later `h = ...`)
    leaves outer `h` unchanged; fixed `hash_colors`.  This initially made all
    prelit color hashes FNV-empty; world corpus caught it.
  - Old skin format has `0xdeaddead` 4-byte tag before each 64-byte inverse
    matrix; fixed skin inverse-matrix hash for `player`/`wmyri` to match
    oracle (all four skin hashes now compared).
  - `LODbuildws07` pair: librw `--pair` appends 3 raster-less dummy textures
    for unresolved DFF material refs (29 TXD -> 32 dumped), Vine core leaves
    dictionary at 29; comparator validates trailing extras are raster-less and
    compares all 29 real textures (documented `txd.pair_dummy_textures`).
  - Synthetic unlit geometry in librw GL3 rendered black without `PRELIT`
    vertex colors because the default vertex shader always reads `in_color`
    (GL default attribute 0,0,0,1); synthetic quads now provide opaque-white
    prelit colors so material/texture modulation behaves as intended.
- `python3 vine-city/testbench/librw/compare.py --skip-run --skip-vine`
  still runs the legacy parser compare (`structural_ok=true`, 34 expected old
  `mesh_lib` DXT1 RGB565 failures recorded in old report); old fixtures kept.
- Corpus scan of all 4617 DFF entries in `models/gta3.img` found **no**
  2dfx (`0x0253F2F8`), extra-color (`0x0253F2F9`) or collision (`0x0253F2FA`)
  plugin signatures; those raw-preservation paths remain known gaps/untested.
  `lh_*`/`LOD*` world samples do exercise SKYMIPMAP/DXT/mip and many
  materials; `player`/`wmyri` exercise Skin/HAnim/Rights.

### Alternatives considered (new work)

1. **Use an independent Vine raw exporter per corpus asset / patch
   `mesh_lib.vi`** — rejected: new port must use `#librw` core modules;
   temp generated entrypoint + reusable `vine_librw_dump.vi` avoids touching
   tracked library and scales to arbitrary jobs.
2. **Hash only structural fields or skip decoded pixels** — rejected:
   requirement is structural *and* pixel-hash parity; full mip raw+decoded
   hashing passed corpus (and deduplicated level0 decode saved ~half the
   runtime).
3. **Patch `vine-city/librw` to add missing fields (unique_rgba, raw
   scanner, hierarchy tables)** — deferred/rejected for this experiment
   (avoid edits owned by other agents; no core bug found in compared fields).
   Dumper omissions are recorded as known gaps instead.
4. **Render wheels as a separate `World` clump at origin or only wheel-only
   capture** — rejected in favor of corrected static attachment (raw NodeName
   frame map + 4 scaled geometry atomics on dummy frames) because it matches
   Vine preprocessing and gives exact coverage/IoU comparison; still cheap in
   the existing GL3 harness (no new build dependency).
5. **Use `sk::InitRW`/skeleton for GL3 scenarios** — rejected: render_capture
   already has minimal Engine open/start and SDL2 offscreen setup; synthetic
   scenario helpers construct Raster/Texture/Geometry/Clump/World directly,
   and `Charset::open()` is called explicitly for im2d/charset.
6. **Make synthetic textures from PNG files / assets** — rejected: procedural
   Raster upload keeps scenarios deterministic and asset-free; checker/mip
   patterns are generated in C++ and uploaded via `Raster::lock/unlock`.
7. **Write fresh fixtures unconditionally from `run_parity.py`** — rejected
   by default (would mask fixture drift); default compares to committed
   fixtures and fails on mismatch, `--update-fixtures` is explicit.

### Known gaps / limitations

See `slop/ORACLE_CORPUS.md` for the full list; main ones: Vine dumper does
not emit `unique_rgba`, raw extension paths/payload hashes, typed UVAnim/
UserData/MatFX embedded texture refs, HAnim hierarchy tables, skin RLE/split
data, light/camera objects, or 2dfx/collision/extra-color blob summaries;
GL3 render parity is deterministic-oracle + coverage/metrics comparison, not
byte-exact against Vine's software renderer; corpus full data run ~2 min;
no Vine implementation of the synthetic render suite yet (Vine render
library tests exist separately in `experiments/librw-render`).

### Open questions / next experiments

1. Wire `#librw::plugins` typed parsers (UVAnim/UserData/MatFX embedded
   textures/Skin split/HAnim hierarchy) into core/dumper path and compare
   those fields; add a synthetic fixture containing 2dfx/extra-colors/
   collision chunks (or raw-scan preservation tests) since VC archive DFFs
   lacked them.
2. Add Vine-renderer scenario runner matching the five synthetic GL3 fixtures
   with tolerance metrics (alpha/blend, lighting, fog, mip/filter, im2d/
   charset) and canonicalize cross-backend tolerance thresholds.
3. Optimize corpus dumping (parallelize per-asset jobs or cache decoded
   texture hashes) so full parity runs are < 30 s; keep `unique_rgba` deferred
   unless a use case needs it.
4. Investigate/remove latent hivm linear-net post-flush warning for
   generated string-heavy dumpers (valid JSON is currently accepted with
   warning).

---

## Integrated scene dump/compare + scenario expansion (`exp/librw-oracle3`, Dec 2026)

Status: **implemented and verified** on branch `exp/librw-oracle3` (base
`fd48cb6e`, all subsystems + second-wave merges).  Baseline/regression
checklist: `slop/ORACLE_PARITY_STATUS.md`.  Owned files: `testbench/librw/**`,
`experiments/librw-oracle/**`, `slop/ORACLE*.md`; no `vine-city/librw/**`
changes.

### What changed

- **`#librw::scene` render parity path**:
  - `testbench/librw/scene_render.vi` — Vine program module rendering
    Infernus+wheels (corrected preprocessing) and filtered Infernus no-wheels
    through `#librw::scene`/`#librw::render` at 320x240 front34 with the
    oracle camera/lights/render options: clear `0x1b222c`, `CULL_NONE`,
    `DEPTH_LEQUAL`, shade smooth, fog off, alpha test GE/10, single pass,
    default ambient 0.4 + directional 0.7 rotated 150°, camera focal 2.1 /
    near 0.5 / far 200 from scene bounds.  Also writes the new scene metadata
    JSON.
  - `testbench/librw/run_scene_parity.py` — generates a temporary entrypoint
    under the external build dir, runs the scene render, compares against
    `fixtures/librw_render_infernus_wheels_front34.ppm` and raw
    `fixtures/librw_render_infernus_front34.ppm` with tolerance metrics
    (nonbg/IoU/MAE/pct>8) and known-diff expectations, checks scene metadata
    against oracle fixtures (16 textures/49 mip levels, geometry totals,
    atomics/preprocessing, MatFX resolution, lights/cameras), and writes
    `experiments/librw-oracle/results/scene_parity_report.json`.
  - `run_parity.py` runs scene parity by default (`--skip-scene`,
    `--scene-report`, `--scene-runs` options); it is independent of the
    2.5min corpus and remains available with `--skip-corpus` (`make
    parity-fast`).  Current scene run ~32s (single run; `--runs 2` verifies
    determinism).
- **GL3 scenarios/fixtures** (`src/render_capture.cpp` + 3 new fixtures):
  - skinned peds `player_skinned_front34` and `wmyri_skinned_front34`
    (extracted at run time from `gta3.dir`; plugins registered; explicit
    `Skin::setPipeline`; metadata records `skinned_atomics=1`,
    `skin_pipeline=gl3_skin`; bind pose with identity bone matrices because
    no HAnim animation update is performed);
  - `synthetic_matfx_env`: MatFX ENVMAP expected pixels
    `(128,96,64)` from base 64 grey + 0.5 * env `(128,64,0)`, plus DUAL and
    UVTRANSFORM panels documenting librw GL3 fallback (gl3matfx implements
    ENVMAP only).  Vine dual/UV-transform expected semantics remain covered
    by `experiments/librw-render2`.
- **Data dumper/comparator hardening** (`vine_librw_dump.vi`,
  `compare_librw_core.py`):
  - emit/compare full HAnim hierarchies (flags/nodes/parent/interpolator/node
    info), resolved MatFX embedded texture metadata (name/mask/filter/
    addressing/raster format/dims/platform/type/alpha), material texture
    raster metadata, triangle material-id histograms, atomic `matfx_effects`,
    and exact raw-extension payload multiset (type/length/version/build/
    FNV-1a64 hash);
  - closed known gaps in report: `hanim_hierarchies`,
    `matfx.embedded_texture`/`matfx.fx_texture_metadata`,
    `material.texture.raster_metadata`, `geometry.triangles.material_counts`,
    `raw_extensions.payload_hashes`; stale unconditional gaps for absent
    UVAnim/UserData/pipeline are now conditional/null-checked;
  - `geometry.mesh.serial_num` confirmed as a librw runtime counter (not DFF
    stream data) and kept as a documented gap.

### Findings / verification

- `python3 vine-city/testbench/librw/run_parity.py --skip-build` (temp oracle
  build in `/tmp/opencode/librw-oracle-build`) → **`summary.ok=true`**:
  - Infernus+wheels data **5250/5250 checks**, 0 mismatches, 12 known-gap
    fields; raw-extension payload hashes exact (135/135 on Infernus, 20/20
    wheels).
  - VC corpus **27917/27917 checks**, 0 mismatches across 14 TXDs + 12 clumps
    (16 manifest assets), 14 known-gap fields (corpus includes `skin.rle_data`
    + `txd.pair_dummy_textures`).
  - GL3 render **10/10** scenarios deterministic and fixture-hash matching
    (existing 7 hashes unchanged; new: `synthetic_matfx_env`
    `fb6270b9b4cd7797`, `player_skinned_front34` `0043c702e3704834`,
    `wmyri_skinned_front34` `f5e2625bf7755f39`).
  - Scene parity `ok=true`: wheels nonbg 12359/12359, IoU 1.0, MAE
    1.007/channel, pct>8 5.182%; no-wheels nonbg 11983/12875, IoU 0.9148,
    MAE 4.8415, pct>8 13.534% (expected raw/unfiltered oracle vs corrected
    filtered scene + GL3/software shading); scene metadata 10/10 checks.
- `run_scene_parity.py --runs 2` repeated outputs identical sha256/fnv1a64
  (wheels `e426810dac0dd8a4`, no-wheels `2fe0caf80c52955e`); default one-run
  mode kept fast (~32s vs ~64s for two).
- Existing fixtures regenerated via `--update-fixtures` retained byte-identical
  PPM/JSON for the 7 prior scenarios.

### Alternatives considered (new work)

1. **Reuse old `librw-scene` / `librw-render` PPMs for scene parity** —
   rejected: those use the old default options (cull back/depth LESS/two
   pass) and not oracle-exact options; requirement is a new `#librw::scene`
   dump/compare path.  New program renders fresh outputs with oracle options.
2. **Use oracle fixture camera explicitly for no-wheels comparison** —
   considered; scene path derives camera from filtered scene bounds, while raw
   oracle uses raw unfiltered bounds.  Kept scene-derived camera and documented
   the expected hidden-atomic/bounds difference (IoU 0.9148) instead of
   hiding it by forcing raw camera; exact corrected wheels path still matches
   oracle bounds/camera (IoU 1.0).
3. **Render twice by default for determinism** — rejected for speed after
   confirming determinism with `--runs 2`; default single run (~32s) and
   `--runs 2` available.  Report records `determinism_verified`.
4. **Make corpus opt-in / change `run_parity.py` defaults** — rejected:
   existing full run must keep checking corpus; added fast `--skip-corpus`
   (`make parity-fast`) and scene parity is independent of corpus assets.
5. **Render skinned ped animation** — not done: GL3 skin pipeline and data
   are exercised, but no animation clip is loaded/applied; fixtures are bind
   pose with identity bone matrices.  HAnim hierarchy data parity is checked
   in the data oracle instead.
6. **Synthetic DUAL/UVTRANSFORM expected pixels in GL3** — rejected because
   librw `gl3matfx` only implements ENVMAP (DUAL/UVTRANSFORM use fallback);
   synthetic panels document fallback and Vine expected semantics remain in
   `librw-render2` tests.  ENVMAP expected pixels are asserted by fixture +
   metadata.
7. **Add a separate synthetic DXT1/RGB565 mip scenario** — deferred: real
   Infernus/wheels fixtures already exercise DXT1/DXT3 mip chains and the
   data oracle compares every decoded level; synthetic_mip covers filter
   modes.  Could be added if a GL3-upload-specific regression appears.
8. **Add synthetic DFF with UVAnim/UserData for oracle compare** — deferred:
   VC corpus assets in scope have no material UVAnim/UserData/2dfx chunks
   (and wire notes synthetic DFF hits oracle NULL/driver issues); comparator
   records those as known gaps only when present, and core/wire plugin
   parsing has unit coverage in `librw-plugins`/`librw-wire`.

### Known gaps / limitations

- Remaining data known gaps: `atomic.bounding_spheres`, `atomic.pipeline`,
  `cameras`/`lights` (empty in corpus), `decoded.unique_rgba`,
  `frame.children_object_list`, `geometry.mesh.serial_num` (runtime),
  `material.ref_count`, `skin.rle_data`, `texture.raw_stride/ref_count/
  user_data/raw_extensions`, `txd.pair_dummy_textures`.
- GL3 vs Vine software shading pixel differences are expected; scene parity
  uses tolerance thresholds and exact coverage for corrected wheels, not
  byte-exact pixels.
- Scene render cost ~32s for two views; full corpus run ~2.5min.
- No GPU/device acceleration; all rendering semantics remain Vine software.

---

## Corpus render coverage + integrated scene parity (`exp-librw-oracle4`, Dec 2026)

Status: **implemented and verified** on branch `exp-librw-oracle4` (base
`c58abe3b`).  Owned paths: `vine-city/testbench/librw/**`,
`vine-city/experiments/librw-oracle/**`, `slop/ORACLE*.md`; no
`vine-city/librw/**` edits, no assets/references committed.  Detailed corpus
note: `slop/ORACLE_CORPUS.md`; regression baseline:
`slop/ORACLE_PARITY_STATUS.md`.

### What changed

- **GL3 harness (`src/render_capture.cpp`)**:
  - model metadata now reports `model`/`label` (`--label`), `atomics_dff`/
    `atomics_rendered`, `hidden_atomics_filtered`, `wheels_attached`, unique
    rendered geometry/material/vertex/triangle totals, world bounds
    (`bounds_min/max/center/radius`), `txd_textures`/`txd_dummy_textures`,
    `material_texture_refs`/`material_dummy_texture_refs`,
    `skinned_atomics`/`skin_pipeline`;
  - missing/dummy handling counted explicitly: `LODbuildws07` reports
    `txd_textures=32`, `txd_dummy_textures=3`,
    `material_dummy_texture_refs=3`; unpaired `zonecylb.DFF` reports
    `txd_textures=0`, `material_dummy_texture_refs=1` (verified smoke);
  - 7 new 320x240 corpus fixtures captured from manifest/IMG extraction:
    `admiral_front34`/`admiral_raw_front34`, `banshee_front34`/
    `banshee_raw_front34` (filtered hides 12/8 `_dam/_vlo/_lo` atomics;
    raw keeps all), `lh_haiblockc1_front34` (11 textures/51 mats),
    `gf_clubhouse1_front34` paired with `golf_clubhouse1.txd` (19 textures/
    11 mats), `LODbuildws07_front34` (3 missing TXD refs -> dummy textures);
  - existing 10 fixture PPMs remained byte-identical (only JSON metadata
    regenerated with the new accounting fields).
- **Generic scene asset renderer (`scene_render.vi`)**:
  - `oracle_render_options(width,height)` / `asset_scene_config(w,h,hide)`;
  - `render_scene_asset` loads arbitrary DFF+TXD via `load_clump_scene` with
    explicit raw/filtered config, derives camera from scene bounds, renders
    through `#librw::scene`/`#librw::render`, writes PPM + metadata JSON;
  - `render_infernus_mode` renders wheels-only or no-wheels-only targets so
    the two Infernus views can run in parallel; `render_scene_pair` preserved.
- **Scene parity runner (`run_scene_parity.py`)**:
  - extracts manifest corpus entries at run time into temp corpus dir, renders
    11 targets: Infernus wheels/no-wheels, admiral/banshee filtered+raw,
    player/wmyri bind-pose skinned peds, lh_haiblockc1/gf_clubhouse1
    buildings, LODbuildws07 missing/dummy texture case;
  - parallel independent hivm tasks (`--workers`, default 4; single run ~40s
    same wall time as prior 2-render sequential run); `--runs 2` checks
    determinism across all outputs; `--skip-assets` renders only Infernus;
  - per-asset metadata checks against GL3 fixture metadata (8/8 each, 9/9
    peds: atomics, hidden filtering, real TXD textures, unresolved/dummy refs,
    unique used geoms/materials/verts/tris, bounds center/radius, skin
    atomics/rigs, wheels);
  - report schema `librw-scene-parity-report/2`; `run_parity.py` embeds
    render/asset metrics and asset metadata summary.
- **`run_parity.py`**: extracts all corpus render assets, captures **17** GL3
  scenarios twice (old 10 + new 7), adds corpus render known diffs, passes
  `--corpus-dir`/`--scene-workers`; `--skip-corpus` default fast subset remains
  feasible (~scene 40s + data dump + 17 captures).
- **Makefile**: added `update-fixtures` and `scene-parity-determinism`;
  build dir remains `/tmp/opencode/librw-oracle-build`.

### Findings / metrics

Scene parity vs GL3 fixtures (all `ok=true`; coverage IoU / MAE / pct>8):

- Infernus+wheels: 12359/12359, IoU 1.0, MAE 1.007, 5.182% (GL3 shading diff).
- Infernus no-wheels: 11983/12875, IoU 0.9148, MAE 4.8415, 13.534% (raw
  unfiltered oracle + raw bounds vs filtered scene).
- Admiral filtered/raw: IoU 1.0 both; MAE 0.7926 / 0.2976; pct>8 3.016% /
  1.064%.
- Banshee filtered/raw: IoU 1.0 both; MAE 0.2171 / 0.1496; pct>8 0.961% /
  0.444%.
- Player/wmyri peds bind pose: IoU 0.9973 / 0.9979, MAE 0.0945 / 0.0725,
  pct>8 0.094% / 0.055% (per-vertex skinning/weight quantization known diff);
  scene metadata skin_atomics=1, rigs=1 matching GL3 `skinned_atomics=1`.
- lh_haiblockc1: IoU 1.0, MAE 2.4939, pct>8 6.314%.
- gf_clubhouse1: IoU 1.0, MAE 7.8485, pct>8 12.227% (higher shading delta,
  still tolerance-bounded).
- LODbuildws07: coverage IoU 1.0, non-bg 26100/26100; MAE 67.8238, pct>8
  33.984% — **known diff** missing/dummy textures: GL3 renders 3 dummy-textured
  materials black (2 colors), scene has 3 unresolved refs and draws fallback
  material colors (150 colors); coverage-only check with loose sanity bounds.
  Metadata: scene textures 29 vs GL3 32-3 dummy, unresolved_refs 3 vs GL3
  material_dummy_refs 3.

New fixture hashes (`fixtures/librw_render_*.ppm`, all deterministic twice):

- `admiral_front34`: `b3ef9ea47fcfbe1b`, non-bg 11997, bbox `[92,85,263,203]`
- `admiral_raw_front34`: `eff6c5fa092161e8`, non-bg 12982, bbox `[91,79,270,201]`
- `banshee_front34`: `db1e48dff85cd5d4`, non-bg 11036, bbox `[93,88,263,200]`
- `banshee_raw_front34`: `2228102487e65513`, non-bg 11440, bbox `[93,84,266,197]`
- `lh_haiblockc1_front34`: `0818416aeba0f202`, non-bg 5482, bbox `[29,109,245,164]`
- `gf_clubhouse1_front34`: `6c77c60fb1399826`, non-bg 9460, bbox `[73,86,236,192]`
- `LODbuildws07_front34`: `356207fd114cbeb7`, non-bg 26100, bbox `[57,65,286,231]`

### Alternatives considered (new work)

1. **Only filtered or only raw vehicle fixtures** — rejected: captured both
   for admiral/banshee so scene `hide_damaged=true/false` both verify with
   exact coverage and hidden-atomic counts (12/8 vs 0); costs extra 226KB PPMs
   but renders run in parallel with no wall-time penalty.
2. **Hard-code one scene program per asset** — rejected: added
   `render_scene_asset` + generated temp entrypoints from manifest paths, same
   pattern as generic data dumper; scales to more corpus assets without
   tracked per-asset Vine code.
3. **One hivm process rendering all assets sequentially** — rejected: 11
   renders would take ~110s+; split Infernus pair plus independent asset tasks
   across temp entrypoints run by ThreadPoolExecutor (`--workers 4` default,
   ~40s total; deterministic outputs verified with `--runs 2`).  Alternative
   parallelizing inside Vine/library rejected (no host threading assumptions in
   `#librw`; harness-level process parallelism is independent and tunable;
   host has 32 cores, ~0.7GB/proc; `--workers 1` restores sequential).
4. **160x120 for new corpus fixtures** — rejected: benchmarks showed per-render
   cost nearly resolution-independent (scene load/texture decode/frame setup
   dominate; 160 vs 320 similar wall time); kept 320x240 consistency with
   existing model fixtures (new fixtures 226KB each).  Synthetic fixtures remain
   160x120.
5. **Attach wheels to admiral/banshee** — deferred: wheels already covered on
   Infernus corrected path; generic wheel attachment for other vehicles would
   need asset-specific wheel source/frame mapping not required by task ("wheels
   optional if practical"). Raw/filtered vehicle coverage gives stronger
   atomic-filter parity evidence.
6. **Exclude LODbuildws07 or make scene emulate dummy-black** — rejected:
   excluded would leave missing/dummy texture path untested in render parity;
   forcing scene to emit black dummy textures would change library/renderer
   semantics outside ownership.  Chose fixture + explicit metadata counts +
   coverage-only tolerance with documented known diff.
7. **Full oracle NULL dump metadata check per corpus asset in scene runner** —
   rejected for speed/repo size: `run_corpus.py` already checks full data parity
   over manifest; scene runner compares against lightweight GL3 fixture
   metadata (atomics/bounds/textures/dummy/skin/used geometry totals) and stays
   independent of the ~2.5min corpus run.  Infernus+wheels retains full oracle
   NULL metadata check (10/10).
8. **Keep old fixture JSON schema and only add new fields on new fixtures** —
   rejected: regenerated all model fixture JSONs with `--update-fixtures` for
   schema consistency; verified all existing PPM sha256/fnv1a64 hashes
   unchanged.  Synthetic JSONs unchanged.
9. **Store scene metadata JSON in repo** — rejected: per-asset metadata can be
   ~115KB; runner keeps it in temp work dir and stores summarized counts/checks
   only in `scene_parity_report.json`; only small PPM/JSON fixtures + reports
   committed.

### Known gaps / limitations (new)

- Cross-backend pixel parity remains tolerance-based, not byte-exact; gf
  building shading delta (MAE 7.85) is largest resolved non-dummy case.
- LODbuildws07 pixel colors differ intentionally due to missing dummy
  textures; only coverage/metadata parity asserted.
- Skinned ped bind pose only; no animation clip applied in render oracle/scene
  path; small per-vertex differences from software vs GL3 skinning/weight
  quantization.
- Missing/unpaired DFF textures: GL3 creates raster-less dummy textures
  (black), scene records unresolved refs and uses fallback/untextured material
  colors; metadata accounts for both; no attempt to unify dummy rendering.
- Parallel harness uses up to 4 hivm processes (~0.7GB each observed at
  320x240); `--workers` controls memory/CPU tradeoff.  Render time is dominated
  by per-asset scene load/frame overhead rather than resolution.
- No `vine-city/librw/**` modules changed; corpus game bytes and extracted
  entries remain under `/tmp/opencode` only.

### Reproduce (`exp/librw-oracle4`)

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-oracle4
export PATH="$HOME/.cargo/bin:$PATH"
./vine-city/testbench/librw/build.sh all
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-corpus
python3 vine-city/testbench/librw/run_scene_parity.py --runs 2
```
