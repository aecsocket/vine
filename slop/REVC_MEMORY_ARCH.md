# REVC_MEMORY_ARCH — paged heap / growable buffers / bulk-data migration experiments

Goal: cut IVM interaction-heap peak/churn and fit the reVC free-roam slice into
an FPGA memory budget (**256 MB DDR3 target**, **64 MB stretch**).  Baseline
memory profile (`exp/revc-perf-memory` @ `cee4847e`, note
`slop/REVC_RENDER_PERF_MEMORY.md`): IVM heap high-water 1.915 GB, live
steady-state ~130 MB, host Buffer peak active 7.4 MB, RSS 2.782 GB; startup
peak growth from transient interaction graphs (HUD TXD decode +850.8 MB, IPL
parse +521.6 MB / paths.ipl +281.2 MB, Player TXD +194.3 MB, initial streaming
+179.9 MB, COL +99 MB, IDE +59.1 MB); ticks/frames add 0 to peak but high churn
(tick 72.1 GB, frames 34.2 GB).

User hypothesis to test: split the runtime `Heap` into fixed-size **pages**
allocated on demand (e.g. 4 KB), some pages to interaction-node pair allocator,
some to linear Buffer backing; add Buffer make/resize/append primitives, maybe
paged/segmented Buffers; move bulk data out of interaction-heap trees into
linear `Buffer`/`Blob` memory.

Architecture constraints: generic linear Buffer + immutable copyable Blob only;
no host rasterizer/GPU/fixed-function/tile/depth/blend/sampler semantics; only
generic memcpy/fill accel; no shared mutable aliasing / Arc<Mutex> around
render/state; linear ownership; Blob/Shared lifetime via linear types, no VM
atomic refcount hooks; Vine assumes nothing about workers/parallelism;
references read-only; revc library pure (no &IO/kernel coupling).

## Parallel experiment worktrees (all based on `exp/revc-perf-memory` @ cee4847e)

| # | Worktree | Branch | Scope / designs | Session |
|---|---|---|---|---|
| 1 | `exp-revc-mem-pages` | `exp/revc-mem-pages` | Unified on-demand paged heap: page pool shared by ixn pair allocator + Buffer backing; 4K/16K/64K sweep; page reclaim/free; unified vs dedicated per-purpose pools vs per-worker slabs; Buffer/bench page accounting | `ses_d4cc63db0ffeFs6iPvWgJW6IEO` |
| 2 | `exp-revc-mem-buffers` | `exp/revc-mem-buffers` | Growable/paged Buffer primitives: reserve/resize/truncate/append_u32/append_bytes/append_words/extend/read/write/freeze; contiguous capacity growth vs page-chain/segmented Buffer vs arena/slab backing; microbenchmarks + API | `ses_d4cc63dafffegNzjO4ech8yeLT` |
| 3 | `exp-revc-mem-bulk` | `exp/revc-mem-bulk` | Move bulk decode/parse data off interaction heap: selective HUD TXD decode (only 7/50 used textures), direct linear-buffer TXD/DFF/parse output, skip ignored IPL paths data; measure peak/churn/time and parity | `ses_d4cc63d7affetrv0eI0wp2duxn` |
| 4 | `exp-revc-mem-arena` | `exp/revc-mem-arena` | Bounded/FPGA memory policies: heap/memory cap (`--memory-limit`, 256/64 MB tests), on-demand page pool/reclaim vs phase arenas/reset vs trimming/idle-page return; fail-fast OOM diagnostics; arena sizing | `ses_d4cc63d79ffeN66C6pq62K21Zk` |

Each agent builds its own private `target` (no shared target symlink; modifies
`hivm`/`ivm` Rust), commits to its branch without pushing, writes a detailed
`slop/REVC_MEM_<AREA>.md` note with alternatives, measurements, parity/tests,
limits, and reports back.  Next step after results: compare page sizes/policies,
pick Buffer API + allocator design, then integrate selective HUD decode / bulk
linear decoders and re-measure startup peak/churn + freeroam/V0 parity.

## Experiment results (all 4 branches completed, not merged yet)

| Branch / commit | Key implementation | Results | Limits |
|---|---|---|---|
| `exp/revc-mem-bulk` `20d27980` | Selective `load_txd_textures_selected`, HUD only 7 used textures; banded direct-to-Buffer DXT/texture decode; streamed IPL parse + path/2dfx skip; Player TXD/streaming decode linearized | **Heap peak 1,914.9 -> 471.7 MB (-75.4%)**; startup after city load/init **193.1 MB**; RSS **2.782 -> 1.299 GB**; churn -3.5%; HUD 10.79->2.09s (+850.8MB peak -> 0); IPL peak 521.6MB -> 0; Player peak 194.3MB -> 0; streaming peak 179.9MB -> 0; state hash 249653925 + 4/4 PPM identical; all tests pass | Startup fits 256MiB, full scenario 471.7MB because world_opaque frames +271.9MB; 64MiB needs reducing steady ~129MB heap (COL 97MB, IDE 59MB, placements 26.6MB) and frame transients |
| `exp/revc-mem-pages` `f4a0cd53` | Shared on-demand `PagePool` (page.rs; 4K default, 16/64/256K; mmap virtual arena; reclaim + madvise; unified/reserved); interaction heap + `PagedData`/`PagedBlob` Buffer/Blob backing in same pool; zero-copy freeze; page accounting | Peak heap unchanged (1.915GB) as expected; **final RSS 2.744 -> 0.848GB (-69%)**; interactions/parity identical; hivm 15/15, ivm 5/5 tests; page sweep 4K-256K | Paging alone doesn't reduce live peak; 4K active page bytes / live heap median 1.59x (max 2.88x) fragmentation; 64K reduces page transitions but inflates small Blob pages; single-worker paged heap/test; OOM still panics (ARENA adds caps) |
| `exp/revc-mem-buffers` `55eca0f6` | Growable flat Buffer (`reserve/resize/truncate/append_u32/append_words/append_bytes/extend_from_buffer/blob/read_bytes/write_bytes`; GrowthPolicy double/1.5/exact) + paged Buffer (4K/64K pages, zero-copy paged freeze, compact freeze) + `PageAllocator` hook; Blob byte/u8..u32/bulk read | Rust 1M-word append: flat double 4.12ms/19 reallocs/4.19MB copy, paged 4K 3.81ms/0 copy/977 pages; random 500k load+store flat 1.09ns vs paged 2.11ns/iter; bulk fill/copy 121-129 GB/s; freeze 1MiB paged 0.0002ms vs compact 0.0289ms; Blob read 1.17/1.50ns per word; Vine handle-to-handle extend ~0.005-0.008 ixns/word vs per-word Vine append 29M ixns/560MB heap churn | Paged random access slower than flat; List-based bulk API ~20 ixns/word; Blobs pinned; needs wiring PageAllocator to PagePool + bulk ext ops; no split/join views |
| `exp/revc-mem-arena` `3517b2f3` | Bounded paged IVM heap (`--paged-heap --page-size --no-page-trim`), shared `MemoryBudget` caps (`--memory-limit/--heap-limit`), `ERR_OOM`, structured `HIVM_OOM marker=...` fail-fast diagnostics; arena/phase-region analysis | On pre-BULK baseline: 64MiB OOM in IDE (56.1MB live), 256MiB OOM in IPL (232.6MB live), 1750MiB OOM streaming; 2GiB passes (shared budget peak 1,921MB); paged 64K final RSS 827MB but peak RSS unchanged, +11.1% wall; state hash/PPM parity | Caps/arenas don't reduce live peak; need combine with BULK + reduced frames/steady heap; paged heap single-worker; budget excludes host program/compile RSS ~824MB; OOM exits process rather than recoverable; Blobs pinned |

## Synthesis / next integration order

1. **BULK first** (biggest peak win; byte-identical; all tests pass): selective HUD 7 textures, linear TXD/IPL/Player/streaming output. Combined with PAGES Buffer backing/PagePool reclaim and ARENA caps, re-measure caps: 256MiB startup now plausible but watch 4K fragmentation (use reserved/slab classes); 64MiB still blocked by steady ~129MB + frame transient.
2. **Wire PAGES PagePool + BUFFERS PageAllocator/bulk Buffer API**, use BUFFERS paged buffers for append-only decoders/streaming/atlas and flat for random access; never per-word Vine loops (use handle-to-handle/bulk ext ops; avoid List marshalling ~20 ixns/word).
3. **ARENA caps/diagnostics**: keep `--memory-limit`/`HIVM_OOM marker`, trim free pages, expose pool/page/buffer stats; combine with Blob free/cache lifetime.
4. Reduce remaining memory peaks: `world_opaque` transient +271.9MB/frame (linearize/bulk renderer or combine with RASTER/TILED); compact COL 97MB / IDE 59MB / placements 26.6MB into packed linear Buffer/Blob SoA and stream sectors; shrink steady heap from ~129MB toward <64MB and reduce host program baseline for HIVM.
5. Only after combined peak/caps under 256/64MiB should we claim FPGA budget fit; current standalone BULK gives 256MiB startup fit but not full-scenario 64MiB.

## Integration decision (CPU/VM path)

Decision: on CPU/VM keep memory flat/simple; **do not integrate paging into
the VM**. Hardware paging/frames belong to the future HIVM memory system.
Integrated from experiments into `exp/revc-port`:

- **BULK** (`exp/revc-mem-bulk` @ `20d27980`): selective `load_txd_textures_selected`
  (case-insensitive names), HUD/font decode only the 7 used textures
  (`radardisc`, `radar_centre`, `radar_north`, `arrow`, `fist`, `font1`,
  `font2`), direct linear-Buffer DXT/TXD decode, streamed IPL parsing with
  `path`/`2dfx` skip, player/streaming decode off interaction-heap trees.
  Measured before this integration: heap high-water 1.915 GB -> 471.7 MB,
  startup/init 193.1 MB, RSS 2.782 -> 1.299 GB, state hash/4 PPMs identical.
- **Flat Buffer API** (from `exp/revc-mem-buffers` @ `55eca0f6`, flat subset
  only): `Buffer::new/with_capacity/capacity/reserve/resize/truncate/
  shrink_to_fit/append_u32/append_words/append_bytes/extend_from_buffer/
  extend_from_blob/read_bytes/write_bytes/freeze/freeze_flat`; Blob
  `len/byte_len/load_u32/load_u8/load_u16_le/load_u32_le/read_u32s`; growth
  policy Double (default)/Growth15/Exact; capacity accounting; bulk
  handle-to-handle copies (~0.005-0.008 ixns/word vs 29M ixns per 1M per-word
  appends). Added `tests_buffer.vi`.
- **Not integrated**: PAGES (shared page pool/PagedData/PagedBlob), ARENA
  paged heap policies, and paged Buffer APIs/PageAllocator. Keep only simple
  flat Vec<u32> + capacity; `Heap::with_size`/memory limit sufficient on CPU.
  Bulk decode already uses linear Buffers; remaining memory reductions are
  compact city/collision/placement storage + frame-render transients, not
  VM paging.
