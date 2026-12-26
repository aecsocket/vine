# REVC_FREEROAM_COLLISION — static COL loading, placement queries and streaming instances

Status: implemented / verified (no commit). Owner: collision subagent.
Files owned:
- `vine-city/revc/collision/collision.vi`
- `vine-city/experiments/revc-slice/tests_collision.vi`
- `slop/REVC_FREEROAM_COLLISION.md`

Related notes: `slop/REVC_FREEROAM.md` (workstream tracker),
`slop/REVC_FREEROAM_VEHICLE.md`, `slop/REVC_FREEROAM_PLAYER.md`,
`slop/REVC_FREEROAM_CAMERA.md`.

## Goal

Replace the V0 synthetic-box collision stub with real Vice City `.col` model
loading and placed-world queries for the reVC Vine free-roam slice, while
preserving the shared collision contract and synthetic box fallback:

- `CollisionHit { hit, distance, point, normal, surface, model }` and
  `collision_hit_miss()`
- `CollisionDB` (`new/add_col_file/find/count`)
- `CollisionWorld` (`new/add_box/add/ground_z/line/sphere`)
- `ground_z`: highest supporting solid top `<= from_z + 0.05` and
  `>= from_z - max_drop`
- `line`: nearest segment hit, `distance` = world distance from start,
  outward normal
- `sphere`: vertical capsule (`center` -> `center + (0,0,height)`, radius),
  `distance` = penetration depth, `normal` = push-out direction,
  `point` = closest solid surface point

Added for free-roam streaming (additive, existing APIs unchanged):
`collision_world_add_instance`, `collision_world_remove_instance`,
`collision_world_instance_count`, `collision_world_clear_instances`.

`collision.vi` remains pure library code: no `&IO`, no `from_file`, no
kernel/Asset dependency, no threads/globals. It does depend on
`#librw::plugins::geoplg` for COL parsing (and `#librw::plugins::stream` for
byte loads and `#librw::gta::text::ascii_lower`); all experiment/test builds
already link `vine-city/librw`.

## Progress

### 1. CollisionDB — real COL parsing

- Stores `Array[CollisionModel]` where `CollisionModel { name, name_lower,
  model: geoplg::CColModel }`, plus `Map[String, I32]` keyed by ASCII-lower
  model name.
- `collision_db_add_col_file(&db,&buf,len)`:
  1. Fast path: `geoplg::parse_col_file(&buf, 0, len)` (same parser used by
     librw tests; parses model header, spheres, lines, boxes, float vertices,
     triangles, surfaces/pieces).
  2. Tolerant fallback: if `parse_col_file` rejects the whole stream and the
     buffer starts with `'COLL'`, scan entries sequentially with
     `geoplg::parse_col_model`; on a malformed header/entry resync to the next
     `'COLL'` marker instead of aborting the whole file. Returns the number of
     models actually added.
- `collision_db_find` is case-insensitive (`ascii_lower`) and returns `-1`
  when missing; `collision_db_count` returns stored model count.
- Lines are stored when present in the CColModel payload; queries follow reVC
  `ProcessLineOfSight`/`ProcessVerticalLine`, which test spheres, boxes and
  triangles (reVC uses model lines only in dynamic model-vs-model
  `ProcessColModels`).

### What real VC collision data contains

Measured by the test/parser on `vine-city/references/gtavc`:

| File | Entries | Spheres | Boxes | Verts | Tris | Notes |
|---|---:|---:|---:|---:|---:|---|
| `models/coll/generic.col` | 306 | 467 | 265 | 1311 | 1508 | first `bar_gatebar01`, last `veg_palm01`; tested `bar_gatebar01`, `veg_palm01`, absent `lh_buildingg1` |
| `models/coll/vehicles.col` | 110 | 2486 | 0 | 1877 | 1452 | first `admiral` idx 0, `infernus` idx 46, last `zebra` idx 109 |
| `models/coll/weapons.col` | 4 | 4 | 0 | 0 | 0 | `molotov` idx 0, `TearGas`/`teargas` idx 2, `missile` idx 3 |
| `models/coll/peds.col` | 30 COLL headers; 26 salvaged | — | — | — | — | see corruption note below |
| `data/maps/littleha/littleha.col` | 252 | 7 | 95 | 10422 | 13532 | Littleha map/building/road collision |

`peds.col` finding: the file has 30 `COLL` headers physically, but Rockstar's
PC version stamp embeds `"grandtheftauto3Version 1.0"` by reading/writing bytes
at offset 100 with stride 100 (`reVC/src/core/main.cpp:ValidateVersion`),
which corrupts 4 entries (`cop`, `male01`, `fatmale02`, `b_wom1`). `geoplg`'s
all-or-nothing parser rejects the entire file; the tolerant fallback resyncs
and salvages 26 structurally valid entries (`playert` idx 0, `fireman` idx 5,
`male02` idx 6, `busker4` idx 25; corrupted `cop` is skipped). Note
`peds.col` is not listed as a collision `COLFILE` in `gta_vc.dat`/`default.dat`
(it is only opened by `ValidateVersion`), unlike `generic.col` (gta_vc.dat)
and `vehicles.col`/`weapons.col` (default.dat). The task hint said "8?"; the
actual physical/valid counts are 30 headers / 26 salvageable entries.

### 2. CollisionWorld — placements and transforms

- `WorldInstance { id, model: I32, transform: Mat4, inv: Mat4, inv_ok,
  min_scale, aabb_ready, aabb_min, aabb_max }`.
- `Mat4` follows reVC `CMatrix` columns `right/forward/up/pos`; render
  `world::Placement.transform` columns map directly to those columns.
- `mat4_affine_inverse` computes the full affine inverse (works for rotation
  + uniform/non-uniform scale) and `min_scale` (minimum column length).
- World queries transform the query into model space via `inv`, intersect
  model-space primitives, transform hit points back with `transform`, and
  local normals back with `(A^-1)^T` (`local_normal_to_world`) then normalize.
- World-space AABB is the affine hull of the 8 transformed local model
  bounding-box corners, cached lazily on first query (`aabb_ready`), because
  `collision_world_add`/`add_instance` don't take a `&CollisionDB`. Invalid or
  out-of-range model indices are accepted/stored by add and skipped by
  queries (`instance_model_index`).
- Synthetic boxes remain in `boxes: Array[BoxCollider]` exactly as before and
  are queried first; `add_box` still stores min/max/surface.

### 3. Query algorithms

- **ground_z**: copies the synthetic-box top-face rule, then casts a vertical
  segment in world space from `limit_hi = from_z + 0.05` to
  `limit_lo = from_z - max_drop` through every AABB candidate instance
  (transformed into each model's space). Model boxes, spheres and triangles
  are intersected; model boxes whose start is strictly inside are skipped so
  a solid extending above `limit_hi` does not incorrectly ground the query.
  Nearest hit t => highest world z in range.
- **line**: synthetic boxes first, then placed instances in insertion order
  (reVC model primitive order: spheres, boxes, triangles). Slab test for
  boxes with outward entering-face normal; ray/sphere quadratic ignoring
  starts inside spheres (reVC `ProcessLineSphere` behavior); plane + 3D
  barycentric test for triangles with double-sided normal flipped to oppose
  the ray. `distance = t * |end-start|`; `model` is instance model index or
  `-1` for synthetic boxes; `surface` comes from COL piece surface.
- **sphere**: vertical capsule vs synthetic boxes and instance models.
  Radius in model space is `radius / min_scale`; local penetration is scaled
  back by `min_scale`. Exact capsule-vs-sphere; capsule-vs-triangle uses
  segment-triangle intersection plus closest segment/edge/face points;
  capsule-vs-AABB maximizes sphere-box penetration along the segment using 8
  samples + 12 ternary-search refinements, then picks nearest-face push when
  the deepest center is inside. Deepest penetration wins across primitives and
  instances; point = closest collider surface point; normal = push-out.
  Initial V0 stub only tested the segment center against a clamped box; this
  now resolves ground below the capsule bottom and walls beside it.

### 4. Streaming instance API (added follow-up)

`CollisionWorld` now has `instance_slots: Map[I32, N32]` and
`next_instance_id: I32` in addition to `boxes` and `instances`.

- `collision_world_add_instance(&w, model, transform) -> I32`: same validation
  as add (model >= 0, non-singular transform), allocates monotonic stable id,
  stores instance and slot map, returns id (or `-1`).
- `collision_world_add(&w, model, transform) -> Bool`: wraps add_instance and
  returns `id >= 0`; behavior/signature unchanged.
- `collision_world_remove_instance(&w, id) -> Bool`: map lookup `id -> slot`
  (`O(log n)` persistent map), swap-remove last instance into the slot
  (`O(log n)` array at/get/pop_back), update moved instance's slot mapping,
  remove id from map. No full rebuild/compaction per call; boxes untouched;
  removed ids are not reused (until `clear_instances`) so stale handles return
  false. Returns false for negative/unknown id.
- `collision_world_instance_count(&w) -> N32`: live instance count (no
  tombstones; `instances.len()` O(1)).
- `collision_world_clear_instances(&w)`: replaces instance array/map with
  empty and resets `next_instance_id` to 0; synthetic boxes preserved.

Cached per-instance AABB and inverse transform move with the instance during
swap-remove, so query results and broadphase data stay consistent; there is no
spatial index to rebuild. Complexity: add O(log n) map insert + O(log n)
persistent-array push; remove O(log n) map get/remove/insert + O(log n) array
access/pop; count O(1); clear O(1); queries remain O(instances) AABB filter
with cached AABBs.

## Alternatives considered

Status labels: **selected**, **deferred**, **rejected**.

1. **Brute-force linear scan + world AABB filtering (selected) vs spatial
   grid/sector hash (deferred).** Selected: 666 Littleha instances, each query
   checks cached world AABB against point/segment/capsule AABB, then transforms
   only candidates into model space. Simple, deterministic, no grid
   invalidation on streaming add/remove. Deferred: 50 m sector grid or
   uniform grid; benchmark below (~17.5 ms/query in headless Vine interpreter)
   suggests a spatial index may be worthwhile if free-roam calls multiple
   collision queries per frame, but tests and single/few contact queries are
   fine and this pass prioritizes correctness.
2. **Model-space inverse transform (selected) vs transforming all geometry into
   world space per query (rejected).** Selected follows reVC `CCollision`:
   transform query ray/sphere into model space once per candidate, use stored
   inverse for points and inverse-transpose for normals. Rejected transforming
   vertices/boxes/spheres into temporary world arrays: extra allocation/copy
   per query and more work for large Littleha triangle models.
3. **Exact COL primitives (selected) vs box/sphere approximation only
   (rejected) vs brute-force tessellation of triangles for sphere push
   (rejected).** Line/ground use exact plane/barycentric triangle tests and
   analytic sphere tests; capsule push uses exact sphere, closest-point
   segment-triangle, and numerically optimized deepest point on segment for
   boxes. V0 stub's single-point box check was too weak for wheels/body gravity
   and walls; pure box approximations of buildings/terrain would be too coarse.
4. **Store `geoplg::CColModel` directly (selected) vs copy into new local
   structs (rejected).** Avoids duplicating the already-tested parser/types;
   tradeoff is a `revc::collision -> librw::plugins::geoplg` dependency (already
   linked in all slice/tests builds). Writing a second COL parser in revc was
   rejected except for the tiny tolerant header scan needed for `peds.col`.
5. **geoplg fast path + tolerant per-entry resync fallback (selected) vs
   geoplg-only (would return 0 for peds.col) vs silently treating malformed
   files as empty.** Selected keeps strict well-formed behavior via geoplg and
   salvages the real version-stamped peds stream; documented actual count 26
   (not the hinted 8).
6. **ground_z via vertical segment cast (selected) vs explicit top-face
   formulas for each primitive (rejected).** Vertical cast handles rotated /
   non-uniformly scaled boxes, spheres and triangles uniformly; explicit
   world-space top formulas are difficult for oriented boxes and don't match
   reVC vertical-line semantics. Start-inside box skip added to preserve the
   "top <= from_z + 0.05" contract.
7. **Synthetic boxes kept separate alongside instances (selected) vs merging
   into COL geometry (rejected).** Preserves exact stub contract/test fallback,
   `model = -1`, and keeps boxes unaffected by streaming clear; merging would
   complicate transform/instance bookkeeping and surface/model reporting.
8. **Streaming removal: map id->slot + swap-remove (selected) vs linear scan
   tombstone/compact (rejected/deferred) vs rebuild arrays per remove
   (rejected) vs slot id with holes/free list (rejected).** Selected is
   O(log n) with no dead slots and no query skip overhead; monotonic ids avoid
   stale-handle reuse after remove. Slot-reuse/freelist considered but risks
   removing a recycled id; tombstones would require per-query alive checks and
   eventual compaction; rebuild is O(n) per stream event.
9. **Lazy AABB cache on first query (selected) vs recompute 8 corners every
   query (rejected) vs add-with-db overload required (rejected).** Add
   signature has no db, so lazy fill on first query lets streaming and existing
   callers keep signatures while making repeated queries cheap. Experiment
   verified `aabb_ready` flips false->true after first query. Risk noted: if a
   model at an existing index were replaced in db after caching (no replace
   API exists), cached AABB would be stale.
10. **Non-uniform scale handling:** line/ground/normals are exact affine;
    capsule radius uses `min_scale` (conservative over-estimate for non-uniform
    axes). Exact ellipsoid capsule or world-space primitive fallback deferred;
    Littleha has only 13 distinct non-unit scale triples (34 placements), one
    non-uniform triple `(1.12,0.896,1.12)`, so impact is tiny. Alternative
    average/geometric scale rejected as non-conservative.
11. **Capsule-vs-box deepest point numeric search (selected) vs analytic
    segment-AABB shape cases (deferred).** 8 coarse samples + ternary refine
    keeps code compact and deterministic; potential to graze very thin boxes
    between samples, no such case in real map (Littleha boxes are chunky);
    analytic candidate-face solution could be added if needed.
12. **Triangle deep crossing push = radius (selected approximation).** Crossing
    segments use triangle normal and depth = radius rather than measuring exit
    distance through the plane; matches the task's "approximate nearest point"
    allowance for triangles. Exact slab-style signed distance could improve
    extreme wall penetration later.
13. **Sparse line/see-through/shoot-through surface filters (deferred).**
    reVC line-of-sight has `ignoreSeeThrough`/`ignoreShootThrough` surface
    predicates and water/glass flags; not needed for ground/contact/vehicle
    rays yet. Model `.lines` payload is stored but not queried; reVC also
    ignores them in `ProcessLineOfSight`/`ProcessVerticalLine`.
14. **Dynamic entity-vs-entity (vehicle/ped) COL collision (deferred).** This
    module handles static placed world instances + synthetic boxes; dynamic
    entity collision can be layered later via `ProcessColModels`-style sphere/
    line tests if needed.

## Performance / verification evidence

Command:

```sh
./target/release/hivm vine-city/experiments/revc-slice/tests_collision.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
```

Timing on this host (`/usr/bin/time`):

- Normal full suite (COL parse generic/vehicles/weapons/peds/littleha,
  Littleha IDE/IPL load, build 426 generic-only + 666 full instances, all
  synthetic/real/streaming queries, 3x determinism repeat): elapsed `4.86 s`,
  user `4.67 s`, maxrss `682212` (~666 MiB).
- Benchmark variant same suite with determinism loop raised from 3 to 103
  iterations (300 extra ground/line/sphere queries over 666 instances):
  elapsed `10.10 s` (delta `5.24 s` => ~`17.5 ms` per query in headless Vine
  interpreter; AABB cache already filled after first repetition).

Result: `ALL_REVC_COLLISION_TESTS ok=true`.

Key output values:

- Synthetic boxes: ground `Some(0)`/`Some(4)` tolerance/platform behavior,
  line hit distance `5.0` at `(5,5,0)` normal `(0,0,1)` surface1, wall hit
  distance `7.0` at `x=2` normal `(-1,0,0)` surface2, nearest box surface8,
  sphere ground depth `0.099999994` normal `(0,0,1)` point `(0,0,0)`, sphere
  wall depth `0.100000054` normal `(-1,0,0)` point `(2,0,1)`, capsule depth
  `0.200000003`, miss/zero-length/invalid model all false/None.
- COL parsing: generic `306`, vehicles `110`, weapons `4`, peds tolerant `26`
  (all name lookups case-insensitive; `bar_gatebar01` idx0, `veg_palm01`
  idx305; `infernus` idx46; `admiral` idx0; `zebra` idx109; `TearGas` idx2).
- Littleha: 845 IDE models, 666 IPL instances, 666 placements. Generic-only
  world: 426 instances; `ground_z(-1080,-540)` = `None` (road/building
  collision is not in generic.col). Full generic+littleha.col (558 models):
  666 instances; `ground_z(-1080,-540)` = `Some(10.2698441)` — actual road
  surface `miamiland176` model index 317 is ~10.27, not ~11.x; `from_z=30,
  max_drop=30`. `line` down from `(-1080,-540,20)` to z=5: hit, distance
  `9.73015881`, point `(-1080,-540,10.2698412)`, normal `(0,0,1)`, surface5,
  model317. Wall line `(-1085,-550,18)->(-1070,-550,18)` into
  `lh_buildingg1` (model310): hit, distance `7.63726377`, point
  `(-1077.36279,-550,18)`, normal `(-0.986118734,-0.166041613,0)`, surface1
  (tested at `y=-550,z=18` because building geometry at `y=-540` has no wall
  crossing; facade is angled). Sphere ground at `gz+0.2`, r=0.5: depth
  `0.299998283`, normal `+z`, point z `10.2698421`, surface5, model317;
  vertical capsule at `gz+0.25`, r=0.4, height1.6: depth `0.149998099`,
  normal `+z`. Sphere 0.2 outside wall hit point, r=0.5: depth `0.299903095`,
  normal dot wall normal > 0.7, model310. Repeated deterministic queries pass.
- Streaming: ids `(0,1)`, invalid model/singular `-1`, count3 after add/wrap;
  clear keeps synthetic box (surface42); ray hits instance at `(10,10)` with
  distance4 normal `(0,0,1)` model0 surface0; remove id0 => hit_a false, hit_b
  true, count1, second remove false; add again id2, remove swapped id1 still
  finds id2 in slot0 and after removing id2 count0; clear+add again works;
  out-of-range model `+999` stored as id and skipped by ray, removable.

Note: full log also has other agents' warnings when compiling the shared
worktree; `collision.vi`/`tests_collision.vi` themselves compile without
warnings/errors.

## Limitations / open questions

- `generic.col` alone is insufficient for Littleha map ground/walls; the map
  `.col` (`data/maps/littleha/littleha.col`) must also be loaded into the same
  `CollisionDB` (world test does both). `default.dat` only lists
  vehicles/weapons; `gta_vc.dat` lists generic; map `.col` files come from the
  map data (Littleha has its own).
- Actual Littleha road height at `(-1080,-540)` is ~10.27 (not the ~11.x
  guess in the task prompt); `from_z`/`max_drop` tolerance and query are
  correct against the real mesh.
- Ground/line/sphere queries are static world queries only; no entity-vs-entity
  dynamic rigid body resolution, no visual/water/glass surface filtering.
- `peds.col` is a version-stamped/corrupted stream; 26 entries are structurally
  parseable with resync, not 30. It is not loaded by VC collision lists.
- Non-uniform scale capsule collision uses `min_scale` radius approximation;
  line/ground and normals are affine-exact. Deep triangle crossing push uses
  radius as depth approximation. Box capsule deepest point uses finite
  sampling + ternary refinement.
- No spatial grid yet; worst-case query scans all live instances' cached AABBs
  (666 for Littleha). Streaming add/remove is O(log n) and does not rebuild
  spatial data; if per-frame query cost becomes a bottleneck, add a sector grid
  or accelerate candidate lists behind the same API.
- `collision_world_add_instance` accepts any model id >= 0 (validation is lazy
  in query because no db is passed); singular transforms return -1. Instance
  ids are monotonic until `clear_instances`, which resets the counter to 0;
  overflow not handled.
- World AABB cache is populated on first query; there is no API to mutate a
  placed instance's transform in-place (add/remove instead), so cache
  invalidation is not needed for normal streaming.
