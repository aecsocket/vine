# MEMORY / big blobs / linear buffers

## Goal

Support large linear byte storage (textures, framebuffers, tiles, vertex/index buffers, asset files, serialized chunks) with low overhead and O(1)-ish indexed access on Vine/IVM/HIVM. Existing `Array`/`List` are interaction-net structures: `Array` is O(log n) random access and both have per-node overhead; not suitable for megabyte-scale linear memory or per-pixel rasterizer access.

## Relevant existing context

- `NOTES.md` (21 Oct) sketches hardware/IVM-level "freeze a byte array": immutable machine-level byte array; handle; O(1) random indexing; ref-counted sharing like `Arc<[u8]>`; last handle erased frees it. Notes concern: freeing a 2 GiB blob shouldn't require 2 billion freelist operations; two separate heaps (inet heap + blob heap) seems undesirable when RAM scarce.
- `NOTES.md` (28 Oct) repeats the one-read/write-per-cycle memory access limits and raises frozen immutable shared memory + allocator architecture; vector/paged allocations considered; no decision yet.
- Vine `Array[T]`: O(log n) access, O(log n) push/pop, persistent/tree-like; high per-element overhead for dense data.
- IVM ext values (`ivm/src/runtime/ext.rs`):
  - `ExtVal` has 45-bit payload + 16-bit type id; per-type `COPY: bool`.
  - Copyable values are freely duped/erased in the net silently; non-copyable values copied or erased during reduction set an IVM error flag.
  - `Boxed<T>` is non-copyable and stores a host `Box` pointer in the payload; current `File`/`Display` ext values use boxed host objects; explicit drop ExtFns exist in some APIs.
- IVM heap: pair-word (2-word) node allocation/free-list oriented; heap sizing constants; no MMU currently in HIVM (NOTES mentions avoiding MMU so far).
- HIVM hardware: DDR3 ~256 MiB on board (NOTES), allocator/linker/arbiters in Amaranth; display/framebuffer work pending.

## Requirements for blob primitive

- O(1) indexed access (or at worst one page-table lookup), not O(log n) tree descent.
- Low memory overhead: bytes stored densely, no per-word inet nodes; metadata per allocation, not per element/word.
- Whole-allocation lifetime: allocate/freeze/release/free as a unit (or page granularity), never per-word freelist churn.
- Random access + sequential streaming + bulk copy/fill; enough throughput for asset parsing, image decode, software rasterizer pixels/texels, vertex buffers.
- Explicit byte order/alignment (RW assets are little-endian; host byte order must not leak into format).
- Bounds safety; capability/permission checks if untrusted code can hold handles.
- Clear ownership/aliasing story: read-only sharing (assets/textures/geometry) vs exclusive mutable ownership (framebuffers/tiles/staging) vs double-buffer/swap.
- DMA/display friendliness for framebuffers/scanout and possibly assets; alignment/contiguity needs identified.
- Fits HIVM's memory constraints and no-MMU/fragmentation constraints; unified accounting/quota if multiple processes/domains exist later.
- Handle size fits 45-bit ExtVal payload (or boxed/table indirection) and can be validated/generation-tracked.

## Storage / allocation options considered

### 1. Flat contiguous extent blob
- One contiguous allocation per blob; metadata = base ptr + len (+ alignment/capacity for mutable).
- Pros: simplest, fastest access, DMA/scanout friendly, O(1) slice/offset, easy bulk ops.
- Cons: fragmentation; large contiguous allocations may fail without MMU/VMM; grow may require realloc+copy; mixed with inet heap can fragment badly.
- Status: best first implementation and likely required for display/framebuffer/DMA textures.

### 2. Paged / page-table / extent-chain blob
- Blob = fixed-size pages (e.g. 4 KiB or 64 KiB) with page table/directory; index `i`: page = i >> shift, off = i & mask, then page base.
- Pros: no giant contiguous requirement, growth without copy (add pages), matches physical page allocator, easier to share pages/COW later; keeps RAM usable under fragmentation.
- Cons: one extra indirection/translations per access (unless hardware walks page table/cache); DMA/display scanout needs scatter-gather or contiguous pages; page table metadata overhead; 2D stride/texture sampling more complex if pages split rows; freeing still touches page entries (though far fewer than words).
- Variants: fixed-size pages + page directory; variable extents in a list/tree; hybrid large contiguous for video/display and paged for general blobs.
- Status: strong general-purpose fallback; hybrid with flat extents for framebuffer/texture if DMA requires contiguity.

### 3. Shared physical pool vs separate heaps vs single mixed allocator
- (a) One physical RAM pool with a page/extent allocator handing pages either to node heap or blob arena; unified accounting/quotas.
  - Pros: avoids static partition waste/fragmentation between subsystems; each gets suitable allocation policy; matches "one RAM" intuition.
  - Cons: needs global page manager above both; policy/balancing and reclaim coordination; inet heap currently word-oriented.
- (b) Static/dynamic split: separate blob arena and inet heap.
  - Pros: simpler, isolated fragmentation, predictable.
  - Cons: fixed split can waste RAM; NOTES worried about two heaps when RAM is scarce.
- (c) Single allocator serving both 2-word inet nodes and large blobs.
  - Pros: one allocator.
  - Cons: poor fit: word freelist/bump allocator terrible for contiguous large blocks; fragmentation; large frees expensive; mixing granularities harms both. Not recommended.
- Status: (a) likely right direction; page granularity chosen to suit both; verify with memory-constrained GPU/FPGA budget.

### 4. Handle / lifetime / sharing models
- **(i) Linear / non-copyable handle** (works with current ExtTy COPY=false):
  - Explicit `dup/split`, explicit `release/drop`; erasing without release faults; ops return error without consuming.
  - Pros: deterministic, capability/ownership aligned, no hidden refcount work, safe against silent lost frees.
  - Cons: sharing read-only textures requires explicit dup; more ceremony in Vine; erasing linear handle must be consumed by release ExtFn or faults.
- **(ii) Copyable table handle + refcount hook**:
  - Handle = `(slot, generation)` in table; dup/erase trigger host/hardware refcount inc/dec; free whole blob at zero.
  - Pros: ergonomic sharing like `Arc<[u8]>`; generation enables revocation/stale-handle detection; asset/texture lifetime natural.
  - Cons: current IVM only has per-type static COPY bit; silent dup/erase when copyable gives no refcount notification. Requires runtime/HIVM support (e.g. copy/erase callbacks/hooks, or value-level refcount semantics). Refcount atomics/concurrency on hardware; overhead per dup/erase.
- **(iii) Copyable handle + explicit free / no auto-GC**:
  - Table handle copyable; entries live until explicit `free` (or process exit); easiest prototype, good for session-lifetime assets, no refcount hooks.
  - Cons: leaks/tedium for per-frame buffers; manual lifetime bugs; not general enough for arbitrary sharing; still needs revocation/cleanup on domain kill.
- **(iv) Non-copyable host `Boxed`/raw pointer in ExtVal**:
  - Current IVM capability; easy for host prototype (`Box<[u8]>`).
  - Cons: embeds host pointer; 45-bit payload limits; no table validation/revocation; not suitable for real hardware/sandbox; migration needed later.
- **(v) Copy-on-write + parent ownership**:
  - Immutable Blob shared; mutable edit creates new version/pages; lifetime tied to parent; good for asset mutation/freezing.
  - Cons: implementation complexity; only needed when editing shared assets.
- Status: use (i) or (iii) for v1; design toward (ii) for shared read-only assets/textures, but depends on runtime/hardware hook extension. Linear exclusive `Buffer` for render targets/tiles; immutable shared `Blob` for assets/textures/geometry.

### 5. Immutable vs mutable types
- `Blob`: immutable bytes, freezable, shareable; source of truth for assets/textures/geometry/encoded streams.
- `Buffer`: mutable bytes; unique/linear owner (renderer framebuffer, staging, builders); fixed-size or growable; explicit operations.
- `freeze(Buffer) -> Blob` (move/no-copy) or copy-on-write view; thaw/copy for editing.
- `View`/slice: `(root/ref, offset, len)` kept alive by root; typed views/stride/dims in Vine library (`Texture`, `Surface`, `VertexBuffer`).
- Double buffering / tiles: avoid shared mutable buffers entirely where possible; per-tile local mutable storage then composite; swap/present handles ownership transfer.
- Rejected/avoided: shared mutable dense arrays across concurrent net reductions (inets don't have global locks; races/data corruption/ordering).

### 6. Access / performance mechanisms
- **Generic ExtFn per load/store** (`blob.load_u32(idx)` through host callback): works in host prototype but too slow for rasterizer inner loops (millions of pixels/texels/frame), each crossing runtime dispatch/host boundary.
- **Intrinsic blob operations in IVM/HIVM**: recognize blob load/store/copy as fast-path primitive (bounds-checked) rather than generic tagged ExtFn; compiled fast path in IVM, dedicated hardware interaction/instruction in HIVM.
- **Mapped linear address window**: blob memory has machine address; code accesses via load/store with base+offset; fastest, needs bounds/domain checks, hardware addressing, possibly no general load instr in HIVM yet.
- **Blob as inet node/port (memory server interaction)**: index wire interacts with blob port returning value (+ updated handle); keeps inet style, threading handle/dup semantics, likely still interaction-overhead per word unless batched; good conceptual fit for hardware routing maybe, questionable for per-pixel.
- **Bulk operations first-class**: `read_range`, `write_range`, `copy`, `fill`, `blit/tile_write`, `texture_sample` style coarse ops. Rasterizer writes local tiles and flushes once; parser reads chunks/streams into local buffers. Reduces boundary crossings.
- **DMA / device buffers** for display/audio/disk: host/device writes directly into blob memory; completion interrupt/resolves promise wire; synchronization/flush/cache coherence issues.
- **Texture sampling as special unit/op**: if per-texel reads can't be fast enough, provide hardware/bulk sampling or cache; keep API open until benchmarks on HIVM.
- **Read-only shared-page cache/copies**: replicate texture pages into per-tile/local memory if cross-domain reads slow; costs memory.
- Status: API should hide access mechanism; start with ExtFns on host for correctness, then add bulk ops and intrinsic fast path; measure early.

### 7. Allocation / free algorithms
- Whole-extent free: free all pages/extents in one operation; track extent list/descriptor.
- Page allocator options: bitmap (clear range O(pages/word)), buddy (O(log orders) per block), slab for small blobs, bump for startup/never-freed assets, free-extent list coalescing.
- For 2 GiB free concern: 64 KiB pages => 32k page entries; extent/buddy release O(log n) or region descriptor release O(1)-ish; never iterate 2B words; no word freelist use.
- Small blobs: slab/size classes to avoid wasting full page; large blobs direct pages/extents.
- Growth: fixed-size buffers avoid realloc copies for framebuffers; builders over-allocate or use page list; `freeze` trims.
- Fragmentation under no MMU: reserve large contiguous video/display memory early or use page-backed blobs with display scatter-gather/page table; consider buddy/compaction policy later.
- Zeroing: security/cleanup for sandboxing may require zeroing freed pages (cost proportional to pages; can be deferred/lazy); decide whether trusted-only first.
- Quotas/accounting: track per-domain blob bytes and cap failures; integrate with OOM fault path later.

### 8. Representation / validation details
- Handle: table index + generation fits 45-bit payload for years; hide generation masking; stale/revoked handle fails safely.
- Metadata in kernel/table: base/extents, len, capacity, flags (mutable/immutable/device), owner/domain, refcount if shared.
- Bounds checks: every access or at view/slice construction; views carry subrange; hardware trap/handler for violations in sandbox future.
- Alignment: alloc API takes alignment; typed f32/u32 views require alignment; byte loads allow unaligned; hardware might prefer aligned/word accesses.
- Endianness: explicit little-endian load/store for RW formats; or document host little-endian assumption? Better explicit helpers in Vine library.
- Device/format metadata: format enum, stride, width/height for surfaces/textures; mutable buffer vs read-only blob; `RwRaster` compatibility later.
- Serialization/testbench: blobs back parse dumps/raw pixels; views help decode.

## Minimal v1 API sketch (host prototype)
```vi
Blob::len(&self) -> N32
Blob::slice(&self, offset, len) -> Result[BlobView, Error]
Blob::load_u8/16/32(&self, offset) -> Result[N32, Error]
Blob::copy_to(&self, dst: &mut Buffer, dst_off, src_off, len) -> Result[Unit, Error]

Buffer::alloc(len) -> Buffer
Buffer::len / fill / store / copy_from / slice
Buffer::freeze(self) -> Blob   // or copy/CoW variant
```
- Host v1: storage in host table (`Box<[u8]>`/`Vec<u8>`) keyed by handle; non-copyable linear handle or explicit-free copyable id; flat extent allocation; ops as ExtFns for correctness; add bulk tile ops for framebuffer.
- Then: page allocator/extents, intrinsic fast path/bulk ops, table+generation handles, shared refcount hook, hardware linear memory integration.

## Rejected / questionable ideas (with reasons)
- **Building large dense data from `Array`/`List` interactions**: O(log n) access and per-node bytes/interactions; unacceptable for MB/GiB textures and per-pixel rasterization.
- **Freeing blob bytes through the inet word freelist**: 2 billion word-free ops for GiB blob; fragmentation; allocation granularity mismatch; defeats refcount GC promise. Use extent/page-level free.
- **One unified allocator for 2-word inet nodes and multi-MB blobs**: conflicting size classes/contiguity/free policies; likely worst fragmentation and slow large frees.
- **Raw host pointers in ExtVal on hardware**: not sandboxable/revocable/validatable across domains; pointer width/payload limit; only acceptable for host simulation prototype.
- **Shared mutable dense buffers across concurrent inet reductions**: races/ordering with no locks; use immutable shared blobs + unique mutable buffers/tiles + ownership transfer.
- **Per-element ExtFn or interaction for every pixel/texel in hot loops**: dispatch/host roundtrip cost dominates; need intrinsic/mapped/bulk path.
- **Automatic refcounting with current COPY=true ExtTy**: copyable ext values' dup/erase are silent in IVM, so refcount cannot be maintained without runtime/hardware hooks; must use linear/explicit ref ops or extend runtime.
- **Static huge blob partition with no sharing/rebalancing**: can strand RAM when either side needs more; prefer page pool handing pages to both (still open to verify).
- **Eagerly zeroing/clearing giant blobs on every alloc/free**: cost; consider lazy/on-demand if trusted-only or explicit secure-zero operations when sandboxed.

## Open questions
- Does display/scanout/DMA require physically contiguous framebuffer, or can it follow a page table/extent list? Determines flat vs paged for surfaces.
- Actual RAM budget on FPGA and interaction heap/blob split; page size choice (4 KiB vs 64 KiB).
- Do we need blob mutation after sharing (COW), or is strict immutable-share / unique-mutable enough?
- What lifetime/GC model does HIVM hardware want: linear handles with explicit release vs hardware refcount-on-dup/erase? How does that interact with capability table/gen (see `slop/DISPLAY.md`)?
- What is the fastest viable access primitive on HIVM (intrinsic, mapped memory, bulk-only, memory node)? Depends on HIVM instruction/graft architecture; prototype/benchmark.
- Small allocation strategy and fragmentation coalescing without MMU.
- Security/zeroing/quota expectations if untrusted domains are in scope.
- How do RenderWare/librw rasters, textures, geometry streams, and image codecs map onto `Blob`/`Buffer`/views? (librw details in `vine-city/references/librw`; target input/output and testbench notes elsewhere.)

## Buffer regions with split/join (selected direction)

A whole-buffer linear handle serializes all operations on it, even disjoint ranges:
writing `buf[0]` then `buf[1]` consumes/returns the same handle and creates a total order. For parallel inet/HIVM work we need disjoint regions that are independent capabilities.

Design:
- `Buffer` is a generic HIVM primitive (not graphics-specific): a linear, uniquely-owned **contiguous region** capability (`COPY = false`), backed by a refcounted allocation table.
- A handle represents `(allocation, offset, len, generation)`; allocations are freed when the last live region is freed/consumed. Invariant: all live regions of an allocation are disjoint.
- Primitive operations: `alloc(len)`, `len`, `split(self, at) -> Result<(Buffer, Buffer), (Buffer, Err)>` (consumes region, returns `[0,at)` and `[at,len)`), `join(left, right) -> Result<Buffer, (Buffer, Buffer, Err)>` (same allocation, adjacent ranges; failure returns both handles so linearity is preserved), `free`, plus load/store/fill/copy/read/write range. Operations thread/consume the region handle and bounds-check against the region.
- Splitting recursively partitions a buffer; children have no data dependency on each other and may be reduced/executed in parallel. `join` consumes the returned child handles and is the natural frame-end synchronization before scanout/present.
- `Surface` (a hivm-library type, not an ExtTy) wraps a root `Buffer` + width/height/stride/format. A renderer can split the root buffer into disjoint **row bands** (contiguous in row-major) for parallel fragment work, then join before `Display::present`. For 2D tiles, either use tile-major backing layout (each tile contiguous) or the approach-2 tile pool + explicit composite into a flat front buffer.
- Read-only sharing is a separate concept: mutable `Buffer` regions remain linear; textures/shared assets should use an immutable `Blob` (copyable/refcounted or hardware read-only) so many fragment workers can read it concurrently without serialization.
- Linearity handles overlap too, as long as the region handle stays linear and every mutation threads it: overlapping writes inside one region are serialized by the single handle/place dependency (same way `&IO` orders async IO calls); disjoint regions from `split` have no dependency and run in parallel with no races. The old caveat only applies if the handle is made forkable/copyable or an operation mutates aliased/raw memory without threading the linear handle. Linearity guarantees serialization/mutual exclusion, not a particular source order or value semantics: if overlapping fragments must resolve deterministically (depth/painter), impose dependencies or use atomic depth-test/ownership (as approach 2's `frag` did). Parallel read-only access still needs immutable `Blob`/shared RO handles.
- Host prototype caveat: a global mutex in the host table would still serialize simulated parallel work; per-allocation/region synchronization (or trusting disjointness with unsafe/sharded access) is needed to actually exercise parallelism. IVM's current host runner is single-threaded; the dataflow independence is what matters for HIVM scheduling.

## Shared<T>: immutables with refcounted handles

Second primitive alongside `Buffer`: `Shared<T>` = fixed, immutable, ref-counted value of arbitrary shareable Vine type `T`.

- Surface: opaque generic Vine type wrapping a machine handle `(slot, generation)`; `T` is compile-time only (erased at runtime), kind of like `File`/`Ext[T]`. Wrapper implements `Fork[Shared<T>]` (retain handle / increment rc) and `Drop[Shared<T>]` (release / decrement rc, free at 0); `T` need not be Forkable just to copy the handle, but `get`/thaw requires `T: Fork` (or use read-only `with`/borrow).
- Machine payload: ideally a frozen closed Vine value/net graph in immutable memory (template) + rc/len/metadata; `freeze(value)` snapshots/moves the value into read-only store; `get` instantiates/fork a fresh copy from the template (or `with`/read-only view reads it in place without copying). This supports arbitrary pure data without per-type serialization. Needs VM/hardware support for graph freeze/copy or read-only references; cannot freeze linear resources (`IO`, `Buffer`, places) or anything needing interior mutation; `T+`/Fork bound or `Shareable` marker enforces.
- Prototype alternative (current IVM/host): restrict to `T` with an `Ext[T]`/codec encoding (structural derive covers most data types) and store encoded blob/object in host table; `get` decodes a copy. Simpler but not truly arbitrary T and pays copy/encode cost.
- Refcount variants: (a) underlying handle linear `COPY=false` + explicit `shared:retain`/`shared:release` ExtFns called by wrapper `Fork`/`Drop` (works with today's IVM; accidental raw dup/erase faults); (b) hardware/VM-level refcounted copyable ExtVal where fan/eraser/dup automatically inc/dec rc (zero-overhead wrapper, requires ExtVal hook/hardware atomics). Refcount must be atomic/linearized for concurrent retain/release; free table slot/pages on zero and bump generation.
- `Shared<T>` is immutable/copyable/shareable only; mutable data stays in linear `Buffer` regions split disjointly. Textures/asset blobs/geometry caches naturally use `Shared<Blob>`/`Shared<Geometry>`; `Shared<T>` values must be closed/pure and not contain mutable Buffer handles or resources needing side-effecting drop.
- API sketch: `Shared::new[T+](value: T) -> Shared[T]`, `Shared::get[T+](&self) -> T`, optionally `Shared::with[R, T](&self, f: fn(&T)->R) -> R` for zero-copy read-only access; `Fork`/`Drop` on the wrapper for refcounting.
- At the net/ExtVal level, freezing an ExtVal can store its `(ty_id, 45-bit payload)` in an immutable shared cell and hand consumers a read-only ExtVal/view sharing the same payload (same bits, distinct frozen/read-only ExtTy or checked frozen flag). This is only sound if (a) the payload is genuinely immutable/reference-like, (b) consumers cannot call mutating ExtFns on it (separate frozen type id or frozen bit check), (c) ownership/lifetime is tracked (Shared wrapper retain/release, or VM copy/erase refcount hooks; do not hand out untracked raw copies), and (d) `freeze` consumes/owns or copies the backing so the caller has no mutable alias. For structural Vine values that are not a single ExtVal, need frozen net-graph snapshot or an `Ext[T]`/codec representation.
- Byte-array/shared-blob access should get bulk range ExtFns rather than per-element calls: `shared:len`, `shared:load_u8/u32(offset)`, `shared:slice(offset,len)` (refcounted view into same backing, no copy), `shared:copy_out(offset, dst Buffer, dst_off, len)` / `shared:read_range` into mutable disjoint buffer, optional checksum. Bounds/alignment checked; parallel reads are safe without locks because backing is immutable. `Shared<Blob>`/`Shared<Bytes>` is the practical core; generic `Shared<T>` wraps it for structured values.

## Cross-link: tiled/paged render target experiment (Dec 2026)

Branch `exp/mesh-tiled` (merged corrected `exp/mesh-base` @ `6687386d`);
details in `slop/TILED.md` and `vine-city/experiments/mesh-tiled/README.md`.

- Implemented a 32x32 tile pool/page-table render target for the corrected
  Infernus (host Rust backing in `hivm/src/tiled.rs` + `hivm/hivm/tiled/tiled.vi`,
  Vine rasterization in `tiled_lib.vi`): each tile is 8192 B (32*32 u32 color +
  32*32 u32 depth), page table 4 B/tile, lazy allocation/free list, bound tile
  handle per nonempty tile (112 binds / 116,970 fragment tests = 0.0958%).
  Vehicle preprocessing hides `_dam`/`_vlo`/`_lo` atomics, attaches scaled
  `wheel_rim_l0` geometry to four wheel dummies, and merges 5 Infernus + 11
  wheels TXD textures into one 16-texture linear atlas (102,400 texels =
  409,600 B; wheel textures decode from the `wheels.TXD` buffer).
- Memory tradeoff measured: 320x240 tiled payload 655,360 B vs flat 614,400 B
  (+6.67% padding), 480x360 1,474,560 B vs 1,382,400 B (+6.67%); page table
  320/720 B (0.049%).  Pool peak 180 tiles (1.47 MB), 260 allocs/frees with 80
  freed slots reused by the larger surface; final live 0.  Tiles are contiguous
  linear per-tile color/depth arrays behind host backing; future HIVM mapping
  is tile-major linear Buffer regions / `split`/`join` disjoint regions (this
  note's Buffer-region design) or host page-table walk unit.
- Shared read-only atlas `Buffer` (one `load_u32` per tested fragment) works
  for single-threaded IVM and multi-instance/wheel sharing; parallel tile
  workers will need frozen `Shared<Blob>`/`Shared<T>` (above) rather than shared
  mutable buffers.  Tile-by-tile compositing goes through page table via host
  Rust; hero present read back 76,800 pixels via `tb:get` into flat Buffer ->
  Surface -> Display (corrected checksum 2574759398 matches mesh-base).
- Ordering finding: plain-N32 side-effecting ExtFns are unordered by IVM nets,
  so tile fragment updates needed explicit dependency tokens (per tile:
  `dep -> (dep+2 masked)|passed` low bit pass/fail) and clear/bind/save salts;
  per-tile tokens preserve tile independence while making blend RMW
  deterministic.  Also flexible `struct*` value copies in hot paths fork
  contained arrays/strings (avoid by refs/`.at()`), which is another argument
  for flat linear Buffer streams (SoA) later.
- Result: corrected 320x240 views pixel-identical to corrected mesh-base, same
  2574759398 Surface checksum; host run 23.06 s / 484.7 M interactions / 128.5 M
  extrinsic / 514.4 MB heap for setup+decode + 3 single-car views + extra
  3-instance 480x360 view + hero present (corrected mesh-base: 14.90 s / 345.5 M
  interactions / 78.8 M extrinsic / 163.4 MB heap for setup+3 flat views).
  Full alternatives/tradeoffs (16x16/64x64 tiles, per-tile Buffer handles,
  bitmask vs list binning, fused vs separate fragment ops, alpha sorting,
  sampling/depth order, composite/present, wheel merge vs separate instance,
  name-suffix filtering) in `slop/TILED.md`.

## Linear memory refactor for Vine-native tiling (Dec 2026)

- `BufferRuntime` no longer uses `Arc<Mutex<BufferState>>`.  It owns a fixed
  slot table; `Buffer` handles are linear ExtVals; hot read/write operations
  touch only their slot via linear-ownership invariant (no global lock).
  ExtFn closures borrow `&'ivm BufferRuntime` rather than cloning an Arc.
- Read-only scene data uses a copyable immutable `Blob` frozen from a
  consumed linear Buffer into a `OnceLock` slot; `Blob::load_u32` is lock-free
  and safe for concurrent worker fan-out.  Blobs are pinned to runtime
  lifetime (no refcount/free/atomics); explicit shared lifetime can layer on
  top later.
- This allows disjoint linear tile Buffers to run in parallel across 16 IVM
  workers without any host Arc/Mutex on the tile hot path.  See
  `slop/VINE_TILED.md`.
