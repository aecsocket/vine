# LIBRW_CAPS — kernel/HIVM capability + async IO boundary

Branch: `exp/librw-caps` (based on `9f7f34a9`).
Status: **implemented and verified** for the host/HIVM simulation layer.
Integration follow-up (`exp/librw-caps2`, base `d7c283bc`): **RenderWare
capability adapters + core-parser→renderer→Display scene path implemented and
verified** (see "Integration with RenderWare / Vine City" below).
Third-wave follow-up (`exp/librw-caps3`, base `fd48cb6e`): **replaces the
minimal bridge with the real `#librw::scene` Infernus+wheels load/draw, full
Asset-cap scene loading, and RGBA target/destination-alpha Display path**
(see "Full-scene capability integration (caps3)" below).
Related notes: `slop/HANDOFF.md` (authoritative architecture decisions),
`slop/DISPLAY.md` (Surface/Display capability split), `slop/MEMORY.md`
(Buffer/Blob/Shared lifetime history).

## Goal

Give Vine City / RenderWare a capability and IO boundary that matches the
authoritative architecture answers in `slop/HANDOFF.md`:

- renderer/game code never receives raw `&IO`;
- the kernel/HIVM takes `&IO`, mints scoped linear capabilities, and passes
  them to game/library code;
- capabilities are linear ExtVals (`COPY = false`) with generation/stale
  checking, so duplication/erasure is rejected and released handles fail
  safely;
- input/IO queues use a generic bounded ring abstraction, used by timestamped
  keyboard/mouse events and available for future audio/asset streams;
- frame timing / acquire-next-frame / IO completion use unresolved inet wires
  resolved by an event interaction, not blocking host Condvar loops.

## Implemented files

- `hivm/src/caps.rs` — Rust host extrinsics, capability tables, generic
  `Ring<T>`, promise/clock wire resolution, Rust unit tests.
- `hivm/hivm/caps/caps.vi` — Vine API wrappers:
  `Asset`, `Ring`, `Input`/`Keyboard`/`Mouse`, `Clock`,
  `Promise`/`PromiseResolver`/`PromiseAwaiter`.
- `vine-city/kernel/kernel.vi` — kernel capability wrapper. Only this module
  and the kernel entry point take `&IO`; it mints `Asset`, existing
  `Display`/`Surface`, `Input`, `Clock`, and `Promise` capabilities.
- `vine-city/experiments/librw-caps/main.vi` — kernel entry point: takes
  `&IO`, checks asset-root denial, mints caps, calls `consumer::run(caps...)`.
- `vine-city/experiments/librw-caps/consumer.vi` — consumer library with **no
  `&IO` parameter anywhere**; verifies all capability behaviors.
- `vine-city/experiments/librw-caps/unresolved.vi` — negative test: waiting on
  an unresolved frame wire without a tick must not run the continuation.
- `vine-city/experiments/librw-caps/fork_cap.vi` — negative compile test:
  linear `Asset` has no `Fork` impl (`cannot find impl of trait Fork[Asset]`).
- `vine-city/experiments/librw-caps/{README.md,run_tests.sh}` — reproduction.
- Minimal registration edits only: `hivm/src/lib.rs` (`pub mod caps`),
  `hivm/src/main.rs` (register `caps::extrinsics()` in headless and window
  runners), `hivm/hivm/hivm.vi` (`pub mod caps`). No changes to
  `hivm/src/buffer.rs`, `hivm/hivm/buffer/buffer.vi`, or
  `vine-city/librw/**`; no changes to `ivm/**` were required.

## Capability model and API

All capability handles are `(slot, generation)` values packed into the 45-bit
ExtVal payload. Every handle type implements `ExtTyCastStatic` with
`COPY = false`, so IVM's existing linear interaction rules flag accidental
dup/erase (`ext_copy` / `ext_erase`). Operations validate slot generation and
kind; releasing/consuming a capability bumps the slot generation and invalidates
stale handles (`ERR_STALE`/`ERR_BAD_HANDLE`). Capacity is 4096 slots per table
in this prototype.

Error codes (`hivm/src/caps.rs`, mirrored in `caps.vi`):
`ERR_OK=0`, `ERR_BAD_HANDLE=1`, `ERR_STALE=2`, `ERR_BAD_PARAMS=3`,
`ERR_NOT_FOUND=4`, `ERR_IO=5`, `ERR_FULL=6`, `ERR_EMPTY=7`, `ERR_DENIED=8`.

### Kernel minting extrinsics (take `&IO`)

- `hivm:caps:asset:open(io, path) -> Result<Asset, N32>` — resolves `path`
  under `VINE_ASSET_ROOT` (default `vine-city/references/gtavc`), rejects
  absolute paths, `..` components, and canonical escapes via symlinks, and
  opens the file read-only. Only this open is privileged; `Asset` has no write
  operations.
- Existing display capabilities are preserved as-is and minted through the
  kernel wrapper: `#hivm::display::Display::take(&io)` and
  `#hivm::display::surface::Surface::create(&io, ...)`. `Surface` remains a
  linear render-target capability; `Display` remains the linear presenter.
- `hivm:caps:input:take(io) -> Result<Input, N32>` — coarse input grant.
- `hivm:caps:clock:take(io) -> Result<Clock, N32>` — frame clock/tick source.
- `hivm:caps:promise:new(io) -> Result<Promise, N32>` — generic linear
  one-shot promise cell.

### Capability operations

- `Asset`: `len()`, `read(offset, len) -> List[N32]` (byte values, bounded
  range, read-only), `release()`. Host reads file ranges with seek/read under
  the caps table mutex.
- `Input::split(self, capacity) -> (Result<Keyboard>, Result<Mouse>)`: consumes
  the linear `Input` grant and mints two distinct linear device capabilities;
  each owns a bounded `Ring<InputEvent>` with `overwrite = true` (oldest event
  evicted on overflow, overruns/dropped counters retained).
- `Keyboard`/`Mouse`: `inject(timestamp, kind, code, value)` (host/silicon
  event-source simulation), `pop() -> Result<List[N32], N32>` (`[timestamp,
  kind, code, value]`), `len`, `capacity`, `overruns`, `dropped`, `release`.
- `Ring`: `create(capacity, overwrite)`, `push(value)`, `pop()`, `len`,
  `capacity`, `overruns`, `dropped`, `release`. `overwrite == 0` rejects full
  pushes with `ERR_FULL`; `overwrite != 0` drops oldest and returns Ok. Both
  count overruns. Used by input rings and exposed generically for future
  audio/stream IO.
- `Clock`: `next_frame(&self) -> Result<PromiseAwaiter, N32>`, `tick(&self) ->
  Result<N32, N32>` (advances frame and resolves due frame cells, returning the
  new frame number), `frame(&self)`, `release()`.
- `Promise::split(self) -> (Result<PromiseResolver>, Result<PromiseAwaiter>)`.
  `PromiseResolver::resolve(self, value)` and `PromiseAwaiter::wait(self) ->
  Result<N32, N32>` implement the async completion primitive.

## Async frame timing / promise wire mechanism

No IVM change was needed. A host extrinsic already receives the interaction
net's output `Wire`s (`ExtFn` manual signature
`Fn(&mut Runtime, [ExtVal; I], [Wire; O])`). The caps layer uses that directly:

1. `PromiseAwaiter::wait` validates/consumes the linear awaiter under the caps
   mutex. If the cell already has a value, it immediately links the output
   wire to an encoded `Result::Ok(value)`. If pending, it records the raw
   `Addr` of the output `Wire` in the cell and returns **without linking the
   wire**. Downstream interactions depending on that wire are therefore never
   queued; the net simply leaves the future unresolved.
2. `PromiseResolver::resolve` (or `Clock::tick` for frame cells) sets the cell
   value. If a waiter wire was registered, it reconstructs `Wire::from_addr`
   and calls `rt.link_wire(wire, Port::new_ext_val(encoded_result))` from the
   resolving interaction. That atomically fulfills the wire and wakes the
   downstream interaction in the current runtime/net, with no blocking host
   loop, thread, or Condvar.
3. `Clock::next_frame` creates a pending cell targeting `frame + 1` and returns
   its linear awaiter. `Clock::tick` increments the frame and resolves all due
   cells with that frame number. Ordering of `next_frame` before `tick` is
   enforced by linear threading of the `Clock` handle through `&self` calls.
4. Resolution-before-wait is also supported: the value is stored in the cell
   and a later `wait` returns it immediately. The Rust unit tests cover both
   orders; `unresolved.vi` proves a pending waiter never runs without
   resolution.

## Mapping to authoritative architecture decisions

1. **Inets as async runtime**: promise/frame wait leaves the output wire
   dangling; resolve/tick links it. No Condvar/host future loop added in the
   caps layer. (Legacy `display::present_async` still uses its old Condvar
   completion token; left untouched because `display.rs` is outside this
   change and preserved as-is.)
2. **Split `&IO` into capabilities**: only `hivm/src/caps.rs` minting
   extrinsics and `vine-city/kernel/kernel.vi` / kernel `main` see `&IO`.
   `consumer.vi` has no `&IO`; it receives `Asset`, `Display`/`Surface`,
   `Keyboard`/`Mouse`, `Clock`, `Promise`.
3. **Swappable linear surface**: existing linear `Surface`/`Display` are
   preserved and kernel-minted. No row-major layout or tiling policy is baked
   into capabilities or the consumer/RenderWare boundary; the caps layer is
   generic IO wrappers.
4. **Shared/Blob lifetime**: capabilities are linear handles with explicit
   release/consume and generation invalidation; no VM atomic refcount hooks.
   `Buffer`/`Blob` semantics remain in their own module.
5. **No thread assumptions**: caps do not assume worker count; tests pass with
   `--workers 1` and `--workers 16`.
6. **No hardware acceleration**: host layer only does generic file IO, ring
   storage, capability bookkeeping, and wire linking; no raster/tile/GPU
   semantics in Rust.
7. **Refs allowed, no shared mutable aliasing**: linear ownership + explicit
   split (`Input`, `Promise`); no copyable/forkable capability handles or
   `Arc<Mutex<...>>` over render state. The host caps table mutex only guards
   capability metadata/queues.
8. **No process/domain model**: no protection domains or process abstraction.
9. **RenderWare is a library**: kernel mints caps; consumer library consumes
   them as ordinary function parameters.
10. **Ring buffers abstract**: generic `Ring<T>` in Rust / `Ring` capability in
    Vine; input devices use it internally, API is capacity/overwrite-agnostic.

## Verification

Commands run from worktree root (release `hivm`):

```sh
cargo build -q --release --bin hivm
cargo test -q -p hivm -p ivm
./vine-city/experiments/librw-caps/run_tests.sh

./target/release/hivm vine-city/experiments/librw-caps/main.vi \
  --lib hivm/hivm --lib vine-city/kernel \
  --lib consumer=vine-city/experiments/librw-caps/consumer.vi \
  --headless --width 64 --height 48 --workers 16
```

Evidence (release, 16 workers; same with workers=1):

```
librw-caps: rooted=true ok=true asset_len=122880 dff=true display=64x48 checksum=1400734473 key_overruns=2 key_popped=6 mouse_overruns=0 mouse_popped=3 ring=true frame=1,2 tick=2 promise=1234
```

Negative tests:

- `unresolved.vi` (await pending frame with no tick): exits 1 with
  `Error: the net did not return its IO handle` and no consumer output line
  (`unresolved: consumer ran ...` is never printed), proving the dependent
  interaction stays pending until resolution.
- `fork_cap.vi`: compile fails with
  `error: cannot find impl of trait Fork[Asset]`.
- Rust unit tests in `hivm/src/caps.rs`: ring reject/overwrite wrap and
  overflow behavior; capability generation/stale ops fail; device ring
  overrun/pop; clock pending frame resolves on tick; promise split
  resolve-before-await and await-before-resolve wire handoff; and a direct IVM
  runtime test that a `dup` combinator (Comb label 1) interacting with a
  capability ExtVal sets `flags.ext_copy` (linear enforcement error).

The experiment `run_tests.sh` builds release `hivm`, runs `cargo test -p hivm
-p ivm`, runs the positive 16-worker example, and checks both negative tests.

## Alternatives considered

### Capability representation
- **Linear ExtVal `(slot, generation)` table handle (selected)**: cheap
  validation, explicit stale failure, works with current IVM `COPY=false`
  rules and no VM hooks; slots are host metadata.
- **Host `Boxed`/raw pointer ExtVal**: rejected as prototype-only; no
  validation/stale checking, embeds host pointer, unsafe on hardware.
- **Copyable table handle with refcount hooks**: rejected; current IVM has no
  copy/erase callbacks, and user decision #4 forbids VM atomic refcount hooks.
- **Pure language/module discipline with raw `&IO`**: rejected; game code must
  not receive raw IO authority and `$ivy` is an escape hatch.

### Kernel minting / Display
- **Preserve existing `Display` + `Surface` and mint via kernel wrapper
  (selected)**: keeps existing linear render-target/presenter split, avoids
  duplicating display semantics, and makes only kernel call `take`/`create`.
- **New `caps::Display` host table duplicating display authority**: rejected
  for now; would fork display state and require wrapping/reimplementing
  surface presentation.
- **Pass raw `Display`/`Surface` creation to game**: rejected; `Surface::create`
  currently takes `&IO`, so kernel wrapper creates/mints the surface and gives
  only capabilities to the consumer. Future work can add a surface-allocation
  capability if RenderWare needs to allocate render targets dynamically.

### Async promise / frame timing
- **Host Condvar/thread frame loop or `present_async` wait**: rejected for new
  frame timing; violates inet-as-async-runtime rule and blocks host workers.
- **ExtFn returns a `Wire` directly**: checked; not needed / not supported as a
  return value, but manual ExtFns receive output `Wire`s and can delay linking
  them. Selected implementation stores the output wire `Addr` in a host cell
  and links it when resolve/tick runs; no IVM changes.
- **Promise as a single linear handle with `resolve`/`wait`**: rejected;
  producer and consumer need distinct authority, so split into linear
  `PromiseResolver` and `PromiseAwaiter` (`Promise::split`).
- **Clock split into independent `Ticker` and `FrameClock` capabilities**:
  considered and deferred. Two independent linear handles let `tick` fire
  before `next_frame` in the interaction net, creating a schedule-dependent
  missed frame unless an explicit linear arm token is passed. A single linear
  `Clock` with both operations gives deterministic dataflow ordering for this
  prototype; a future split design should add an explicit linear tick/arm
  handoff (e.g. compositor-held ticker + framed handoff token).
- **Externally resolved promises from OS/silicon threads**: deferred. Linking
  from outside the current normalize run needs a host event loop/wakeup
  extension in IVM; current tests resolve from within the net (resolver/tick
  extrinsic). Not needed for the in-net test but noted for real host IO
  completion.

### Ring buffers
- **Fixed `VecDeque` only, no generic API**: rejected; input uses the same
  `Ring<T>` generic type/API that future audio/asset streams can use.
- **Overwrite vs reject**: both implemented; input device rings use overwrite
  oldest (keeps latest events, tracks dropped/overruns); generic `Ring`
  exposes both policies for tests/future IO.
- **Typed event ring vs generic u32 ring capability**: Input uses typed
  `Ring<InputEvent>` internally; the generic `Ring` capability stores u32
  words to stay layout-agnostic for future streams.
- **Per-event host-write API vs ring-backed poll**: chose bounded ring with
  explicit `inject` (host/silicon source simulation) and `pop`; can later hide
  injection behind an interrupt/device capability.

### Asset access
- **Eager load whole file into memory**: rejected for arbitrary GTA assets
  (large IMG files); implementation opens a read-only file and reads bounded
  ranges. For small test fixtures and existing parsers a range read returns a
  `List[N32]` of bytes.
- **Allow absolute/`..` paths**: rejected; canonicalized under asset root with
  lexical and canonical containment checks. `Asset` has no write ops.
- **Buffered/streaming Asset via Ring**: deferred; the generic ring API is
  available for a future `Asset::read_into` / stream service without changing
  capability semantics.

## Limitations / open questions

- Capability tables use a single host `Mutex<CapsTable>`; fine for prototype,
  but if asset reads/input injection become hot or concurrent, per-capability
  state/sharding is needed (still no shared mutable render state).
- Promise cells are pinned for the caps runtime lifetime (no reclamation of
  resolved cells/max cell cap); explicit `<T>` Shared/lifetime semantics for
  future assets/blobs remain separate work in `MEMORY.md`.
- `Clock` is a single capability with both request/tick for deterministic
  ordering; splitting producer/consumer clock authority requires an explicit
  linear handoff token (open design).
- Host runtime `normalize` ends when no active pairs remain. A promise resolved
  by an external host/silicon event would need an IVM idle/wakeup event loop
  extension; current frame tick/resolve happens through in-net extrinsics.
- Asset file open/read uses synchronous host file IO (no blocking loop, but not
  yet represented as an async completion wire); future IO completion should
  reuse the same promise/dangling-wire primitive.
- Existing `display::present_async`/`wait_present` still uses a Condvar token
  host path; migrating it to promise/wire completion is left as follow-up
  because this task preserves the existing Display/Surface files.
- Safe Vine cannot construct a stale capability handle directly (linear
  consume/release prevents reuse); stale ops/generation behavior is covered by
  Rust host table tests, while linear duplication enforcement is covered by
  compile-time `Fork` rejection and the direct IVM `ext_copy` unit test.
- `unresolved.vi` reports `no_io` plus `vicious` from the incomplete net; this
  is expected for a deliberately unresolved test, not a capability failure.

---

# Integration with RenderWare / Vine City (`exp/librw-caps2`, base `d7c283bc`)

Status: **implemented and verified**. This closes the library-side part of
gap #6 in `slop/LIBRW_INTEGRATION.md`: RenderWare / Vine City consumers now
receive kernel-minted capabilities (`Asset`, `Display`/`Surface`, `Input`
keyboard/mouse, `Clock`, `Promise`) and never raw `&IO`; an end-to-end scene
runs asset cap → core DFF/TXD parser → renderer → Display present.

## New integration files (minimal diffs)

New library-side adapters under `vine-city/librw/caps/` (only root
`vine-city/librw/librw.vi` adds `pub mod caps;`; no existing librw render/
stream/geometry/etc. module was modified):

- `asset.vi` — generic `Asset` capability byte-source adapter:
  - `byte_len(&Asset)`, `read_span(&Asset, offset, len)` (bounded streaming
    window), `read_into(&Asset, &Buffer, total_len)` (chunks of `CHUNK_BYTES =
    65536`, packs little-endian u32 words with `Buffer::write_u32s`),
    `read_all(&Asset) -> Result[Buffer, N32]`,
    `read_all_and_release(Asset)`.
  - Validates `total_len <= asset.len()` / buffer word capacity, maps asset
    errors through (`ERR_STALE=2`, bounds `ERR_BAD_PARAMS=3`, `ERR_NOT_FOUND=4`,
    `ERR_IO=5`, `ERR_DENIED=8`) and adapter-local `ERR_ALLOC=100` /
    `ERR_WRITE=101`. Buffer `byte_len()` is word-rounded; callers pass the
    exact `Asset::len()` to stream parsers.
  - No `&IO` and no host path parameter; asset root/policy remains in
    `hivm/src/caps.rs` `ensure_root_clean` (`VINE_ASSET_ROOT` or default
    `vine-city/references/gtavc`; lexical + canonical containment).
- `present.vi` — capability based Display/present:
  - `upload_buffer(&Buffer, &Surface, w, h, format)` validates surface
    dimensions/format (`Surface::format_rgb888`), buffer word count, then
    uploads rows via coarse 16-pixel `Surface::write_span` calls using
    `Buffer::read_u32s` (one span per 16 pixels). Supports
    `FORMAT_RGB888 = 0` (`0x00RRGGBB`, renderer target layout) and
    `FORMAT_RGBA8888 = 1` (RenderWare RGBA word `0xAABBGGRR`, converted to
    RGB888).
  - `present_buffer(&Display, &Surface, &Buffer, w, h, format)` uploads then
    calls `Display::present(&surface)`; `present_surface` presents an existing
    Surface. Reuses the existing kernel-minted `Display` + linear `Surface`
    capabilities; no new host display table or duplicate authority.
- `frame.vi` — `await_next_frame(&Clock) -> Result[N32, N32]`:
  `Clock::next_frame()` → `PromiseAwaiter::wait()` (leaves result wire
  dangling) → `Clock::tick()` (links the stored wire) → consume resolved
  frame. Draw/present work after this call is gated on the resolved frame
  value; no blocking host frame loop, Condvar, thread, or VM atomic.
  `current_frame(&Clock)` reads the counter.
- `input.vi` — `InputState { yaw, events, turns, last_code, overruns,
  dropped }`, `poll_key(&Keyboard, &InputState)` consumes at most one queued
  timestamped event per frame via abstract `Keyboard::pop()`, maps Left/Right
  keys to yaw changes, and reads overruns/dropped counters.
  `drain_keys` is a bounded drain helper. The ring's storage/capacity policy
  is not assumed by the library.
- `vine-city/kernel/kernel.vi` — existing mints plus fallible
  `try_take_display`, `try_create_surface(io, w, h, format)`,
  `try_take_input`, `try_take_clock`, `try_new_promise` helpers. Only kernel
  code accepts `&IO`.
- `hivm/src/caps.rs` — added host test
  `asset_policy_bounds_and_stale_rejection`: deterministic temp-file asset
  bounds/read errors, release → stale reads/release, and root policy checks
  (`../Cargo.toml`, absolute path denied; missing asset not found) when the
  default root exists. No capability production semantics changed.

Experiment `vine-city/experiments/librw-caps-scene/`:

- `main.vi` — kernel entry point (only `&IO` in the experiment). Checks
  parent traversal / absolute / missing asset policy, opens `extracted/
  infernus.dff` and `extracted/infernus.txd` as `Asset` caps, mints
  `Display` + `Surface` sized 320×240 from display params, `Input` split into
  capacity-2 `Keyboard`/`Mouse` rings, injects 3 right-arrow key events (1
  overrun/dropped observed), mints `Clock` and `Promise`, calls
  `consumer::run(caps...)`.
- `consumer.vi` — library with **no `&IO` parameter**. Splits `Promise`, calls
  `awaiter.wait()` to leave a pending wire, reads both assets through `Asset`
  caps into linear `Buffer`s, resolves the promise with total bytes read to
  link/wake it, releases the asset caps, parses via `core_scene`, runs two
  frames: each frame `frame::await_next_frame(&clock)` gates draw, consumes
  one key via `input::poll_key` (yaw animation), renders 320×240 through
  `#librw::render::Device`/`draw_world_two_pass`, uploads/presents via
  `present::present_buffer` (Formats `FORMAT_RGB888`), records surface
  checksum, then releases color/depth/stencil buffers and keyboard/mouse/
  clock/surface/display caps.
- `core_scene.vi` — experiment-local minimal core→render bridge: core
  `#librw::texture::parse_txd/decode_level`, `#librw::clump::parse_clump/
  filter_visible_atomics/frame_ltm/compute_bounds`, geometry/material
  conversion into `#librw::render::{Texture, Geometry, Material, Atomic}`.
- `negative_missing.vi` — kernel policy negative (`missing=4`, `parent=8`,
  `absolute=8`).
- `fork_cap.vi` — compile-negative test:
  `error: cannot find impl of trait \`Fork[Asset]\``.
- `run_tests.py` — builds release hivm, runs 16-worker scene run with
  `--headless --width 320 --height 240 --screenshot out/frame.ppm --bench-raw
  out/raw.json`, validates stdout fields, recomputes FNV-1a over screenshot
  `0x00RRGGBB` words and requires it to equal reported surface checksum,
  checks non-empty render/dimensions, runs both negatives, strips comments
  and asserts `&IO` and `from_file` do not occur in library-side files
  (`librw/caps/*.vi`, `consumer.vi`, `core_scene.vi`), then runs host
  `cargo test -q -p hivm -p ivm --release`.

## Integration verification evidence (workers=16)

Command:

```sh
python3 vine-city/experiments/librw-caps-scene/run_tests.py --workers 16
```

Positive run (also in `experiments/librw-caps-scene/out/run.log`):

```
librw-caps-scene: parent_denied=true abs_denied=true missing_err=4 ok=true
display=320x240 asset_bytes=176128 ready_bytes=176128 textures=5 geometries=12
atomics=6 source_frames=27 verts=2429 tris=1915 mats=41 frames=2 ticks=2
first_tick=1 last_tick=2 input_events=2 input_turns=2 overruns=1 dropped=1
render_tris=3236 render_pixels=44056 present_ok=true checksum=3097176948
```

Evidence artifacts committed under
`vine-city/experiments/librw-caps-scene/out/`:

- `frame.ppm` — headless Display screenshot of final presented frame,
  320×240 P6, 230415 bytes; FNV-1a over `0x00RRGGBB` words = `3097176948`
  (exactly matches reported `Surface::checksum`), 11494 non-clear pixels,
  1104 unique colors (Infernus DFF/TXD from core parser rendered textured and
  rotated by the queued input events).
- `run.log` — positive run, negative policy output, fork compile error.
- `raw.json` — host stats from `--workers 16`: 16 spawned/16 used workers,
  407,274,471 interactions / 105,270,786 extrinsic, heap peak 297,815,584
  bytes, setup/compile 990 ms, normalize wall 7531 ms, process wall 8534 ms.
- `verification.json` — all checks (`17/17` including host cargo tests)
  `ok=true`, report fields, PPM stats/checksum.

Negative checks observed:

- `negative_missing.vi`: `librw-caps-scene-negative: missing=4 parent=8 absolute=8`.
- `fork_cap.vi`: exit 1 with ``cannot find impl of trait `Fork[Asset]` ``.
- Host unit tests: `cargo test -q -p hivm -p ivm --release` 12 tests pass
  (including new asset bounds/policy/stale test and existing linear `ext_copy`
  IVM rejection).
- Existing `./vine-city/experiments/librw-caps/run_tests.sh` still passes
  (asset/display/input/ring/clock/promise + unresolved/fork negatives).

## Integration alternatives considered

### Asset boundary
- **Chunked Asset cap → linear Buffer adapter (selected)**: reuses existing
  RenderWare stream/core parsers unchanged; reads bounded 64 KiB windows and
  honors bounds/stale/policy; no raw path in library. For current GTA fixture
  (DFF 122880 B, TXD 53248 B) one contiguous buffer is simple and sufficient.
- **Streaming `Asset` callback/Ring consumer directly in stream layer
  (deferred)**: would avoid whole-file buffers for large assets (e.g. IMG) and
  let `Ring` carry byte windows, but requires changing core stream readers
  (owned by core subsystem) and a chunk-cache abstraction. Adapter already
  exposes `read_span`/`read_into` as the building block.
- **Host `Buffer::from_file` or kernel path string (rejected)**: bypasses
  capability policy and violates "no host filesystem path/&IO to library";
  boundary test rejects `from_file` in library files.
- **Host preloads assets into Blob before consumer (rejected for now)**:
  would keep library pure but moves parse/asset authority into host/kernel and
  loses explicit `Asset` capability read ownership tests; future immutable
  `AssetBlob` capability could be explored for shared read-only fan-out.

### Display/present
- **Reuse `Display` + linear `Surface`; upload Buffer via `write_span` spans
  then present (selected)**: no new display authority/state; no edits to
  `display.rs`; keeps renderer output generic linear RGB888 Buffer and
  surface layout behind capability ops; supports RGB888/RGBA8888 conversion in
  one adapter.
- **New host `surface:upload_buffer` / `caps::Display` table (deferred)**:
  could cut 4800 `read_u32s` + 4800 `write_span` interactions/frame to one
  bulk op, but touches host display/buffer owned elsewhere and bakes a
  row-major linear upload primitive rather than keeping coarse surface ops
  swappable for tiled/page-flip scanout. Good follow-up if display upload
  becomes hot; keep behind capability API.
- **Renderer writes directly into Surface via write_span (rejected)**: would
  couple `#librw::render` to Surface capability and prevent offline Buffer
  export/testing; current Buffer→adapter→Surface keeps RenderWare generic and
  surface abstract.
- **New `Display` wrapper / async present promise (deferred)**: existing
  `display.present_async` still uses legacy host token/Condvar completion;
  replacing with promise wire requires IVM external wakeup/event-loop work
  (already listed as open in original caps layer).

### Clock / Promise / Input loop
- **Clock `next_frame` pending wire + tick helper, promise gate for asset
  ready, abstract keyboard ring poll per frame (selected)**: demonstrates all
  four async/IO capabilities end-to-end; only in-net extrinsic links resolve
  wires, no blocking host loop or threads. Input ring capacity/overrun policy
  is a kernel mint parameter (`split(2)`), consumer only pops.
- **Explicit consumer call to `clock.next_frame().wait()` separated from tick
  (considered)**: helper keeps contract in one documented place and
  preserves same wire ordering; existing `librw-caps/unresolved.vi` covers the
  no-tick hanging-wire negative at raw caps level.
- **Host blocking frame loop/Condvar (rejected)**: violates authoritative
  inet-async-runtime decision.
- **Generic Ring capability in demo (not added)**: input device ring already
  uses generic `Ring<T>` internally; generic `Ring` capability remains tested
  in original `librw-caps` experiment. Adding another ring here would not
  exercise a new path.
- **Real OS event source / interrupt cap (deferred)**: kernel entry injects
  simulated events; actual host/silicon event integration would need an
  IVM idle/wakeup event source.

### Scene/core integration
- **Experiment-local `core_scene.vi` bridge using core `#librw::clump`/
  `texture`/`raster`/`geometry`/`material` → `render` (selected)**: proves real
  core parser output feeds renderer via caps without duplicating W2 shared
  `librw/scene` or reusing old `mesh_lib`; only experiment-owned file.
- **Use old `mesh_lib` path from `librw-render/infernus.vi` (rejected)**:
  would bypass the new core parser and not demonstrate core→renderer caps
  integration.
- **Wait for shared `librw/scene` / Infernus+wheels preprocessing (deferred)**:
  full W2 scene module owns wheels merge, real mip chains, BinMesh/plugins;
  this experiment intentionally keeps minimal adapter (Infernus only) to
  isolate capability plumbing. Canonical synthetic scene was fallback only if
  core parser failed; core Infernus parse/render worked so not needed.
- **One frame vs two frames (selected two)**: two clock ticks and two queued
  input events demonstrate state change across frames and ring overrun/drop;
  rendered pixel stats/checksum differ in state (final rotated view).

## Integration limitations / open questions

- `core_scene.vi` decodes level 0 and generates box mip chains
  (`render::texture_with_mipmaps`) rather than decoding every core TXD mip
  level; no wheel pair/preprocessing, no plugin/MatFX/skin/BinMesh native
  conversion, no DFF lights/cameras from core clump. Infernus-only visual
  differs from corrected wheels screenshot; shared `librw/scene` (W2) remains
  owner of full scene parity.
- Present adapter uses synchronous `Display::present` (existing legacy host
  token wait inside display.rs, untouched/owned elsewhere). Frame timing itself
  is pure inet promise wires; no host frame loop. Present completion is not
  yet wired to a Promise capability.
- Buffer→Surface upload cost is 2 interface calls per 16-pixel span (4800
  `read_u32s` + 4800 `write_span` per 320×240 frame); render wall time
  dominates but a coarse bulk upload cap is the obvious optimization.
- Asset capability reads remain synchronous host file IO under the caps table
  mutex; no async read-completion wire/promise. Whole asset is buffered into a
  `Buffer` before parsing; `read_span`/`read_into` enable future partial
  streaming adapters and ring-backed IO.
- Keyboard events are kernel-injected simulation; no real OS/keyboard source
  or mouse state animation is wired (mouse cap is threaded through and
  released only).
- Stale capability handles cannot be forged in safe Vine (linear consume),
  so stale asset rejection is covered by deterministic Rust host test; compile
  negative covers linear fork rejection; runtime missing/policy denial covers
  kernel path policy.
- Two frames render sequentially in one Vine task; `--workers 16` is host
  scheduling only and this demo does not tile/parallelize frame rendering.
- Headless `--screenshot` writes each presented frame to the same path
  (final frame evidence); display/CLI path policy stays outside library code.

---

# Full-scene capability integration (caps3, branch `exp/librw-caps3`, base `fd48cb6e`)

Status: **implemented and verified** (25/25 `run_tests.py` checks pass).
This closes the caps2 limitations: the experiment consumer now uses the real
shared `#librw::scene` vehicle loader (Infernus+wheels preprocessing, real TXD
mip levels, MatFX env pipeline) and renders/draws through `render::Device`,
with all four assets loaded through kernel-minted `Asset` capabilities. No raw
`&IO` or `Buffer::from_file`/host path exists in any `vine-city/librw/**/*.vi`
library file or the consumer.

## Owned changes in caps3

- `vine-city/librw/caps/asset.vi`:
  - added `words_for_bytes(len)` (word-rounded buffer size) and
    `chunks_for_bytes(total_len)` (number of bounded `Asset::read` windows);
    reused them in `read_into`/`read_all`;
  - existing API `byte_len`, `read_span` (streaming bounded window),
    `read_into`, `read_all`, `read_all_and_release` now drives full vehicle
    scene loading for body+wheels DFF/TXD (4 assets);
  - no `&IO`, no path parameter, no `from_file`; asset-root policy remains in
    `hivm/src/caps.rs` (`VINE_ASSET_ROOT`, lexical+canonical containment).
- `vine-city/librw/caps/present.vi`:
  - added `present_rgba_target(&Display, &Surface, &Buffer, w, h)` using the
    existing `FORMAT_RGBA8888` upload conversion (`0xAABBGGRR` target word ->
    surface `0x00RRGGBB`) and Display cap present. Surface stays RGB888;
    conversion is done during coarse span upload, no new host display table.
- `vine-city/experiments/librw-caps-scene/`:
  - `main.vi` (only `&IO`): policy checks (parent/absolute/missing), opens
    `extracted/infernus.dff`, `extracted/infernus.txd`,
    `models/generic/wheels.DFF`, `models/generic/wheels.TXD` as four separate
    `Asset` caps; mints Display/Surface/Input/Clock/Promise; injects three
    key events into capacity-2 ring (event 1 dropped; retained right then left
    => frame 1 yaw +0.35, frame 2 yaw returns 0).
  - `consumer.vi` (no `&IO`): waits pending Promise wire, reads all four assets
    via `read_all` (and validates DFF header via `read_span`), resolves promise
    with total bytes, releases all assets, calls
    `scene::load_vehicle_scene(&dff,..,&wdff,..)`, computes metadata totals,
    runs `scene::render_world_to_target` for two clock-gated frames on
    `render::Device`, consumes `input::poll_key` per frame, presents each frame
    through `Display`/`Surface` cap, then renders final frame to RGBA target via
    `Device::with_rgba_target(true)`, compares RGBA conversion word-for-word to
    RGB output, verifies `render::export_rgba_target_to_rgb888` in-place export,
    and presents through `present::present_rgba_target`. Includes synthetic
    32x16 destination-alpha test (clear alpha, opaque alpha, DESTALPHA,
    INVDESTALPHA, SRCALPHA/INVSRCALPHA, BLEND_DESTALPHA, export conversion).
  - removed `core_scene.vi` minimal bridge (replaced by `#librw::scene`).
  - negative tests: `negative_missing.vi` (policy), `fork_cap.vi` (linear
    Asset cannot fork), new `stale_cap.vi` (release consumes linear Asset;
    later use rejected at compile time), new `unresolved_frame.vi` (pending
    clock wire without tick never runs continuation).
  - `run_tests.py`: 25 checks — boundary lint (all `librw/**/*.vi` + consumer:
    no raw `&IO`, no `from_file`; consumer additionally no host path/export),
    full scene metadata, clock/input ordering, RGB/RGBA/dest-alpha fields,
    screenshot PPM checksum/dimensions/nonempty, **byte-identical** match to
    `vine-city/experiments/librw-scene/out/infernus_wheels_front34.ppm`, GL3
    oracle IoU/MAE, raw worker stats, negatives, host cargo tests + targeted
    stale-asset host unit test.
- No edits to `vine-city/librw/scene/**`, render, core or other subsystems.

## Evidence (workers=16, `run_tests.py`)

```
librw-caps-scene: parent_denied=true abs_denied=true missing_err=4 ok=true
display=320x240 asset_bytes=296171 ready_bytes=296171 asset_chunks=6
asset_words=74043 read_span_ok=true textures=16 texture_levels=49
geometries=13 atomics=10 base_atomics=6 wheel_atomics=4 hidden_atomics=6
matfx_mats=21 matfx_resolved=21 unresolved_tex_refs=0 verts=2542 tris=2025
mats=44 lights=2 default_lights=true frames=2 renders=3 ticks=2
first_tick=1 last_tick=2 input_events=2 input_turns=2 overruns=1 dropped=1
frame1_turns=1 frame2_turns=2 render_tris=6174 render_pixels=68625
present_ok=true checksum=2384160057 frame1_checksum=3758250899
rgb_checksum=2384160057 rgba_checksum=2384160057 rgba_match_rgb=true
rgba_export_ok=true dest_alpha_ok=true
```

- `out/frame.ppm` (320x240 P6, 230415 B) FNV-1a `2384160057`; 12359 non-clear
  pixels, 2397 unique colors; byte-identical to scene reference
  `librw-scene/out/infernus_wheels_front34.ppm` (same checksum). GL3 oracle
  fixture: non-bg IoU `0.9335`, MAE `4.8725`/channel (documented differences
  inherited from scene/GL3: filtered/processed wheels vs raw oracle clump,
  MatFX env/coverage/raster/mips).
- Two clock ticks gate two frames; frame 1 (rotated yaw +0.35) checksum
  `3758250899` differs from final canonical frame `2384160057`, proving input
  state animation across wires; ring overrun=1/dropped=1.
- Asset copy path measured: 296171 bytes across 4 assets, 6 bounded chunks
  (64 KiB each where needed), 74043 packed little-endian words; header read via
  `read_span`; host raw stats `interactions_total=923811478`,
  `extrinsic=245525973`, heap peak 610988944 B, normalize wall 12277.57 ms,
  process wall 13602.36 ms.
- Negative results: `unresolved_frame.vi` exit 1 (`net did not return IO`,
  no continuation output); `negative_missing.vi` prints `missing=4 parent=8
  absolute=8`; `fork_cap.vi` compile error `cannot find impl of trait
  Fork[Asset]`; `stale_cap.vi` compile error `cannot fork/drop Asset` on use
  after release; host `cargo test -p hivm -p ivm --release` and targeted
  `asset_policy_bounds_and_stale_rejection` pass.

## Alternatives considered / selected for caps3

- **Full-scene load through Asset caps -> linear Buffers (selected)**:
  reuses existing core parsers and shared `#librw::scene` unchanged; all four
  assets flow through `read_span`/`read_all`; no path/IO in library. Cost is
  whole-file copy (296 KB / 74k words / 6 reads) and synchronous host file
  reads, acceptable for current assets.
- **Per-request streaming Asset callback into core stream readers (deferred)**:
  would avoid whole-file Buffers for large IMG/world assets and cut copy, but
  requires core stream parser changes owned by another subsystem and an
  asset-range/cache lifetime design; `read_span` already exposes the needed
  bounded-window primitive. Ring-backed Asset streaming remains future work.
- **Asset cap direct-to-Buffer host read op (deferred)**: could replace the
  per-byte Vine packing loop with one host read into a Buffer, cutting
  interactions, but would add a host-side Buffer-aware capability intrinsic and
  blur the generic capability boundary; current copy measured cheap relative
  to render/parse.
- **Reuse Display/Surface RGB888 format and convert RGBA target words during
  upload via `FORMAT_RGBA8888` (selected)**: keeps Surface/Display capability
  ownership and format unchanged (no edits to `hivm/src/display.rs` or
  `surface.vi`), gives a real RGBA target/destination-alpha render path and
  Display present with identical final checksum. Export compatibility uses
  existing `render::export_rgba_target_to_rgb888`.
- **New RGBA Surface format / host display table entry (deferred)**: would
  preserve alpha through present/scanout but requires changing display
  capability owner and format validation; not needed for current RGB888
  surface/present contract.
- **Two-frame input sequence right then left returning yaw to 0 (selected)**:
  provides visible state change and checksum difference on frame 1 while final
  frame stays canonical front34, enabling byte-exact comparison with the scene
  reference through the Display screenshot without any host path/export in the
  consumer. Alternative of exporting frame 1 from consumer to PPM was rejected
  (would put host path/export in consumer and violated boundary).
- **Synthetic destination-alpha test inside consumer (selected)**: exercises
  RGBA target/destination-alpha and export conversion in the capability
  experiment itself with no host files; existing render2 tests remain broader.
- **Keep RGB final present only and isolate RGBA test offline (rejected)**:
  would not prove the RGBA target -> Display cap path end-to-end; final RGBA
  present with RGB/checksum equality covers both.

## caps3 remaining limitations

- Inherits `#librw::scene` limitations: Skin/HAnim/morph/UVAnim/2dfx plugins
  not rendered, per-atomic single MatFX coefficient/frame, no world sector/
  streaming/LOD, single scene material/geometry path.
- Asset reads are synchronous host file IO under caps mutex, no async
  completion promise; whole assets buffered into Buffers before parsing.
- `Display::present` remains legacy synchronous host completion token;
  frame gating itself is pure Clock/Promise wires with no host loop.
- Buffer->Surface upload remains 16-pixel spans (4800 reads + 4800 spans per
  320x240 frame); RGBA path adds one conversion per pixel during upload.
- Three sequential render passes in one Vine task (2 frame draws + RGBA path
  comparison); `--workers 16` host scheduling only, no tiled frame rendering.
- Input events are kernel-injected simulation; mouse cap is threaded/released
  only, no mouse animation/event source.
- Stale handle use is rejected at compile time in safe Vine (`stale_cap.vi`);
  generation-level stale errors are additionally covered by host Rust tests
  because safe Vine cannot forge a stale ExtVal handle.
