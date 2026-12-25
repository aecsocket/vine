# Vine City canonical render benchmark

This directory is the shared benchmark scene and checker for comparing the
RenderWare-style / software-rasterizer experiments.

## Files

- `scene.json` — canonical scene input: 192×144, 18 flat-colored world-space
  triangles (floor, rotated 6-color cube, 4-color pyramid), camera/render state.
- `render_reference.py` — source of truth for the scene and golden render. Run
  it to regenerate `scene.json` and `golden.ppm` (Python stdlib only).
- `golden.ppm` / `golden.png` — reference image (`P6` PPM; PNG for viewing).
- `check_output.py` — verifies a candidate PPM and prints diff metrics.
- `golden_4x.png` — 4× nearest-neighbor preview of the golden image.

## Canonical render contract

All experiments must render the **same scene** with the same visible result.
Implementations may use their own RenderWare-style API/objects and memory
layout, but must match these conventions:

- **Output:** binary `P6` PPM, `192 144`, maxval `255`, RGB bytes. Final
  screenshot path: `vine-city/experiments/<exp>/bench/out.ppm` (plus a PNG
  preview if easy). Do not hardcode or blit `golden.ppm`; render the triangles.
- **Scene geometry:** read world-space triangle positions and flat RGB colors
  from `scene.json` (`triangles`), clear color `[16, 16, 24]`.
- **Camera/projection:** right-handed OpenGL convention:
  - `view = lookAt(eye, target, up)` with
    `f = normalize(target - eye)`, `s = normalize(cross(f, up))`,
    `u = cross(s, f)`, view rows `[s, -dot(s,eye)]`, `[u, -dot(u,eye)]`,
    `[-f, dot(f,eye)]`, `[0,0,0,1]`; camera looks down `-Z` in view space.
  - OpenGL perspective matrix with vertical FOV `fov_y_deg`, aspect `w/h`,
    `near`, `far`; clip = `proj * view * world`; `ndc = clip.xyz / clip.w`.
  - Screen mapping: `x = (ndc.x * 0.5 + 0.5) * width`,
    `y = (0.5 - ndc.y * 0.5) * height`, window depth
    `z = ndc.z * 0.5 + 0.5`; pixel center at `(x + 0.5, y + 0.5)`.
- **Raster state:** flat shading using each triangle's RGB color (no lighting,
  vertex interpolation, textures, alpha, blending, or fog); backface culling
  **off** (`cull: none`); depth test `less` with depth write on; clear depth to
  `1.0`. Triangles may be submitted in any order; depth resolves visibility.
- **Determinism:** same scene/state must produce the same output on repeated
  runs. Use flat colors exactly as given (no gamma conversion).
- **Verification:** run
  `python3 vine-city/testbench/check_output.py <your out.ppm>`.
  It must exit 0 (`"ok": true`); report the JSON metrics in your results. The
  thresholds tolerate edge-fill/float rounding differences, not wrong geometry,
  camera, depth, or colors. If it fails, fix the renderer rather than loosening
  the checker (report if the checker itself seems wrong).

## Benchmark protocol

Benchmark the canonical render (same `scene.json`, `192×144`, same 18 triangles
and state) using your existing experiment's renderer. In the `bench/` directory
of your experiment produce:

- `out.ppm` — final frame (192×144 P6 PPM) passing `check_output.py`.
- `bench.json` — results in this shape (use `null` for unobservable fields;
  include extra details in `notes`/`stats_source`):

```json
{
  "implementation": "flat-buffer",
  "resolution": [192, 144],
  "scene": "vine-city-bench-v1",
  "frames": 5,
  "warmup_frames": 1,
  "render_ms_per_frame": [0.0, 0.0, 0.0, 0.0, 0.0],
  "render_ms_median": 0.0,
  "render_ms_mean": 0.0,
  "render_ms_total_timed": 0.0,
  "total_wall_ms": 0.0,
  "setup_or_compile_ms": null,
  "interactions_total": null,
  "extrinsic_interactions": null,
  "heap_peak_bytes": null,
  "impl_stats": {},
  "verification": {},
  "command": "exact command used",
  "notes": ""
}
```

- Run **5 timed frames after 1 warm-up frame** (render all frames into the
  same target/surface, clearing each frame; only the final frame needs to be
  exported). If your renderer currently renders one frame per process, either
  add a loop around the render phase (preferred) or clearly state the deviation
  in `notes`; in that case report per-process wall time and divide by frames.
- Time the **render loop itself** (transform + rasterize + clear + any required
  flush), excluding one-time compilation/startup/asset setup and final PPM/PNG
  encoding when you can separate them. Put wall time around the whole command
  in `total_wall_ms`, and separately report setup/compile time if measurable.
  Use a monotonic clock (`std::time::Instant` / host timing); do not count
  time spent reading/writing the final screenshot as render time.
- Experiment runners may add a small host timing loop/metrics or pass frame
  count; the actual scene math and rasterization must remain in Vine (host
  Rust only for runner/harness/timing/extrinsics/stats/screenshot output).
- Preserve your experiment's measurement ability: report IVM interaction
  counts, extrinsic call counts, heap peak, buffer/tile stats, etc. when
  available in `impl_stats` or the top-level fields. Note whether numbers are
  for the 6 total frames (warmup + timed) or 5 timed frames in `notes`.
- Record your benchmark result and any findings in `slop/*.md` and the
  experiment README, and commit `bench/out.ppm`, `bench/bench.json`, and code
  changes on your experiment branch.

Run the reference generator/checker if needed:

```sh
python3 vine-city/testbench/render_reference.py
python3 vine-city/testbench/check_output.py vine-city/experiments/<exp>/bench/out.ppm --json
```
