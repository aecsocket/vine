# LIBRW_WIRE — core ↔ plugins integration and DFF/TXD writers

Status: **implemented and verified** on branch `exp/librw-wire` (base
`d7c283bc`, all first-wave librw subsystems merged).
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-librw-wire`.

Cross-links: `slop/HANDOFF.md` (architecture decisions),
`slop/LIBRW_CORE.md`, `slop/LIBRW_PLUGINS.md`, `slop/LIBRW_INTEGRATION.md`.

## Changes (owned paths only)

- `vine-city/librw/stream/stream.vi`
  - low-level byte-copy/zero helpers (`stream_copy_bytes_at`, ...);
  - padded string chunk writer `write_string_chunk_padded_at` matching
    librw `Texture::streamWrite` string layout;
  - retained-plugin extension writer `write_extension_from_chunks_at`,
    `write_plugin_chunk_at`, `plugins_payload_size`,
    `extension_chunk_size_from_chunks`.  Extensions are always emitted
    (including empty) to mirror librw `PluginList::streamWrite`.
- `vine-city/librw/material/material.vi`
  - `texture_ref_chunk_size` / `write_texture_ref_at` (material `ID_TEXTURE`
    reference: STRUCT filter + name/mask strings + plugin extension);
  - `material_chunk_size` / `write_material_at` (MatStreamData, optional
    surface props for `>=0x30400`, texture ref, plugin extension);
  - `material_list_chunk_size` / `write_material_list_at` /
    `write_material_list` (MATLIST STRUCT index table + child materials).
- `vine-city/librw/geometry/geometry.vi`
  - `geometry_struct_size` / `geometry_chunk_size` / `write_geometry_at` /
    `write_geometry`: flags + texcoord-set count, prelit colors, multiple UV
    sets, triangles, all morph targets (bounds/vertices/normals), MATLIST and
    plugin extension.  Legacy pre-`0x34000` surface props preserved.
- `vine-city/librw/clump/clump.vi`
  - `parse_clump_with_objects` parses `LIGHT`/`CAMERA` chunks into typed
    `LightRecord`/`CameraRecord` (wrapper frame index + canonical
    `light::Light` / `camera::Camera` + trailing plugin chunks) and returns
    `(Clump, ClumpObjects)`.  Existing `parse_clump` API is unchanged and
    simply drops the side-car objects; `parse_clump_objects` extracts them.
  - `write_clump_with_objects_at` / `write_clump_with_objects` /
    `write_clump`, plus `clump_stream_size[_with_objects]`: clump STRUCT,
    framelist (frames + per-frame extensions, synthesizing NodeName if a
    frame has `name` without a retained NodeName chunk), geometry list,
    atomics (modern embedded geometry index / old embedded geometry path),
    light/camera wrapper STRUCT + ID_LIGHT/ID_CAMERA chunks + inner plugin
    extensions (outer length patched), clump extension.
  - `write_clump(&clump, &src)` recovers light/camera records from the source
    stream when `light_frames`/`camera_frames`/counts are non-zero; explicit
    modified objects use `write_clump_with_objects`.
- `vine-city/librw/plugins/wire.vi` (declared in `plugins/plugins.vi`)
  - `parse_clump_with_plugins[_uv]` / `resolve_clump_plugins` yields a
    `ResolvedClump` containing typed arrays keyed by frame/geometry/material/
    atomic index, clump plugin fields, typed `objects` (lights/cameras), and
    `PluginRegistryInfo` registration metadata.
  - Typed handlers: NodeName presence/name, BinMesh (`geoplg::MeshHeader`),
    MatFX material (`ResolvedMatFX`: effects + resolved embedded texture
    references) and atomic enable flag, UVAnim material, Skin (geometry new +
    atomic legacy), HAnim (`HAnimData` hierarchy), UserData, ExtraVertColour,
    raw 2dfx/Breakable/Collision/Morph blobs, Atomic/Material Rights,
    NativeData, VertexFormat, Visibility presence, plugin-id lists.
  - `resolve_matfx_texture_ref` routes MatFX embedded `ID_TEXTURE` ranges
    through core `material::parse_texture_ref` and resolves the texture index
    against supplied TXD names/masks.
  - `default_plugin_registry` registers all known plugins with
    `plugins::registry::PluginList` and exposes offsets/stream/IDs metadata
    without global mutable state.
  - TXD/texture/raster header writers (kept here because `texture/`/`raster/`
    are owned by another agent): `write_raster_header_at` (D3D8/D3D9/GL3
    platform headers), `write_texture_native_at` / `write_texture_native`
    (STRUCT header + palette + raw level bytes copied from source + texture
    plugin extension), `texture_dictionary_chunk_size` /
    `write_texture_dictionary_at` / `write_texture_dictionary`.

## Host architecture compliance

All parsing/writing/plugin resolution and raster-header layout selection is
Vine code.  Host `Buffer` is only generic byte storage; writers write into
caller-created zeroed linear Buffers using existing core stream helpers, and
plugin writers in the core path copy retained raw payload byte ranges from the
source `Buffer`.  No host asset/RW code, no new host APIs, no `Arc`/`Mutex`,
no VM atomics/refcounts, no thread/worker assumptions, no raw `&IO` or process
assumptions in `vine-city/librw/`.  Existing core object structs are not
changed; old `Clump`/parse APIs and all existing experiments keep compiling.

## Camera / Light core storage and conversions

`Clump` keeps its existing fields (`num_lights`, `num_cameras`, `light_frames`,
`camera_frames`) for compatibility.  Typed payloads live in `ClumpObjects`:
`Array[LightRecord]` and `Array[CameraRecord]`, each storing the wrapper frame
index, the canonical `light::Light` or `camera::Camera` value, and retained
trailing plugin chunks.  No second Light/Camera struct is defined —
`plugins::wire::ResolvedClump.objects` exposes the same records directly.
Parsing uses existing `light::read_light_payload` / `camera::read_camera_payload`
and sets the record's frame; writing calls existing `write_light_chunk` /
`write_camera_chunk` and appends the extension inside the outer ID_LIGHT /
ID_CAMERA chunk (matching librw's stream layout; this also makes librw's NULL
oracle accept written light/camera chunks, which require the extension chunk).
Dedicated synthetic test covers point light radius/color/angle/flags and
parallel camera window/offset/near/far/fog; `write_clump` auto path and
`write_clump_with_objects` both roundtrip.

## Evidence

Commands run from the worktree root:

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-wire/run.py
python3 vine-city/experiments/librw-port/run.py
python3 vine-city/experiments/librw-plugins/run.py
```

Results:

- `experiments/librw-wire/run.py`: **89 passed, 0 failed**,
  `returncode=0`, `verification.json ok=true`.  Coverage:
  - Real assets: Infernus + wheels (`references/gtavc`), and extracted corpus
    admiral/banshee/player when present at `/tmp/opencode/librw_corpus/`.
    Infernus resolves 27 frames/27 NodeName/27 HAnim, 12 geometries/12
    BinMesh, 41 materials, 21 MatFX env materials with 21 resolved embedded
    env textures (e.g. `infernus86speca`), 11 MatFX atomics.  Wheels: 31
    frames/31 NodeName, 20 geometries/20 BinMesh, 20 MatFX atomics.  Player:
    25 frames/25 HAnim/NodeName, 1 geometry with new Skin, 1 atomic with
    Rights + MatFX, HAnim hierarchy with 24 nodes.  Admiral/banshee: 46/33
    frames, 24/16 geometries + BinMesh, 43/18 MatFX env materials resolved.
  - DFF writer roundtrip for all five real assets compares frame transforms &
    names, geometry data hashes, atomic fields, plugin ids and raw plugin
    payload hashes, and resolved typed counts: all true; written files go to
    `/tmp/opencode/librw-wire/`.
  - TXD writer roundtrip for all five real TXDs compares metadata and every
    mip level decoded pixel hash (D3D8, 5/11/7/6/1 textures): all true.
  - Synthetic plugin DFF: NodeName, HAnim hierarchy, frame UserData/Visibility,
    BinMesh, new Skin, ExtraVertColour, geometry UserData, raw 2dfx/Breakable/
    Collision/Morph blobs, NativeData, VertexFormat, material MatFX with
    embedded env texture, UVAnim, material UserData/Rights, atomic MatFX/
    legacy Skin/Rights/Visibility/UserData, clump Visibility/UserData;
    roundtrip and standalone `write_geometry` / `write_material_list` checks
    pass.
  - Synthetic light/camera DFF parse → `write_clump_with_objects` →
    parse, plus `write_clump` auto recovery: pass.
  - Synthetic D3D9 TXD and GL3 TXD parse/write/parse metadata + decode hash
    roundtrips pass (covers the writer header paths not present in VC PC
    corpus).
  - Registry metadata check: frame/geometry/material/atomic/clump/texture
    plugin lists + IDs built from existing registration helpers.
- **librw NULL oracle** (`/tmp/opencode/librw-oracle-build/bin/librw_dump`)
  run by `run.py` on written DFF/TXD pairs for all five real assets:
  - semantic clump comparison (frames/matrix hashes, atomics, geometries,
    materials, meshes/skin/userdata, totals, bounds) matches original asset
    parse for all five;
  - TXD semantic comparison matches all five (only source path/file padding
    differs);
  - written `lights_cameras.dff` loads in oracle with 1 light (radius 25,
    color .25/.5/.75, minus_cos -0.5, frame 0) and 1 camera (window .8/.6,
    offset .1/-.2, near .5, far 100, fog 50, projection 2, frame 0).
- `experiments/librw-port/run.py`: pass (`verification.json ok=true`,
  `oracle_compare: ok`).
- `experiments/librw-plugins/run.py`: **97 passed, 0 failed**.

Observed file sizes: written Infernus DFF 122209 bytes, wheels DFF 96067
bytes (same as source), admiral 176829, banshee 143408, player 86217; TXDs
52788/23976/43944/41768/43904 bytes.  Semantic parity is exact; bytes are not
claimed identical for every file because the writers re-emit material lists
as full child MATERIAL chunks, always emit empty plugin extensions, and drop
original file block padding.

## Alternatives considered / rejected / deferred

1. **Adding typed plugin fields to core `Clump`/`Frame`/`Geometry`/`Material`/
   `Atomic` structs** (rejected): would break existing literal constructors in
   `experiments/librw-port` and `experiments/librw-render` and couple all core
   data objects to plugin modules.  Chose a side-car `ResolvedClump` typed
   view + existing raw `PluginChunk` arrays; core parse APIs unchanged.
2. **Adding `lights`/`cameras` arrays directly to `Clump`** (rejected for same
   compatibility reason): chose `ClumpObjects` side-car parsed by
   `parse_clump_with_objects` and auto-recovered by `write_clump`; explicit
   modified-object writes use `write_clump_with_objects`.
3. **Re-encoding plugin chunks from typed structs during `write_clump`**
   (deferred): retained raw chunk ranges already give lossless byte-exact
   roundtrips for parsed assets and preserve unknown/unsupported plugins
   (e.g. SKYMIPMAP, MORPH marker, 0x105).  If callers mutate typed plugin
   structs, they must use the existing plugin writers to produce a new source
   range or a future `write_clump_from_resolved` will be needed; not
   implemented to avoid silently dropping fields our typed view does not
   model.
4. **Copying plugin payloads / texture level bytes into owned objects at
   parse time** (rejected): keeps zero-copy linear-source semantics matching
   the core parser; writers therefore take the source `&Buffer`.  Copying
   would be a separate `Blob`/owned variant if source eviction is needed.
5. **Material-list duplicate references preserved via shared indices**
   (deferred/not needed): core parser copies duplicate material values into
   the array without pointer identity; writer emits each entry as a full
   MATERIAL child (index -1).  Patch-level index table is valid and preserves
   all fields/plugins; only loses cross-reference compression.
6. **Putting TXD/texture writers in `texture/`/`raster/`** (rejected by
   ownership constraints on this branch): implemented in `plugins/wire.vi`
   over the core `Texture`/`TexDictionary` values and generic stream helpers.
   When subsystems are merged, these functions can move/re-export from
   `texture` without semantic change.
7. **Fabricating Visibility plugin payload streams** (rejected): existing
   `plugins/gta.vi` only has constructors/runtime state, librw has no stream
   callbacks, and VC DFF corpus has no visibility payloads.  Resolver exposes
   presence flags + raw plugin chunks/registration metadata instead of an
   invented binary layout; runtime payload parsing can be added with an
   oracle asset if one appears.
8. **Decoding MatFX embedded textures as full rasters** (rejected): embedded
   `ID_TEXTURE` chunks in DFF are texture references (`Texture::streamRead`:
   filter + name/mask + plugins), not TXD native rasters.  They are routed to
   core `parse_texture_ref` + dictionary name index; actual pixels come from
   the current TXD.
9. **Synthetic DFF oracle check** (deferred): oracle `librw_dump` segfaults on
   the hand-built synthetic plugin DFF (likely incomplete plugin assumptions
   for NULL driver/raw geometry), so synthetic streams are verified by the
   Vine parser/writer roundtrip while all five real asset pairs and the
   light/camera DFF are oracle-verified.
10. **Oracle GL3 TXD crash** (documented limitation): NULL-platform oracle
    `librw_dump --txd gl3.txd` aborts in `gl3raster.cpp` ("Invalid raster
    format") because GL3 native raster loading expects a GL3 backend context;
    GL3 writer is verified by Vine parse/write/decode roundtrip instead.
11. **Old (<0x30400) clump/atomic writer path**: implemented best-effort
    structure consistent with core reader (embedded geometry atomics, no
    geometry list) but real assets/corpus are modern `0x34003`, so legacy
    writer path is not oracle-exercised; noted as deferred coverage.

## Limitations / follow-ups

- Writers require source `Buffer` for retained plugin payloads, embedded
  material textures and TXD mip raw bytes; extending objects by hand without a
  retaining source needs an owned/Blob variant or explicit plugin re-encode.
- TXD writer supports native headers for parsed D3D8, D3D9 and GL3 textures;
  PS2/Xbox native raster layouts remain unsupported (only platform word/empty
  metadata path).
- D3D8 palette alpha is reconstructed from parsed canonical palette (alpha
  forced to 255 when `has_alpha` was false); no VC PC corpus palette TXD to
  validate against.
- `UVAnimDictionary` loading from external assets is caller-supplied via
  `parse_clump_with_plugins_uv`; `parse_clump_with_plugins` uses an empty
  dictionary (channels become dummy animations as in existing plugin tests).
- Camera/Light plugin extensions are parsed/retained/raw-written and exposed
  in `ClumpObjects` records; UserData extraction helper
  `resolve_userdata_from_chunks` is available, no dedicated ResolvedLight/
  ResolvedCamera struct duplicates are introduced.
- Older/native geometry writer follows reference `streamWrite` (native morph
  has flags 0/0, native BinMesh raw chunks preserved); native WarDrum
  BinMesh/PS2/Xbox native geometry remains outside corpus coverage.
- Old clump version embedded-geometry writer path lacks asset/oracle coverage.
