# Surface / Display capability experiment

This experiment tests splitting HIVM graphics authority into two capabilities:

- **Surface** (`hivm/src/display.rs`, `hivm/hivm/display/surface.vi`): a linear,
  renderer-owned render target capability. Pixel storage lives in a host table
  addressed by an opaque `(generation << 8) | slot` handle. Operations are bulk
  (`create`, `clear`, `fill_rect`, `write_span` up to 16 pixels, `read_pixel`,
  `read_span`, `checksum`, explicit `release`). The handle is a non-copyable
  `ExtVal` threaded through every operation, so ordering follows data
  dependence and IVM flags accidental copy/erase; releasing bumps the slot
  generation so stale handles fail with `ERR_STALE_HANDLE`.
- **Display** (`hivm/hivm/display/display.vi`): a separate linear presenter
  capability. It does not own renderer pixels. `present` blits/copies a finished
  surface to the presenter output; `present_async` returns a completion token
  and `wait_present` waits on it (worker-thread + Condvar simulation of a
  completion promise). In `--headless` mode the presenter writes a screenshot
  (24-bit BGR TGA or P6 PPM) without opening a minifb window.

The experiment also contains a RenderWare-style layer and software rasterizer
written in Vine (`renderer.vi`): `Frame`/`Mat4`, `Camera` (view/projection/
viewport/clear), `Mesh` (`Vertex`/`Tri`), `Material` (flat + Gouraud, cull),
`Atomic`, and `Raster` (owns one `Surface`). The rasterizer transforms to clip
space, near-plane clips, projects, culls backfaces, edge-function fills
triangles, depth-tests locally, does flat lit and affine Gouraud shading, and
flushes a local full-frame Vine buffer to the Surface in 16-pixel bulk spans.
All rasterization logic runs in Vine; only the bulk span uploads cross into the
Surface capability.

## Files

- `renderer.vi` — RW-style layer, rasterizer, and three deterministic scenes.
- `scene1.vi`, `scene2.vi`, `scene3.vi` — main entrypoints selecting a scene.
- `smoke.vi` — capability smoke test (clear/fill/span/read/checksum/OOB,
  mismatch rejection, sync + async present, release/retake).
- `screenshots/scene1.tga`, `screenshots/scene2.tga`, `screenshots/scene3.tga`
  — 160x120 headless screenshots emitted by the Display presenter path.

## Screenshot descriptions

- `scene1.tga` (160x120): Gouraud-shaded cube with per-face/per-vertex colour
  gradients on the left, flat-lit golden pyramid on the right, and a Gouraud
  terrain strip; dark blue `0x101828` background. Single Surface, synchronous
  present.
- `scene2.tga` (160x120): four overlapping flat-shaded pyramids (red, blue,
  green, yellow) at different depths, showing depth-buffer ordering and
  per-face directional flat lighting. Two Surfaces are rendered independently
  and presented via `present_async` token 1 and token 2, then both awaited; the
  final presented frame (B) is captured.
- `scene3.tga` (160x120): inset viewport with an 8-pixel background border,
  Gouraud terrain whose near-plane-crossing front triangles are clipped, a
  Gouraud cube on the right, and a flat-lit pyramid on the left. Exercises
  viewport scissoring and near-plane clipping.

## Reproduce commands

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-surface-display
export PATH="$HOME/.cargo/bin:$PATH"

# Build HIVM with in-process Vine compilation support.
cargo build -q --release --bin hivm

# Render the three deterministic scenes to screenshots via Headless display.
for i in 1 2 3; do
  ./target/release/hivm \
    vine-city/experiments/surface-display/scene$i.vi \
    --lib hivm/hivm \
    --lib vine-city/experiments/surface-display/renderer.vi \
    --headless --width 160 --height 120 \
    --screenshot vine-city/experiments/surface-display/screenshots/scene$i.tga
done

# Capability smoke test (prints `smoke: ok ...`).
./target/release/hivm \
  vine-city/experiments/surface-display/smoke.vi \
  --lib hivm/hivm --headless --width 64 --height 48

# Host table tests.
cargo test -q -p hivm
```

Alternatively use `cargo run -q --release --bin hivm -- <args>`; a debug build
works too (`cargo run -q --bin hivm -- <args>`) but the Vine rasterizer is
roughly 8-14x slower in debug (~8-14 s per scene vs ~1 s release). To use the
optional minifb window path, omit `--headless` and `--screenshot` (requires a
display server). Existing `.iv` Ivy inputs still work with `hivm`.

## Expected output

Scene runs print one status line each, e.g.:

```
scene 1: 160x120 render=0 present=0 checksum=749198257
scene 2: 160x120 frameA=0 tokenA=1 frameB=0 tokenB=2 waitA=0 waitB=0 checksumB=2229845792
scene 3: 160x120 render=0 present=0 checksum=2724270785
```

`smoke.vi` prints `smoke: ok (64x48, checksum=1754514095)` (checksum depends on
the fill values, not on the display dimensions).

## Canonical benchmark (`vine-city/testbench`)

`bench/` renders the canonical `vine-city-bench-v1` scene (192x144, 18 flat
colored triangles, OpenGL lookAt + perspective 55 deg fov, clear RGB(16,16,24),
flat unlit, cull off, depth less+write) using the same RenderWare-style layer
and Vine rasterizer, then presents via Display to `bench/out.ppm`.

Files:
- `bench/bench_scene.vi` — entrypoint calling `render_bench(&io, 6)` (1 warmup
  + 5 timed frames, final synced present).
- `bench/run_bench.py` — driver: builds release hivm, runs the Vine benchmark
  with `--headless --width 192 --height 144 --screenshot bench/out.ppm
  --bench-raw bench/raw.json`, runs `check_output.py --json`, writes
  `bench/preview.png` and `bench/bench.json`.
- `bench/out.ppm`, `bench/preview.png`, `bench/bench.json` — canonical result
  and metrics.

Exact reproduce command:

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-surface-display
python3 vine-city/experiments/surface-display/bench/run_bench.py
```

Latest result (release hivm, single-core IVM):
- Verification: `check_output.py` → `ok: true`, `mean_abs_channel: 0.0`,
  `max_channel_diff: 0`, `pct_pixels_any_diff: 0.0`, nonbg 13062 = golden
  13062, `dominant_colors_missing: []` (exact parity with `golden.ppm`).
- `render_ms_per_frame`: `[1141.389, 1131.529, 1142.204, 1133.311, 1132.820]`
  (warmup ~1211.982 ms), median `1133.311 ms`, mean `1136.251 ms`, total timed
  `5681.253 ms`, `total_wall_ms: 7282.243` (includes ~353 ms Vine compile +
  final present/PPM write).
- Full-run IVM stats (all 6 frames + final present/epilogue, not timed only):
  `interactions_total: 227,041,200`, `extrinsic_interactions: 67,756,563`,
  `heap_peak_bytes: 55,316,432`.
- Surface usage: 1 Surface handle created/released, 1,728 `write_span` spans
  per frame (16 px each), 1 final sync present.

Timing is taken by host `Instant` inside `hivm:bench:begin/end` extrinsics
bracketing each frame's Surface clear + local clear/rasterize/bulk flush; the
begin gate is XORed into clear colour and the end result returns the next frame
id so inet scheduling cannot reorder timer calls around render work. The clear
is one bulk `Surface::clear` plus local color buffer init; full surface is
uploaded via 16-px spans every frame. The bottleneck (~1.13 s/frame) is local
`Array` indexing and per-pixel raster math in Vine, not the Surface bulk API.
