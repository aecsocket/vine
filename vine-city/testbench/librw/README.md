# librw oracle testbench (`vine-city/testbench/librw`)

Reference **librw** oracle harnesses for the Vine City port.  Nothing in this
directory edits `vine-city/references/librw`: the reference clone is compiled
read-only, with build outputs placed outside the repo (default
`/tmp/opencode/librw-oracle-build`).

Artifacts:

- `src/librw_dump.cpp` — NULL-platform (`RW_NULL`) DFF/TXD data oracle.
  Emits deterministic JSON with exact values/hashes for clumps, frames,
  atomics, geometries, materials, plugins, and TXD dictionaries/textures.
- `src/render_capture.cpp` — GL3 offscreen rendering oracle.  Uses SDL2's
  `offscreen` EGL driver (Mesa llvmpipe) to render any DFF(+TXD) model scene
  (Infernus+wheels, corpus vehicles `admiral`/`banshee`, skinned peds
  `player`/`wmyri`, world buildings/LODs; with optional corrected wheels
  attachment / hidden-atomic filtering and configurable camera/lights/fog/
  render states; skinned-ped models explicitly attach the GL3 Skin pipeline) or
  a synthetic scenario (alpha/blend, lighting, fog, texture filter/mip, MatFX
  ENVMAP + DUAL/UVTRANSFORM fallback, im2d+charset), writing a P6 PPM + JSON
  metadata (model/label, atomics/filtered/wheels, geometries/materials/
  vertices/triangles, TXD/real vs raster-less dummy texture counts, bounds,
  lights/camera).  No X11/Wayland server needed.
- `build.sh`, `Makefile` — direct `g++`/`gcc` build (no cmake/premake needed).
- `compare.py` — legacy Vine `mesh_lib` parser comparison (temporary appended
  exporter over tracked `mesh-base/mesh_lib.vi`, plus existing
  `mesh_info.json`/`verification.json` references); kept available.
- `vine_librw_dump.vi` + `run_vine_librw_dump.py` — generic Vine dumper using
  the new `#librw` core modules (clump/geometry/material/texture/raster/
  plugins) for `librw-oracle-dump/1`-shape JSON with FNV-1a 64 hashes.
- `compare_librw_core.py` — compares `librw_dump` JSON against the new Vine
  dumper JSON (structural fields, mesh/skin/matfx hashes, all mip raw+decoded
  RGBA hashes, plugin ID inventory), reporting known-gap fields separately.
- `corpus_manifest.json` + `run_corpus.py` — stable VC corpus manifest
  (relative install sources/archive entry names only, no game bytes) and
  extractor/oracle/Vine/compare runner.  Extracts archive entries to a temp
  work dir (default `/tmp/opencode/librw-oracle-corpus`).
- `scene_render.vi` + `run_scene_parity.py` — `#librw::scene` render parity
  harness: generated temp entrypoints render Infernus+wheels/no-wheels plus
  corpus vehicles (`admiral`/`banshee` filtered and raw), skinned peds
  (`player`/`wmyri` bind pose), buildings (`lh_haiblockc1`, `gf_clubhouse1`)
  and `LODbuildws07` (3 missing/dummy textures) through `#librw::scene`/
  `#librw::render` with oracle camera/lights/render options, compare PPMs
  against committed GL3 fixtures with tolerance/known-diff metrics, check
  scene metadata counts/bounds/textures against the GL3 fixture metadata, and
  write `scene_parity_report.json`.  Independent scene tasks run in parallel
  (default 4 hivm processes; deterministic).
- `run_parity.py` — end-to-end parity runner: builds oracle binaries, runs
  Infernus+wheels and corpus data comparisons, runs `#librw::scene` render
  parity, captures all GL3 render scenarios twice for determinism/fixture
  match, writes `parity_report.json`.
- `run_oracle.py` — legacy one-command build + NULL dump + old parser compare +
  single render capture (kept working; `run_parity.py` is the new full runner).
- `vine_dump_body.vi` + `run_vine_parser_dump.py` — read-only harness that
  concatenates an exporter body into a temporary copy of the tracked Vine
  `mesh_lib.vi` (keeping module-private struct access) and runs `hivm`.

## Quick start

All commands run from the repo/worktree root.

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-oracle

# Build both oracle binaries (NULL dump + GL3 renderer).
./vine-city/testbench/librw/build.sh all

# New full parity run: builds, Infernus+wheels + corpus data compare,
# render scenario determinism/fixture checks, writes results/parity_report.json.
python3 vine-city/testbench/librw/run_parity.py

# Legacy run (mesh_lib parser compare + single Infernus render fixture).
python3 vine-city/testbench/librw/run_oracle.py

# Or separately:
./vine-city/testbench/librw/build.sh dump
./vine-city/testbench/librw/build.sh render
python3 vine-city/testbench/librw/compare.py                  # old parser compare
python3 vine-city/testbench/librw/run_corpus.py               # corpus only
python3 vine-city/testbench/librw/compare_librw_core.py \
    --oracle /tmp/opencode/librw-oracle-parity/librw_oracle_infernus_wheels.json \
    --vine /tmp/opencode/librw-oracle-parity/vine_librw_infernus_wheels.json
./target/release/hivm vine-city/testbench/librw/vine_dump_main.vi \
    --lib /tmp/opencode/librw-oracle-build/vine/mesh_lib.vi \
    --lib hivm/hivm --headless
# (run_vine_parser_dump.py creates that temporary combined mesh_lib.vi)
```

`run_parity.py` accepts `--skip-build`, `--skip-corpus`, `--skip-render`,
`--update-fixtures`, `--work-dir DIR`, `--report FILE`.  All generated dumps,
extracted corpus entries, and builds live under `/tmp/opencode` (override with
`LIBRW_ORACLE_BUILD` / `LIBRW_PARITY_WORK`); only small fixtures/reports are
committed.

`build.sh` auto-detects:

- reference librw: `$LIBRW_REF`, `vine-city/references/librw`, or the main
  checkout path `../../../vine/vine-city/references/librw` (override with
  `LIBRW_REF=...`);
- build dir: `$LIBRW_ORACLE_BUILD`, default `/tmp/opencode/librw-oracle-build`;
- SDL2 headers: `$SDL2_INCLUDE`, tracked `reVC/vendor/sdl2/include` (from the
  reference clone, read-only), `/usr/include/SDL2`;
- SDL2 shared library: `$SDL2_LIB`, `/lib64/libSDL2-2.0.so.0` (or common
  lib64/lib paths).

`make` convenience targets: `make dump`, `make render`, `make compare`,
`make oracle`, `make render-fixture`, `make update-fixtures`, `make parity`,
`make parity-fast` (`--skip-build --skip-corpus`), `make scene-parity`,
`make scene-parity-determinism` (`--runs 2`), `make corpus`, `make clean`
(removes only the external build dir).

## `librw_dump` CLI and output schema

```sh
librw_dump [--txd FILE] [--dff FILE] [--pair DFF,TXD] [--out FILE]
           [--values] [--raw-chunks] [--pretty|--compact]
```

- `--txd FILE`: load TXD; append to `txds`.
- `--dff FILE`: load standalone DFF (textures resolve to named dummies, so
  material texture name/mask are preserved without a TXD).
- `--pair DFF,TXD`: load TXD, set it as librw's current TexDictionary, load
  the DFF so material texture pointers resolve into that dictionary, then clear
  the current dictionary.  Appends one TXD and one clump; the clump records
  `paired_txd_index`.
- `--out FILE`: output path (default stdout).
- `--values`: include exact vertex/normal/UV/color/triangle/mesh-index/raw
  level/user-data matrix values in addition to hashes (large).
- `--raw-chunks`: include the full recursive raw RW chunk tree (otherwise a
  flat `raw_extensions` list with payload hashes is always included).
- `--compact` / `--pretty`: JSON formatting (default pretty; fixtures use
  `--compact`).

Example for Infernus + wheels:

```sh
A=/var/home/boris/Projects/vine/vine-city/references/gtavc
/tmp/opencode/librw-oracle-build/bin/librw_dump \
  --pair $A/extracted/infernus.dff,$A/extracted/infernus.txd \
  --pair $A/models/generic/wheels.DFF,$A/models/generic/wheels.TXD \
  --compact --out vine-city/testbench/librw/fixtures/librw_oracle_infernus_wheels.json

# Generic VC assets work the same way, e.g. arrow/zonecylb with generic.txd:
/tmp/opencode/librw-oracle-build/bin/librw_dump \
  --pair $A/models/generic/arrow.DFF,$A/models/generic.txd \
  --pair $A/models/generic/zonecylb.DFF,$A/models/generic.txd \
  --compact --out /tmp/opencode/generic_dffs.json
```

Top-level JSON schema (`schema: "librw-oracle-dump/1"`):

- `generator`: platform/compile flags (`RW_NULL`, rw version/build).
- `inputs`: ordered load jobs (`txd`/`dff`), basename, size, FNV-1a 64 hash.
- `txds[]`: `source`, `version`/`build` (+ hex), `header_num_textures`,
  `device`, `texture_count`, `textures[]`:
  - `name`, `mask`, `filter_addressing`, `filter`/`filter_raw`,
    `address_u`, `address_v`, `ref_count`, `user_data`;
  - `raster`: platform (`D3D8`/`D3D9` as read by the PC TXD code), type,
    flags, `format` (+ hex/name), `width`/`height`/`depth`/`stride`,
    `format_has_alpha`, `d3d_format`(+name), `d3d_has_alpha`,
    `custom_format`, `autogen_mipmap`, `bpp`, `has_palette`;
  - `levels[]`: per mip `level`, `width`, `height`, `raw_stride`, `raw_bytes`,
    `raw_hash`, and `decoded`: librw `Raster::toImage()` conversion
    (`librw_rasterToImage`), `rgba_hash`, `alpha_min/max`,
    `alpha_zero_pixels`, `alpha_smooth_pixels`, `unique_rgba`, `alpha_kind`
    (`0` opaque, `1` cutout, `2` smooth);
  - `level0_rgba_hash`; `raw_extensions` captured in clump-free TXD fixtures
    via the raw scanner.
- `clumps[]`: `source`, `size`/`hash`, `paired_txd_index`,
  `version`/`build`, raw struct counts (`raw_struct_num_atomics`,
  `_lights`, `_cameras`), loaded `num_atomics`/`num_lights`/`num_cameras`,
  `num_frames`, `frames[]`, `atomics[]`, `geometries[]`,
  `hanim_hierarchies[]`, `lights[]`, `cameras[]`, `world_bounds`,
  `totals`, `raw_extensions`, optional `raw_chunk_tree`.
  - `frames[]` in raw file order: `index`, `raw_index`, `name` (from raw
    NodeName `0x0253F2FE` extension), `parent`, `children`,
    `local_matrix`/`local_matrix_hash`/`local_matrix_flags`,
    `ltm`/`ltm_hash`/`ltm_flags`, HAnim `id`/hierarchy flag, `user_data`.
  - `atomics[]`: `frame`, `frame_name`, `geometry`, `flags` (+ hex),
    lib/rw bounding spheres (local + world), `matfx_effects`,
    `legacy_skin_hierarchy`, `pipeline` plugin id/data.
  - `geometries[]` in first-atomic-appearance order: `flags` (+ hex),
    `num_vertices`, `num_triangles`, `num_morph_targets`,
    `num_texcoord_sets`, `has_colors`, `has_mesh_header`, `native`,
    `inst_data_platform`, `bounding_sphere`, `morph_targets[]` (bounding
    sphere, vertex/normal present + hashes), `local_bounds`,
    `positions`/`normals`/`uv_sets`/`colors` (count + hash; values with
    `--values`), `triangles` (hash + material-id counts), `mesh` (MeshHeader
    flags/tristrip/num_meshes/total_indices, each mesh's `num_indices`,
    `material_index`, `indices_hash`), `skin`, `user_data`, `materials[]`.
  - `materials[]`: `color_word_le`/`color_hex`/`color_rgba`
    (`red,green,blue,alpha`), `surface_props`, `textured`, `texture` ref
    (name/mask/filter/addressing/raster metadata), `pipeline`, `matfx`
    (type + two effects: bump/env/dual textures/coefficients/blends),
    `uvanim` (UV matrices, interpolator/animation metadata + keyframe hash),
    `user_data`, `ref_count`.
  - `raw_extensions[]`: every plugin/extension chunk encountered with path,
    type/name, payload length/hash; includes `BINMESH_PLG`, `NODENAME_PLG`,
    `SKIN_PLG`, `HANIM_PLG`, `USERDATA_PLG`, `MATFX_PLG`, `MORPH_PLG`,
    `SKYMIPMAP_PLG`, `2DFX_PLG` (`0x0253F2F8`), `EXTRACOLORS_PLG`
    (`0x0253F2F9`), `COLLISION_PLG` (`0x0253F2FA`), etc.  (librw itself does
    not implement 2dfx/extra colors/collision/NodeName objects, so these are
    surfaced from the raw chunk scanner in addition to librw plugin objects.)

Registered plugins match `tools/clumpview`: Mesh, NativeData, AtomicRights,
MaterialRights, Skin, UserData, HAnim, MatFX, UVAnim.  Texture loading uses
`Texture::setLoadTextures(false)` + `Texture::setCreateDummies(true)` so
standalone DFF dumps retain texture names/masks; paired dumps resolve through
the TXD dictionary.

### Deterministic hashing

All `*_hash` fields are **FNV-1a 64-bit** (`offset=1469598103934665603`,
`prime=1099511628211`), lowercase 16-hex digits.  Canonical byte order:

- matrix: `right.xyz, up.xyz, at.xyz, pos.xyz` float32 little-endian;
- vertices/normals: per vertex `x,y,z` float32 LE;
- UVs: per vertex `u,v` float32 LE;
- prelit colors: per vertex the four bytes `red,green,blue,alpha` (librw
  `RGBA` struct layout; for Vine `N32` little-endian words this is the same
  byte sequence as the file);
- triangles: per triangle `uint16 v0,v1,v2,matId` LE;
- mesh indices: `uint16` LE;
- raw texture levels: exact stored level bytes;
- decoded RGBA: top-down pixel order, `R,G,B,A` bytes per pixel from librw's
  `Image` after `Raster::toImage()`/`convertTo32()`.

Float JSON values use `%.9g` (round-trip for float32); NaN/Inf emit `null`.

## New Vine librw-core data oracle compare

`vine_librw_dump.vi` parses assets with the new `#librw` core modules
(`clump`, `geometry`, `material`, `texture`, `raster`, `animation`, `plugins`)
and emits `vine-librw-dump/1` JSON mirroring the NULL oracle hashing contract.
`run_vine_librw_dump.py` generates a temporary entrypoint with asset jobs baked
in (the dumper itself takes no CLI args), runs `hivm --lib vine-city/librw
--lib vine-city/testbench/librw/vine_librw_dump.vi`, and validates the JSON.

```sh
A=vine-city/references/gtavc
python3 vine-city/testbench/librw/run_vine_librw_dump.py \
  --pair $A/extracted/infernus.dff,$A/extracted/infernus.txd \
  --pair $A/models/generic/wheels.DFF,$A/models/generic/wheels.TXD \
  --out /tmp/opencode/vine_librw_infernus_wheels.json
python3 vine-city/testbench/librw/compare_librw_core.py \
  --oracle vine-city/testbench/librw/fixtures/librw_oracle_infernus_wheels.json \
  --vine /tmp/opencode/vine_librw_infernus_wheels.json \
  --report /tmp/opencode/core_cmp_inf.json
```

`compare_librw_core.py` checks TXD metadata/levels (raw level hashes and
decoded RGBA hashes/alpha stats for **every** mip level, level0 hash),
clump/frame/atomic/geometry/morph/mesh/material records, MatFX type/effect
coefficients/blends **and resolved embedded texture metadata** (name/mask/
filter/addressing/raster format/dims/platform/type/alpha), material texture
raster metadata, triangle material-id histograms, Skin counts and all four
hashes (including legacy `0xdeaddead`-prefixed inverse matrix hashes), HAnim
per-frame id/hierarchy flags **and full HAnim hierarchy tables** (flags/nodes/
parent frame/parent hierarchy/interpolator/node info), atomic MatFX enable
flags, world bounds/totals, plugin chunk ID inventory, and **full raw
extension payload-hash multiset** (type/length/version/build/FNV-1a64 payload
hash) from the new Vine core dump.  It reports fields not emitted/modeled yet
as `known_gaps` rather than failures (decoded unique RGBA count, texture
refcounts/raw_stride/user_data/raw_extensions, runtime atomic bounding
spheres/pipeline/skin-role, material refcount, runtime mesh serial_num,
frame child object lists, skin RLE split arrays, light/camera objects, and
UVAnim/UserData/2dfx/extra-color/collision payloads when present — the VC
corpus has no such chunks).  Infernus+wheels: **5250/5250 checks match**; the
new core already uses librw's `v*255/(31|63)` RGB565 expansion, so all decoded
pixel hashes match.

## VC corpus (`corpus_manifest.json` + `run_corpus.py`)

`corpus_manifest.json` is a stable list of 16 representative assets with
relative install sources or `models/gta3.dir` entry names and feature tags:
vehicles (`infernus`, `admiral`, `banshee`, `taxi`), generic wheels, skinned
peds (`player`, `wmyri` with Skin + HAnim hierarchy), world samples
(`lh_haiblockc1` lh building, `gf_clubhouse1` paired with
`golf_clubhouse1.txd`, `LODbuildws07` LOD), loose TXDs (`generic.txd`,
`hud.txd`, `MISC.TXD`, `particle.txd`), and standalone generic DFFs
(`arrow.DFF`, `zonecylb.DFF`).  No game bytes are committed; `run_corpus.py`
extracts archive entries into a temp work dir, runs both NULL oracle and Vine
dumpers on the identical job order, and calls `compare_librw_core.py`.

```sh
python3 vine-city/testbench/librw/run_corpus.py \
  --summary-out /tmp/opencode/corpus_summary.json
```

Result (current corpus): **27917/27917 checks match**, 14 TXD + 12 clump
comparisons, 0 mismatches.  Known gaps are listed in
`parity_report.json` / `slop/ORACLE_CORPUS.md`; note that
`LODbuildws07.txd` has 29 TXD textures but paired DFF material refs for 3
missing names cause librw `--pair` to append 3 raster-less dummy textures to
the dumped dictionary (Vine core does not mutate the dictionary); the
comparator treats those trailing dummy entries as an oracle pair-loading
artifact and matches all 29 real textures.  No 2dfx/collision/extra-color
plugin chunks were present in the selected VC corpus (an archive-wide DFF scan
for those plugin IDs found none), so that raw-preservation path remains a
documented gap/untested area.

## GL3 render oracle scenarios

`render_capture` keeps the original model invocation and adds:

- model options: `--fov DEG`, custom camera `--eye/--target/--up x,y,z`,
  `--ambient r,g,b`, `--directional r,g,b`, `--dir-angle DEG`, `--fog-start F`,
  `--fog-color RRGGBB`, `--cull none|back|front`, `--ztest 0|1`,
  `--zwrite 0|1`, `--filter NAME`, `--filter-hidden`, `--label NAME`;
- corrected wheels assembly: `--wheels-dff FILE --wheels-txd FILE` loads a
  second DFF/TXD pair, finds `wheel_rim_l0` via raw NodeName frame mapping,
  scales its geometry vertices/bounds by `0.74`, and attaches four atomics to
  the Infernus `wheel_rf/rb/lf/lb_dummy` frames; `--filter-hidden` removes
  `_dam`/`_vlo`/`_lo` atomics before framing/rendering (mirrors reVC/Vine
  static vehicle preprocessing);
- model metadata records `model`/`label`, `atomics_dff`/`atomics_rendered`,
  `hidden_atomics_filtered`, `wheels_attached`, unique rendered geometry/
  material/vertex/triangle totals, `txd_textures` vs `txd_dummy_textures`,
  `material_texture_refs` vs `material_dummy_texture_refs`, world bounds
  (`bounds_min/max/center/radius`) and `skinned_atomics`/`skin_pipeline` for
  skinned peds.  TXD dummies appended by librw for missing DFF texture refs
  (and unpaired DFF dummy textures) are thus counted explicitly:
  `LODbuildws07` reports `txd_textures=32`, `txd_dummy_textures=3`,
  `material_dummy_texture_refs=3`; unpaired `zonecylb.DFF` reports
  `txd_textures=0`, `material_dummy_texture_refs=1`;
- synthetic scenarios via `--scenario`:
  - `synthetic_alpha` (160x120): opaque red, semi-transparent blue, alpha-0
    green quads + checker texture alpha cutout; depth test/write off.
  - `synthetic_lighting`: three quads with different vertex normals and
    ambient+directional world lights, material surface props.
  - `synthetic_fog`: four quads at z=2,0,-2,-4; fog start/far/color configured
    (`--far 12 --fog-start 3 --fog-color 806040 --clear 101018`).
  - `synthetic_mip`: 64x64 autogen-mipmap checker texture panels for
    NEAREST/LINEAR/MIPNEAREST/MIPLINEAR with WRAP/CLAMP addressing.
  - `synthetic_im2d_charset`: im2d blended rects + line + VGA Charset text.
- Every capture writes PPM P6 + JSON metadata (`scenario`, hash, non-bg
  pixels, unique colors, camera/lights/fog/clear/preprocessing fields).

Committed fixtures in `fixtures/` (deterministic across repeated runs on
SDL2 offscreen + Mesa llvmpipe):

| fixture | size | fnv1a64 | non-bg / colors |
| --- | --- | --- | --- |
| `librw_render_infernus_front34` | 320x240 | `66b46821bd33b6de` | 12875 / 3748 |
| `librw_render_infernus_wheels_front34` | 320x240 | `5214576c650defba` | 12359 / 3164 |
| `librw_render_synthetic_alpha` | 160x120 | `96bbf3b4990fb90a` | 5247 / 5 |
| `librw_render_synthetic_lighting` | 160x120 | `8bf0435cf3fa7889` | 7434 / 4 |
| `librw_render_synthetic_fog` | 160x120 | `19566968cdf50690` | 6745 / 5 |
| `librw_render_synthetic_mip` | 160x120 | `0fe1c95e256f5b0b` | 9604 / 598 |
| `librw_render_synthetic_im2d_charset` | 160x120 | `bb842d8a3c057cab` | 5765 / 6 |
| `librw_render_synthetic_matfx_env` | 160x120 | `fb6270b9b4cd7797` | 8004 / 4 |
| `librw_render_player_skinned_front34` | 320x240 | `0043c702e3704834` | 4865 / 4097 |
| `librw_render_wmyri_skinned_front34` | 320x240 | `f5e2625bf7755f39` | 5119 / 3374 |
| `librw_render_admiral_front34` (new) | 320x240 | `b3ef9ea47fcfbe1b` | 11997 / 3013 |
| `librw_render_admiral_raw_front34` (new) | 320x240 | `eff6c5fa092161e8` | 12982 / 2753 |
| `librw_render_banshee_front34` (new) | 320x240 | `db1e48dff85cd5d4` | 11036 / 2117 |
| `librw_render_banshee_raw_front34` (new) | 320x240 | `2228102487e65513` | 11440 / 2150 |
| `librw_render_lh_haiblockc1_front34` (new) | 320x240 | `0818416aeba0f202` | 5482 / 3382 |
| `librw_render_gf_clubhouse1_front34` (new) | 320x240 | `6c77c60fb1399826` | 9460 / 3479 |
| `librw_render_LODbuildws07_front34` (new) | 320x240 | `356207fd114cbeb7` | 26100 / 2 |

The corpus fixtures are extracted from `models/gta3.dir`/`gta3.img` at run
time (manifest paths, never committed).  `admiral_front34` / `banshee_front34`
filter hidden `_dam/_vlo/_lo` atomics (admiral 24→12 atomics, banshee 16→8);
the `_raw_` fixtures keep all atomics.  `gf_clubhouse1` is paired with
`golf_clubhouse1.txd`; `LODbuildws07` has 3 missing texture refs rendered as
librw dummy textures (GL3 black object, 2 unique colors) documented as a known
diff.  The corrected wheels oracle coverage matches the existing Vine corrected
render (`librw-render/out/infernus_front34.ppm`) exactly: non-bg 12359, IoU
1.0, MAE 0.5227/channel, 1.689% pixels diff >8 (GL3 vs Vine shading/alpha
differences are expected; fixed pixel exactness is not expected across
backends).  The raw-atomic no-wheels fixture differs from Vine's filtered
no-wheels output as expected (IoU 0.9148).

## `#librw::scene` render parity (`scene_render.vi` + `run_scene_parity.py`)

`scene_render.vi` exposes:
- `render_scene_pair` / `render_infernus_mode` — load Infernus+wheels through
  `load_vehicle_scene` (corrected preprocessing: hidden atomics filtered, four
  scaled `wheel_rim_l0` atomics) and render wheels and/or base-only subsets;
- `render_scene_asset` — load any DFF+TXD pair through `load_clump_scene` with
  explicit `hide_damaged` (raw vs filtered), derive the same front34 camera
  from scene bounds, and emit PPM + `metadata_json` (textures/mips, geometries/
  atomics, lights/cameras, rigs/skin bindings, MatFX/UVAnim metadata).

All renders use 320x240 front34 with the librw GL3 oracle camera/lights/
options: `clear=0x1b222c`, `CULL_NONE`, depth `LEQUAL`, smooth shading, fog
off, alpha test GE/10, single pass (matching `render_capture`'s default GL3
world loop).  `run_scene_parity.py` extracts manifest assets into a temp corpus
dir (default `<out-dir>/../corpus`), generates a temp entrypoint per task,
runs independent hivm processes in parallel (`--workers`, default 4; single run
~40s on this host), and compares outputs to the committed GL3 fixtures:

| scene render | oracle fixture | non-bg (scene/oracle) | IoU | MAE/ch | pct > 8 | check / known diff |
| --- | --- | --- | --- | --- | --- | --- |
| `scene_infernus_wheels_front34.ppm` | `librw_render_infernus_wheels_front34.ppm` | 12359 / 12359 | 1.0 | 1.007 | 5.182% | pass (IoU>=0.99, MAE<=2, pct>8<=8); GL3 vs software shading |
| `scene_infernus_nowheels_front34.ppm` | `librw_render_infernus_front34.ppm` (raw) | 11983 / 12875 | 0.9148 | 4.8415 | 13.534% | pass (IoU>=0.90, MAE<=6, pct>8<=16); expected raw/unfiltered oracle (6 hidden `_dam/_vlo/_lo` atomics + raw bounds/camera) vs filtered scene |
| `scene_admiral_front34.ppm` | `librw_render_admiral_front34.ppm` | 11997 / 11997 | 1.0 | 0.7926 | 3.016% | pass; 12 hidden atomics filtered both sides; meta 8/8 |
| `scene_admiral_raw_front34.ppm` | `librw_render_admiral_raw_front34.ppm` | 12982 / 12982 | 1.0 | 0.2976 | 1.064% | pass; raw all 24 atomics; meta 8/8 |
| `scene_banshee_front34.ppm` | `librw_render_banshee_front34.ppm` | 11036 / 11036 | 1.0 | 0.2171 | 0.961% | pass; 8 hidden atomics filtered both sides; meta 8/8 |
| `scene_banshee_raw_front34.ppm` | `librw_render_banshee_raw_front34.ppm` | 11440 / 11440 | 1.0 | 0.1496 | 0.444% | pass; raw all 16 atomics; meta 8/8 |
| `scene_player_skinned_front34.ppm` | `librw_render_player_skinned_front34.ppm` | 4872 / 4865 | 0.9973 | 0.0945 | 0.094% | pass; bind-pose Skin/HAnim rig+palette; known diff per-vertex skinning; meta 9/9 |
| `scene_wmyri_skinned_front34.ppm` | `librw_render_wmyri_skinned_front34.ppm` | 5124 / 5119 | 0.9979 | 0.0725 | 0.055% | pass; bind-pose skinning; meta 9/9 |
| `scene_lh_haiblockc1_front34.ppm` | `librw_render_lh_haiblockc1_front34.ppm` | 5482 / 5482 | 1.0 | 2.4939 | 6.314% | pass (MAE<=4, pct>8<=10); 11 textures/51 materials; meta 8/8 |
| `scene_gf_clubhouse1_front34.ppm` | `librw_render_gf_clubhouse1_front34.ppm` | 9460 / 9460 | 1.0 | 7.8485 | 12.227% | pass (MAE<=10, pct>8<=18); paired golf_clubhouse1.txd; meta 8/8 |
| `scene_LODbuildws07_front34.ppm` | `librw_render_LODbuildws07_front34.ppm` | 26100 / 26100 | 1.0 | 67.8238 | 33.984% | pass (IoU/coverage only); **known diff** 3 missing TXD refs -> GL3 dummy black vs scene fallback colors; meta 8/8 |

Scene output hashes (single run; `--runs 2` verifies determinism across
parallel task outputs):
- Infernus wheels `fnv1a64=e426810dac0dd8a4`,
  `sha256=8c8d5bc40b64d8b20e0ddf50a35757cd5c6cab2b547bd2c86903296ea0d52b63`;
  no-wheels `fnv1a64=2fe0caf80c52955e`,
  `sha256=5e87915f5affd8c0d6b092907f2d6a3ff0df773db1c144a3d04200c13440c041`.
- New asset outputs:
  `admiral` `188fcfcb30b8ccc4` (filtered) / `5384759172b22866` (raw),
  `banshee` `763bb66dba7b4056` (filtered) / `48d0467c4ce0dd84` (raw),
  `player` `d8c8a8e2668994f1`, `wmyri` `a620f7bb8fdbe75d`,
  `lh_haiblockc1` `78e1126ecb2e4784`, `gf_clubhouse1` `ed4ce521e25fce08`,
  `LODbuildws07` `253827ae8b1e4f09`.
- Each asset's scene metadata is checked against the corresponding GL3 fixture
  metadata: atomics rendered, hidden atomics filtered, real TXD textures,
  unresolved/dummy texture refs, unique used geometry/material/vertex/triangle
  totals, bounds center/radius, skin atomics (and rig presence for peds), and
  wheels attached.  Infernus+wheels metadata against oracle NULL dump remains
  10/10 checks (16 textures / 49 mip levels with decoded RGBA hashes, 13
  geometries / 2542 vertices / 2025 triangles / 44 materials, filtered base +
  4 wheel atomics, 21 MatFX env resolutions, 2 default lights, no cameras).
  Report:
  `vine-city/experiments/librw-oracle/results/scene_parity_report.json`.
  `run_parity.py` invokes this fast path by default (independent of the 2.5min
  corpus; `--skip-scene`, `--scene-runs`, `--scene-workers`, or
  `run_scene_parity.py --skip-assets` available).

## `run_parity.py` report

`run_parity.py` writes `vine-city/experiments/librw-oracle/results/
parity_report.json` with pass/fail, per-asset checks, known gaps, scene parity
summary/metrics, render scenario hashes/determinism/fixture checks, and
informational Vine-vs-oracle render diffs.  Current full run: `ok=true`,
Infernus+wheels data 5250/5250, corpus 14 TXD + 12 clump records all match
(0 mismatches; exact check count in `parity_report.json`), **17/17** GL3 render
scenarios deterministic and fixture-matching (10 prior + 7 new corpus
fixtures), scene parity `ok=true` with 10/10 Infernus metadata checks and
**9/9** new asset renders + metadata checks passing (all 11 scene renders
including Infernus).  `--skip-corpus` (`make parity-fast`) gives a fast subset
(no 2.5min corpus); `--skip-scene`/`--scene-runs N`/`--scene-workers N` tune
the scene parity step.  Known differences are documented in the reports
(backend shading differences; raw-vs-filtered no-wheels scene render;
filtered/raw vehicle fixtures; skinned-ped per-vertex differences; missing/
dummy textures in `LODbuildws07`; data dumper known-gap fields; DXT RGB565 now
matches).  Temp dirs: `/tmp/opencode/librw-oracle-build` and
`/tmp/opencode/librw-oracle-parity`.

## Comparison results (current fixtures)

Fixtures in `fixtures/`:

- `librw_oracle_infernus_wheels.json` — full librw oracle dump
  (Infernus + wheels, paired with their TXDs).
- `vine_parser_dump.json` — same data from the tracked Vine parser
  (`mesh-base/mesh_lib.vi`) via the appended exporter harness.
- `comparison_report.json` — detailed checks, exact hashes/mismatches,
  per-texture pixel diff counts, oracle-only plugin/mesh-split metadata.
- `librw_render_infernus_front34.ppm` / `.json` — GL3 offscreen reference
  capture (320x240, P6 PPM; `fnv1a64=66b46821bd33b6de`,
  `non_background_pixels=12875`, `unique_colors=3748`).

Summary from `comparison_report.json`:

- Infernus DFF: version `0x34003`/build `0xffff`, 27 frames (names/parents and
  local/LTM matrix hashes exact), 12 atomics, 12 geometries, 41 materials,
  2429 vertices, 1915 triangles.  All counts, flags, bounding spheres, and
  positions/normals/UVs/triangles hashes match the Vine parser exactly.
  Materials (color/surface/texture name/mask) match exactly.  Oracle-only
  data present for downstream: 12 mesh splits (`total_indices=3693`, bin-mesh
  flags), MatFX plugin records on 21 materials, raw extension counts
  (`BINMESH=12`, `HANIM=27`, `MATFX=32`, `MORPH=12`, `NODENAME=27`,
  `SKYMIPMAP=25`).
- Wheels DFF: 31 frames, 20 atomics, 20 geometries, 50 materials, 1843
  vertices, 1460 triangles; all frame/atomic/geometry/material checks match
  exactly.  Oracle-only mesh splits=20 (`total_indices=2723`); raw extensions
  `BINMESH=20`, `MATFX=20`, `MORPH=20`, `NODENAME=31`.
- TXD metadata: all 5 InferNus + 11 wheels textures match version/device/
  names/masks/format/depth/levels/filter-addressing/compression/level0 size,
  and librw's raw level0 hash matches the Vine-reported file offset/size.
- **Known mismatch — DXT1 RGB565 expansion:** decoded RGBA hashes differ for
  all DXT1 textures (3 InferNus + 11 wheels); DXT3 alpha-mask textures
  (`white64a`, `white128a`) match exactly.  librw expands 5/6-bit channels
  with `v*255/(31|63)`; Vine uses bit replication
  `(v<<3)|(v>>2)` / `(v<<2)|(v>>4)`.  Max channel delta is 1; exact differing
  pixel counts are in `comparison_report.json`:
  - Infernus: `infernus86speca` 236/4096, `infernus86body128a` 13056/16384,
    `infernus868bit128` 3797/16384; `unique_rgba` 124→125, 947→965,
    831→863 (librw vs Vine).
  - Wheels: all 11 textures mismatch (484..1996 of 4096 pixels; see report).
  - This is why `summary.ok=false` while `summary.structural_ok=true`
    (34 non-structural pixel-decode/unique-color failures, 0 structural).
  Downstream port decision: match librw's `v*255/(31|63)` expansion for oracle
  parity (or explicitly document a chosen divergence).
- Existing `mesh_info.json` / `verification.json` reference checks: top-level
  counts, bounds (`min/max`), per-geometry stats/materials, texture metadata
  and alpha stats match; the only failures are the same DXT1
  `unique_rgba`/pixel differences.  Note the existing `verification.json`
  compared Vine against an independent Python DXT decoder that used the same
  bit-replication formula, so it could not detect this librw divergence.

Harness caveats: `run_vine_parser_dump.py` writes a valid JSON fixture but
`hivm` prints a latent `Error: the net created a vicious circle` after flush
(exit status is normalized to 0 only after validating the JSON).  The
exporter omits `tex_index` from its material JSON because reading that field
inside the appended string-builder triggered the net-cycle error; material
texture names/masks and existing parser fields are still compared.  These are
Vine/hivm harness issues to revisit, not librw oracle failures.

## GL3 offscreen rendering environment

Environment probe (Dec 2026):

- no `cmake`, no `premake5`; no `/usr/include/GL`, EGL, GLES3, SDL2, or GLFW
  headers.  (`g++ 16.2.1`, `gcc`, `make`, `python3` available.)
- runtime libraries present: `/lib64/libGL.so.1`, `libEGL.so.1`,
  `libGLESv2.so.2`, `libGLX_mesa.so.0`, Mesa DRI `swrast/llvmpipe`,
  `libSDL2-2.0.so.0`, `libglfw.so.3` (libraries without headers).
- tracked read-only headers available from reference checkout:
  `reVC/vendor/sdl2/include/SDL.h` (complete SDL2 headers).
- librw bundles GLAD (`src/gl/glad/glad.h`, `glad.c`, `khrplatform.h`), so no
  system OpenGL headers are required.

Implemented route (works, no display server):

1. Compile librw with `-DRW_GL3 -DLIBRW_SDL2` using the vendored SDL2 headers,
   link against `/lib64/libSDL2-2.0.so.0` + `-ldl -lpthread -lm`; compile
   `src/gl/glad/glad.c` with C11.
2. SDL2 `offscreen` video driver creates an EGL context on Mesa llvmpipe
   (`GL_VERSION=4.6 (Core Profile) Mesa 26.2.8`,
   `GL_RENDERER=llvmpipe (LLVM 23.1.6, 256 bits)`).  Probe evidence:
   - without `SDL_VIDEODRIVER`: `init fail: No available video device`;
   - `SDL_VIDEODRIVER=offscreen`: `init ok current=offscreen`, displays=1,
     1024x768 mode, GL 4.6 core context created.
   `render_capture` automatically sets `SDL_VIDEODRIVER=offscreen` when
   `DISPLAY` and `WAYLAND_DISPLAY` are unset.
3. `render_capture` loads TXD via librw, converts D3D8/D3D9 rasters onto GL3
   via `Raster::convertTexToCurrentPlatform`, loads DFF, creates World +
   ambient 0.4/directional 0.7 lights (same as `tools/clumpview`), frames the
   camera from world-space vertex bbox (`center`, `radius`; same formula as
   Vine `compute_bounds`), uses focal `2.1`, near `0.5`, far `200`, clear
   `0x1b222c`, renders, reads `camera->frameBuffer->toImage()` (row order
   already top-down), and writes PPM P6 + metadata JSON.

```sh
/tmp/opencode/librw-oracle-build/bin/render_capture \
  --dff $A/extracted/infernus.dff --txd $A/extracted/infernus.txd \
  --out vine-city/testbench/librw/fixtures/librw_render_infernus_front34.ppm \
  --meta vine-city/testbench/librw/fixtures/librw_render_infernus_front34.json \
  --width 320 --height 240 --view front34
```

Expected metadata for the fixture: 320x240, `fnv1a64=66b46821bd33b6de`,
`non_background_pixels=12875`, `unique_colors=3748`, eye
`[3.27332878, 5.50745249, 2.39808726]`, target
`[-2.53915787e-05, 0.0518621206, -0.00237247348]`.  The camera framing now
matches Vine `front34`, and coverage is close to Vine's `12848` non-bg pixels
(lighting/shading/alpha rasterization differ because this is librw GL3 vs
Vine's flat software rasterizer; use this as the rendering oracle reference,
not as an expected byte-exact Vine image).

Alternatives considered for GL3:
- install/locate cmake+premake and use upstream build: unnecessary; direct
  source compile is ~9 s and avoids touching reference build files.
- GLFW linking: `libglfw.so.3` exists but no `GLFW/glfw3.h`; would require
  writing a replacement header/dlopen shim; SDL2 vendor headers already exist.
- direct EGL/GLX/minimal platform backend: would require defining a custom
  RW_GL3 device backend or vendoring EGL headers; SDL2 `offscreen` achieves
  the same headlessly with zero new headers.
- OSMesa: no `libOSMesa` in ldconfig; EGL/llvmpipe via SDL2 is available and
  tested.
