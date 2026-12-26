![important.png](important.png)

# Design

The `IO` handle is the entry point into the whole machine, that gets passed down to the kernel. Userland/unprivileged _NEVER_ has access to the `IO` because then they could do any arbitrary ops on peripherals. We have to scope access to that tightly.

But the kernel gets the `IO` -> it can mint structs which wrap the `IO` and don't expose it to users directly, but they can still do certain IO ops - e.g. a `Display`, `Keyboard` which grant access to certain peripherals. Of course in the future, when we have the concept of a display compositor, we don't grant launched apps the _whole_ `Display` etc - the compositor would mint new fractional capabilities based on the `Display` it gets from the kernel, and give those to apps.

To get access to a peripheral my initial design is something kinda like how atomics work - you say you want to "acquire" a peripheral token, then the wire is unresolved; once the silicon finds a display connection (or on our hardware we assume we always have the VGA ready), then silicon will fulfil that wire with the ExtVal representing that display. In the HIVM we instead assume we always have the window display available.

So the kernel net can acquire a display peripheral token, but holding the token is not a guarantee that the peripheral is actually available (maybe the eDP/HDMI/etc. got disconnected). How do we handle this case? My initial idea is that every op on a display is fallible, and if the op fails, you don't get the `Display` token back. This is basically how Rust wrappers around stuff like files, etc. already work (although they don't consume the `File`, but the handle becomes basically useless and you end up early-returning and dropping it anyway). Alternatively, could we have some way to revoke tokens in the middle of the net? Like some kind of revocational capability? IIRC CHERI uses some kind of epoch system on capabilities which revokes them in one big sweep. Could that work for inets? Ok well assuming we have a display `ExtVal` in the net, and then it's no longer valid, what do we replace that `ExtVal` with? An eraser? That sounds radically unsafe because you have no clue what you're really about to erase and will probably fuck up all your higher-level (Vine) control flow.

Update on the eraser solution: this wouldn't even work because the `Display` extrinsic is not one you're allowed to erase.

# Implemented prototype: Surface + Display split

The HIVM host prototype implements the split described above as two linear capabilities:

- `Surface` (`hivm/hivm/display/surface.vi`, `hivm/src/display.rs`): renderer-owned render target. Opaque table handle with 24-bit generation (`(gen << 8) | slot`), explicit `release`, `clear`/`fill_rect`/`write_span` (up to 16 pixels per bulk call)/`read_pixel`/`read_span`/`checksum`. The ExtVal is non-copyable (`COPY = false`) and every op consumes and returns it, so ordering is enforced by data dependence and misuse is flagged by the IVM.
- `Display` (`hivm/hivm/display/display.vi`): separate presenter capability with `take`/`release`, `params`, synchronous `present`, and `present_async`/`wait_present` completion tokens. It takes a finished `Surface`; `present`/`present_async` copy it to presenter output (optional minifb window or headless screenshot TGA/PPM) and return the surface.

`hivm` can compile Vine sources directly (`hivm <file.vi> --lib hivm/hivm ...`), and supports `--headless --screenshot <path>` for display-server-free tests. See `vine-city/experiments/surface-display/` and `slop/DISPLAY.md` for the full experiment and findings.


# Benchmark timing hooks

`hivm` registers `hivm:bench:begin(frame) -> 0` and `hivm:bench:end(frame, dep) -> next_frame` extrinsics and accepts `--bench-raw <path>` to write per-frame host `Instant` timings plus full-run IVM `Stats` JSON (interactions, extrinsics, heap). Vine code uses dependency gates so timing brackets actual frame work.
