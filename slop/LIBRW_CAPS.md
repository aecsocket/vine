# LIBRW_CAPS — kernel/HIVM capability + async IO boundary

Branch: `exp/librw-caps` (based on `9f7f34a9`).
Status: **implemented and verified** for the host/HIVM simulation layer.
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
