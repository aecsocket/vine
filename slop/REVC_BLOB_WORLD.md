# REVC_BLOB_WORLD — flat frozen-Blob collision DB/world prototype

Status: **implemented, parity-verified, benchmarked** on branch
`exp/revc-blob-world` (based on `exp/revc-port` @ `b2bba3fc`).
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-blob-world`.

Cross-links: `slop/REVC_MEMORY_ARCH.md` (integration synthesis and next-lever
list), `slop/REVC_MEM_BULK.md` (linear TXD/IPL decode), `slop/REVC_RENDER_PERF_MEMORY.md`
(per-phase heap/Buffer/RSS baseline and 256/64 MiB budget),
`slop/REVC_FREEROAM_STREAMING.md` (TXD/model eviction), `slop/MEMORY.md`
(Buffer/Blob/`Shared<T>` linear-memory design), `slop/REVC_FREEROAM_COLLISION.md`.

## Goal

Move the persistent city collision database out of interaction-heap
`Array`/`String`/struct trees into immutable flat packed word `Blob` chunks
with offsets/indexes and lock-free generic reads, and integrate the flat
representation into the hot `collision_world_ground_z` / `collision_world_line`
/ `collision_world_sphere` paths used by vehicle physics.

Targets from the memory analysis:

- COL parse/pack startup: **+99.0 MB** heap peak growth (97 MB steady in the
  profile), **13.47 GB** churn / 17.79 s in the full scenario profile.
- Vehicle physics ticks: **~85%** of tick churn (~61.68 GB in the profile).
- Native `.col` payloads are only ~6.6 MB of bytes; the persistent heap blowup
  was per-model `Array`/struct overhead, not irreducible data.

All parsing/query logic remains in Vine. Host changes are limited to two
generic linear-memory primitives (`Buffer`/`Blob` words/handles only); no game
types or collision semantics were added to Rust.

## Implemented representation

`vine-city/revc/collision/collision.vi` now stores each `.col` file as one
frozen `Blob` chunk (per-file chunks avoid copying/re-freezing the whole DB on
every `collision_db_add_col_file`, which is an append-only API used
incrementally by tests and city loading).

`CollisionDB` fields:

```vi
pub struct* CollisionDB(pub {
  chunks: Array[Blob],       // one immutable Blob per non-empty .col file
  chunk_bases: Array[N32],   // global model index base per chunk
  model_count: N32,
  by_name: Map[String, I32], // existing String map compatibility (lowercase)
});
```

`chunks`/`chunk_bases` are only 34 entries for the full VC city; model names
stay in the existing lowercase `by_name` map (tests access `col_db.by_name`).

### Chunk layout (32-bit words, little-endian raw F32 bits preserved)

```
word 0        magic 0x314C4F43 ('COL1' LE)
word 1        model count
word 2        directory word offset
word 3        model record stride = 22
word 4..      interleaved 22-word model records + packed primitive arrays
dir_off..     one N32 per model: absolute record word offset in this chunk
```

Model record (22 words):

```
 0..3   bounding sphere radius,cx,cy,cz (raw F32 bits; preserved for parity)
 4..9   bounding box inf xyz, sup xyz   (raw F32 bits)
10,11   spheres word offset,count       (5 words/sphere: r,cx,cy,cz,surface|piece)
12,13   lines word offset,count         (6 words/line: p0 xyz,p1 xyz)
14,15   boxes word offset,count         (7 words/box: min xyz,max xyz,surface|piece)
16,17   vertices word offset,count      (3 words/vertex: x,y,z)
18,19   triangles word offset,count     (4 words/tri: a,b,c,surface+pad)
20      level (0)
21      reserved
```

Primitive arrays are stored as homogeneous flat sections inside the chunk
(struct-of-arrays at model level): raw VC COL layout is already word-aligned
(5/7/6/3/4 words per sphere/box/line/vertex/triangle), so packing is a **bulk
`Buffer::extend_from_buffer` copy per section** with zero per-element Vine
work. Model record bounds/header words are read once per model and appended as
a 22-word record list. On normal files all source offsets are 4-byte aligned;
only the tolerant `peds.col` resync fallback can hit unaligned entries, and
`append_col_block` falls back to per-word `load_u32_le` only for those.

Parsing matches `geoplg::parse_col_file` / `parse_col_model` semantics
exactly:

- fast path validates every entry/model with the same bounds/signed-count
  checks; any malformed entry frees the tentative `Buffer` and restarts the
  tolerant resync scanner from offset 0 (so partial fast-path writes never
  leak into the DB);
- tolerant fallback only runs when the file starts with `COLL`, rescans to the
  next `COLL` header on damage, and accepts individually valid models
  (`peds.col` still yields the same 26 entries);
- names are lowercased into `by_name` with monotonically appended global
  indices; duplicates overwrite the map key exactly as before while model
  entries are still appended.

### Query integration

`WorldInstance` now caches only the model locator resolved lazily with its
AABB: `(model_chunk, model_rec)`, so per-query instance loops do not rescan
`chunk_bases` after the first AABB initialization. `instance_ensure_aabb`
loads the packed bounding box and computes the world AABB once.

All three query entry points (`ground_z`, `line`, `sphere`) now read boxes,
spheres, vertices, triangles, surfaces and counts directly from the immutable
`Blob` chunk using `Blob::load_u32` / `Blob::load_f32` and preserve the exact
original test order and arithmetic (boxes/spheres/vertices/triangles order as
before; surfaces are low byte of the packed surface word). No model structs or
primitive arrays are materialized on query.

Compatibility kept: existing public types/functions (`CollisionDB`,
`CollisionWorld`, `CollisionModel` type alias, `collision_db_new`,
`collision_db_add_col_file`, `collision_db_find`, `collision_db_count`,
`collision_world_*`) keep their signatures and behavior. Added diagnostics:
`collision_db_blob_bytes`, `collision_db_model_counts`,
`collision_db_model_bbox`; legacy `geoplg` parser/writer is untouched.

### Generic host primitive added

`hivm/src/buffer.rs` / `hivm/hivm/buffer/buffer.vi`:

- `Blob::load_f32(index) -> F32` (`hivm:buffer:blob_load_f32`) — generic typed
  read of one immutable 32-bit word as IEEE-754 f32 (bounds errors return
  `0.0` like `load_u32` returns 0). Avoids a second Vine
  `F32::from_bits` extrinsic for every packed float loaded in collision
  queries. Added Rust unit test `blob_load_f32_preserves_bits`.

This is deliberately generic linear-memory access (same category as
`load_u8/load_u16_le/load_u32_le`), not a collision/game operation.

## Exact benchmark commands

Benchmark harness: `vine-city/experiments/revc-blob-world/bench_collision.vi`.
It loads the real full-city 33 `.col` files from `data/gta_vc.dat` (direct
`Buffer::from_file`, no provider byte-loop), builds the real Littleha 666
placement collision world, runs 8×9 collision queries (ground_z/line/sphere),
and runs 60 deterministic Infernus `vehicle_update_physics_inputs` ticks on
that world. Each phase is bracketed by `hivm:bench:begin_dep`/`end` with
result-hash dependencies (so work is actually forced inside the markers).

```sh
export PATH="$HOME/.cargo/bin:$PATH"
# from worktree root:
cargo build --release --bin hivm
./target/release/hivm vine-city/experiments/revc-blob-world/bench_collision.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi \
  --headless --bench-raw vine-city/experiments/revc-blob-world/results/blob_bench.json
```

Baseline was measured without touching other worktrees by exporting commit
`b2bba3fc` to an isolated `/tmp` snapshot with its own private `target`:

```sh
mkdir -p /tmp/opencode/vine-base
git archive b2bba3fc | tar -x -C /tmp/opencode/vine-base
ln -s /absolute/path/to/vine/vine-city/references /tmp/opencode/vine-base/vine-city/references
mkdir -p /tmp/opencode/vine-base/vine-city/experiments/revc-blob-world
cp vine-city/experiments/revc-blob-world/bench_collision.vi \
  /tmp/opencode/vine-base/vine-city/experiments/revc-blob-world/
(cd /tmp/opencode/vine-base && cargo build --release --bin hivm && \
  ./target/release/hivm vine-city/experiments/revc-blob-world/bench_collision.vi \
    --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
    --lib vine-city/kernel \
    --lib provider=vine-city/experiments/librw-world/asset_source.vi \
    --headless --bench-raw /tmp/opencode/bench_base.json)
```

Committed result files: `results/baseline_bench.json`, `results/blob_bench.json`
(plus baseline/final logs and collision suite logs). Host AMD Ryzen AI Max+ 395,
single IVM worker; interactions/heap/churn numbers are deterministic across
runs; wall times vary ~±10–20% run-to-run, so medians of 3 runs are reported
below (single representative JSON committed).

## Results — baseline `b2bba3fc` -> flat Blob

### Phase table (medians of 3 runs; interaction/churn exact)

| phase | ms baseline → blob | heap alloc churn GB baseline → blob | phase heap live Δ MB baseline → blob | peak after MB baseline → blob | interactions baseline → blob | extrinsic baseline → blob |
|---|---:|---:|---:|---:|---:|---:|
| full-city COL parse/pack (33 files, 4245 models) | 3815.8 → **753.4 (-80.3%)** | 2.423 → **0.543 (-77.6%)** | +38.25 → **+1.64 (-95.7%)** | 47.46 → **3.83** | 121,934,266 → **24,651,860 (-79.8%)** | 35,857,930 → **6,271,464 (-82.5%)** |
| Littleha IDE/IPL/placements + 666 instances (+ littleha.col 252 models) | 2154.4 → 1921.0 (-10.8%) | 1.440 → 1.342 (-6.8%) | +2.57 → +0.72 | 52.59 → 8.72 | 69,796,199 → 64,711,174 (-7.3%) | 16,657,341 → 15,115,863 (-9.3%) |
| query microbench (8 iters; 666-instance full Littleha world) | 1161.1 → **933.0 (-19.6%)** | 0.572 → 0.606 (+5.9%) | +1.36 → +0.20 | 55.34 → 8.72 | 28,140,465 → 29,396,718 (+4.5%) | 6,076,860 → 6,886,637 (+13.3%) |
| vehicle physics 60 ticks (real Littleha collision) | 29292.5 → **24350.7 (-16.9%)** | 14.138 → **13.585 (-3.9%)** | -41.92 → -2.28 | 59.85 → 11.34 | 682,903,171 → **645,097,420 (-5.5%)** | 145,757,212 → **137,228,082 (-5.9%)** |

Whole benchmark process:

| metric | baseline | blob | change |
|---|---:|---:|---:|
| IVM heap peak (`heap_peak_bytes`) | 59.85 MB | **11.34 MB** | **-81.1% (5.3× lower)** |
| whole-run IVM heap alloc churn | 18.573 GB | **16.076 GB** | -13.4% |
| whole-run interactions | 902,832,605 | **763,915,392** | -15.4% |
| whole-run extrinsic interactions | 204,349,343 | **165,502,046** | -19.0% |
| process wall median | 39.36 s | **30.12 s** | -23.5% (host-noisy) |
| frozen Blob memory (full city, 33 COL chunks) | 0 B | **1,707,352 words = 6,829,408 B (6.51 MiB)** | +6.51 MiB linear |
| frozen Blob memory after littleha.col (34 chunks) | 0 B | **1,799,246 words = 7,196,984 B (6.86 MiB)** | +6.86 MiB linear |
| Blob reads/handles | 0 blobs | 34 blobs, peak Buffer 252,458 words (0.96 MiB) | live heap delta ~1.64 MB (names map etc.) |

Collision memory footprint from the committed scenario profile for context:
4,245 models / 3,566 spheres / 5,785 boxes / 184,144 vertices / 249,707
triangles previously cost +99 MB startup peak and +62 MB live heap delta; the
same full-city data now occupies **6.83 MB of immutable Blob words plus a
~1.6 MB heap live delta for the lowercase name map**. Raw COL files total
~6.63 MB, so the packed representation is ~1.03× raw bytes with no
interaction-tree overhead.

### Correctness / parity

- `tests_collision` output lines are byte-identical to baseline
  (`diff` of `COLLISION ...` lines empty); `ALL_REVC_COLLISION_TESTS ok=true`.
  All real Littleha ground/line/sphere numbers and case-insensitive lookups
  match exactly.
- New `vine-city/experiments/revc-slice/tests_collision_blob.vi`
  (`ALL_REVC_COLLISION_BLOB_TESTS ok=true`):
  - per-model parity against legacy `geoplg::parse_col_file` for all 306
    generic.col, 110 vehicles.col, 4 weapons.col models: exact primitive
    counts and bounding-box floats; generic totals spheres=467 boxes=265
    verts=1311 tris=1508, vehicles spheres=2486 tris=1452, weapons spheres=4;
  - peds.col tolerant fallback still 26 models (legacy whole-file parse fails
    as expected; fallback totals spheres=416 verts=328 tris=247);
  - freeing the source Buffer after `collision_db_add_col_file` still leaves
    queries working (Blob owns immutable data);
  - invalid/non-COLL buffers add 0 and do not change DB counts;
  - empty DB blob bytes == 0; generic blob bytes = 84,788 B.
- Benchmark correctness hashes are identical baseline vs blob for all phases:
  parse hash `797822583`, world hash `993320442`, query hash `1652646768`
  (16 hits), physics 60-tick hash `3021197432`
  (`pos=(-1080.15002,-526.410583,10.7416458)`, `heading=-0.0954252034`,
  `speed=-0.0751254857`, 4 contacts).
- Existing suites on the final branch: `tests_core`, `tests_script`,
  `tests_vehicle`, `tests_collision`, `tests_collision_blob`, `tests_weapon`,
  `tests_ped`, `tests_hud`, `tests_camera`, `tests_assets`, `tests_streaming`
  all `ok=true`; `cargo test --release -p hivm --lib` **15/15 passed**
  (including new `blob_load_f32_preserves_bits`).
- Full `freeroam.vi` scenario (full city + 216 ticks + 4 rendered frames):
  `ALL_REVC_FREEROAM ok=true`, state hash **249653925** = expected, all four
  PPM SHA-256 byte-identical to `revc-slice/out/`:
  shoot `727832b1…6094c`, run `9350d586…0ef1c`, drive `eac591c0…353a`,
  exit `a07f5a87…a128f`. See "Full-scenario confirmation" below.

## Full-scenario confirmation

Full `freeroam.vi` with `--bench-raw` (run on the packed Blob branch; the final
revert of the experimental `WorldInstance` metadata cache happens after this
run, and all final benchmark/test hashes above are identical):

| metric | baseline `b2bba3fc` | blob | change |
|---|---:|---:|---:|
| process wall (`freeroam.vi`) | 511.53 s | **321.38 s** | **-37.2%** |
| normalize wall | 507.12 s | **318.64 s** | -37.2% |
| IVM heap peak | 627.53 MB | **583.71 MB** | -7.0% |
| IVM heap alloc churn | 213.07 GB | **175.36 GB** | -17.7% |
| interactions | 10,364,428,277 | **8,519,057,999** | -17.8% |
| frozen Blob words | 1,098,608 (4.39 MB) | **2,805,960 (11.22 MB)** | +6.83 MB city COL blobs |

Streaming/collision counters, gameplay timeline/state hash and all 4 rendered
frames match baseline exactly (`baseline_freeroam.log` / `blob_freeroam.log`,
`baseline_freeroam_bench.json` / `blob_freeroam_bench.json` committed). The
remaining 583.7 MB scenario heap peak is still dominated by the
`world_opaque` renderer transient (+271.9 MB in the profile), not city/collision
data; collision startup peak is now 3.83 MB + 6.83 MB blobs instead of ~99 MB.

## Why tick churn only fell ~4–5% (important finding)

The storage change removes **all** persistent collision heap objects and
startup COL churn (and cut physics interactions 5.5%, churn 3.9%, wall ~17%
because queries no longer walk interaction-heap trees/struct copies), but
remaining tick churn is dominated by **F32 arithmetic/comparison extrinsic
interactions**, not data storage:

- Every `F32` add/sub/mul/div/lt/le/eq and `F32::from_bits` in Vine is a host
  extrinsic (`util/src/arithmetic.rs` registers `vi:f32:*`); each primitive
  geometry test (`local_line_triangle`, `closest_segment_triangle`,
  `resolve_triangle_local`, etc.) emits tens of F32 ext interactions and an
  evolving interaction graph. `CollisionDB` storage is now ~6.8 MB immutable
  memory with lock-free reads; tests on the full 666-placement Littleha world
  are dominated by huge land/road models with thousands of triangle tests
  (total 14,693 triangles over placements), so F32 math still accounts for
  ~95% of tick interactions/churn.
- Blob reads themselves still cost one host `ExtFn` per word/f32 on the CPU/IVM
  path (`Blob::load_u32` / `load_f32`); adding `load_f32` removed the extra
  `from_bits` ext call, but cannot remove arithmetic ext calls.
- Query phase interaction count is slightly higher (+4.5%) than the legacy
  heap representation because legacy field reads are interaction-net tree
  traversals while packed reads are host ext calls; wall time is still lower
  (~933 ms vs ~1161 ms median) because host Blob reads are flat O(1) and no
  arrays/structs are forked.
- A test caching model record metadata (offsets/counts/bbox) in
  `WorldInstance` was **reverted**: flexible `struct*` field reads in hot loops
  added ~10M physics interactions vs loading the record once per passing
  instance from the Blob. Only the immutable locator `(model_chunk, model_rec)`
  is cached.

To cut the remaining tick churn, the next lever is **not data layout** but:
(a) spatial/model broadphase or per-model triangle AABB/BVH culling to test
fewer primitives, or (b) moving `F32` arithmetic/query kernels or intrinsic
Blob loads into HIVM hardware/native ops (keeping host generic), or
(c) packed query data with bulk SIMD loads on hardware. Pure storage migration
is essentially complete for collision.

## Alternatives considered / rejected / deferred

1. **One global append-only Blob for the whole city rebuilt per file** —
   rejected for the incremental `collision_db_add_col_file` API: rebuild+freeze
   each file copies all accumulated data and pins old Blob versions (no Blob
   free); would add ~100 MB of leaked intermediate blobs for 34 adds.
   Per-file Blob chunks avoid copies/leaks; only 34 chunk handles.
2. **Growable mutable `Buffer` DB with at most one freeze** — considered
   (would give one contiguous region, no chunk lookup); rejected because the
   DB must remain queryable between incremental file loads and immutable
   locked-free `Blob` reads are the target hardware model. A parallel
   `Buffer`+freeze-on-query variant would copy once at freeze.
3. **2-word packed triangles (a|b<<16, c|surface<<16)** — deferred: would cut
   triangle words from 4 to 2 (~1 MB saved out of 6.8 MB) but requires
   per-triangle Vine packing (List push or store loops) adding parse
   interactions/churn; raw 4-word COL blocks are bulk-copied with one
   `extend_from_buffer` per model section and preserve exact bits. If memory
   is later tight, a generic packed-word view/transform primitive on
   `Buffer` would be needed; not game logic in host.
4. **Global SoA arrays across all models** (all boxes in one array, all
   vertices in one array, per-model offsets only) vs per-model sections in a
   chunk — considered; per-model sections keep `extend_from_buffer` bulk
   copies contiguous and avoid per-primitive scatter during packing; root
   directory is still flat and SoA across model metadata/primitive sections.
5. **Host-side COL parser/packer or collision query kernel** — rejected by
   architecture constraint (no game/collision types in host memory; only
   generic linear Buffer/Blob operations). All parsing and query math stays
   in Vine; host got only generic `Blob::load_f32`.
6. **Cache model metadata in `WorldInstance`** — tested/reverted (see above;
   flexible struct field access cost more interactions than Blob loads).
7. **Streaming/lazy COL model loading or eviction** — deferred. The packed DB
   is now only 6.8 MB for the whole city (fits the 64 MiB stretch goal
   comfortably vs 97 MB heap), so per-model eviction is no longer a memory
   priority; `Shared<Blob>` lifetime/eviction remains needed for TXDs/geometry
   streaming (below).
8. **Flat placement/IDE/IPL data** — deferred (design below); collision was
   the largest single persistent heap/churn target and validates the
   chunk-Blob packing pattern.

## Deferred designs (concrete)

### Flat placement/IDE/index data

Apply the same per-file chunk-Blob pattern to streaming/placements:

- `IdeDB`/`IplDB` chunk blob: fixed-stride model records (id/kind/flags/
  dists/string byte offsets) + interned string byte blob (lowercase names/
  txd keys), maps replaced by sorted flat index arrays in a Blob (binary search
  in Vine or open-addressing hash index packed as u32 words). Current IDE/IPL
  heap was +59 MB/+521 MB peak before BULK streaming; after BULK streaming IPL
  adds ~0, IDE adds +59 MB and placement DB +26.6 MB live/20.3 GB churn.
- `PlacementDB`: flat SoA immutable Blob/`Shared<Blob>` per sector or global
  packed records `{model_index u32, sector_id i32, x/y/z f32, ... transform
  12 f32, model_name_hash}`; sector buckets as offset/count arrays in a Blob;
  direct sector lookup by focus grid cell without `Array[Placement]` copies.
  Streaming active placements can then be a small temporary set referencing
  immutable packed records; collision instance locator can store packed record
  index directly.
- Expected win: remove `placement_db_build` ~29 s / 20.3 GB churn and IDE
  59 MB peak; chunk-per-file + bulk copy keeps parse mostly host memcpy like
  COL. Risk: string fields (names/txd/handling) need interned bytes + lookup
  helper; existing public `IdeDB.models`/`IplDB.instances` field APIs are used
  by tests and world/streaming code (unlike COL, many direct accesses), so
  compatibility wrappers/iterators would be needed or a parallel flat path.

### `Shared<Blob>` / Blob eviction for streaming TXDs

Current `Blob`s are pinned for runtime lifetime (`OnceLock` + monotonic slot,
`MAX_BLOBS=4096`); evicted TXD Blobs stay resident forever (4.76 MB for the
short scenario, unbounded over full-city roaming). Options:

1. **Linear `Shared<Blob>` wrapper with explicit retain/release ExtFns**
   (`Fork[Shared[Blob]]` calls `shared:retain`, `Drop` calls `shared:release`;
   host table per Blob slot stores `refcount: AtomicU32` + immutable
   `Box<[u32]>`; last release clears slot and frees backing, bumping
   generation). Fits current IVM linear/copyable model without VM refcount
   hooks; `Blob` remains the read-only payload capability, `Shared` owns
   lifetime. Needs Vine wrapper ownership discipline and linear ExtTy
   (`COPY=false`) for `Shared` so accidental raw dup/erase faults; explicit
   Fork/Drop implementations handle counts deterministically. For hardware,
   refcount atomics can become table/hardware counters. Streaming `TxCacheEntry`
   would hold `Shared[Blob]` per decoded texture; on eviction dropping it
   releases the last ref after any cached model/geometry no longer references
   it. Caveat: surfaces/textures in `render::Texture` currently embed `Blob`
   copies; migration requires changing renderer texture handles to
   `Shared[Blob]` (or keeping geometry-owned refs) consistently.
2. **Arena/epoch-based reclamation**: streaming retains a per-epoch Blob arena;
   unload epoch and reset arena when all active render/geometry references are
   gone (no per-Blob refcount/atomic, bulk free; simpler HIVM), but can hold
   dead data until epoch boundary and needs double-buffer/epoch discipline for
   concurrent render workers.
3. **Hardware/VM refcount copy/erase hooks on copyable Blob** (best ergonomics:
   `Blob` itself refcounted with dup/erase hooks); requires IVM/HIVM runtime
   changes and atomic inc/dec on every dup/erase including fan-out, not
   available today. Deferred to HIVM capability/lifetime work.
4. **Explicit manual `blob_free` only** — rejected for general sharing: raw
   copyable Blob aliases make premature free unsafe; only valid for unique
   builder-owned staging blobs.

## Verification / limits / open questions

- Full-scenario `freeroam.vi` parity run on this branch: state hash
  **249653925** and 4/4 PPM SHA-256 byte-identical; unit/streaming/asset
  suites and exact benchmark hashes pass; collision query arithmetic is
  bit-exact because every F32 raw bit is preserved and the same `F32`
  operations are executed in the same order.
- Host wall timings vary; interaction/heap/churn numbers are exact deterministic
  measurements. Baseline snapshot was built from `git archive b2bba3fc` in
  `/tmp` with private target; references read-only symlink; no other worktree
  touched.
- `placement_db_build`/sector grid and IDE 59 MB remain the largest startup
  heap targets after COL; full-city scenario `world_opaque` +271.9 MB remains
  the global peak driver (renderer-side lever).
- `Blob::load_f32` and `Blob::load_u32` are still host ExtFns in IVM; HIVM
  should provide them as generic intrinsic linear reads for the hot collision
  path. `Blob` slots are still runtime-lifetime; `Shared<Blob>` design above
  is required for bounded TXD streaming memory.

## Files changed

- `vine-city/revc/collision/collision.vi` — flat packed Blob `CollisionDB`
  parser/paker (fast + tolerant fallback), directory/chunk layout, dense query
  reads in `ground_z`/`line`/`sphere`, lazy `WorldInstance` locator cache,
  diagnostic accessors; compatibility APIs preserved.
- `hivm/src/buffer.rs` — generic `blob_load_f32` ExtFn + `blob_load_f32_preserves_bits` test.
- `hivm/hivm/buffer/buffer.vi` — `Blob::load_f32` binding.
- `vine-city/experiments/revc-slice/tests_collision_blob.vi` — new parity/lifetime/error tests.
- `vine-city/experiments/revc-slice/run_freeroam.py` — include new test suite.
- `vine-city/experiments/revc-blob-world/bench_collision.vi` — reproducible phase benchmark.
- `vine-city/experiments/revc-blob-world/results/` — baseline/blob bench JSON/logs, baseline/final collision logs, baseline full-scenario log/bench.
- `slop/REVC_BLOB_WORLD.md` — this note (copied to main workspace `slop/`).
