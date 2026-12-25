# DISPLAY / IO / capabilities / sandboxing

## Goal

For Vine City, start with the rendering/IO path: write the software rasterizer and RenderWare-compatible layer in Vine, hook the rasterizer to the HIVM display model, and hook the other end to RenderWare calls. This note tracks the display, IO, capability, and sandboxing design space, including all alternatives considered so far.

## Current state in the repo

- `hivm/README.md` describes:
  - `IO` handle is the entry point into the whole machine, passed to the kernel.
  - Userland/unprivileged code never gets `IO`; kernel mints structs wrapping it (`Display`, `Keyboard`, etc.) that grant scoped peripheral access.
  - Future compositor would mint fractional capabilities (e.g. subset of Display) for launched apps.
  - Peripheral acquisition idea (like atomics): ask for a peripheral token, leave a wire unresolved until silicon finds the device; in HIVM we assume the window display is always available.
  - Open concern: holding an acquisition token is not a guarantee the peripheral is present/disconnected. Fallible display ops that consume the token on failure; alternative revocable capabilities (CHERI-epoch-style); replacing an invalid `ExtVal` with an eraser (noted as unsafe; `Display` extrinsic is not erasable anyway).
- Current HIVM host-side implementation:
  - `hivm/src/display.rs`: `Display` is a `Boxed` ExtTy in a `Mutex<Option<Display>>` singleton; extrinsics `hivm:display:take`, `drop`, `params`, `acquire`, `write` (single pixel `(x,y,u32)`), `present` (sends framebuffer to window thread, blocks on `rx_done.recv()`, gets framebuffer back). No explicit release/refcount. Single framebuffer round-trip.
  - `hivm/hivm/display/display.vi`: Vine `Display`, `Frame(Display)`, `take(&IO) -> Result[Display, Error]`, `acquire(&self) -> Frame`, calls raw extrinsics via `safe $ivy { vi:ext#N[hivm:display:...] }`. `Display` Ext impl uses `safe Ext::identity`.
  - `hivm/src/main.rs`: creates window + channel, spawns IVM worker thread, runs `Runner`; main thread pumps `display::update`.
- Vine docs: `IO` is passed to `main(&io: &IO)`; IO calls are async and don't block program; IO handle gets updated per low-level op to ensure ordering. `io.split()` / merge give concurrent tasks handles (current model gives both full authority).
- IVM ext details relevant to capability handles (`ivm/src/runtime/ext.rs`):
  - `ExtVal` payload is 45 bits with a 16-bit type id; type has `COPY` bool.
  - Copyable ext values can be duped/erased by the net silently; non-copyable ext values copied or erased during reduction set an IVM error flag.
  - `Boxed<T>` is a non-copyable ext value holding a host `Box` pointer in the payload.
- RenderWare/librw/reVC references live in `vine-city/references/` (ignored).

## Options / routes considered

### A. Trusted-machine semantics (language/kernel discipline only)
- Kernel is privileged Vine code; userland never imports `IO`; wrappers expose scoped operations.
- Safety comes from compiler/type system/module visibility (+ possibly banning raw `$ivy` ext calls outside privileged modules or signing/verifying grafts).
- Pros: lowest hardware cost, fastest to build the IO/render stack.
- Cons: not a sandbox against raw/untrusted nets; `$ivy` ext escape hatch bypasses wrappers (e.g. `display.vi` itself calls `vi:ext#2[hivm:display:take]`); shared heap allows wire-level attacks; no preemption/quota.
- Status: viable assumption if HIVM only runs trusted compiled Vine; does not satisfy hard sandboxing.

### B. Linear capabilities enforced by the inet machine
- Capability ExtVals are linear: duplication faults (or only explicit `split`), erase only via explicit `release`, ops return `Err` without consuming authority.
- Relies on machine-checked dup/erase interaction rules for ext values (dup/erase are primitive inets).
- Pros: no capability table needed, authority flow follows linear logic, simple hardware, clear disposal story for non-erasable tokens.
- Cons: no mid-flight revocation; hot-unplug only makes ops fail; ergonomics in Vine (`&io` sharing) may need rethink; killing a domain still needs reclamation story; a cap copy must be an explicit split.
- Status: attractive first hardware-enforceable model.

### C. Capability table + generation (indirection, no net rewriting)
- Capability word is `(slot, generation)` into a kernel/device capability table; every op validates. Revoke = clear slot/bump generation. Stale in-net handles become inert zombies that fail `Revoked`; normal GC eventually drops them.
- Pros: revocation without rewriting graph; cheap check; inspectable/auditable; works for fractional delegation (compositor minting sub-caps); avoids unsafe eraser replacement.
- Cons: extra lookup per op; need disposal/refcount semantics for slots; generation-wrap/quiescence story; table size limits.
- Variants: flat global table vs per-domain cap space; revoke-by-generation vs seL4-style derivation/revoke-subtree.
- Status: likely long-term architecture; can be prototyped entirely in host-side HIVM using slot+gen `ExtVal` (u32/u64 payload) before silicon.

### D. Domains / hardware process isolation
- A process = protection domain: private heap/region (or tagged pointers/protection keys checked by heap arbiter), own cap space, scheduler tag on worklist entries, memory/time quotas.
- Mechanism choices:
  1. Tagged pointers / region IDs on heap words; cross-domain wire faults.
  2. Partitioned heap regions per domain (allocator aware of domains; reclaim story harder).
  3. IPC-only actors: no shared wires across domains; explicit port pairs/mailboxes; easiest kill/reclaim, least "one big net".
- Requires fault/exception path (from NOTES: trap handlers/IDT-like concept): bad cap, cross-domain link, worklist overflow, OOM/quota -> kernel handler kills domain, revokes caps, reclaims region.
- Pros: actual sandboxing against untrusted nets and safe kill/cleanup.
- Cons: most work; changes heap/allocator/scheduler; cross-domain shared blobs/caps need refcounts.
- Status: mandatory if untrusted apps/nets are in scope; decide trust assumption early so heap words/scheduler tags can accommodate it.

### E. Drivers/compositor as userland nets (microkernel shape)
- Kernel holds raw IO/MMIO primitives + capability table; display/keyboard/network servers are nets granted device caps; compositor receives `Display` cap and mints fractional capabilities for apps.
- Pros: exercises cap transfer, domain boundaries, revocation, async completion; matches README compositor vision.
- Cons: needs domain basics + non-blocking device completion (interrupt resolves promise wire); startup/latency complexity.
- Cheap first step: single-heap display server net with explicit cap handoff + promise wires, no isolation yet.

### F. Gate/combinator-based IO (IO as interaction rule)
- Instead of generic `vi:ext#N[tag]` host callbacks, capability = special node/rule or generic syscall node taking cap wire; interaction triggers hardware op, result is a wire.
- Pros: inet-native, natural async completion, avoids bolted-on calling convention; generic `SYS` node + cap table dispatch can stay small.
- Cons: extends interaction rule set hardware must implement; risk of turning interactor into large switch; device-specific rules scale badly if not generic.
- Status: worth exploring as the generic mechanism behind E/C.

### G. Software/virtualized cap table in current host HIVM
- Prototype semantics in Rust host: ExtVal = slot+gen; explicit release; caps not consumed on failed ops; async present promise; device-present events separate.
- Pros: derisks API/semantics in Vine before silicon; supports existing test/runner.
- Cons: doesn't enforce isolation/revocation against raw nets; host-side only.
- Status: concrete next experiment candidate.

## Display / rendering boundary options

### Display-as-pixel-sink (original assumption) — reconsidered
- Write pixels into `Display` directly via `write(x,y,color)`.
- Problem: per-pixel `ExtFn` calls are far too slow (each is a roundtrip/interaction); serializes on display cap; mixes scarce display authority with render targets; no offscreen targets for RW cameras/textures/tests; `present` round-trip/blocks.
- Status: do not make Display the rasterizer's pixel sink.

### Surface / framebuffer + presenter split (favored direction)
- `Surface`/`Framebuffer` capability = mutable pixel buffer object with bulk ops (create(w,h,format), clear, write_tile/rect, blit, read_pixels for tests); renderer owns render target.
- `Display` presenter capability = `present/bind surface`, page flip/vblank/mode, async completion; compositor/launcher holds it; RenderWare never sees `Display`.
- Double-buffer/back-buffer flip matches hardware scanout and avoids copy-back; HIVM sim presenter blits surface to minifb window.
- Tile/bulk granularity (e.g. 32x32/64x64 tiles or scanlines) keeps boundary crossing rare; hardware DMA/burst later.
- Offscreen surfaces enable golden-frame tests and RenderWare `RwRaster`/textures/render-to-texture.

### Rasterizer structure options for inets
- Tile-binned: frame setup transforms/clips vertices, bins triangles into screen tiles; each tile reduction produces local color+depth buffer with no shared mutable contention; resolve/composite to back surface; completion promise wires; present waits/flip.
- Alternative: one imperative mutable framebuffer loop (closer to CPU rasterizer) — simpler conceptually, but fights inet model and needs shared mutable state/sync.
- Alternative: pure functional scanline/span reduction into per-tile/per-surface Result arrays — clean but allocation/interactions per tile/pixel can explode; needs blob/buffer primitive.
- Retained world static sectors can be pre-binned/culled; dynamic clumps submitted per frame.
- Texture sampling is a hot-path concern: per-texel ExtFn/sample calls too slow; options are native indexed blob loads, cached/local tile reads, or later hardware/bulk sampling unit.

## Rejected / questionable ideas (with reasons)
- **Replacing an invalidated ExtVal with an eraser in the net**: unsafe; eraser has no knowledge of higher-level control flow and could erase arbitrary connected structure; plus `Display` extrinsic is not allowed to be erased (README update).
- **CHERI-style epoch sweep on capabilities / in-place tag sweeping in nets**: poor fit for inet graphs (can't cheaply walk/rewrite arbitrary live nets, stop-the-world sweep costly); table indirection + generation is the inet-native equivalent and doesn't touch net structure.
- **Consume capability on failed op**: makes transient device state destroy authority; awkward in inet control flow; causes DoS if device glitches; unnecessary if capability rights and device liveness are separate.
- **Silicon resolves peripheral acquisition by leaving a wire unresolved until device appears**: mixes device policy/discovery into hardware, can hang on absent device, hard to distinguish absent/waiting/never, unresolved wire lifetime/leak/cancellation unclear; better: acquisition resolves promptly to Result, hotplug is an event stream, presence separate from authority.
- **Authority tied to device presence**: capability should outlive unplug/replug; ops return device-state errors.
- **Per-pixel display ExtFn writes**: performance and design smell (see above).
- **Single display framebuffer round-trip present (`send fb -> window -> recv fb`)**: blocks worker thread, conflates surface and display, prevents double buffering/offscreen; fine only as temporary HIVM simulation shortcut.
- **`Boxed`/host pointer ExtVals on real hardware**: host-address ownership doesn't support revocation/validation/table lookup/sandboxing; fine for HIVM simulation prototype, wrong long-term representation.
- **Raw `IO` split gives two full-authority handles**: `io.split()` is reactor/concurrency split, not capability narrowing; conflates authority, event loop/reactor, and resource endpoints.

## Open questions
- What is the trust assumption for HIVM apps/nets: trusted compiled Vine only (A/B) vs untrusted raw nets (D/E)? Determines heap tagging and scheduler/fault work early.
- Capability handle form and semantics: linear vs table+gen vs derivation tree; dup/erase behavior; explicit release op; generation wrap; table quota.
- Device presence/hotplug model and async completion format (promise wires, vblank events, interrupt injection into worklist).
- What is a "process"/domain and what are kill/cleanup/quota/preemption semantics?
- Surface/buffer representation and allocator details (see `slop/MEMORY.md`).
- Exact seam between RenderWare/rasterizer and Vine code: commands, render states, vertex/index formats, immediate-mode im2d/im3d vs retained World/Clump/Atomic.
- Minimal capability/display API for HIVM simulation prototype first.

## Refinement: Display capability + library Surface + Buffer regions

- `Display` is a machine capability taken via `&IO` (singleton output/scanout authority); present/flip/async are the only display-bound operations.
- `Surface` is a hivm-library type, not an ExtTy: `{ width, height, stride, format, buffer: Buffer }` where `Buffer` is a generic HIVM linear-memory region primitive. Any code (subject to memory quota) can create/clear/draw into surfaces without holding `Display`.
- Flat buffer (approach 1) is preferred for the display-facing surface: fastest benchmark (107.8 ms/frame vs 123.3 tiled), linear `base+stride` scanout/readback, direct RenderWare raster mapping, no tile padding/composite step. Tiled/paged can remain an optional renderer-internal strategy (split buffer into bands or tile-major backing) that composites/joins before present.
- `Buffer` supports disjoint regions via `split`/`join`: a single linear handle serializes writes even to disjoint ranges; split consumes a region into two independent region handles (disjointness invariant), operations thread/consume only their region, join merges adjacent regions (or surface joins bands before present). Enables parallel fragment work on disjoint bands/tiles; see `slop/MEMORY.md`.

## Cross-link: tiled render target + Surface/Display present (Dec 2026)

Branch `exp/mesh-tiled` (merged corrected `exp/mesh-base` @ `6687386d`);
full experiment in `slop/TILED.md` and
`vine-city/experiments/mesh-tiled/README.md`.

- Implemented a 32x32 tiled/paged render target for the corrected textured
  Infernus (hidden `_dam`/`_vlo`/`_lo` atomics + scaled `wheel_rim_l0` geometry
  at four wheel dummies + 16-texture merged atlas; color+depth tiles in host
  tile pool, page table, bound tile handles, fused depth-test/alpha-blend
  extrinsics; Vine triangle prep/binning/scanline raster with perspective-
  correct UV and shared atlas sampling).  Single-car 320x240 views are
  pixel-identical to corrected flat-buffer mesh-base (0 differing pixels) and
  hero front34 composite presented through Surface+Display has corrected FNV
  checksum **2574759398** / `hero.tga == front34.ppm`.
- Tile layout/pool: 8192 B/tile, 80/180 tiles for 320x240/480x360, 6.67%
  padding, page table 0.049%, 112 binds / 116,970 fragments; pool peak 180
  tiles, 260 allocs/frees reused across surfaces.  Tiled run (setup+decode + 3
  single-car views + 3-instance 480x360 view + present readback) is 23.06 s
  wall vs corrected mesh-base 14.90 s for setup+3 views; flat remains preferred
  for the display-facing surface, while tiled remains the renderer-internal
  strategy for sparse allocation/parallel tile work (see Buffer regions +
  Shared<T> in MEMORY.md and tile-independence notes in TILED.md).
- Presentation/compositing: host tile compositor walks page table into flat
  PPM/TGA screenshots; hero present read tiles via `tb:get` into a flat Buffer
  and flushed via 16-pixel `write_span` to Surface then `Display::present`.
  Direct tile->Surface DMA/bulk blit is deferred; the 76,800 readback
  extrinsics are acceptable for verification only.
- Side-effecting plain-N32 ExtFns are unordered by IVM nets; tile fragment/blend
  updates had to thread explicit per-tile dependency tokens (low bit pass/fail)
  and views chain clear salts + `hivm:bench:begin_dep`; transparency ordering
  within a tile is serialized by the token, preserving base two-pass results.
  Alternative display/parallel designs, tile sizes (32 selected; 16/64
  considered), compositing/present paths, wheel/texture merge choices and all
  rejected options are recorded in `slop/TILED.md`.
