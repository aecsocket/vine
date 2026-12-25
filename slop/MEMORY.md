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

## Cross-link: observations from Surface/Display experiment (Dec 2026)

See `slop/DISPLAY.md` for the full Surface/Display split experiment (`vine-city/experiments/surface-display/`).

- Renderer kept a full-frame local `Array[N32]` colour buffer + `Array[F32]` depth buffer in Vine and uploaded the completed frame with 16-pixel bulk `write_span` calls to a linear `Surface` capability. No per-pixel host/display ExtFn calls were used.
- `Array[T]` works for local render targets but its O(log n) tree traversal (`%`, `/`, `/2`, `+1/2` N32 ext arithmetic per level) dominates rasterizer cost (~1 s/scene at 160x120 in release, ~8-14 s in debug for 1-2 frames). This reinforces the case for the Buffer/Blob primitive / bulk ops in this note.
- Passing pixel spans as `Ext[List[N32]]` from Vine in a hot loop still costs one `ivm:list:push` host call per pixel; a fixed-arity 16-pixel span (64 bytes) was used instead (one extraction per 64-byte chunk). `read_span` using an ExtList is acceptable for low-frequency test readback only.
- Linear ExtVal handles (`COPY = false`) for both Surface and Display gave deterministic ordering of side-effecting ops via data dependence; copyable handles allowed `release` to be scheduled before `present` in the unordered net evaluation. Table+generation was kept underneath for stale-handle safety.

## Canonical benchmark observation (Dec 2026)

Ran `vine-city-bench-v1` (192x144, 18 flat triangles, full-frame local `Array[N32]` color + `Array[F32]` depth, 6 frames incl. 1 warmup) through the Surface/Display renderer:

- Exact pixel match to `golden.ppm` (0 differing pixels by `check_output.py`).
- Release: mean 1136.25 ms/frame (median 1133.31), total timed 5681.25 ms for 5 frames, heap peak ~55.3 MB, 227.0 M interactions / 67.8 M extrinsics over the full 6-frame run (~37.8 M interactions and ~11.3 M ext callbacks per frame).
- Bottleneck is overwhelmingly local `Array` indexing + per-pixel float edge/raster arithmetic in Vine, not Surface bulk spans (1,728 `write_span` calls/frame, 16 px each) or clear/present.
- Reinforces priority of a real Buffer/Blob linear memory primitive (or intrinsic mapped fast path) and possibly tile-binned rasterization over further host-span API tuning.
