# Canonical benchmark results — `vine-city-bench-v1`

Scene: `scene.json` (192×144, 18 flat-colored triangles, depth test/write, cull
off, flat shading). All five implementations matched `golden.ppm` **pixel-for-pixel**
(`check_output.py --json`: `ok: true`, `max_channel_diff: 0`).

| Experiment | Branch / commit | Median ms/frame | Timed total | Wall ms | Interactions (whole program) | Extrinsic | Heap peak | Notes |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Flat buffer | `exp/flat-buffer` @ `30eca79a` | **107.8** | 539.4 ms | 982.6 | 21,464,549 | 5,295,962 | 7.37 MB | 1 warm-up + 5 timed frames; in-process host timing + `buffer:mark` barriers. Buffer stats: 309k ext calls (111k loads / 198k stores / 12 fills / 1 export). |
| Tiled / paged | `exp/tiled-buffer` @ `b1cee5aa` | **123.3** | 616.2 ms | 1027.2 | 22,450,319 | 5,027,957 | 1.91 MB | 1+5 frames; 192×144 = 6×5 = 30 tiles, 240 KiB tile payload (11.1% padding), 120 B page table, 180 tile binds vs 111k frag tests. |
| RW device/trace | `exp/rw-device-trace` @ `cd0ea3e1` | **858.6** | 4327.8 ms | 6747.1 | 208,180,701 | 56,261,175 | 30.21 MB | 1+5 frames; 18 draws / 18 tris / 90 state calls per frame, 111-event canonical trace. |
| Streaming scanline | `exp/streaming-scanline` @ `f6921b05` | **830.0** | 4147.0 ms | 5442.4 | 174,501,919 | 51,862,276 | 144.52 MB | Release `target/release/vine`. Per-frame from 5 single-frame runs (discard sink, IVM `Performance Time`), because eager reduction hides pure raster work outside the IO chain; canonical 6-frame run aggregate = 844.5 ms/frame. Logical scanline pixel buffer 1,536 B vs 221,184 B full framebuffer. |
| Surface/Display | `exp/surface-display` @ `140ae255` | **1133.3** | 5681.3 ms | 7282.2 | 227,041,200 | 67,756,563 | 55.32 MB | 1+5 frames; host timing via `hivm:bench:begin/end` around local clear/rasterize/flush; 1,728 bulk 16-px `write_span` spans/frame; final sync present. |

All builds used for the benchmark table are **release** (except where noted in
individual `bench.json`; streaming was rerun with release `vine`). Whole-program
interaction/extrinsic/heap numbers include setup/compile-independent runtime
work for all 6 frames (+ final export/present/trace where applicable), not only
the timed loop, and implementation runners count setup/trace/export differently
— use the per-frame ms as the main comparison and the structural stats for
architecture insight.

Raw artifacts: `vine-city/experiments/<exp>/bench/{bench.json,out.ppm,preview/out.png}`
in each worktree under `~/Projects/worktrees/vine-city/`.
