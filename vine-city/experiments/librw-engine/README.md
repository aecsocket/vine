# librw-engine experiment

Tests and demo for the `#librw::engine` Engine/Driver/Device/Pipeline/plugin
facade.

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-engine
python3 vine-city/experiments/librw-engine/run_tests.py
```

The script runs `main.vi` headless (192x144, kernel cap minting via
`vine-city/kernel`), checks every `PASS`/`FAIL` line, verifies the canonical
render against testbench `golden.ppm` byte-for-byte, verifies the Display
present surface checksum, verifies the Infernus scene facade render matches
the direct `#librw::scene` render byte-for-byte, and writes
`out/verification.json`.

Coverage summary:

- NULL-mode Engine lifecycle and error/state transitions.
- Vine software Engine open/start/stop/close/term, Driver lookup and
  per-platform raster conversion hooks (NULL stubs + Vine conversion/image
  roundtrip).
- DeviceSystem subsystem/video mode/MSAA queries, render state get/set,
  geometry/indexed/im2d/im3d hooks, camera plugin command bridge.
- ObjPipeline/renderer pipeline registry (default/skin/matfx/custom).
- Plugin registration offsets/flags, lifecycle generic callbacks, stream
  read/size/always/rights hooks, seeded `wire` core plugin metadata.
- Memory function callbacks + bookkeeping; generic file callback and Asset
  capability read.
- Canonical 192x144 render through `world_render` -> `out/canonical.ppm`
  (byte-identical golden), `world_render_visible`, showRaster PPM/Buffer/
  Display paths, and Infernus scene smoke through `world_render_two_pass`.

Library code is in `vine-city/librw/engine/`; design/mapping/limitations are
documented in `slop/LIBRW_ENGINE.md`.
