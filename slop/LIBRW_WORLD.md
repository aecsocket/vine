# LIBRW_WORLD — GTA VC IMG/IDE/IPL world pipeline

Status: **implemented, extended and verified** on branch `exp/librw-world2`
(base `c58abe3b`, all third-wave modules merged; earlier model/streaming
pipeline from `exp/librw-world`).  Owned library files:
`vine-city/librw/gta/{gta,text,img,ide,ipl,dat,texture_fast,world}.vi`,
experiment `vine-city/experiments/librw-world/{tests,parse_vc,bench_world,render_scene,asset_source}.vi`,
`run.py`, `verify.py`, `out/**`.  One minimal documented renderer hook was
added in `vine-city/librw/render/render.vi`
(`draw_geometry_instance_pass`); no other librw subsystem/reference/asset
files were edited.  Cross-links: `slop/HANDOFF.md` (architecture),
`slop/LIBRW_INTEGRATION.md`, `slop/LIBRW_CORPUS.md`, `slop/LIBRW_SCENE.md`.
Related existing notes: `slop/LIBRW_PLUGINS.md` (GTA plugins/world plugin),
`slop/LIBRW_CORE.md`, `slop/LIBRW_RENDER.md`.

## Goal / result

Build the minimal real GTA VC world pipeline in Vine on top of the Vine
RenderWare modules:

- IMG v1 archive directory/index + case-insensitive lookup + on-demand entry
  extraction over a generic random-access byte provider;
- IDE object-type parser (objs/tobj/weap/hier/cars/peds/path/2dfx) with
  model id/name/TXD/draw distances/flags/kind metadata;
- IPL parser (inst/zone/cull/pick/path/occl/2dfx) preserving reVC placement
  transform semantics (id/name/area/translation/scale/quaternion);
- DAT manifest parser (`gta_vc.dat`/`default.dat`) for IDE/IPL/TEXDICTION/
  MODELFILE/COLFILE/CDIMAGE directives;
- world placement/sector grid, shared TXD/model cache over IMG streaming,
  stream-distance/frustum culling, `#librw::world` sector constants,
  `#librw::render::VisibilityFilter`/`draw_world_visible` render path;
- real VC data tests (6043-entry `gta3.dir`, 845 IDE models from
  `default.ide`+`maps/generic.ide`+`maps/littleha/littleha.ide`, 666
  littleha IPL instances, zones/culls/occlusions, 12 IMG sample
  extractions) and a real exterior `littleha` scene rendered at 320×240 to
  `out/scene_littleha.ppm` with stats JSON.

## Library API (`#librw::gta`)

`vine-city/librw/gta/gta.vi` re-exports submodules `text`, `img`, `ide`,
`ipl`, `dat`, `world`.  Library code has **no `&IO`, no host paths, no
`Buffer::from_file`, no `Asset` coupling** (verified statically by
`verify.py`).

### `gta/text.vi`
- ASCII case helpers `ascii_lower`, `ascii_upper`, `ci_eq`; `split_fields`
  matching reVC `LoadLine` (commas + whitespace collapse; quoted 2dfx strings
  kept as one token), `buffer_lines`, `fields_of_line`, `parse_n32/i32/f32`,
  `section_is`.

### `gta/img.vi` — IMG v1 reader
- `pub trait[S] ByteSource { fn .source_len(self:&S)->N32; fn .read_chunk(self:&S, offset, len)->Result[Buffer,N32]; }`
- `pub impl buffer_source: ByteSource[Buffer]` (in-memory Buffer provider for
  tests/metadata; named impl must be imported by callers, Vine resolves named
  impls across modules).
- `parse_img_dir(&dir, dir_len, img_size_bytes) -> Result[ImgIndex,String]`
  parses 32-byte entries `{u32 offset_sectors, u32 size_sectors, char name[24]}`
  at 2048-byte sectors, lowercases names, builds `ImgEntry` (offset/size
  bytes), validates sector bounds when `img_size_bytes > 0` and skips
  out-of-range entries.
- `load_img_index(dir_src, img_size_bytes)` reads `.dir` via provider;
  `source_read_all(src, offset, len)` copies any byte range in ≤64 KiB
  provider chunks into one linear Buffer (word-aligned chunking).
- `img_find`/`img_find_lower` (case-insensitive exact name), `img_entry`,
  `img_read_entry`, `img_extract_named`, `img_validate`, `img_count_ext`.
- Memory approach: only the compact directory (`ImgEntry` array, 6043 entries
  for VC) is retained; entry bytes are read on demand in bounded chunks and
  returned as linear `Buffer`s that callers free.  The 313 MiB `gta3.img`
  (327,487,488 bytes in this install) is **never loaded whole**; the
  experiment's `AssetSource` implements `ByteSource[Asset]` outside the
  library using kernel-minted `Asset::read` bounded windows (64 KiB chunks).
  A future async/streaming provider only has to implement `ByteSource`.

### `gta/ide.vi`
- `IdeModel` fields: `id, name/name_lower, txd/txd_lower, kind, num_atomics,
  dist0..2, flags, first_damaged, time_on/off, vehicle_type, handling_id,
  game_name, anim_file, vehicle_class, wheel_id, wheel_scale, ped_type,
  ped_stats, anim_group, cars_can_drive, radio1/2` — matching reVC
  `LoadObjectTypes` sections.
- `IdeDB { models, by_id: Map[N32,N32], by_name: Map[String,N32], stats }`.
- `parse_ide(&Buffer, len, &db) -> Result[IdeParseStats,String]` merges
  multiple files in load order; supports comments, comma/space fields,
  `objs/tobj/weap/hier/cars/peds/path/2dfx` sections terminated by `end`,
  damaged-distance heuristic, car wheel id/scale, weapon anim/dist, ped
  type/anim/radio, TOBJ time on/off.  (Stats returned are the cumulative
  `db.stats`; callers can diff snapshots if per-file counts are needed.)
- `ide_find_by_id`, `ide_find_by_name`, `ide_model_count`,
  `ide_model_is_simple`, `ide_model_is_building`.

### `gta/ipl.vi`
- `IplInstance { id, name, name_lower, area, x,y,z, sx,sy,sz, qx,qy,qz,qw,
  has_area }`; accepts both 13-field (area + quat) and 12-field VC lines like
  reVC's fallback `sscanf`.
- `IplZone`, `IplCullZone`, `IplOcclusion` structs; `IplDB { instances,
  zones, cull_zones, occlusions, stats }`.
- `parse_ipl` handles `inst/zone/cull/pick/path/occl/2dfx` sections; `end`
  closes section; `ipl_find_instance`.

### `gta/dat.vi`
- `parse_dat(&Buffer, len) -> DatFile { directives, stats }` with directive
  kinds IDE/IPL/TEXDICTION/MODELFILE/HIERFILE/IMAGEPATH/COLFILE/CDIMAGE/
  SPLASH/EXIT, backslash→slash path normalization, `dat_stat_total`.

### `gta/world.vi` — placement/registry/streaming/visibility
- Placement: `Placement` holds resolved model/txd lower names, id, position,
  scale, `render::M4 transform`, draw distance, LOD flag, sector grid id/gx/gy.
  `instance_transform(&IplInstance)` implements reVC `LoadObjectInstance`:
  quaternion fields are `(axis.xyz, cos(theta/2))`, rotation angle
  `-2*acos(w)` (equivalent to negating quaternion vector part then rotating),
  scale applied first, then rotation, then translation.  Unit test checks
  `(0,0,-0.70710678,0.70710678)` maps `(1,0,0)` to `(0,1,0)` (reVC +90° Z)
  plus translation.
- `placement_db_build(&IdeDB, &IplDB)` resolves instance id→IDE model (with
  name fallback), skips non-buildings/out-of-grid/missing ids, records counts;
  `placements_filter_names(&placements, lower_names)` for curated subsets.
- Sector grid: `sector_coords_for_pos` over VC grid constants (80×80, 50 m,
  origin −2400,−2000), `sector_grid_build`, `sector_grid_query` (sector bucket
  XY bounds near camera + placement distance + draw distance), stats
  `nonempty_sectors`, `max_per_sector`.
- Shared cache: `WorldCache { txds, models, warnings, img_reads,
  img_bytes_read, txd_loads, model_loads, reused_txds, reused_models }`.
  `cache_load_model(src, index, ide, model_name, cache)` resolves
  `model.dff`/`txd.txd` through the IMG dictionary, decodes TXD once via
  `scene::load_txd_textures` (shared across models using the same TXD, e.g.
  havanahouse02/havanahouse10 share `lithahouse`), parses the DFF through
  `scene::load_clump_scene` (core TXD/Clump/Material/MatFX path), stores
  renderer geometries/atomics and bounds/counters; frees source IMG buffers
  after decode.
- `assemble_streamed_world(src, index, ide, placements, grid, cache, camera,
  stream_distance, include_lods)`: iterates sector buckets near camera
  (`eye.xy` within `stream_distance` sector bounds), skips LOD placements when
  `include_lods=false`, distance-culls placements beyond
  `stream_distance + draw_distance`, loads models through cache, frustum-culls
  placed model bounds with `render::Camera::frustum_test_sphere`, transforms
  each template atomic by `placement.transform * atomic.world`, returns
  `(render::World, AssembleStats)`; stats include sectors/placements
  considered/streamable/distance/frustum culled/asset-missing/drawn, atomics,
  triangles/vertices, model/TXD cache loads/reuses, IMG reads/bytes, LOD skips.
- `render_world_visible_to_ppm(world, camera, opts, visible_indices,
  max_distance, path)`: allocates linear color/depth/stencil Buffers, Device,
  applies `scene::default_render_options`/`configure_scene_device`, draws
  opaque + blend passes via `render::draw_world_visible` with
  `VisibilityFilter` (frustum, max distance, explicit index list, near/far
  ordering), exports P6 PPM, returns `WorldRenderReport` with device stats and
  summed visibility counters.  Stats JSON helpers `assemble_stats_json`,
  `world_render_report_json`.

## Experiment and evidence

Files under `vine-city/experiments/librw-world/`:
- `asset_source.vi` — `pub impl asset_source: ByteSource[Asset]` adapter over
  kernel-minted `Asset` (named impl imported by scripts); outside library.
- `tests.vi` — synthetic IMG v1 bound/index/case-insensitive lookup/extraction
  (magic, bytes, out-of-range validation), synthetic IDE (all sections + car
  wheel fields + TOBJ times + damaged heuristic), synthetic IPL
  (13/12-field inst, zones/cull/occl, reVC quaternion rotation), DAT parsing.
- `parse_vc.vi` — real VC files via kernel `Asset` capability: `gta_vc.dat`,
  `default.dat`, `default.ide`, `maps/generic.ide`,
  `maps/littleha/littleha.ide`, `maps/littleha/littleha.ipl`, `map.zon`,
  `maps/cull.ipl`, `occlu.ipl`; building placement/sector grid/query around
  littleha; streaming `gta3.dir`+`gta3.img` directory and extracting 12
  samples (Infernus/Admiral/Banshee/Player DFF/TXD + littleha/lithablk world
  DFF/TXD) with magic + FNV-1a32 hashes; dictionary resolution check.
- `render_scene.vi` — real littleha IDE/IPL + curated cluster of 3 placements
  (havanahouse02, havanahouse10 sharing `lithahouse.txd` + miamiland176 ground
  using `generic.txd`), camera eye `(-1190,-560,44)` target `(-1105,-495,12)`
  focal 1.8 stream distance 220 m, renders through `#librw::scene`/
  `render_world_visible_to_ppm` to `out/scene_littleha.ppm` (320×240) and
  `out/scene_stats.json`.
- `run.py` builds/runs tests/parse_vc/render_scene and calls `verify.py`;
  `verify.py` also independently reads `gta3.dir/gta3.img` in Python for the
  12 sample entries and compares size/magic/FNV-1a32 against Vine's log,
  checks library boundary/no `&IO`/`from_file`/Asset coupling/no shared
  mutable/thread words, and validates rendered PPM nonblank/colors/bbox and
  stats JSON.

Reproduce (from worktree root; ~61 s release runtime mostly TXD decode +
software raster):

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-world/run.py
```

Latest results: **PASS 30/30** (`out/verification.json ok=true`).
Evidence:
- Unit tests all pass (`ALL_GTA_WORLD_TESTS ok=true`): synthetic IMG 2 valid
  entries/1 bad bounds skipped, extraction bytes/magic 0x10, missing out-of-
  bounds read rejected; synthetic IDE 7 models across sections; synthetic IPL
  2 instances/zones/culls/occl with rotation transform; synthetic DAT 6
  directives.
- Real parse: `gta_vc.dat` 71 directives (31 IDE, 36 IPL, 3 SPLASH, 1
  COLFILE); `default.dat` 7 directives (1 IDE, 2 TEXDICTION, 2 MODELFILE, 2
  COLFILE); IDE total 845 models after default (287 total: 127 peds, 107 cars,
  11 objs, 37 weap, etc.), maps/generic.ide, littleha.ide; Infernus id 141
  wheel 237; `lh_buildingg1` TXD `lithablk9`, draw distance 140.
- Real littleha IPL: 666 instances; map.zon 33 zones; cull.ipl 631 cull
  zones; occlu.ipl 344 occlusions; all 666 placements resolve to IDE models
  (0 missing/non-building), 103 nonempty VC sectors, max 32 placements/sector;
  query around (-1060,-535) radius 120 gives 25 sectors/237 placements in 103
  tested.
- IMG: directory 6043 entries, 4617 DFF/1368 TXD/30 COL; `gta3.img` size
  327,487,488 bytes; 12 sample extracts match independent Python oracle
  byte size, magic (0x10 DFF / 0x16 TXD), entry name, and FNV-1a32 (e.g.
  Infernus.DFF 122880 bytes magic16 fnv 3398521111; Infernus TXD 53248 bytes
  magic22 fnv 1436084400; lh_buildingg1.dff 45056 magic16 fnv 1448510470;
  lithablk9.txd 858112 magic22 fnv 802488502).
- Exterior scene: 3 placements/3 atomics/3 models (718 triangles, 1069
  vertices) from 3 sectors; 2 shared TXDs loaded (havanahouse02 +
  havanahouse10 share `lithahouse`, miamiland176 uses `generic`), TXD reuse 1;
  5 IMG reads / 755,712 bytes streamed (vs 327 MB archive); no missing assets;
  visibility tested 6/drawn 6 across opaque+blend; renderer 718 tris, 133
  clipped, 314 culled, 5515 fragments, 5312 pixels written; PPM 320×240
  non-background 4611 pixels, 3088 unique colors, bbox `[90,106,319,180]`.
  No librw oracle exists for IPL/world; DFF/TXD content is decoded through the
  already oracle-verified core/scene loaders, and IMG extraction is
  independently cross-checked by Python.

## Architecture constraints honored

- **Library only / no IO coupling**: `vine-city/librw/gta/**` accepts only
  caller-owned Buffers/Strings and the abstract `ByteSource` trait; no `&IO`,
  no host paths, no `from_file`, no `#hivm::caps::Asset`.  The `Asset` adapter
  lives in `experiments/librw-world/asset_source.vi`.
- **Generic memory**: all byte reads return linear `Buffer`s or are decoded
  into immutable `Blob`-backed renderer textures/geometries; no shared mutable
  aliasing, `Arc<Mutex>`, VM atomics, process/domain, thread/worker assumptions,
  or hardware raster/GPU.
- **Linear/ownership**: IMG entry Buffers, text Buffers and Asset capabilities
  are released/freed after use; cache owns decoded renderer values/Blobs.
- **Streaming abstraction**: `ByteSource` supports synchronous chunked reads
  now; an async/hardware stream provider can implement the same trait later
  (or a future async trait mirror returning inet wires).  Sector cache/stream
  API is explicit and data-oriented for future async prefetch/eviction.

## Alternatives considered (including rejected/deferred)

1. **Load `gta3.img` into one Buffer via `Buffer::from_file`** (rejected for
   library/experiment): 313 MiB allocation and copy per run; hid the real
   streaming requirement.  Selected `ByteSource` chunked provider + Asset cap
   experiment adapter; only directory index (6043 entries) retained and
   requested entries read on demand.  `Buffer` source impl remains for
   synthetic tests and small files.
2. **Hard-code an `Asset` parameter in `#librw::gta`** (rejected): couples
   library to kernel caps and blocks host-side test buffers / future async
   streams.  Selected generic named trait impl; external `asset_source.vi`
   plugs Asset in.
3. **Case-sensitive IMG lookup or `Map[String,N32]` index** (deferred): linear
   scan over 6043 lowercased entries is simple and fast enough for lookups
   (12 samples/tests); `Map`/hash index is an easy optimization if full-world
   materialization queries thousands of names.
4. **Validate IMG entries only at read time** (rejected): parse-time skip of
   out-of-range entries prevents a corrupt dir from showing bogus entries, and
   read-time bounds still checks against provider length; both tested.
5. **Standard quaternion rotation for IPL** (rejected): reVC negates the
   angle (`-2*acos(w)`), equivalent to negating vector part; using standard
   quaternion sign would mirror many rotated props/buildings.  Selected reVC
   semantics with a rotation unit test.
6. **IDE per-file stats vs cumulative** (selected cumulative snapshot):
   `parse_ide` returns `db.stats` after merge; simple and deterministic; tests
   fresh DB or use not-zero thresholds on real multi-file parse.  Alternative
   per-file delta struct deferred.
7. **Parse all 67 gta_vc.dat IDE/IPL files in experiment** (deferred): parser
   supports them, but real test parses whole littleha + generic + default +
   aux zone/cull/occl to keep runtime reasonable; full-world parse is a next
   step once model streaming/caching handles all sectors.  Some VC map IPLs
   reference models defined in other map IDEs; `placement_db_build` reports
   and falls back to name lookup, which is why generic.ide is included.
8. **Store raw DFF/TXD Buffers in cache / reparse per placement** (rejected):
   linear buffers cannot be retained without ownership and reparsing TXDs per
   model would re-decode shared dictionaries.  Selected decoded TXD cache
   (`TextureSet` with immutable Blobs) + model cache (renderer geometries/
   atomics/bounds); source buffers freed immediately after decode.
9. **Keep one shared `render::Geometry` per model referenced by instances**
   (deferred): current `render::Atomic` owns `Geometry` by value, so each
   placement forks/copies geometry arrays.  For the 3-placement curated scene
   this is fine; full-city streaming needs a geometry-handle/instance world
   representation or Blob-backed shared geometry.  Documented as a renderer/
   world API hook need (avoided editing renderer).
10. **Use existing `#librw::world::World` sectors/`world_visibility_cull` as
    the primary world runtime** (deferred): that module already implements
    WorldSector/ATOMICSECT stream format, sector LOD/order/cull; but it
    expects prebuilt atomic/frame IDs and a serialized sector layout, while VC
    provides text IDE/IPL and needs model/TXD streaming keyed by model name.
    Selected a lightweight placement sector grid + model cache in `gta/world.vi`
    and leverage the existing renderer `draw_world_visible` visibility filter;
    integrating cache/sector results into `librw::world` WorldSector objects is
    a future hook.
11. **Use `scene::render_world_to_ppm` (all atomics, no visibility filter)**
    (rejected for experiment): added `gta::world::render_world_visible_to_ppm`
    using `render::draw_world_visible` to exercise frustum/distance/index-list
    culling and visibility stats; uses scene's device/render options and PPM
    Buffer export.  Renderer triangle culling still also runs per-triangle.
12. **Decode only TXD level 0 / downsample textures to speed real scene**
    (rejected): would hide the real TXD mip chain cost and diverge from
    `#librw::scene` parity; instead kept full real mip decode and chose a
    small curated building set (2 houses sharing one TXD + ground) for the
    runnable scene (~43 s).  A future asset cache/decoded corpus or parallel/
    bulk Asset reads can make larger scenes practical.
13. **Implement IMG v2/audio `cuts.img` (ANPK) in this wave** (deferred):
    `models/gta3.img` is IMG v1 and is the world asset archive; VC
    `anim/cuts.img` is a different audio archive (`ANPK`/IMG v2 container,
    115 MB in this install) not needed for world models.  N32 byte offsets
    cover both file sizes (<2 GiB); IMG v2 header/entry support is a separate
    format task if audio streaming is added later.
14. **Use CSV/quoted fields naively in text parser** (avoided): `split_fields`
    strips quotes and preserves quoted 2dfx tokens as one field, commas and
    whitespace both separators like reVC `LoadLine`; inline comments after
    fields are ignored where reVC `sscanf` stops.

## Limitations / open questions

- Real scene is a curated 3-placement exterior cluster (2 buildings + ground),
  not full littleha or full VC; `placements` parses all 666 instances and
  streaming/culling selects sectors, but no LOD switching is performed yet
  (`include_lods=false` skips LOD placements; `render::WorldLod` not wired).
- No collision (`COL` files), CULL zones, occlusion volumes, time-cycle/weather,
  sky/water/particles, interiors, or dynamic vehicles/peds/scripts applied;
  zones/culls/occlusions are parsed and counted but not used by renderer
  culling.  VC IPL `inst` has building/object placements; car/ped models are
  parsed in IDE registry for future dynamic placement.
- `render::Atomic` owns geometry by value; assembly forks geometry per
  placement (fine for the curated scene, a blocker for dense full-world
  streaming without a shared geometry/instance representation).
- TXD mip decode + software raster are single-threaded and slow in this
  experiment (~43 s for 3 placements/2 TXDs, 755 KiB IMG read); no async
  prefetch, eviction, or parallel workers (architecture leaves scheduling to
  host/HIVM).  `ByteSource` is synchronous chunked reads; async streaming
  trait/interface is future work.  `AssetSource` packs each 64 KiB `Asset`
  read byte-list into words in Vine; a bulk/words Asset cap extension could
  speed loading significantly.
- IMG v1 only for `gta3.img`; IMG v2/audio `cuts.img` (`ANPK`) not supported.
  N32 offsets limit archives to <2 GiB (both current files fit).
- IDE/IPL parser covers VC sections/fields used by VC and default/generic/
  littleha data; exotic platform variants or newer GTA formats not covered.
  `parse_ide` returns cumulative DB stats; per-file deltas not separated.
- No librw world/IPL oracle exists; evidence relies on independent Python IMG
  oracle + core/scene DFF/TXD loaders and synthetic unit tests for IDE/IPL
  semantics (plus reVC-derived rotation test).  Full GL3 oracle comparison for
  world buildings would need a world scenario fixture in testbench.
- Library does not use `#librw::world` WorldSector storage; it uses its own
  sector grid with same VC constants and only consumes existing module
  constants/order helpers conceptually.  Hook to serialize/integrate with
  WorldSector/World plugin data is future work.

## Next experiments

1. Shared geometry/instance representation (or Blob-backed vertex/triangle
   arrays) + geometry LODs/world sector objects so full littleha (666
   placements) or a whole map can stream without per-placement geometry forks.
2. Async/chunked Asset/cap provider and decoded-asset cache/eviction; bulk
   Asset read (u32 words) or predecoded TXD/model corpus to cut scene load
   time; background/worker scheduling at host/HIVM layer (no library threads).
3. Wire placements into `#librw::world` WorldSector/LOD ordering, CULL zone
   and occlusion culling, collision (`COL`) loading, and `render::WorldLod`
   switching; add moving vehicle/ped placement/script hooks.
4. Full VC manifest load (`gta_vc.dat` all 31 IDE/36 IPL) with per-map
   diagnostics; parse `cuts.img`/IMG v2 if audio work needs it.
5. Add world building GL3/librw oracle scenarios and compare scene renders
   (coverage/MAE/tolerances) with determinism fixtures; add PPM render for
   additional cameras/areas.
6. Integrate scene/capability path fully (Display cap present from Device
   target, frame clock wires) similarly to `librw-caps-scene`.


---

## World2 addendum — larger exterior sector, shared geometry, fast textures

### Result

The world pipeline now streams and renders a real larger littleha exterior
sector (not just a 3-placement curated cluster) with shared model/TXD cache,
LOD/draw-distance/frustum culling, zero per-placement geometry copies, and a
640x360 PPM render:

- 666 littleha placements parsed/resolved, 103 nonempty VC sectors;
- camera `(-1190,-560,48) -> (-1105,-495,12)`, focal 1.7, 640x360,
  stream distance 140 m, strict draw-distance scale 1.5, LODs skipped,
  prefer-near-LOD heuristic enabled, coarse occlusion available (off for this
  render), frustum/distance culling;
- 189 placements considered in 22 sectors; 62 culled by draw distance,
  46 by frustum, 27 LOD placements skipped, 0 missing assets;
- **54 drawn placements / 61 renderable instances / 31 unique models /
  33 unique geometries / 13,092 triangles / 16,484 vertices**;
- **45 models loaded (55 model cache reuses), 19 TXDs loaded (26 TXD
  reuses), 64 IMG reads = 5,541,888 bytes** streamed from the 327 MB archive
  (never materialized whole); fast texture path decoded **211 textures /
  330 levels / 570,782 block texels** with 0 fallbacks;
- **0 geometry copies** per placement (`geometry_copies_avoided=61`);
  renderer `draw_calls=62` (61 opaque + 1 blend; 60 opaque-only instances
  skipped the blend pass), `geometry_copies=0`;
- renderer stats: 13,092 triangles, 4,488 clipped, 4,267 culled, 230,334
  fragments, 161,682 fragments/pixels written, 15,213 blend fragments;
  640x360 PPM nonblank 141,078 pixels / 55,476 unique colors, bbox
  `[0,68,639,359]`, SHA-256
  `b855e2dbb58ac8c6977bf371ca7c4400bbde260833d598f8229fc958e4f12c8e`
  (golden deterministic check in `verify.py`);
- host wall timing of the final script run (run-to-run variation ~75-79 s):
  load/assembly wall 49.573 s, render pass wall 28.685 s, total 79.307 s
  (injected into `scene_stats.json` `timing` and `out/timings.json` by `run.py`
  from `stage_pre_render`/`stage_post_render` markers); peak RSS ~1.2 GiB;
  no OOM/timeouts.

Geometry-sharing benchmark (`bench_world.vi`, 3-placement curated cluster at
320x240, same cache/camera/options):
- legacy `assemble_streamed_world` (Atomic owns/copies Geometry per
  placement): `geometry_copies=3`, 718 triangles, 5,312 pixels;
- instanced `assemble_instanced_world`: `geometry_copies=0`,
  `geometry_copies_avoided=3`, 3 unique geometries/instances, 718 triangles,
  5,312 pixels, 3 draw calls;
- both PPMs are byte-identical (SHA-256
  `9e6aae582229340de90b6dbd7e2bd4d7c2c3c3d59936ad05255fcdb5a627a752`),
  proving the signature `&Geometry` draw hook preserves exact render output.

Verification: `python3 vine-city/experiments/librw-world/run.py` runs tests,
parse_vc, bench_world, render_scene, writes timing and calls `verify.py`.
The verification suite checks boundary/policy lint, all unit tests (including
new cull-zone/occlusion/stream-options tests), real data/IMG Python oracle,
large-scene breadth/cache/culling/draw-count stats, fast texture counts,
golden PPM SHA-256, timing fields and legacy-vs-instanced benchmark parity.
Latest verification result is recorded in `out/verification.json`
(`ok=true`, 42/42 checks; `out/verification_detailed.json` carries decoded
stats/bench details).

### Architecture added

1. **`gta/texture_fast.vi` — fast world DXT texture decode (owned library).**
   The reference `#librw::texture` parser (`parse_txd`) is reused and
   `render::Texture` still owns immutable `Blob` texels, but world TXDs use a
   bulk decoder:
   - each compressed level's bytes are read once with `Buffer::read_u32s`
     into a linear `List` and consumed block-by-block with `pop_front`;
   - each 4x4 DXT block is decoded with the same DXT1/2/3/4/5 palette math
     and emitted as **one quarter-resolution texel** (representative center
     texel `n=5`) into a row-major `List`, written once with
     `Buffer::write_u32s` and frozen to a `Blob`; per-pixel verification
     hashes and per-texel Buffer ExtFn traffic are skipped;
   - DXT1/2/3/4/5 on D3D8/D3D9 use the fast path; any other platform/format
     falls back to the reference `scene::load_txd_textures` path for the
     whole TXD (stats count fast/fallback);
   - `cache_new()` uses fast textures by default;
     `cache_new_full_textures()` selects the original full-resolution
     hash/parity path for tests/oracle parity. `WorldCache` records
     `fast_tex_textures/levels/pixels` and `fallback_tex_textures`.
   This is an explicit world-LOD quality/perf tradeoff (see alternatives);
   geometry/material/UV/TXD metadata remain real VC data.

2. **Shared geometry model (`gta/world.vi`).**
   `LoadedModel` now stores `geometries: Array[render::Geometry]` once plus
   `model_atomics: Array[ModelAtomic]`, where `ModelAtomic` holds
   `geometry_index`, local `world` matrix, pipeline/flags, a precomputed
   `has_blend` flag, skin and MatFX — **no Geometry value**.  Model loading
   keeps the scene's geometry arrays directly instead of copying them into
   Atomic values per model, and `WorldCache` access uses Array `at()` refs
   for models so cache lookups do not fork geometry trees.  The legacy
   `assemble_streamed_world` remains as a parity/benchmark path and
   deliberately forks geometry per placement (reported as
   `geometry_copies`).

3. **Instanced world assembly + render (`gta/world.vi`).**
   `WorldInstance` stores placement/model/atomic index, per-instance world
   matrix, precomputed world bounds center/radius (derived once from model
   bounds × placement scale), and draw distance.
   `assemble_instanced_world(src, index, ide, placements, grid, cache, camera,
   &StreamOptions, &occlusions)` streams sectors/placements and returns
   `(WorldInstances, AssembleStats)` with no geometry copies.  Stats include
   `instances_added`, `unique_models_drawn`, `unique_geometries_drawn`,
   `geometry_copies`, `geometry_copies_avoided`, draw-distance/occlusion/
   frustum culls, LOD skips/preferred-near counts and cache/IMG counters.
   `render_instances_visible_to_ppm(cache, &WorldInstances, camera, &RenderOptions,
   max_distance, order_by_distance, path)` does frustum + max-distance culling
   against the precomputed instance bounds (no per-frame vertex bounds scan),
   optional near-to-far insertion sort, skips the blend pass for opaque-only
   geometries (`has_blend=false` derived from material alpha / texture
   `alpha_kind==2` / prelit vertex alpha), and calls the shared geometry by
   reference.  It reuses `scene::configure_scene_device`,
   `scene::matfx_env_matrix_for_camera`/`MatFX::with_env_matrix`,
   `render::LightSet`, `Device` and `Buffer::export_ppm`.

4. **Minimal renderer hook (`librw/render/render.vi`).**
   Added public `draw_geometry_instance_pass(device, color, depth, stencil,
   &geometry, world, &lights, pass_filter, pipeline, &skin, &matfx)` next to
   `draw_geometry_pass`; it resolves pipeline kind and calls the existing
   private `draw_geometry_into` directly, so callers can draw a shared
   `&Geometry` with per-instance world matrix/pipeline state without creating
   an owning `Atomic`.  No existing render API/struct changed.  Shared
   geometry handle API note: world cache owns model geometry arrays and
   instances reference them by `(model_index, geometry_index)`; a future
   renderer-side Blob-backed shared Geometry handle would be the next step if
   geometry must outlive the cache or cross asynchronous streamers, but is not
   needed for the synchronous world pipeline today.

5. **Streaming/LOD/cull options and zone/occlusion helpers.**
   `StreamOptions { stream_distance, include_lods, prefer_near_lods,
   lod_near_distance, strict_draw_distance, draw_distance_scale,
   use_occlusion }` with `default_stream_options(stream_distance)`.
   - LOD skip: `include_lods=false` skips `lod*` placements (`lods_skipped`).
   - Simplified near-LOD preference: when `include_lods=true` and
     `prefer_near_lods=true`, an LOD placement `lod<name>` is skipped if a
     non-LOD placement with model `<name>` is within `lod_near_distance`
     (`lods_preferred_near`); otherwise the LOD placement is drawn.  This is
     a name/pair heuristic, not a general RenderWare WorldLod graph.
   - Draw distance thresholds: legacy `dist <= stream_distance +
     placement.draw_distance`, or strict `dist <= draw_distance *
     draw_distance_scale` (`placements_culled_draw_distance`).
   - `cull_zone_flags_at(cull_zones, x,y,z)` implements reVC attribute-zone
     box lookup (OR flags / max wanted drop); in VC `cull.ipl` zones are
     camera/audio/player attribute zones, not per-object visibility boxes, so
     the experiment parses all 631 zones and reports camera flags/attributes
     rather than using them to cull objects (documented metadata + applied
     camera attribute lookup).
   - `segment_hits_occluder(eye, target, &IplOcclusion)` is an optional coarse
     rotated-box segment test over `occlu.ipl` volumes (height extends +z;
     eye inside box is ignored).  `use_occlusion=false` leaves all 344 parsed
     occluders as metadata in the main render; the helper is unit-tested and
     exposed for optional culling (not reVC screen-space occlusion).
   - Precomputed bounds + cached `has_blend` are applied in the render path;
     `max_distance` renderer culling + near-to-far ordering are applied.

### Alternatives considered (including rejected/deferred)

1. **Keep reference `scene::load_txd_textures` (all mips + hashes) for the
   large scene** (rejected for world streaming, retained as
   `cache_new_full_textures`): measured 39 s for just 2 TXDs (29 textures,
   1.4M pixels) and 30.8 s in `decode_level` alone; loading 19 littleha TXDs
   would take ~250+ s.  Full hash/parity remains available for small
   fixtures/oracle comparisons.
2. **Optimize exact full-resolution DXT decode in owned `gta/texture_fast.vi`
   with bulk source/output Lists and no hashes** (explored, rejected):
   implemented and measured 52.9 s for the same 2 TXDs (slower than reference;
   pure per-texel IVM interactions dominate).  Also tried only removing hashes
   (would save ~8 s of 39 s, still too slow) and tried packing Asset reads via
   per-word `store_u32` (no meaningful change vs List packing).
3. **Quarter-resolution block-center DXT LOD (selected)**: one texel per 4x4
   block reduces decoded texels 16x and removes per-texel Buffer/hash
   traffic; 2 TXDs dropped to ~5.1 s total incl. compile/IMG read, and the
   full 19-TXD scene decodes in a few seconds.  Tradeoff: fine texture detail
   is blocky at close range; accepted for the larger exterior render and
   isolated behind `cache_new()` vs `cache_new_full_textures()`.
   Block-average/4-corner sampling was deferred (16x/4x more per-texel work
   for modest quality gain); full-resolution fast decode via parallel workers
   or host bulk copy is deferred to host/HIVM scheduling/API work.
4. **Geometry sharing via renderer `Atomic` with shared `Geometry` handle**
   (explored; core `Atomic` owns `Geometry`, so copying an Atomic forks
   geometry arrays): chose a minimal `draw_geometry_instance_pass` hook +
   index-referenced `WorldInstances`, avoiding any `Atomic`/`Geometry` copy
   and leaving `render::World`/`Atomic` compatibility untouched.  Alternative
   Blob-backed shared geometry handle / renderer-side instance array was
   deferred (not needed synchronously; future async/out-of-cache renderer
   work may want it).  Alternative grouping/batching by model was not needed
   for correctness; instances keep model/atomic indices and can be sorted by
   model later for cache locality.  No Arc/Mutex/atomic refcounts introduced.
5. **Use `render::WorldLod` for LODs** (deferred/rejected for this wave):
   `WorldLod` stores another `Geometry` by value, which would reintroduce
   geometry copies per LOD; scene/IDE/IPL LOD pairs are separate placements
   named `lod<name>`, handled with the simpler skip/prefer-near heuristic and
   stats.  A future LOD graph can reference `(model, geometry)` indices in the
   cache and reuse the same instance draw hook.
6. **Full reVC screen-space occlusion / occlusion volume rasterization**
   (deferred): requires camera-space polygon rasterization and reVC visibility
   integration; selected an optional coarse segment-vs-rotated-box test and
   kept `use_occlusion=false` for the main render, with 344 parsed occluders
   reported as metadata.  Full reVC `CCullZones` behavior is camera/audio
   attributes, so implemented attribute lookup rather than misusing zones as
   object culling.
7. **Keep `render::draw_world_visible` for the large instanced scene**
   (rejected): it requires `render::World` atomics owning geometry copies,
   and recomputes geometry vertex bounds every frame; instanced path stores
   precomputed bounds and draws shared geometry directly.  `render_world_visible_to_ppm`
   remains for legacy/benchmark parity.
8. **33-placement/-texture full decode or full-city parse for this run**
   (deferred): loading 666 placements without distance/LOD filters would pull
   many more DFF/TXD assets and still be slow single-threaded; current
   filters load 45 models/19 TXDs and draw 54 placements (31 models) which
   demonstrates real sector breadth without OOM/timeout.  Full-city streaming
   needs async/bulk Asset reads, cache eviction/budgets, parallel decode at
   host/HIVM layer, and likely predecoded/compressed corpus fixtures.

### Remaining full-city limits / open questions

- Single exterior littleha camera/scene; not full VC map (31 IDE/36 IPL) or
  interiors; only one frame, no streaming residency/eviction across frames.
- Fast texture LOD is quarter-res block-sampled; no mip chain/trilinear
  quality on the fast path, and no texture streaming budget/eviction.  Use
  `cache_new_full_textures()` for exact reference texture pixels on small
  fixtures.
- LOD is heuristic `lod<name>` skip/prefer-near + strict/scaled draw distance;
  no general LOD parent/child graph, fade bands, or `render::WorldLod`
  switching.  No LOD geometry drawn for far buildings in this render.
- Occlusion is optional coarse box segment test only; screen-space occlusion
  / 2dfx / water/sky/timecycle/weather/collision/CULL-zone gameplay effects
  not applied (cull zones parsed and camera attribute lookup only).
- Assembly/render single-threaded; Asset reads synchronous chunked Vine
  packing (~3.5 us/byte overhead measured); no async ByteSource prefetch,
  incremental/decode cache, or host/HIVM worker scheduling (architecture leaves
  scheduling to host/HIVM; no threads in library).  Final full-scene load
  ~50 s and render ~29 s for 640x360; RSS ~1.2 GiB.  Full city would exceed
  practical single-run time/memory without these.
- IMG v1 only (`gta3.img`); IMG v2/audio `cuts.img` (ANPK) unsupported;
  N32 offsets limit archives to <2 GiB (current fits).
- Geometry sharing is cache-lifetime index references + one render helper
  (`draw_geometry_instance_pass`); no standalone Blob-backed Geometry handle
  independent of `WorldCache` yet.  Per-model DFF parse/scene conversion
  still forks geometry inside `scene::load_clump_scene`'s atomics before
  world extraction; only world per-placement copies are eliminated.
- No world building GL3/librw oracle comparison; evidence remains independent
  Python IMG oracle, core/scene loaders, deterministic golden PPM checksum,
  synthetic unit tests, and legacy-vs-instanced byte-identical benchmark.
- `#librw::world` WorldSector plugin storage remains separate; integration
  hook still future work.

### Next experiments

1. Full-city streaming with explicit residency/eviction budgets, asynchronous
   `ByteSource`/asset prefetch interface, and host/HIVM scheduled decode
   (no library threads/atomics); reduce Asset byte-packing overhead (bulk
   words Asset cap or word-addressed provider trait).
2. LOD parent/child graph + `render::WorldLod`/geometry-handle sharing and
   fade bands; batch/sort instances by model/material for cache locality and
   build GL3/librw world oracle scenarios.
3. Screen-space occlusion/collision/timecycle/sky/water/dynamic vehicle/ped
   placement hooks, `#librw::world` WorldSector integration; compare larger
   640x360/960x540 views/cameras with deterministic fixtures.
