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
  `offscreen` EGL driver (Mesa llvmpipe) to render a DFF(+TXD) and write a P6
  PPM + JSON metadata.  No X11/Wayland server needed.
- `build.sh`, `Makefile` — direct `g++`/`gcc` build (no cmake/premake needed).
- `compare.py` — compares the librw oracle against the Vine parser (via a
  temporary appended harness over the tracked `mesh-base/mesh_lib.vi`) and
  against the existing `mesh_info.json`/`verification.json` references.
- `run_oracle.py` — one-command build + dump + compare + render capture.
- `vine_dump_body.vi` + `run_vine_parser_dump.py` — read-only harness that
  concatenates an exporter body into a temporary copy of the tracked Vine
  `mesh_lib.vi` (keeping module-private struct access) and runs `hivm`.

## Quick start

All commands run from the repo/worktree root.

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-oracle

# Build both oracle binaries (NULL dump + GL3 renderer).
./vine-city/testbench/librw/build.sh all

# Run everything: build, oracle dump, Vine parser dump, compare, render fixture.
python3 vine-city/testbench/librw/run_oracle.py

# Or separately:
./vine-city/testbench/librw/build.sh dump
./vine-city/testbench/librw/build.sh render
python3 vine-city/testbench/librw/compare.py
./target/release/hivm vine-city/testbench/librw/vine_dump_main.vi \
    --lib /tmp/opencode/librw-oracle-build/vine/mesh_lib.vi \
    --lib hivm/hivm --headless
# (run_vine_parser_dump.py creates that temporary combined mesh_lib.vi)
```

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
`make oracle`, `make render-fixture`, `make clean` (removes only the external
build dir).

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
