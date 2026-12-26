# Vine City / RenderWare capability scene experiment (`librw-caps-scene`)

End-to-end demonstration that the kernel/HIVM minted capabilities drive a real
RenderWare pipeline with **no raw `&IO` and no host asset path on the library
side**:

```
kernel main(&IO)                         (experiment main.vi)
  -> Asset caps (Infernus DFF/TXD)       root/policy checked in kernel/HIVM
  -> Display + Surface caps (320x240)
  -> Input -> Keyboard/Mouse ring caps
  -> Clock + Promise caps
        |
        v
scene consumer (consumer.vi, no &IO)
  -> #librw::caps::asset  (Asset cap -> linear Buffer, chunked)
  -> #scene_core          (core #librw::clump/texture/raster/material -> render)
  -> #librw::render       (320x240 Device draw, depth/alpha/textures)
  -> #librw::caps::present (linear RGB Buffer -> Surface cap -> Display cap)
```

## Files

- `vine-city/librw/caps/asset.vi` — `Asset` capability stream/byte-source
  adapter (`read_span`, `read_into`, `read_all`,
  `read_all_and_release`). Reads bounded 64 KiB chunks and packs little-endian
  words into one contiguous linear `Buffer`; validates length/bounds and maps
  errors. No `&IO` or host path.
- `vine-city/librw/caps/present.vi` — `Display`/`Surface` present adapter.
  Uploads a linear renderer `Buffer` (`FORMAT_RGB888` `0x00RRGGBB` or
  `FORMAT_RGBA8888` RenderWare `0xAABBGGRR`) via coarse 16-pixel
  `Surface::write_span` spans, then presents through the kernel-minted
  `Display` capability. No `&IO`.
- `vine-city/librw/caps/frame.vi` — `Clock` frame gate
  (`await_next_frame`): `next_frame` returns a pending promise awaiter;
  `wait` leaves its output wire dangling; `tick` links the wire; the resolved
  frame value gates draw/present. No blocking host frame loop.
- `vine-city/librw/caps/input.vi` — abstract `Keyboard` ring consumer mapping
  queued key events to a small yaw animation state.
- `vine-city/librw/caps/caps.vi` — module root; `vine-city/librw/librw.vi`
  only adds `pub mod caps;`.
- `vine-city/kernel/kernel.vi` — existing `&IO` capability wrapper plus
  fallible `try_take_display`, `try_create_surface`, `try_take_input`,
  `try_take_clock`, `try_new_promise` helpers.
- `vine-city/experiments/librw-caps-scene/main.vi` — kernel entry point; the
  only file here taking `&IO`. Performs asset-root policy checks, mints caps,
  injects 3 keyboard events into a capacity-2 ring (oldest dropped), and calls
  the consumer.
- `vine-city/experiments/librw-caps-scene/consumer.vi` — scene library; takes
  only capability values and generic `Buffer`s, never `&IO`. Loads both assets
  through `Asset` caps, gates on a pending linear `Promise` resolved with the
  total bytes read, consumes one queued key per frame, renders 320x240 for two
  clock-ticked frames, and presents each through the display adapter.
- `core_scene.vi` — minimal experiment-local bridge from the RenderWare core
  parser to `#librw::render` types (Infernus DFF/TXD; level-0 decode + generated
  mips; hidden `_dam/_vlo/_lo` atomics filtered). This is not the shared
  `librw/scene` module workstream.
- `negative_missing.vi` — missing policy test (`missing=4`, `parent=8`,
  `absolute=8`).
- `fork_cap.vi` — negative compile test proving `Asset` cannot be forked
  (`cannot find impl of trait \`Fork[Asset]\``).
- `run_tests.py` — builds release `hivm`, runs the 16-worker scene experiment,
  checks the screenshot PPM checksum against the reported surface checksum,
  runs negative tests, checks the library boundary (`&IO`/`from_file` absent
  from library-side code), and runs host `cargo test -p hivm -p ivm`.
- `out/` — committed evidence: `frame.ppm` (Display headless screenshot of the
  final presented frame), `run.log`, `raw.json`, `verification.json`.

## Run

```sh
python3 vine-city/experiments/librw-caps-scene/run_tests.py --workers 16
```

Manual 16-worker invocation:

```sh
./target/release/hivm vine-city/experiments/librw-caps-scene/main.vi \
  --lib hivm/hivm \
  --lib vine-city/librw \
  --lib vine-city/kernel \
  --lib consumer=vine-city/experiments/librw-caps-scene/consumer.vi \
  --lib scene_core=vine-city/experiments/librw-caps-scene/core_scene.vi \
  --headless --width 320 --height 240 --workers 16 \
  --screenshot vine-city/experiments/librw-caps-scene/out/frame.ppm \
  --bench-raw vine-city/experiments/librw-caps-scene/out/raw.json
```

## Evidence (workers=16)

```
librw-caps-scene: parent_denied=true abs_denied=true missing_err=4 ok=true
display=320x240 asset_bytes=176128 ready_bytes=176128 textures=5 geometries=12
atomics=6 source_frames=27 verts=2429 tris=1915 mats=41 frames=2 ticks=2
first_tick=1 last_tick=2 input_events=2 input_turns=2 overruns=1 dropped=1
render_tris=3236 render_pixels=44056 present_ok=true checksum=3097176948
```

Screenshot `out/frame.ppm`: 320x240 P6, 230415 bytes, FNV-1a over surface
`0x00RRGGBB` words = `3097176948` (matches reported surface checksum),
11494 non-clear pixels, 1104 unique colors. `run_tests.py`: 17/17 checks PASS
with host `cargo test -p hivm -p ivm --release` (12 capability/ring/promise
tests).

## Limitations

- `core_scene.vi` is a minimal experiment bridge: Infernus DFF/TXD only (no
  wheels pair/preprocessing), level-0 texture decode plus generated mip
  chains (not all core TXD mip levels), no plugin/MatFX/skin conversion, no
  BIN mesh fallback. Full scene integration belongs to `librw/scene` (W2).
- `display.present` is the existing synchronous linear Surface/Display
  capability; its internal host completion token is legacy and untouched.
  Frame gating uses Clock wires (no host loop). Buffer upload uses 16-pixel
  `write_span` spans (4800 reads + 4800 spans per 320x240 frame).
- Asset reads are synchronous bounded host file reads behind the capability;
  no async read-completion promise is wired yet.
- Input events are simulated by the kernel entry injecting into the keyboard
  ring; no real OS event source is attached.
- Renderer draws the two frames sequentially in one Vine task; `--workers 16`
  configures host workers but this demo does not split rendering into tile
  tasks.
