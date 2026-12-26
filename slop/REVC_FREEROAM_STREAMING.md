# REVC_FREEROAM_STREAMING — world streaming (full-city residency + collision)

Owner: streaming workstream (`vine-city/revc/core/streaming.vi`,
`vine-city/experiments/revc-slice/tests_streaming.vi`, this note).
Branch/worktree: `exp/revc-port` at
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-port`.

## Goal

Make free-roam moving across the full Vice City map stream new sectors in and
old sectors out, consistent with reVC's sectored world (`CWorld` 80x80 50 m
sectors), with explicit focus-driven residency, shared-geometry visual
instances, matching collision residency, bounded model/TXD cache budget, and
deterministic tests. `streaming.vi` stays pure library code (no `&IO`, no host
paths/`from_file`, no kernel/Asset coupling, no threads/globals); tests load
assets through the kernel `Asset` capability or `Buffer::from_file`.

Flat location for now (`revc/core/streaming.vi`, reVC-aligned move to
`revc/core/streaming.vi` in the later restructure pass).

## Real VC data findings

Loaded via kernel `Asset` (asset root `vine-city/references/gtavc`):

- `data/gta_vc.dat`: 71 directives = 31 IDE + 36 IPL (73 lines directives
  including SPLASH/COLFILE/etc as parsed: `directives=71`, `ides=31`,
  `ipls=36`).
- `data/default.ide` + all 31 IDE directives -> one `IdeDB`: **4418 models**.
- All 36 IPL directives (`map.zon`, `navig.zon`, `info.zon`, all 30 map
  area IPLs, `paths.ipl`, `cull.ipl`, `occlu.ipl`, interiors) -> one `IplDB`:
  **9114 instances**, zones/cull zones/occlusions populated.
- `placement_db_build`: **9114 placements**, 0 skipped missing-model, 0 skipped
  non-building, 0 skipped out-of-grid; `sector_grid_build`: **1755 nonempty
  sectors**, max **118 placements/sector** across the 80x80 grid. (The
  task hand-off guessed 10k+; actual VC data after all directives is 9114
  building placements.)
- Collision: **real road/map collision lives in per-area
  `data/maps/<area>/<area>.col`, NOT in `models/coll/generic.col`**
  (discovered with collision agent/main). `generic.col` has 306 shared prop
  models; every map area has its own `.col` (30 map-area `.col` files, e.g.
  `littleha.col` = 252 models incl. map/road/building collision; ground at
  `(-1080,-540)` = `Some(10.2698441)` from map model `miamiland176` once
  `littleha.col` is loaded). Loading generic + all 30 area cols + vehicles +
  weapons through Asset gives **33 col files, 4245 models**, 0 duplicate model
  names (`models.len == by_name.len`; unique-name overwrite not needed).
- On-disk asset path casing gotcha: the asset root is case-sensitive and four
  VC map files have mixed-case names on disk despite uppercase manifest
  directives: `oceandn/oceandN.{ide,ipl,col}`,
  `airportN/airportN.{ide,ipl,col}`, `haitiN/haitiN.ide` + `haitin.{ipl,col}`,
  `club/CLUB.{ipl,col}`. Loader/tests try `ascii_lower` first and those exact
  variants as fallback (documented in the test helper).

## Public API (`vine-city/revc/core/streaming.vi`)

Data types (all fields pub):

- `StreamingConfig`: `load_radius`, `unload_radius`, `max_cached_models`,
  `max_cached_txds`, `draw_distance_scale`, `include_lods`,
  `prefer_near_lods`, `lod_near_distance`, `use_collision`.
  - `streaming_config_default()`: load 100 m, unload 140 m (40 m hysteresis),
    max cached models 120, max cached TXDs 60, draw scale 1.0, LODs off
    with near-LOD preference distance 180 m, collision streaming on.
  - `streaming_config_new(load, unload, max_models, max_txds)`; unload radius
    clamped `>= load_radius` in `streaming_new`.
- `StreamingStats`: `updates`, `sectors_loaded/unloaded/active`,
  `placements_active`, `instances_active`,
  `models_loaded/reused/evicted`, `txds_loaded/reused/evicted`, `img_reads`,
  `img_bytes`, `collision_instances_added/removed/active`,
  `placements_missing_asset`, `placements_missing_collision`,
  `collision_add_failed`, `lods_skipped`, `lods_preferred_near`,
  `cache_models`, `cache_txds`, `models_active`, `warnings_count`,
  `budget_overflows`, `last_focus_sector`, `focus_gx/gy`, `focus_x/y/z`.
  - `streaming_stats_new()`, `streaming_stats_dump(&stats)` key=value string,
    `streaming_stats_json(&stats)`.
- Residency records: `ResidentModel { name_lower, txd_lower, cache_index,
  refs, last_used }` parallel to `WorldCache.models`; `ActivePlacement
  { placement_index, model_lower, model_index, visual_loaded, collision_ids }`;
  `ActiveSector { sector_id, gx, gy, min_x/max_x/min_y/max_y,
  placement_indices, placements, collision_ids }`.
- `CityStreamer` pub fields: `config`, `cache: world::WorldCache`,
  `world: world::WorldInstances` (instances + lights from
  `scene::default_test_lights()`), `stats`, `active_sectors`,
  `resident_models`, `warnings`, `update_count`. Any render integration can
  read `st.cache` / `st.world` directly; `WorldInstance.model_index` indexes
  `st.cache.models`, `atomic_index` indexes `LoadedModel.model_atomics`, and
  `geometry_index` indexes `LoadedModel.geometries` exactly like
  `world::assemble_instanced_world` / the main render helper.

Functions:

- `streaming_new(config) -> CityStreamer`.
- `streaming_update[S; ByteSource[S]](&st, &src, &index, &ide, &placements,
  &grid, &col_db, &col_world, focus_x, focus_y, focus_z)` — synchronous V0
  update: hysteresis unload, load new sectors (LOD filter, `cache_load_model`,
  build `WorldInstance`s, add collision instances), eviction/compaction,
  stats refresh.
- `streaming_reset(&st, &col_world)` / `streaming_shutdown` — remove all
  streamed collision instances by exact tracked ids (boxes/external instances
  untouched), clear world instances/cache/residents/active sectors/stats.
- Accessors: `streaming_cache(&st) -> &WorldCache`,
  `streaming_world(&st) -> &WorldInstances`,
  `streaming_stats(&st) -> &StreamingStats`,
  `streaming_config(&st)`, `streaming_active_sector_count(&st)`,
  `streaming_active_placement_count(&st)`.

## Streaming semantics

- **Focus**: explicit `(focus_x, focus_y, focus_z)`, no hidden camera/global
  state; `sector_coords_for_pos` gives focus sector id in stats. XY drives
  sector selection (sectors are 2D 50 m cells; z stored for diagnostics).
- **Load criterion**: sector placement-bounds rectangle (bucket min/max x/y)
  within `load_radius` of focus (same clamped-point rectangle distance as
  `world::sector_grid_query`'s bucket test). All placements in a selected
  sector are added (excluding LOD policy skips) — no per-frame frustum/draw
  culling in streaming itself; renderer applies frustum/distance/LOD using the
  active instance list. Placement `draw_distance` stored on instance scaled by
  `draw_distance_scale` (0 distance falls back to `load_radius`).
- **Hysteresis**: active sector unloads only when its bucket rectangle is
  strictly beyond `unload_radius`; small focus movement between radii keeps
  the active set unchanged, preventing thrash. Sectors are loaded/unloaded in
  deterministic grid/active-array order; unload happens before load so old
  refs release before new allocations.
- **Visual residency**: each active placement calls
  `world::cache_load_model(&src,&index,&ide,model_name,&st.cache)`; cache hits
  increment `cache.reused_models`; misses decode DFF+TXD through the existing
  fast-texture cache. On success `ResidentModel.refs += 1`, `last_used =
  update_stamp`; instances emitted for atomics with `ATOMIC_RENDER`, using
  placement transform * atomic world, center = transform * model bounds
  center, radius = bounds radius * max column scale (exact same math as
  `world::assemble_instanced_world`). Missing model/DFF/TXD increments
  `placements_missing_asset`, records deduplicated-ish warning strings (first
  32) and keeps the placement active for collision if its col exists.
- **Collision residency**: if `use_collision`, look up
  `collision_db_find(&col_db, p.model_name)` (case-insensitive); if present
  `collision_world_add_instance(&col_world, cm, revc_mat_from_render(
  p.transform))`; exact returned ids stored per placement and sector. On
  unload every id is removed via `collision_world_remove_instance`; failures
  counted (`collision_add_failed`), missing col counted
  (`placements_missing_collision`). Duplicate placement model names share one
  collision model index but each placement gets its own instance id. Boxes
  (`collision_world_add_box`) never touched by streaming/reset.
- **LOD options**: matches `world::StreamOptions` fields: `include_lods`
  (default false -> `lod*` placements skipped and `lods_skipped` counted);
  when enabled, `prefer_near_lods` checks for a non-LOD counterpart with the
  stripped `lod` name within `lod_near_distance` of the placement and skips
  the LOD (`lods_preferred_near`). (Tests cover default LOD skip; near-LOD
  counterpart scan implemented, not yet exercised by a dedicated real-data
  test.)

## Residency / eviction / compaction policy

Chosen design: **shared global cache + per-model refcounts + LRU compaction
with index remap**.

- `cache.models` and `resident_models` are kept strictly parallel.
  `cache_load_model` appends on miss; streamer appends a `ResidentModel` with
  `refs=0,last_used=0` then acquires ref + stamp for that placement.
- Active sectors hold refs to their models; unload decrements refs per
  `ActivePlacement.visual_loaded` model index. Model/TXD entries with refs 2
  per duplicated placement in a sector are handled per placement.
- When `cache.models.len() > max_cached_models` after update, `evict_models`
  repeatedly chooses zero-ref resident with smallest `last_used` (stable tie
  by lowest index) until count <= budget or no zero-ref candidates remain. It
  compacts
  `cache.models` and `resident_models` into fresh arrays, builds an
  `old_index -> new_index` map, remaps every `WorldInstance.model_index` and
  every `ActivePlacement.model_index`, and rebuilds active sector records
  preserving placement/collision ids. Loaded geometries move with their
  `LoadedModel` value; no geometry copies.
- `evict_txds`: if `cache.txds.len() > max_cached_txds`, remove oldest entries
  preferring TXDs not referenced by any remaining cached model's `txd_lower`,
  then oldest remaining if still over budget. No index remap is needed because
  `LoadedModel` only stores the TXD name string and `Geometry.materials` own
  immutable `render::Texture` blobs (removing a `TxCacheEntry` never
  invalidates already-loaded geometry; next model sharing that TXD simply
  re-reads/re-decodes it and `txds_loaded`/`img_reads` reflect that).
- **Budget bound**: if active sectors alone need more distinct models than
  `max_cached_models`, zero-ref entries are still evicted but active models
  cannot be removed without breaking rendering; `budget_overflows` increments
  and the bound is soft for that update. With configs where active distinct
  models <= budget, `cache_models <= max_cached_models` and `cache_txds <=
  max_cached_txds` always hold (tested at every movement step with tight
  budget 5 models / 3 TXDs).
- `streaming_reset` drops arrays/cache; Vine drop frees geometry/texture
  payloads naturally; `WorldCache` is recreated via `cache_new()`.

### Alternatives considered (all recorded)

1. **Static append-only cache (rejected)**: keep loading sector models into
   `WorldCache` forever, never remove; simplest and preserves all indices but
   unbounded memory/decoded geometry and unbounded TXD blobs as the player
   crosses the city. Violates bounded residency requirement. Kept only as the
   V0 baseline mental model; rejected as final policy (though old entries are
   retained up to budget as cache hits).
2. **Per-sector caches (rejected for now)**: each active sector owns its
   `LoadedModel`/TXD set; unload drops the whole sector cache. Simple bounded
   per-sector lifetime and easy disposal, but duplicates shared models/TXDs
   across neighboring sectors (same building/TXD loaded many times), expensive
   IMG decoding/img reads and worse cache-hit stats; also harder to share
   `WorldCache` indices with the existing renderer, which expects one global
   cache. Could revisit if per-sector memory isolation required.
3. **LRU / refcount compaction (selected)**: global `WorldCache` + refcounts
   + zero-ref LRU eviction and index remap. Best reuse, stays compatible with
   existing render helper, deterministic; costs an occasional O(models +
   instances + active placements) compaction and careful index remapping
   (verified in tests).
4. **Drop/rebuild whole cache when crossing budget while retaining active
   sectors (deferred alternative)**: if compaction were too invasive, clear
   cache and reload models for active sectors; bounded and simple but causes
   large redundant reload spikes every sector transition, non-monotonic
   stats, and still needs index remap for active instances. Compaction
   implemented instead; this remains a fallback if index remap maintenance
   becomes complex.
5. **Separate `WorldCache` per distance ring / sector LRU (explored)**:
   duplicate geometry/TXD ownership or move values between rings; rejected
   due duplication and lack of shared cache compatibility.
6. **Prefetch / priority queues / asynchronous loading (deferred)**: desired
   sector list could be priority-sorted by distance to focus and loaded over
   multiple frames with pending/loading state (`streaming_update` synchronous
   V0 loads all desired immediately; can be slow if a sector has huge assets).
   Background kernel/provider async loading and per-frame budget would smooth
   hitches; V0 keeps deterministic synchronous semantics so tests and main
   integration are simple. Deferred next step if frame-time hitches appear.
7. **Hard budget by dropping farthest active sectors when model budget
   exceeded (deferred/rejected)**: would guarantee `cache_models <= max` even
   in dense areas but creates visible holes inside load radius and complicates
   hysteresis semantics; current soft-overflow stat is honest and main can
   tune budgets. Reconsider only if a strict hard cap is required on target
   hardware.
8. **Collision rebuild whole world per update vs incremental add/remove
   (selected incremental)**: incremental stable-id add/remove uses the new
   collision agent APIs, preserves synthetic boxes and deterministic ordering;
   rebuilding a full collision world per update rejected (expensive and
   invalidates external colliders).

## Tests (`vine-city/experiments/revc-slice/tests_streaming.vi`)

Command:

```sh
./target/release/hivm vine-city/experiments/revc-slice/tests_streaming.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless
```

Coverage:

- **Full-city load**: `data/gta_vc.dat` + `default.ide` + all 31 IDE + all 36
  IPL via kernel Asset path resolver (including mixed-case map file fallback);
  checks directive/file counts, 4418 IDE models, 9114 IPL instances/placements,
  1755 populated sectors, max 118 placements/sector, all placement names/coords
  in grid, known Littleha placements coords (`lh_buildingg1` at
  `-1038.1926,-534.0571`, `miamiland176` at `-1080.1807,-553.0914`), and
  collision DB loading generic + all 30 area cols + vehicles + weapons
  (**4245 models**, 0 duplicate names, `bar_gatebar01` / `miamiland176` /
  `lh_buildingg1` lookup).
- **Phase A (synthetic real-asset placements, tight config 35/75 m, 6
  models / 4 TXDs)**:
  - initial focus `(-1080,-540)` loads one sector (including missing model and
    skipped LOD placement in same sector): active sectors/placements/instances/
    collision counts, model/TXD/img stats, missing-asset & missing-col counts,
    LOD skip, ground/line queries hit streamed map collision (`bar_gatebar01`
    collision box top at z~6) and box ground works.
  - 5 m move within hysteresis dead zone: no sector load/unload, identical
    active placement/instance/collision counts.
  - 50 m move: old sector kept (`50<=unload 75`), new sector loaded -> 2 active
    sectors, 2 collision instances, new location query hits.
  - next 50 m: old sector (`100>75`) unloads, exact collision ids removed;
    old location ground/line misses map collision; new location hits; box
    collider still returns z=3 and line hit surface 42 (boxes unaffected).
  - move back: start sector reloads from cached model (`models_reused>0`),
    ground hits, no duplicate sectors/instances, collision count matches.
  - `streaming_reset`: removes all streamed collision instances, preserves box,
    clears active sectors/world/cache/stats.
- **Phase B (deterministic streaming + eviction, 12 sectors, 2 placements per
  sector sharing model, 10 tiny models cycling, config 35/75 m, 5 models / 3
  TXDs)**:
  - every step validates invariants: resident_models parallel to
    `cache.models`, unique active sectors, active placement references and
    model names, instance placement active, instance model/atomic/geometry
    indices valid and geometry has vertices+triangles, collision active count
    matches `collision_world_instance_count`, cache counts <= budgets,
    `budget_overflows==0`.
  - movement accumulates loaded sectors, unloads old, `models_evicted>0`,
    `txds_evicted>0`, `models_loaded>5`, `txds_loaded>3`; after compaction
    instances still resolve to valid cache model/atomic/geometry entries.
  - jump back to start reloads sector, `bar_gatebar01` reused
    (`models_reused>0`), ground/line hit, box still intact.
  - runs the entire sequence twice on fresh streamers and compares full
    snapshot strings (stats JSON + active sectors/placements/model indices +
    instances + cache model/TXD names + collision count): equal.
- **Missing asset**: `no_such_model_xyz` placement counted in
  `placements_missing_asset`/`placements_missing_collision` with warning, no
  crash, boxes unaffected; LOD placement skipped by default.
- Final line `ALL_REVC_STREAMING_TESTS ok=true`.

### Verification results

Command above run from worktree root on 2026-12-26:

- Exit 0, wall `real 2m33.199s` (full-city manifest + 33 `.col` parse is
  ~2m in the Vine interpreter; synthetic streaming phases are a few seconds).
- Full city:
  `manifest directives=71 ides=31 ipls=36`,
  `loaded default_ide=true ide_files=31 ipl_files=36 col_files=33`,
  `counts ide_models=4418 ipl_instances=9114 placements=9114
  sectors_nonempty=1755 max_per_sector=118 skipped_*=0`,
  `ipl_aux zones=210 cull_zones=631 occlusions=344 pickups=0 skipped_lines=0`,
  `col models=4245 unique_names=4245 duplicates=0`.
  All 8 city checks `ok=true`; known Littleha sample coords matched
  `lh_buildingg1=(-1038.19263,-534.057068)` and
  `miamiland176=(-1080.18066,-553.091431)`.
- Phase A (tight 35/75 m, budget 6/4):
  - initial: `sectors_active=1 placements=2 instances=1 models=1 txds=1
    img_reads=2 img_bytes=16384 col_active=1 missing_asset=1 missing_col=1
    lods_skipped=1 warnings=1`, ground `Some(6.00000095)`, line hit model
    3825 (`bar_gatebar01`), box ground `Some(3)`.
  - hysteresis small move: no load/unload, active counts identical.
  - step1: `loaded=2 unloaded=0 active=2 col_active=2 models_reused=1`;
    step2: `loaded=3 unloaded=1 active=2 col_active=2`, old sector ground/line
    miss, new sector hits, boxes unaffected; back: `loaded=4 unloaded=2
    models_reused=3`, reloaded start ground hit; reset clears streamed
    collisions (count 0) while box still returns `Some(3)`.
  - All Phase A checks `ok=true`.
- Phase B (12-sector movement, 2 placements/sector, budget 5 models / 3 TXDs):
  - run1 step5: `cache_models=5 cache_txds=3 models_evicted=1 txds_evicted=3
    models_reused=6`; step11: `loaded=12 unloaded=10 cache_models=5
    cache_txds=3 models_evicted=7 txds_evicted=9 img_reads=24 img_bytes=108544
    col_added=24 col_removed=20 col_active=4`; back: `loaded=13 unloaded=12
    models_reused=14`, start sector reloaded/ground hit.
  - Every movement/final-back step validated resident/cache parallel
    invariant, unique active sectors, active placement/model match, all
    instance model/atomic/geometry indices valid (`vertices>0` and
    `triangles>0`), collision count matches `collision_world_instance_count`,
    and cache/TXD counts bounded by budget with `budget_overflows=0`.
  - Fresh rerun snapshot equal: `snap1_len=11811 snap2_len=11811 equal=true`.
  - Both run checks + determinism check `ok=true`.
- Final line: `ALL_REVC_STREAMING_TESTS ok=true` (all checks true).

## Performance notes

- Full-city manifest parse (all 31 IDE + 36 IPL incl. 25k-line `paths.ipl`,
  plus all 30 area `.col` files) dominates test runtime in the Vine
  interpreter; synthetic streaming phases themselves are fast with tiny real
  VC props (`bar_gatebar01` etc: 4-12 KiB DFF/TXD pairs). Earlier probe of
  all-city parse only (~2 min) vs probe with 11 real building models loaded
  (~2m41s) showed real building asset decode is expensive (~seconds/model);
  tests therefore validate real city indexing/collision setup once and use
  tiny real assets for repeated movement/eviction steps. Main integration
  should keep default budgets/radii tuned and consider prefetch/async
  (alternative 6) if loading large buildings causes hitches.
- `streaming_update` grid scan is O(nonempty sectors) per update (~1755
  buckets), unloading O(active sectors + active instances), compaction O(cache
  models + resident + world instances + active placements) only when over
  budget. Model lookup/ref updates use array indices; no per-placement
  geometry copies.

## Limitations / open questions

- Synchronous load-all-desired update; no async/pending sectors or frame
  budget (`StreamingConfig` has no per-frame max-load yet). Large sector loads
  can stall for seconds in Vine interpreter.
- Budget is soft if active sectors alone require more distinct models than
  `max_cached_models` (`budget_overflows` increments).
- LOD near-counterpart suppression implemented but only default skip tested
  with synthetic fixture (real data LODs not specifically exercised yet).
- Only building placements from `world::placement_db_build` are streamed
  (same as static world slice); non-building/vehicle/ped IPL placements not
  streamed, dynamic entities/collision not handled.
- Textures are shared immutable blobs owned by material geometry values; TXD
  eviction evicts cache dictionaries, not already-resolved textures.
- Mixed-case asset paths handled in test loader; integration needs same
  fallback or normalized asset tree (no library/IO change made).
- Collision streaming depends on collision additive APIs
  (`collision_world_add_instance/remove_instance/instance_count/clear_instances`);
  `streaming.vi` uses add/remove/instance_count only and preserves boxes.

## Integration into the free-roam scenario

`experiments/revc-slice/freeroam.vi` now loads the full `gta_vc.dat` manifest
(31 IDE / 36 IPL, 33 COL files incl. all 30 area `.col` + generic + vehicles +
weapons) and drives `CityStreamer` every tick around the active entity
(on-foot player or Infernus car). Scenario config: `load_radius=55`,
`unload_radius=70`, `max_cached_models=64`, `max_cached_txds=40`,
`use_collision=true`, `include_lods=false`.

The 55 m radius was chosen after the 28 m test missed `lh_buildingg1` near
spawn: its placement origin is ~45 m from focus even though its geometry
extends to the spawn area. With 55/70 the scenario spawns 6 sectors/75
placements/75 collision instances/21 models/14 TXDs, then while driving north
loads 4 new sectors (10 total) and unloads 3 old sectors, adding 103 and
removing 41 collision instances (62 active, matching world count). Peak
counts stay bounded (34/64 models, 18/40 TXDs, 0 overflows); shared models are
reused 69 times. No cache eviction happens in this short scenario because the
cache never exceeds budget, while `tests_streaming.vi` Phase B proves
eviction/compaction/remap under tight budgets (models_evicted=7,
txds_evicted=9, cache 5/3, deterministic snapshot equal).

Full scenario results and verification are in `slop/REVC_FREEROAM.md`.

## Follow-up: loose `models/generic.txd` override

`cache_get_txd` only searches `gta3.img`; its embedded `Generic.txd` copies
lack `pavebsand256`, making `miamiland*` pavement render flat white. Added
`world::cache_register_txd` + `TxCacheEntry.pinned`: experiments load loose
`models/generic.txd` via Asset and pin it before streaming/assembly;
`evict_txds` skips pinned entries and `streaming_reset` preserves them. In the
scenario the external TXD counts in cache/loaded stats via `cache.txds`
(`generic` index 0); no eviction policy changes for normal TXDs. Verified by
`tests_assets.vi` (`miamiland176 unresolved=0`) and zero pure-white pixels in
new scenario PPMs. Alternatives (patching references, merging only missing
textures, loading all loose TXDs, hiding white materials) documented in
`slop/REVC_FREEROAM.md`.
