# REVC_DATA_DMA — direct Asset -> Buffer DMA and packed sequential BufferCursor

Status: **prototype implemented, tested, benchmarked** on branch
`exp/revc-data-dma` (base `exp/revc-port` @ `b2bba3fc`, which includes the flat
growable `Buffer`/`Blob` API and BULK decode).
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-data-dma`.
Experiment harness: `vine-city/experiments/revc-data-dma/`.

Cross-links: `slop/REVC_MEM_BULK.md` (bulk linear decode and Buffer primitives),
`slop/REVC_MEMORY_ARCH.md` (256 MiB/64 MiB FPGA memory synthesis),
`slop/REVC_RENDER_PERF_MEMORY.md` (baseline heap/RSS/profile),
`slop/MEMORY.md` (generic linear Buffer/Blob design), `slop/HANDOFF.md`
(linear ownership, no shared mutable aliasing, no GPU semantics).

## Goal

Prototype two generic data-movement levers identified for bulk asset and
raster/stream workloads, keeping all semantics in generic linear memory (no
game/render semantics in `hivm`):

1. **Direct Asset -> Buffer packed read/DMA**: a capability op that reads
   host asset bytes directly into an existing linear `Buffer`'s backing words
   without materializing/repacking `List[N32]` (or temporary chunk Buffers),
   wired into real asset loaders.
2. **Packed sequential `BufferCursor`**: one linear 45-bit ExtVal handle that
   packs cursor state + word offset so `seek/read_next/write_next` take 1-2
   inputs and avoid `Pair` allocations/interactions, while preserving linear
   ownership/ordering, bounds and stale-generation safety.

## APIs and semantics

### 1. Asset -> Buffer direct packed read

Rust capability surface (`hivm/src/caps.rs`, `hivm/hivm/caps/caps.vi`):

```vine
Asset::read_into_buffer(&self: &Asset,
                        byte_off: N32, len: N32,
                        &buf: &Buffer, word_off: N32) -> Result[(), N32]
```

Host wiring: `caps::extrinsics_with_buffers(&BufferRuntime)` (existing
`caps::extrinsics()` is preserved and simply attaches no Buffer runtime; the
new op returns `err_bad_params` there). `hivm/src/main.rs` uses
`caps::extrinsics_with_buffers(&buffers)`.

Generic host Buffer API (`hivm/src/buffer.rs`):

```rust
BufferRuntime::write_bytes_with<F: FnOnce(&mut [u8]) -> Result<(), u32>>(
  &self, handle: BufferHandle, byte_off: u32, len: u32, fill: F) -> Result<(), u32>
```

No asset/game/render semantics live in BufferRuntime: it validates the linear
Buffer handle and logical byte range, then hands a scoped mutable byte slice
over the owned `Vec<u32>` backing to a caller closure. On little-endian hosts
this is a direct read into buffer words (`File::seek` + `read_exact` directly
into the backing allocation, no temporary `Vec`/List/repack); big-endian builds
fall back to a temp buffer and pack little-endian. Counters added to
`BufferStats` (and `--bench-raw` `buffer_stats`): `read_into_calls`,
`read_into_bytes`.

**Byte/word layout (precise):** bytes are packed little-endian into u32 words;
byte `p` of the buffer occupies bits `(p % 4) * 8 .. +8` of word `p / 4`.
`word_off` names the destination word; destination byte offset is
`word_off * 4`, and `len` bytes are written starting there. The destination
range `[word_off*4, word_off*4 + len)` must be within the Buffer's current
logical `byte_len()` (`Buffer::alloc(n)` sets `byte_len == n*4`); bytes
outside that range are preserved and `byte_len()` is unchanged (caller
pre-sizes with `alloc`/`resize`/`append_bytes`). Asset source range
`[byte_off, byte_off + len)` must be within the asset; overflow is rejected.

**Errors:**
- `err_bad_params` (3): asset range out of bounds/overflow, or BufferRuntime
  not attached.
- `err_bounds` (9, new caps error constant) and matching Vine
  `Asset::err_bounds`: destination byte range out of bounds or `word_off*4`
  overflow / buffer too small.
- `err_bad_handle` (1): malformed Buffer handle (asset handle errors keep
  existing codes).
- `err_stale` (2): stale/released Asset or stale Buffer handle (also a Buffer
  currently owned by a Cursor). BufferRuntime's stale/invalid codes are mapped
  explicitly so buffer `ERR_IO(4)`/`ERR_STALE(5)` do not collide with caps
  codes.
- `err_io` (5): host seek/read failure.

Real hot paths wired:
- `vine-city/librw/caps/asset.vi::read_into` now calls
  `asset.read_into_buffer(0, total_len, &buf, 0)` directly (keeps
  `words_for_bytes`/`chunks_for_bytes`/`read_span` APIs and existing error
  prechecks; `read_all`/`read_all_and_release` use it).
- `vine-city/librw/gta/img.vi::ByteSource` gained `read_into(&S, offset, len,
  &dst, dst_word)`; `source_read_all` loops bounded 64 KiB windows directly
  into the destination Buffer (no temporary chunk Buffer, no
  `read_u32s`/`write_u32s` List conversion). `buffer_source::read_into` keeps a
  simple List-based fallback for in-memory test buffers.
- `vine-city/experiments/librw-world/asset_source.vi` implements
  `ByteSource[Asset]::read_into` via `Asset::read_into_buffer` and
  `read_chunk` via `read_into_buffer` into a fresh Buffer.

### 2. Packed linear `BufferCursor`

Rust host (`hivm/src/buffer.rs`) + Vine (`hivm/hivm/buffer/buffer.vi`):

- `Cursor::from_buffer(buffer: Buffer, word_off: N32) -> Result[Cursor, N32]`
  **consumes** the linear Buffer handle, transfers exclusive ownership to a
  cursor slot and returns a linear `Cursor` at `word_off` (`0..=len`; end
  position allowed, reads/writes there report bounds).
- `.position(&self) -> N32`, `.len(&self) -> N32`, `.status(&self) -> N32`
  (0 = ok, else sticky error code).
- `.read_next(&self) -> N32` reads word at offset and advances by 1; returns 0
  and leaves offset unchanged + sets sticky error on failure (check
  `status()`; the arithmetic loop remains lazy/ordered through the threaded
  cursor handle).
- `.write_next(&self, value: N32)` writes at offset and advances by 1; leaves
  offset unchanged + sticky error on failure.
- `.seek(&self, word_off: N32)` sets offset to `0..=len`; leaves offset
  unchanged + sticky error on failure.
- `.into_buffer(self: Cursor) -> Result[Buffer, N32]` releases cursor state and
  returns the owned Buffer; `.free(self: Cursor) -> Result[(), N32]` releases
  both cursor slot and Buffer.

**45-bit ExtVal payload layout** (`CursorHandle`, `COPY = false` linear):

| bits | field | width | notes |
|---:|---|---:|---|
| 0..28 | word offset | 28 | max `2^28-1` words (same as `MAX_WORDS-1`) |
| 28..37 | cursor slot generation | 9 | `1..=511`, wraps at 511; 0 invalid |
| 37..45 | cursor slot index | 8 | `1..=255` (slot 0 reserved/invalid; 255 cursors) |

`CursorState` per slot lives in `BufferRuntime` (`CursorSlot`:
`active, generation, buffer: BufferHandle, error: u32`). The cursor slot holds
ownership of the BufferHandle and the sticky error; the hot offset is in the
ExtVal itself, so `read_next/write_next/seek` do not mutate cursor metadata for
positioning. Cursor creation returns `ERR_LEN` if `buffer.len() > 2^28-1`
words (only the absolute max-size `MAX_WORDS == 2^28` case), `ERR_BOUNDS` for
`word_off > len`, `ERR_STALE` if the buffer is already cursor-owned.

**Linear ownership/safety:** `Cursor` has no `Fork`/`Drop` impl and
`CursorHandle::COPY = false` (IVM flags duplication/erasure). Consuming the
`Buffer` at `from_buffer` means a live cursor is the unique owner of its
buffer slot; `SlotData.cursor_owned` additionally rejects ordinary Buffer API
calls on that slot with `ERR_STALE`, and a second cursor creation on the same
buffer fails. `into_buffer` clears ownership; `free` frees the Buffer and
releases the cursor slot. Buffer free/stale generation bump and cursor
slot-generation bump make forged/stale handles fail; cursor slot reuse bumps
generation (Rust tests cover stale after `into_buffer`, after `free`, and after
slot reuse). Cursor slot reuse generation is 9 bits (defense-in-depth; linear
ownership is the primary safety guarantee); BufferHandle generation remains
full 16 bits.

**Zero-Pair hot ops:** `read_next` is I=1/O=2 (`(u32, CursorHandle)`),
`write_next`/`seek` are I=2/O=1 (`CursorHandle`), and `status`/`position`/
`len` are I=1/O=2 (`(u32, CursorHandle)`). These shapes hit the direct
IVM `ext_split`/`ext_merge` arms with no variadic `Pair`/`Ref` wrappers and
no `Result` output (`Result` in Host `ExtOutput` allocates a 2-word pair).
Lifecycle/creation calls (`from_buffer`/`into_buffer`/`free`) still return
`Result` once per lifecycle, not per word. Errors in hot ops are sticky in the
cursor slot inspected with `status()` rather than a per-word `Result`; this is
the deliberate tradeoff that delivers the 1/2-input, 0-Pair hot API.

## Options considered / rejected / deferred

### Direct Asset -> Buffer

1. **Existing `Asset::read` -> `List[N32]` -> Vine byte pack -> `write_u32s`**
   (baseline) — rejected for bulk loads: byte-by-byte Vine pack generates
   millions of interactions and heap churn (e.g. `anim/ped.ifp` 2.2 MB legacy
   loop 148.6M interactions/5.08 s vs direct 83 interactions/2.0 ms including
   harness hash/loop). Kept as benchmark baseline and `read_span` generic API.
2. **Read into temporary `Vec<u8>`/Buffer chunk then `write_u32s`** — rejected:
   still allocates temp storage + List serialization; direct capability writes
   into owned packing words.
3. **Put an `Asset` handle in `BufferRuntime` and expose a Buffer ext op** —
   rejected: mixes capability authority into generic memory; instead
   `caps` owns the Asset file/table and calls the generic
   `BufferRuntime::write_bytes_with` scoped closure.
4. **`mmap`/zero-copy asset-to-Buffer view** — deferred: host `mmap` lifetime
   with linear Buffer/Blob ownership and eviction would need mapping objects/
   refcounts; current direct `read_exact` into buffer words is simple and
   portable to HIVM DMA engines later. Future hardware can replace the host
   seek/read with DMA into the same buffer word range.
5. **`Asset::read_into_buffer` returning count/status or writing at byte
   offset instead of word offset** — deferred: word_off matches Buffer word
   addressing and keeps destination bounds/overflow simple; byte-level
   offset inside a word could be added later if needed (currently word-aligned
   destination only).
6. **Chunk the direct read inside `librw::caps::asset::read_into`** — tried
   internally in design discussion; selected single capability call per
   read_into for minimal interactions. `img::source_read_all` still has its
   64 KiB streaming chunk bounds for generic ByteSource streaming.

### Packed BufferCursor

1. **Direct packing `buffer_slot(12) + gen(16) + offset(17)` into 45 bits** —
   rejected: 17-bit offset only 131,071 words (512 KiB) and/or generation
   wrap; too small for many buffers/framebuffers.
2. **`buffer_slot(12)+gen(9..12)+offset(21..23)` direct packing** — rejected:
   still caps cursor offsets to 8–32 MiB words and loses full buffer
   generation; cursor table + packed offset gives full 28-bit range and
   unchanged 16-bit BufferHandle generation.
3. **Cursor table storing offset, ExtVal only stores slot+gen** — rejected for
   hot ops: every `read_next`/`seek` would mutate table state and require
   locking/aliasing discipline; packing the offset in the ExtVal makes seek a
   pure handle rewrite and keeps offset immutable table-side. Could be
   revisited if offsets > 2^28-1 words were ever needed (worlds are not).
4. **Cursor as a Pair ExtVal or `N64`/two-word handle** — rejected: defeats
   the goal (Pair allocation + extra pair interactions, still linear).
5. **Borrowed cursor (`&Buffer` remains usable while cursor exists)** —
   rejected: creates aliasing/free-while-cursor risk; owned cursor consuming
   the Buffer handle + `cursor_owned` flag is safe under linearity and
   testable even from Rust copies. Users can `into_buffer` to end ownership.
6. **`Result<u32,u32>` per `read_next`/`write_next` returning cursor** —
   rejected for hot path: each `Result` output allocates a host Pair and
   entering/exiting `vi:ext` with >1 input/2 outputs adds wrapper Pairs;
   changed to raw 1/2-input ops + sticky cursor error (`status()`), matching
   the "0 Pair alloc/interaction" requirement. Convenience `Result`-returning
   wrappers can be layered on top if desired.
7. **ASCII/used 45-bit field for error status in handle** — rejected because
   all 45 bits were needed for slot/gen/28-bit offset; sticky state in the
   owning cursor slot costs no handle bits and keeps hot value output full
   32-bit. Documented limitation: `read_next` returns 0 on error, so callers
   must use `status()` to distinguish a real 0 if an error is possible.
8. **Integration into game/raster span loops** — deferred: cursor microbench
   shows write/read wins vs existing APIs; rewriting renderer span loops was
   out of scope for this experiment (microbench only, honestly reported). The
   cursor write/read pattern matches sequential span/row writes.

## Benchmark results

Exact command (worktree root, private `target`; no shared symlink):

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release --bin hivm
python3 vine-city/experiments/revc-data-dma/run_bench.py --runs 3
```

Runner invocation (per run):

```sh
./target/release/hivm vine-city/experiments/revc-data-dma/bench_data_dma.vi \
  --lib hivm/hivm --lib vine-city/librw --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi \
  --headless --bench-raw vine-city/experiments/revc-data-dma/results/bench_raw.json
```

Host: AMD Ryzen AI Max+ 395, 62 GiB, Linux, single IVM worker; 3 runs,
medians for wall ms; interaction/heap counters deterministic across runs.
All phases are bracketed by `hivm:bench:begin_dep`/`end` markers; phase work
depends on the begin marker output via a runtime-zero gate
(`gate_zero(gate)`) so lazy IVM evaluation cannot move work out of markers.
Absolute counts include the shared Vine loop/accumulator harness (and its
own Pair/loop overhead); compare paired rows / arithmetic control.

### 1. Asset -> Buffer direct vs legacy List path

Assets: small files repeated 4×, >400 KB files 1×; direct phase includes
harness loop and FNV-1a hash; legacy includes byte-pack loop and hash.
Payload hashes are identical in every row (`asset_direct_matches_* ok=true`).
`heap_alloc_w` is IVM heap words allocated inside the marker.

| asset (bytes) | legacy wall ms | direct wall ms | legacy interactions | direct interactions | legacy heap_alloc_w | direct heap_alloc_w |
|---|---:|---:|---:|---:|---:|---:|
| data/handling.cfg (26082×4) | 218.754 | 0.062 | 7,042,934 | 197 | 20,189,432 | 440 |
| data/weapon.dat (6908×4) | 57.253 | 0.041 | 1,865,918 | 197 | 5,348,632 | 440 |
| models/hud.txd (107176×4) | 950.253 | 0.145 | 28,938,854 | 197 | 82,957,496 | 440 |
| models/fonts.txd (524584×1) | 1216.764 | 0.511 | 35,410,796 | 83 | 101,510,352 | 134 |
| anim/ped.ifp (2201152×1) | 5082.969 | 2.011 | 148,582,736 | 83 | 425,935,210 | 134 |
| models/generic.txd (262568×4) | 2374.895 | 0.298 | 70,896,422 | 197 | 203,235,200 | 440 |
| models/generic/wheels.DFF (96067×4) | 849.240 | 0.139 | 25,939,438 | 197 | 74,359,192 | 440 |
| models/generic/wheels.TXD (23976×4) | 210.151 | 0.069 | 6,474,278 | 197 | 18,559,264 | 440 |
| img:Infernus.DFF (122880×1, via `img::source_read_all`) | 601.265 | 0.191 | 17,312,385 | 376 | 46,740,166 | 880 |

Direct pack phase interactions are the harness loop/control + 1 capability
interaction per `read_into_buffer` call (4 calls for reps=4 → 197; 1 call for
reps=1 → 83; IMG entry has 2 bounded 64 KiB windows + source/trait overhead →
376), versus millions for per-byte List packing. Whole-benchmark process
totals (median of 3): normalize wall ~12.2 s dominated by the intentionally
included legacy List baseline; peak IVM heap 37.8 MB, RSS peak ~605 MB.

### 2. Packed `BufferCursor` vs existing Buffer APIs (N=65,536 words, 3-run medians)

`arithmetic_control` runs the same `value_at`/`mix` accumulation loop with no
Buffer access (35 ms, 1.18M interactions, 3.01M heap words), showing the
shared loop overhead; cursor read is ~4% above that control while `load_u32`
is ~62% above it. 64 chunks × 1024 words for bulk List APIs.

| phase | wall ms | interactions | extrinsic | heap_alloc_w |
|---|---:|---:|---:|---:|
| arithmetic_control | 34.357 | 1,179,664 | 655,366 | 3,014,662 |
| store_u32 | 49.885 | 1,968,698 | 787,189 | 4,594,652 |
| **cursor_write_next** | **27.514** | **983,197** | **458,823** | **2,490,706** |
| load_u32 | 55.800 | 1,900,562 | 786,438 | 5,111,818 |
| **cursor_read_next** | **35.061** | **1,114,303** | **524,373** | **3,146,112** |
| bulk_write_u32s | 74.646 | 2,494,246 | 853,008 | 6,956,188 |
| bulk_read_u32s | 86.966 | 2,954,092 | 918,891 | 8,139,176 |
| cursor_seek_read (seek+read per word) | 42.930 | 1,442,700 | 786,683 | 3,803,602 |

Deltas (ratios = baseline/new):

| comparison | wall | interactions | extrinsic | heap_alloc_words |
|---|---:|---:|---:|---:|
| cursor_write_next vs store_u32 | 49.885→27.514 ms (1.81×) | 1,968,698→983,197 (2.00× fewer) | 787,189→458,823 (1.72× fewer) | 4,594,652→2,490,706 (1.84× fewer) |
| cursor_read_next vs load_u32 | 55.800→35.061 ms (1.59×) | 1,900,562→1,114,303 (1.71× fewer) | 786,438→524,373 (1.50× fewer) | 5,111,818→3,146,112 (1.62× fewer) |
| cursor_write_next vs bulk_write_u32s | 74.646→27.514 ms (2.71×) | 2,494,246→983,197 (2.54× fewer) | 853,008→458,823 (1.86× fewer) | 6,956,188→2,490,706 (2.79× fewer) |
| cursor_read_next vs bulk_read_u32s | 86.966→35.061 ms (2.48×) | 2,954,092→1,114,303 (2.65× fewer) | 918,891→524,373 (1.75× fewer) | 8,139,176→3,146,112 (2.59× fewer) |
| cursor_seek_read vs load_u32 | 55.800→42.930 ms (1.30×) | 1,900,562→1,442,700 (1.32× fewer) | 786,438→786,683 (~equal) | 5,111,818→3,803,602 (1.34× fewer) |

Pair/overhead interpretation: `store_u32`/`load_u32`/`bulk_*` return `Result`
and/or take multiple handles/scalars whose `vi:ext` lowering creates wrapper
Pair/Ref ExtVals; cursor hot ops have no wrapper Pair and no per-call Result
Pair. The `extrinsic` delta for read (786,438−524,373 = 262,065 ≈ 4×65,536)
and for write (787,189−458,823 = 328,366 ≈ 5×65,536) is the measured Pair/
wrapper-interaction savings; `heap_alloc_words` reductions (−38% read, −46%
write) track the corresponding pair-node allocations. `cursor_seek_read` adds
one 2-in/1-out direct merge per word (~5 interactions/word over cursor read).

## Verification / tests

Exact tests run on the final tree:

- `cargo test --release -p hivm --lib`: **19 passed, 0 failed** (new tests:
  `buffer::tests::cursor_stream_roundtrip_bounds_and_ownership`,
  `cursor_stale_generation_and_slot_reuse`, `cursor_handle_is_linear_in_ivm`,
  `write_bytes_with_little_endian_packing_and_bounds`,
  `caps::tests::asset_read_into_buffer_is_direct_packed_and_bounded`; existing
  tests preserved).
- `cargo build --release --bin hivm` succeeded in private `target`.
- Vine buffer tests:
  `./target/release/hivm vine-city/experiments/revc-slice/tests_buffer.vi
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless`
  => all new `cursor_*` checks ok; `ALL_REVC_BUFFER_TESTS ok=true`.
- Asset/image integration:
  `./target/release/hivm vine-city/experiments/revc-slice/tests_assets.vi
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm
  --lib vine-city/kernel --lib provider=.../asset_source.vi --headless`
  => `ALL_REVC_ASSET_TESTS ok=true` (IFP/player pose/generic TXD parity).
- `python3 vine-city/experiments/librw-caps-scene/run_tests.py --skip-build`
  => `VERIFICATION: OK (25/25 checks)`; exact scene render reference match
  (`checksum=128357165`, `exact=True`), negative linear/stale capability tests,
  host `cargo test -p hivm -p ivm` passed. This exercises
  `librw::caps::asset::read_all` through the new direct `read_into_buffer`
  path.
- `./target/release/hivm vine-city/experiments/librw-world/tests.vi
  --lib vine-city/librw --lib hivm/hivm --headless`
  => `ALL_GTA_WORLD_TESTS ok=true`.
- `python3 vine-city/experiments/revc-data-dma/run_bench.py --runs 3`
  => all `DATA_DMA ... ok=true` checks, equal hashes across legacy/direct and
  cursor/store/load/bulk paths, `ALL_DATA_DMA_BENCH ok=true`.

References under `vine-city/references/*` were read-only; no other worktrees or
main git state were modified except copying this note to the main slop dir.

## Limits / open questions

- No full freeroam 353 s profile rerun was done for wall-time delta; asset
  read microbench + exact parity of `librw-caps-scene` and `tests_assets` are
  the evidence. Startup/load path is wired (all loose assets via
  `asset_source`/`img::source_read_all` and librw caps asset reads), so the
  expected game win is from removing per-byte List packing; full-scenario
  interaction/time win is estimated only.
- `BufferRuntime::stats()` keeps existing per-slot diagnostic counter behavior
  (counters reset when a slot is reallocated); global `read_into_*`/`cursor_*`
  counters in `--bench-raw` are therefore lower bounds after frees unless
  summed differently. `load_u32`/`read_u32s` shared reads remain untracked as
  before; new cursor stats (`cursor_reads/writes/seeks`) count on the owning
  buffer slot while active.
- Direct read is a host `File::read_exact` into buffer words, not hardware DMA;
  it establishes the generic capability shape and LE packed layout for HIVM
  to map to a DMA engine later. Big-endian hosts use a slow fallback temp.
- `read_into_buffer` requires destination range within current `byte_len`;
  it does not append/resize. Callers pre-size with `Buffer::alloc`/`resize`
  (matches existing loaders). `source_read_all` still chunks at 64 KiB for
  generic streaming `ByteSource`.
- `buffer_source::read_into` remains a simple List-based fallback; only the
  `Asset` ByteSource and direct capability path are optimized.
- Cursor offset is limited to 28 bits (`2^28-1` words); buffers of exactly
  `MAX_WORDS=2^28` words cannot create a cursor (`ERR_LEN`). 255 concurrent
  cursors; cursor slot generation 9 bits wraps after 511 slot reuses (linear
  ownership is primary; Buffer gen is 16 bits). Cursor error is sticky and
  hot ops return 0 on error; callers must inspect `status()` when bounds/stale
  errors are possible (stale handle also reports error from `status` without
  mutating a dead slot).
- Cursor owns the whole Buffer while live; no split/multi-cursor views and no
  random-access cursor API beyond `seek`. `seek`/`read_next`/`write_next` are
  not integrated into renderer raster span loops yet; microbench only.
- Absolute benchmark wall/interaction counts include the shared Vine
  loop/accumulator harness (control row included); don't read them as raw
  hardware primitive costs.
- `Result`-returning lifecycle APIs (`from_buffer`/`into_buffer`/`free`) still
  allocate one Pair per lifecycle call; only hot word ops are zero-Pair.

## Files changed

- `hivm/src/buffer.rs` — `BufferRuntime::write_bytes_with`, BufferStats
  read_into/cursor counters, `CursorHandle` 45-bit encoding/linear Ext type,
  cursor slot table/ownership/sticky errors, cursor ops/extrinsics, Rust unit
  tests.
- `hivm/hivm/buffer/buffer.vi` — Vine `Cursor` module bindings
  (`from_buffer/into_buffer/free/position/len/status/read_next/write_next/
  seek`).
- `hivm/src/caps.rs` — `ERR_BOUNDS`, `extrinsics_with_buffers`, direct
  `hivm:caps:asset:read_into_buffer` op, error mapping, Rust tests.
- `hivm/hivm/caps/caps.vi` — `Asset::read_into_buffer` binding + `err_bounds`.
- `hivm/src/main.rs` — register caps with BufferRuntime attached.
- `hivm/src/bench.rs` — additive `buffer_stats` JSON fields for read_into/cursor
  counters.
- `vine-city/librw/caps/asset.vi` — `read_into` uses direct packed op.
- `vine-city/librw/gta/img.vi` — `ByteSource::read_into` +
  `source_read_all` direct window writes; `buffer_source` fallback.
- `vine-city/experiments/librw-world/asset_source.vi` — Asset `ByteSource`
  direct `read_into_buffer` implementation.
- `vine-city/experiments/revc-slice/tests_buffer.vi` — Vine cursor checks.
- `vine-city/experiments/revc-data-dma/` — `bench_data_dma.vi`,
  `run_bench.py`, `README.md`, `results/{summary.json,bench.log,bench_raw.json}`.
- `slop/REVC_DATA_DMA.md` — this note (copied to main slop dir).
