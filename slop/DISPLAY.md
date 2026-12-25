# DISPLAY / IO / capabilities / sandboxing

## Goal

For Vine City, start with the rendering/IO path: write the software rasterizer and RenderWare-compatible layer in Vine, hook the rasterizer to the HIVM display model, and hook the other end to RenderWare calls. This note tracks the display, IO, capability, and sandboxing design space, including all alternatives considered so far.

## Current state after the Surface/Display split experiment (Dec 2026)

The split is implemented and verified on HIVM (host simulation) with a Vine software rasterizer. See `vine-city/experiments/surface-display/README.md` for run commands and screenshots.

- **Surface capability (render target, owned by renderer).**
  - Rust: `hivm/src/display.rs`, table `(slot: u8, generation: 24-bit)` handle in `u32` ExtVal; explicit `release` clears pixels and bumps generation; stale handles return `ERR_STALE_HANDLE`. Max 256 surfaces, max 4096x4096, format 0 = `0x00RRGGBB`.
  - **Linear ExtTy (`COPY = false`)**: every op except `release` consumes the `SurfaceHandle` and returns it again. IVM flags accidental copy/erase. Vine type `Surface` has no `Fork`/`Drop`; methods take `&Surface` and write the capability back through the reference/expectation (`${~self}`), like `root::IO::File`.
  - Ops: `create(&io,w,h,format)` (IO-minted), `params` (packed w<<16|h), `format`, `clear(color)`, `fill_rect(x,y,w,h,color)`, `write_span(x,y,count,c0..c15)` (up to 16 pixels/call, 20 inputs), `write_pixel` helper, `read_pixel`, `read_span` (bulk List[N32] via host ExtList), `checksum`, `release`.
  - All fallible ops return `u32` status (`0` ok); they still return the capability so ownership is never lost on error.
- **Display capability (presenter, separate authority).**
  - Linear `DisplayHandle` (`COPY = false`), table+generation single slot; `Display::take(&io)` mints it, `release` consumes/relinquishes it. No pixels owned by Display; it has output `(width,height)` matching `DisplayConfig`.
  - Ops: `params` (packed), `present(&surface)` synchronous blit/scanout copy, `present_async(&surface)` returns completion token, `wait_present(token)` blocks on token completion, `release`.
  - Host presenter has a worker thread with an mpsc job queue; each present snapshots the surface pixels and the worker writes the optional headless screenshot (TGA 24-bit or PPM) and/or sends a frame to the minifb window channel. `present_async` returns before the job completes; `wait_present` waits on `Arc<Pending>` (`Mutex<Option<u32>> + Condvar`) — this is the host simulation of a completion promise wire. Tokens are monotonic u32 ids in a token map; unknown token -> error.
  - HIVM CLI: `hivm <src.vi|src.iv> [--width W --height H] [--headless] [--screenshot PATH] [--lib PATH] [--debug]`; `.vi` sources are compiled in-process with the Vine compiler (root auto-loaded + `--lib` modules), `.iv` still works; `--headless` skips minifb and writes screenshots through the presenter path; window mode remains optional.
- **Vine RenderWare-style layer + rasterizer** (`vine-city/experiments/surface-display/renderer.vi`):
  - math types `Vec3/Vec4/Color/Mat4` (column-vector 4x4, perspective/look_at/rotation/translation/scale), `Frame`, `Mesh` (`Vertex`/`Tri`), `Material` (`flat` with world-space directional lighting or `gouraud`, backface `cull` flag), `Atomic`, `Camera` (view/projection/viewport/clear), `Raster` (owns one `Surface`, width/height).
  - Software rasterizer in **Vine** (device-side code): transform to clip space, near-plane Sutherland-Hodgman clip, perspective divide/project to screen, signed-area backface cull/flip, bbox-clamped edge-function barycentric fill, depth buffer (`Array[F32]`), flat + (affine) Gouraud shading, viewport scissor.
  - Local full-frame Vine buffers (`Array[N32]` color, `Array[F32]` depth) are used for all per-pixel work; no per-pixel host calls. `Raster::flush` uploads the finished frame row-by-row in 16-pixel `write_span` chunks to the Surface.
  - Scene 2 exercises double buffering with two Surfaces and async presents; scene 3 exercises an inset viewport and near-plane clipping; determinism verified by checksums/screenshots.
- **Note on ordering found empirically:** with copyable handles and side-effecting ExtFns not threaded through values, Vine/inets may evaluate `display.release()` before `present` (we observed release executing immediately after `params`), invalidating the handle. Copying the capability into every call loses ordering; making handles linear and returning them from each op restored deterministic ordering by data dependence. This matches `slop/DISPLAY.md` option B + C hybrid: table/generation for stale safety, linear ownership for flow/ordering.
- **Verification:** `smoke.vi` checks clear/fill/write_span/read_pixel/read_span/checksum/out-of-bounds/mismatch/sync+async present/take-release-retake; `cargo test -p hivm` tests table generation/stale release; 3 scenes write valid non-blank 160x120 TGAs under `vine-city/experiments/surface-display/screenshots/`; both `--release` (~1s/scene) and debug (`cargo run` ~8-14s/scene) run.

## Prior state in the repo (before surface/display split)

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

## Surface / Display split experiment: alternatives considered and decisions (Dec 2026)

Status legend: selected / rejected / deferred / open.

### Capability handle / lifetime representation
- **Copyable table handle + generation + explicit release** (initially explored, then rejected as sole model):
  - Idea: `u32 = (gen << 8) | slot`, `COPY = true`, ops take handle by value, explicit `release` frees slot and bumps generation; stale handles fail.
  - Pros: ergonomic, reusable handle, table validates every op, no host pointer leaks, stale safety via generation.
  - Cons/failure: side-effecting ExtFns on a copyable handle have no ordering dependency; inets can reorder independent effects. In our first test, `display.release()` at the end of the program ran before `display.present(...)`, producing `ERR_STALE_HANDLE` (2). A copyable handle also allows silent duplication/erasure with no IVM warning.
  - Status: **rejected as sole semantics**, but table+generation validity retained underneath.
- **Linear handle (ExtTy `COPY = false`) + table/generation hybrid (selected):**
  - Idea: same opaque `(slot,gen)` table handle, but non-copyable ExtVal; every op consumes and returns the handle; Vine type has no `Fork`/`Drop`; methods borrow and thread the handle through references; IVM flags accidental copy/erase. `release` consumes the handle definitively. Display same.
  - Pros: deterministic ordering by data dependence, ownership is explicit and compile-checked in Vine, runtime flags catch raw-net misuse, stale generation still protects against forged/old handles and host table bugs, supports fallible ops returning status *and* handle, matches hardware linear-capability direction.
  - Cons: no ergonomic implicit sharing of a surface handle; caller must thread mutable variables/references; raw hardware still needs table/check or capability word; generation wrap needs a quiescence story (24-bit gen in prototype).
  - Status: **selected**.
- **Pure linear handle without table** (open/deferred): capability word directly identifies host `Box`/object; simplest but no stale detection/revocation/compositor fractional caps; hostile with host pointers and no hardware safety. Good candidate if HIVM hardware enforces affine/linear caps with no revocation, but table+gen is safer prototype architecture.
- **Copyable handle + refcount-on-dup/erase** (deferred): would need IVM/wiring hooks (COPY bit is static; no refcount callbacks), not available; unsuitable for explicit linear `Display` authority anyway.
- **Boxed host pointer ExtVal** (rejected long-term, used for old Display/File): no validation/revocation/table; fine only as temporary host shortcut. We replaced Display with table handle and Surface with table handle.
- **Per-op consumed handle on failure** (rejected): fallible op returning no capability would destroy authority on transient errors/OOB; instead ops return `(status, handle)` so authority survives failure. `release` is the only consuming throwaway failure-tolerant op.

### Surface operation granularity and bulk transfer
- **Per-pixel host ExtFn writes (`surface.write_pixel` in hot loop)** (rejected): 1 host interaction/pixel; hypothesis explicitly forbids; display authority would serialize on every pixel; would blur Surface/Display split.
- **Bulk arbitrary-length span taking `Ext[List[N32]]` / Vine `List[N32]` in hot loop** (rejected for hot path, kept for readback): Vine's `Ext[List]` encoding calls `ivm:list:push` per element, so it is still one host ExtFn per pixel plus ExtList allocation; useful only for low-frequency test readback (`read_span`).
- **Fixed-arity 16-pixel `write_span(handle,x,y,count,c0..c15)`** (selected): one interaction per 64-byte span/chunk; 20 ExtFn inputs (handle,x,y,count,16 colors) are packed via nested `ivm:pair`/merge by IVM; renderer uploads each row in `ceil(width/16)` calls (10 calls/row at 160px, 1200/frame). Ignores colors after `count`; supports arbitrary widths via `count = min(16, remaining)`. Tradeoff: large inline ivy node/argument list and fixed max span; later hardware DMA would want larger/fuller tile op.
- **Tile-based `write_tile` (e.g. 8x8/16x16 with tile buffer handle)** (deferred): fewer crossings and maps to future tile hardware/renderer; requires an on-device tile buffer/blob (or 64+ ExtFn args); span chunking already proves local-buffer + bulk upload and avoids needing a second mutable capability. Worth revisiting with the Buffer/Blob primitive from `slop/MEMORY.md`.
- **`fill_rect` + `clear`** (selected as convenience bulk ops): flat background/fill in one call; renderer actually uploads every pixel via write_span (no overlapping write ordering needed), but clear/fill_rect are tested and useful for scene setup/backgrounds.
- **`read_pixels` as single-pixel only** (rejected): implemented both `read_pixel` (single) and `read_span` (bulk List output) plus `checksum` for test verification. Pixel readback is not on the render hot path.
- **Mapped local buffer / intrinsic blob loads & stores** (open): `Array` indexing is O(log n) with inet arithmetic ext calls; measured rasterizer cost dominated by `Array[F32]` depth and `Array[N32]` color indexing (~1s/scene release at 160x120 with many bbox tests). A native Buffer/Blob or fast path would be the next big win (see `slop/MEMORY.md`).

### Presenter / display model
- **Display-as-pixel-sink** (rejected, see earlier section): mixes render target and output authority; no offscreen surfaces/framebuffers; poor bulk semantics.
- **Surface/Display split with Display blit-copy present** (selected prototype): renderer owns Surface; present validates size and copies surface pixels into presenter output/frame (worker thread). Simple, capability-safe, headless screenshot naturally lives in presenter; copy cost exists but 160x120 is tiny. Surface remains owned by renderer after present (returned through linear borrow).
- **Zero-copy swap/flip between surfaces (page-flip model)** (deferred/open): present would take ownership of back surface and return previous front, avoiding copy and matching double-buffer scanout; requires Display to track front surface identity and swap handles/tables, and headless screenshot from front buffer. Our scene 2 tests double buffering *around* copy-present (two render surfaces alternating + async tokens), not zero-copy swap. Best next step for hardware DRM/framebuffer flip.
- **Single framebuffer round-trip present (`send fb -> window -> recv fb`)** (rejected for new model; old HIVM shortcut): blocks worker, conflates surface and display, prevents double buffering/offscreen; retained only in historical code replaced by copy-present + worker queue.
- **Synchronous-only present** (rejected as complete model): implemented sync `present` for simplicity and `present_async` + `wait_present` token; presenter worker thread simulates deferred completion. Token is a host table handle + Condvar rather than a genuine inet promise wire (ExtFns are synchronous host calls). A true promise wire resolved by a later presenter interaction/interrupt remains open.
- **Real completion promise wire / vblank event stream** (deferred/open): need HIVM event/interrupt or external value resolution mechanism; current token + wait blocks the calling IVM thread on a Condvar (which is fine for host simulation but would stall a single-threaded hardware core).
- **Screenshot capture inside renderer via `File` IO** (rejected): would bypass presenter and not test Display output path; presenter worker writes TGA (24-bit BGR top-left) or PPM (P6) selected by extension; path supplied by CLI `--screenshot`. Window mode still sends frames over channel to minifb. Headless mode requires no X/display server. `--headless` with no screenshot just drains presents; `--screenshot` without `--headless` also writes files while opening window.
- **Surface dimensions mismatch** (selected): presenter rejects present with `ERR_MISMATCH` instead of scaling/clipping; tests check mismatch rejection. Scaling/letterboxing is compositor policy, not presenter core.
- **Display params / mode surface format** (partially implemented): `params` returns packed width/height, format fixed `RGB888`; `format` query on Surface; no mode-set op yet (open).

### Renderer / rasterizer design in Vine
- **Full-frame local `Array[N32]` color + `Array[F32]` depth in Vine, flush at end** (selected for experiment): keeps all per-pixel rasterization and depth logic in Vine device-side code; only bulk flush crosses to Surface (~1200 calls/frame); no per-pixel host calls. Cost: O(log n) Array access via inet arithmetic; acceptable at 160x120 (~1s release / 8-14s debug), motivates blob/mapped buffer primitive.
- **Rasterizing directly into Surface per pixel / surface-depth-test op** (rejected): moves depth test/interpolation into host Rust (violates rasterizer must be device-side) or creates per-pixel host calls; both rejected even though faster.
- **Tile-binned rasterizer with per-tile local buffers + resolve** (deferred): better locality/parallelism/tile bulk upload; complex in Vine with current per-pixel Array cost; full-frame local buffer is simpler first proof. Could combine with 16x16 `write_tile` later.
- **Depth buffer in a second Surface capability attachment** (rejected for now): surface is color capability; adding depth attachment op API would tempt host-side depth tests; keep depth local to renderer. Could later expose a depth-only Surface if hardware wants depth unit.
- **Scanline span fill / edge-function triangle fill** (selected edge-function barycentric fill): straightforward, matches standard software rasterizer; bbox clamped to viewport and raster; flat and Gouraud shading; affine Gouraud (not perspective-correct) documented as approximation; depth z linearly interpolated in screen space (correct for NDC depth under perspective).
- **Triangle clipping** (selected near-plane only): Sutherland-Hodgman split against clip `z+w >= 0`, output 1 or 2 triangles, clip vertex colors interpolated. Viewport/frustum clipping deferred; off-screen triangles still rasterize only bbox-clamped; far-plane/other planes not clipped (scenes near/far chosen safe). Backface culling via signed screen area (y-down front = negative); non-culled backfaces flip winding.
- **Flat/Gouraud shading** (selected): flat uses material color modulated by world-space face normal dot fixed key light (adds 3D cues even with single-color material); Gouraud interpolates per-vertex colors (affine). Material supports cull toggle; no textures/alpha/blending yet.
- **Scene construction in Vine** (selected): programmatic cube/pyramid/terrain mesh builders; deterministic constant rotation matrices (cos/sin constants, no trig ext needed); scene 1 Gouraud cube + flat lit pyramid + terrain, scene 2 double-buffered async flat overlapping pyramids, scene 3 inset viewport + near-clipped terrain + cube + flat pyramid.

### HIVM runner / language integration
- **HIVM binary compiles `.vi` via Vine compiler in-process** (selected): adds `vine` dependency to hivm; accepts `.iv` unchanged. Root auto-loaded from workspace root; `--lib` loads extra modules (`hivm/hivm`, `renderer.vi`); uses default `main` entrypoint. `platform::all` registered in hivm so Vine IO works for diagnostics; headless runs on main thread, window mode spawns worker thread as before.
- **Run Vine renderer through vine CLI/Ivm only** (rejected): vine CLI doesn't register HIVM Surface/Display extrinsics, so cannot use the presenter/headless path; needed integration in hivm.
- **Ivy-only renderer** (fallback considered, not needed): raw Ivy could call the same ExtFns without Vine compiler integration, but Vine code is required/cleaner for RenderWare-shaped layer and rasterizer; only `hivm` binary needed a small Vine compile path.
- **CLI args via `root:io:args`** (open): current hivm passes empty args list; scene selection via separate tiny wrapper files (`scene1.vi` etc) rather than configurable const/args. Could add `--config` passthrough later.

### Other findings / constraints
- Headless testing works without X/minifb: worker writes screenshot on each present completion; `wait_present` ensures file exists before process exit; `--screenshot` path should be writable; TGA 24-bit top-left is simple and PIL/ImageMagick-readable. PPM P6 supported for `.ppm`.
- Double buffering observation: because present copies rather than flips, two surfaces are truly independent; async tokens queue FIFO on worker, final screenshot is last presented frame; no surface corruption; zero-copy swap would need ownership-return API.
- `Array[N32]`/`Array[F32]` local buffers in Vine are copyable (Fork/Drop) and built with `Array::new`, but updating via `.at(i).assume().* = v` / `.get(i).assume()` dominates runtime and heap churn; worth quantifying against a future Buffer/Blob primitive (`slop/MEMORY.md`).
- All current HIVM host-side table storage is still host Rust (not hardware DRAM/MMU); ExtVal payload 45 bits comfortably holds 32-bit handle; `COPY=false` triggers IVM error flags on raw copy/erase which is useful for testing.
- `hivm/examples/checkerboard.iv` was already stale before this experiment (referenced old `hivm:display:frame:*` extrinsics); not updated, new usage lives in experiment `.vi` files + `smoke.vi`.
- Verification: `cargo test -q -p hivm` (2 table tests), smoke program (`smoke.vi`, checks all ops/errors/retake), three scene runs writing valid 160x120 non-blank screenshots with checksums printed; release timings ~0.87s/1.40s/1.17s, debug ~8-14s.

## Canonical benchmark result: vine-city-bench-v1 (Dec 2026)

The experiment now reproduces `vine-city/testbench/scene.json` and passes `check_output.py` with **zero differing pixels**.

- **Implementation path:** `vine-city/experiments/surface-display/renderer.vi` adds `build_canonical_scene()` (18 triangles from `scene.json`, each an `Atomic` with `Material::flat_unlit(color, cull=false)` so exact RGB colours, cull off, no lighting/vertex colour interpolation) and `render_bench(&io, 6)` (1 warm-up + 5 timed frames into the same `Surface`, then one final sync `present` to `bench/out.ppm`).
- **Convention fixes needed to match the reference:**
  - Camera: OpenGL `look_at(eye=(0,1.8,6.5), target=(0,0.2,0), up=(0,1,0))`, perspective with `focal = 1/tan(55°/2) = 1.920982126971166`, aspect `192/144`, near `0.5`, far `100`, screen y flip, NDC depth `0.5*ndc.z+0.5`.
  - Clear depth changed from `10.0` to canonical `1.0`; depth test is strict `z < depth` with write.
  - Flat material was split into `lit: Bool`: existing scene1/2/3 retain lit flat shading, canonical bench uses `flat_unlit` exact RGB. `Material::flat_unlit` is also useful for RenderWare `rwMATERIAL` without lighting.
  - Triangle orientation fix for the canonical/reference contract: when signed screen area is negative, swap vertex 0 and vertex 2 (same convention as `render_reference.py`); barycentric weights computed directly from the three edge functions rather than `1 - w0 - w1`; degenerate threshold `1e-12`. Existing scene screenshots remain byte-identical after this change.
  - `Raster::clear` calls the bulk `Surface::clear` op; frames also initialize their local color buffer to clear color and upload every pixel via 16-pixel `write_span` spans, with the final frame presented via Display to P6 PPM (`--screenshot bench/out.ppm`).
- **Host timing/stats harness:** added `hivm/src/bench.rs` with `hivm:bench:begin(frame) -> gate(0)` and `hivm:bench:end(frame, flush_status) -> next_frame`. The begin result is XORed into the frame clear colour and the end result becomes the next loop frame id, so data dependence starts/stops the host `Instant` timer around the actual Vine clear/rasterize/flush work and serializes frames. `hivm` CLI gained `--bench-raw <json>` writing per-frame host timings + IVM `Stats` (interactions/extrinsics/heap) for the full normalized run; `bench/run_bench.py` runs release hivm, runs `check_output.py`, writes PNG preview, and assembles `bench/bench.json`.
- **Verification metrics (`check_output.py --json`):** `ok: true`, width 192 height 144, pixels 27648, `mean_abs_channel: 0.0`, `max_channel_diff: 0`, `pct_pixels_any_diff: 0.0`, `pct_pixels_diff_gt2: 0.0`, `pct_pixels_diff_gt8: 0.0`, `nonbg_candidate: 13062`, `nonbg_golden: 13062`, `nonbg_relative_error: 0.0`, `dominant_colors_missing: []`.
- **Benchmark numbers (release, latest run):** `render_ms_per_frame = [1141.389, 1131.529, 1142.204, 1133.311, 1132.820]`, median `1133.311 ms`, mean `1136.251 ms`, total timed `5681.253 ms`, warm-up frame `1211.982 ms`, `total_wall_ms = 7282.243`, `setup_or_compile_ms = 353.351`. IVM stats for the full run (all 6 frames + final present/screenshot + epilogue): `interactions_total = 227,041,200`, `extrinsic_interactions = 67,756,563`, `heap_peak_bytes = 55,316,432` (~52.7 MiB), breakdown annihilate 95,369,239 / commute 40,802 / copy 35,835,202 / erase 10,488,073 / graft 17,551,321 / extrinsic 67,756,563. Surface: 1 handle created/released; 1,728 bulk `write_span` spans/frame (10,368 across 6 frames); 1 final synchronous present.
- **Findings:**
  - Exact pixel parity is achievable with the reference conventions in F32 (no double-precision camera/barycentric needed for this scene; checker also tolerates edge differences, but implementation matched exactly).
  - Canonical 192x144 costs ~1.13 s/frame in release (single core IVM), ~37.8 M interactions/frame, ~11.3 M extrinsics/frame; nearly all cost is local `Array` tree indexing for depth/colour and per-pixel edge/float arithmetic over bbox pixels (including full-screen floor triangles with cull none). This is a strong motivation for a Buffer/Blob primitive or mapped fast path (`slop/MEMORY.md`) and possibly tile binning.
  - Clear+full-frame upload (1 host clear + 1,728 span calls/frame) is negligible compared to rasterization; bulk span boundary is not the bottleneck at this resolution.
  - Host timing extrinsics must be data-dependent on the render work; the same linear-ordering lesson as capability handles. Begin/end gate via clear color XOR and next-frame id works reliably; without it the net could schedule timer calls early/late.
- **Reproduce:** `python3 vine-city/experiments/surface-display/bench/run_bench.py` (builds release hivm, renders `bench/out.ppm`, verifies, writes `bench/bench.json` + `bench/preview.png`). Direct hivm invocation is in `bench.json.command`. Committed files under `vine-city/experiments/surface-display/bench/` and `hivm/src/bench.rs`; `vine-city/testbench/` untouched.
