# LIBRW_WORLD — GTA VC IMG/IDE/IPL world asset pipeline

Status: **implemented and verified** on branch `exp/librw-world` (base
`fd48cb6e`, all librw subsystems + second wave merged).  Owned new files:
`vine-city/librw/gta/{gta,text,img,ide,ipl,dat,world}.vi`,
`vine-city/librw/librw.vi` (+`pub mod gta;`),
`vine-city/experiments/librw-world/{tests,parse_vc,render_scene,asset_source}.vi`,
`run.py`, `verify.py`, `out/**`.  No other librw subsystem/reference/asset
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
