# Vine City / RenderWare capability scene experiment (`librw-caps-scene`)

End-to-end demonstration that the kernel/HIVM minted capabilities drive the
real `#librw::scene` + `#librw::render` RenderWare pipeline with **no raw `&IO`
and no host asset path on the library/consumer side**:

```
kernel main(&IO)                         (experiment main.vi)
  -> Asset caps (Infernus DFF/TXD + wheels DFF/TXD) root/policy in kernel/HIVM
  -> Display + Surface caps (320x240)
  -> Input -> Keyboard/Mouse ring caps
  -> Clock + Promise caps
        |
        v
scene consumer (consumer.vi, no &IO)
  -> #librw::caps::asset   (Asset cap -> linear Buffer: read_span/read_all)
  -> #librw::scene         (load_vehicle_scene: wheels merge/preprocess,
                            real TXD mip levels, MatFX env pipeline)
  -> #librw::render        (Device 320x240 draw, RGB + RGBA target paths)
  -> #librw::caps::present (Buffer -> Surface cap -> Display cap present)
```

## Files

- `vine-city/librw/caps/asset.vi` — `Asset` capability stream/byte-source
  adapter (`words_for_bytes`, `chunks_for_bytes`, `byte_len`, `read_span`,
  `read_into`, `read_all`, `read_all_and_release`). Reads bounded 64 KiB
  windows and packs little-endian words into one contiguous linear `Buffer`;
  validates bounds/lengths and maps errors. No `&IO` or host path.
- `vine-city/librw/caps/present.vi` — `Display`/`Surface` present adapter.
  Uploads a linear renderer `Buffer` (`FORMAT_RGB888` `0x00RRGGBB` or
  `FORMAT_RGBA8888` RenderWare `0xAABBGGRR`) via coarse 16-pixel
  `Surface::write_span` spans, then presents through the kernel-minted
  `Display` capability. `present_rgba_target` is the RGBA target display path;
  pixel conversion (`0xAABBGGRR` -> surface `0x00RRGGBB`) happens during
  upload. No `&IO`.
- `vine-city/librw/caps/frame.vi` — `Clock` frame gate
  (`await_next_frame`): `next_frame` returns a pending promise awaiter;
  `wait` leaves its output wire dangling; `tick` links the wire; the resolved
  frame value gates draw/present. No blocking host frame loop.
- `vine-city/librw/caps/input.vi` — abstract `Keyboard` ring consumer mapping
  queued key events to a small yaw animation state.
- `vine-city/librw/caps/caps.vi` — module root; `vine-city/librw/librw.vi`
  only adds `pub mod caps;`.
- `vine-city/kernel/kernel.vi` — only kernel wrapper taking `&IO`; mints
  `Asset`, `Display`/`Surface`, `Input`, `Clock`, `Promise` with fallible
  try helpers.
- `vine-city/experiments/librw-caps-scene/main.vi` — kernel entry point; the
  only file here taking `&IO`. Performs asset-root policy checks, opens all
  four assets (Infernus DFF/TXD + `models/generic/wheels.DFF/TXD`), mints caps,
  injects 3 key events into a capacity-2 ring (oldest dropped; retained right
  then left), and calls the consumer.
- `vine-city/experiments/librw-caps-scene/consumer.vi` — scene library; takes
  only capability values and generic `Buffer`s, never `&IO`. Gates on a
  pending linear `Promise` resolved with total asset bytes, reads all four
  assets through `Asset` caps (also validates DFF header via `read_span`),
  loads the full Infernus+wheels scene through `#librw::scene`, renders two
  clock-gated frames with input yaw state changes (frame 1 rotated, final frame
  canonical front34), presents via the Display/Surface cap path, and verifies
  the RGBA target path matches the RGB path plus a synthetic destination-alpha
  test.
- `negative_missing.vi` — missing policy test (`missing=4`, `parent=8`,
  `absolute=8`).
- `fork_cap.vi` — negative compile test proving `Asset` cannot be forked
  (`cannot find impl of trait \`Fork[Asset]\``).
- `stale_cap.vi` — negative compile test proving releasing a linear `Asset`
  consumes it; a later use is rejected as fork/use of a dropped capability.
- `unresolved_frame.vi` — negative test proving an unresolved frame wire never
  runs its continuation without `Clock::tick`.
- `run_tests.py` — builds release hivm, runs the 16-worker scene experiment,
  checks the full-scene metadata and screenshots against the scene reference
  (byte-identical) and GL3 oracle IoU/MAE, checks RGBA/RGB/dest-alpha fields,
  runs all negative tests, lints all `librw/**/*.vi` + consumer for no raw
  `&IO`/`from_file` and consumer for no host path/export, and runs host
  `cargo test -p hivm -p ivm` plus targeted stale asset host unit test.
- `out/` — committed evidence: `frame.ppm` (Display headless screenshot of the
  final presented frame, exact match to scene reference), `run.log`, `raw.json`,
  `verification.json`.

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
  --headless --width 320 --height 240 --workers 16 \
  --screenshot vine-city/experiments/librw-caps-scene/out/frame.ppm \
  --bench-raw vine-city/experiments/librw-caps-scene/out/raw.json
```

## Evidence (workers=16)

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

- Screenshot `out/frame.ppm`: 320x240 P6, 230415 bytes, FNV-1a `2384160057`,
  12359 non-clear pixels, 2397 colors; **byte-identical** to
  `vine-city/experiments/librw-scene/out/infernus_wheels_front34.ppm`.
  Against GL3 oracle fixture: non-bg IoU `0.9335`, MAE `4.8725`/channel.
- Two frames gated by Clock wires (`first_tick=1 -> last_tick=2`); input ring
  overrun/drop (`overruns=1 dropped=1`) and yaw turns on both frames; frame 1
  (rotated) checksum `3758250899` differs from final canonical frame
  `2384160057` (which matches the scene reference exactly).
- Asset copy path: 4 assets, 296171 bytes, 6 bounded `Asset::read` chunks,
  74043 packed words; `read_span` header check passes. Host raw stats:
  `interactions_total=923811478`, `extrinsic=245525973`, heap peak
  `610988944` B, normalize wall `12277.57 ms` (16 workers).
- RGBA target path: final frame rendered through
  `Device::with_rgba_target(true)`, matched RGB word-for-word after conversion,
  in-place export conversion matched RGB buffer, and `present_rgba_target`
  uploaded/presented through Display cap (same checksum). Synthetic 32x16
  destination-alpha test (`DESTALPHA`, `INVDESTALPHA`, `SRCALPHA`,
  `BLEND_DESTALPHA`, opaque alpha preservation, export conversion) passes.
- `run_tests.py`: **25/25 checks PASS** including host cargo tests, negatives,
  boundary lint, reference exact match, oracle metrics.

## Limitations

- Full scene support inherits `#librw::scene` limits: Skin/HAnim/morph/UVAnim/
  2dfx plugins parsed but not rendered; per-atomic single MatFX coefficient/
  env frame; no world-sector culling/streaming; single material/geometry path.
- Asset capability reads are synchronous host file reads under the caps table
  mutex; no async read-completion promise; entire assets are buffered into
  linear `Buffer`s for the current parsers. `read_span` is available for
  future streaming.
- `display.present` uses the existing legacy synchronous host completion token
  inside `display.rs` (untouched); frame gating itself is pure clock promise
  wires. Buffer upload remains 16-pixel spans (4800 reads + 4800 write_span
  per 320x240 frame).
- Renderer draws 3 sequential passes (2 RGB frame draws + 1 RGBA comparison
  draw) in one Vine task; `--workers 16` is host scheduling only, no tiled/
  parallel frame rendering here.
- Input events are kernel-injected simulated events; no real OS event source.
