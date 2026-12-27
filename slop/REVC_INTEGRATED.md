# REVC_INTEGRATED — combined runtime/memory/assets/raster/input/native branch

Status: **implemented, integrated, verified, benchmarked** on local branch
`exp/revc-integrated` (worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-integrated`), not
pushed. Base before integration: `ca9ce1bc` (on top of `exp/revc-port` @
`b2bba3fc`, with `exp/revc-render-backend` + `exp/revc-input` +
`exp/revc-loading` + `drive_demo`). Target: single coherent branch containing
all positive work from perf/memory/input/native experiments, ready for the
following video-render pass.

Cross-links: `slop/REVC_PERF_COMBINED.md`,
`slop/REVC_DATA_DMA.md`, `slop/REVC_BLOB_WORLD.md`,
`slop/REVC_RUNTIME_ARITH.md`, `slop/REVC_RASTER_FAST.md`,
`slop/REVC_RASTER_PARALLEL.md`, `slop/REVC_RENDER_BACKEND.md`,
`slop/REVC_INPUT_WINDOW.md`, `slop/REVC_DRIVE_DEMO.md`,
`slop/REVC_FREEROAM.md`, `slop/REVC_MEMORY_ARCH.md`,
`slop/REVC_RENDER_PERF_MEMORY.md`.

## Commit graph (integration sequence)

```
* 85bd9015 Avoid deep copies of immutable render resources in backend command stream
* a62ca1f4 Fix ByteCursor line-end handling in IDE/IPL parsers (LF-only files)
* 785aecaa Fix integrated compile surfaces: Blob f32 binding, fast_raster passthrough
* bd006b15 Prototype parallel prep, cached atlas, and split-tile target for tiled renderer   (cherry-pick 8a380966)
* d448dad4 Add opt-in fast software raster mode and benchmark                                (cherry-pick a60bf771)
* 0a3ed6bb Prototype direct arithmetic builtins and strict ALU chain fusion                  (cherry-pick 4585df92)
* 45e2f76e Prototype flat frozen-Blob collision DB and benchmark vs heap baseline            (cherry-pick d315b204)
* 1e3fb78f Prototype direct asset->buffer reads and packed BufferCursor                      (cherry-pick 0357e5c7)
*   17b5e943 Merge exp/revc-perf-combined into integrated branch
|\
| * a26c17b1 Combine runtime, assets, raster and tiled perf branches
| * 527b51cc Add Vine-native tiled parallel revC frame renderer and benchmark
| * 0cb968c9 Add single-thread RenderWare rasterizer fast paths and benchmark
...
* ca9ce1bc Add full-city Littleha to Little Haiti driving demo and verification
* 3aac8841 Add animated host loading screen during startup
* 4bca763a Add real window keyboard/mouse input and interactive reVC play slice
* 4fc093f9 Add swappable render backend interface and native HIVM software raster prototype
* b2bba3fc Integrate selective linear bulk decode and flat growable Buffer API
```

All six requested branches/commits are represented: `exp/revc-perf-combined`
merged; `data-dma`, `blob-world`, `runtime-arith`, `raster-fast`,
`raster-parallel` cherry-picked with integration fixes. References under
`vine-city/references/*` were read-only; no other worktree/main git state
was modified except copying this note to the main workspace `slop/`.

## Conflicts resolved / integration decisions

### 1. `exp/revc-perf-combined` merge (`17b5e943`)

- `hivm/src/main.rs`: kept both input/loading CLI flags (`--title --windowed
  --scale --max-presents --no-loading-screen --loading-message`) and
  perf-combined trailing `-- prog_args` / `Runner` / bench-raw wiring; window
  worker thread keeps `JoinHandle` (for loading/exit handling) and forwards
  `prog_args`.
- `vine-city/librw/render/render.vi` `Geometry`: combined all fields/init:
  input's structural `id` (native resource key) + perf-combined's
  `vertex_alpha_any`, `batch_order`, `batch_starts`, `has_blend_tri`,
  `has_opaque_tri`; `with_flags` recomputes `id` and preserves perf fields.
- All combined runtime/assets/raster/tiled commits and results merged intact.

### 2. `exp/revc-data-dma` cherry-pick (`1e3fb78f`)

- `hivm/src/caps.rs`: combined input's `InputFeed`/`extrinsics_with_feed`
  with data-dma's optional attached `BufferRuntime`/`extrinsics_with_buffers`.
  Added `extrinsics_with_feed_and_buffers(feed, buffers)`; headless uses
  `extrinsics_with_buffers(&buffers)`, window loop uses
  `extrinsics_with_feed_and_buffers(worker_feed, &buffers)`. `extrinsics()`
  and `extrinsics_with_feed()` remain compatible wrappers.
- `hivm/src/buffer.rs` + `hivm/hivm/buffer/buffer.vi`: kept perf-combined raw
  `Blob.id() -> N32` + raw `blob_id` ExtFn (removed duplicate input Result
  `blob_id` registration and duplicate `.id()` wrapper); kept data-dma cursor
  ExtFns/bindings + `write_bytes_with` and blob-world's later
  `blob_load_f32`.
- `vine-city/experiments/librw-world/asset_source.vi`: kept the optimized
  ByteSource adapter's direct `Asset::read_into_buffer` path (replacing
  perf-combined's List packing adapter).

### 3. `exp/revc-blob-world` cherry-pick (`45e2f76e`)

- `hivm/src/buffer.rs`: kept input native-render helper methods
  (`buffer_words_with`, `blob_words_clone`, `buffer_words_write`) plus
  `blob_load_f32_impl`; removed duplicate `blob_id_impl` dead helper.
- `hivm/hivm/buffer/buffer.vi`: auto-merge placed `Blob::load_f32` inside the
  `Cursor` module; moved it into `pub mod Blob` so `collision.vi` compiles.
- Collision DB/tests/benchmark note files merged unchanged; `tests_collision_blob`
  wired into `run_freeroam.py`.

### 4. `exp/revc-runtime-arith` cherry-pick (`0a3ed6bb`)

- `hivm/src/main.rs`: kept both `--no-fuse-alu` and `--max-presents` /
  loading flags; `fuse_alu = !cli.no_fuse_alu` selects
  `Runner::new_fused` vs `Runner::new`; window worker also selects fused
  runner.
- `ivm` alu/fuse/builtin changes applied cleanly on top of combined runtime
  fast paths. Both `--no-fuse-alu` and default fused paths compile/run.

### 5. `exp/revc-raster-fast` cherry-pick (`d448dad4`)

- `render.vi` auto-merged with input render backend + tiled code, but
  `Device`/`PassSetup` gained `fast_raster: Bool`:
  - fixed input-era `Device` destructure in `backend_destroy` to include
    `fast_raster`.
  - fixed tiled `PassSetup` construction at `render.vi:6607` to include
    `fast_raster: device.fast_raster` (screen_space false already present).
- Opt-in only (`Device::with_fast_raster(true)`); default canonical path
  byte-parity preserved (verified via full slice/freeroam + raster tests).

### 6. `exp/revc-raster-parallel` cherry-pick (`bd006b15`)

- Kept generic `Buffer::split`/`join`/`copy_from_blob` runtime primitives
  (Rust `BufferData::{Owned,Region}`, per-slot cached `ptr`/`words`, disjoint
  `UnsafeCell` backing split/join with linear ownership, `copy_from_blob`)
  with `split_regions_are_disjoint_and_joinable` Rust test + Vine
  `Buffer::split`/`copy_from_blob` bindings. Adapted the refactor into the
  newer BULK/growable `BufferRuntime`: growth operations reject `Region`
  (`ERR_LEN`); `truncate` narrows both owned/region; `freeze` copies a
  region; allocator accounting (`note_alloc`/`note_free`) tracks region
  capacity = len; cursor ownership fields preserved; all existing growable,
  hash/find, direct-read, native helper, cursor and blob tests pass.
- Also kept the opt-in experiment-side `TiledCache` persistent atlas and
  `TiledTarget` split-tile target + parallel prep code in `render.vi` and
  `revc-perf-tiled` scripts (auto-merged, verified 3/3 frame parity for both
  `verify_tiled.vi` and `verify_tiled_fast.vi` at 320x180). **Not wired into
  free-roam/main path**: parallel prep is non-scaling on IVM and the
  benchmark flags remain opt-in; documented in `slop/REVC_RASTER_PARALLEL.md`.

### 7. Input/native/render-backend integration fixes (`785aecaa`, `85bd9015`)

- Preserved `RenderBackend`/`RenderCommand`, `VineSoftwareBackend`,
  `NativeBackend`, `Surface::write_buffer`, `InputFeed`/`WindowInput`,
  loading state machine, all CLI flags and drive_demo APIs.
- `backend.vi`/`render.vi`/`native_backend.vi`: fixed the input branch's
  command structs to hold **references** to immutable resources
  (`&Geometry`, `&LightSet`, `&Skin`, `&MatFX`, `&Atomic`) instead of
  copying them by value. In Vine, copying a `Geometry`/`Atomic` deep-copies
  its `Array` fields (`Array::Fork` recursively copies the tree), which had
  doubled free-roam heap peak (`314.92 MiB` before fix). References are safe
  because commands are consumed synchronously; native/Vine parity unchanged.
  Also verified `Atomic` field access via `safe a.*.field` in native adapter.

### 8. Pre-existing/latent bugs found and fixed

- `a62ca1f4`: perf-assets `ByteCursor` token parser called `skip_line()`
  after `next_token()` for section headers/`end`; on LF-only files
  `next_token()` already consumes `\n` (`line_done = true`), so `skip_line()`
  swallowed the following data line (test fixture lost every section's first
  line). Fixed `ide.vi`/`ipl.vi` to `if !c.line_done { c.skip_line(); }`.
  `librw-world/tests.vi` now passes (`ide_parse models=7 ...`); real VC data
  parsing counts/state hashes were unchanged.
- `785aecaa`: `Blob::load_f32` binding placement, `Device` destructure and
  tiled `PassSetup.fast_raster` compile fixes above.

## Alternatives considered / deferred / rejected during integration

- **Keep both raw and Result-returning `Blob.id()` registrations** — rejected:
  duplicate ExtFn name with incompatible ABIs; kept perf-combined raw
  `N32` slot id used by renderer/tiled caches; input Result wrapper removed.
- **Implement only generic split/join/copy_from_blob without `BufferData`
  regions** — rejected: copying split children into independent Vecs would
  lose the "one backing allocation, disjoint concurrent regions" semantics
  targeted by the tiled target/FPGA work; merged `BufferData` properly and
  validated all existing Rust/Vine buffer tests.
- **Drop raster-parallel experiment-side TiledCache/TiledTarget/parallel prep
  to minimize changes** — rejected/deferred as main path only: it merged
  cleanly and is useful opt-in evidence/harness; kept isolated behind
  benchmark scripts/flags, parity-verified, not wired into default free-roam.
- **Keep command structs by value and rewrite `Array` Fork/refcount** —
  deferred: the render command stream only needs synchronous borrows, so
  reference fields are the smaller semantics-preserving fix; a refcounted/
  shared immutable geometry representation is a larger memory-architecture
  project discussed in `slop/REVC_BLOB_WORLD.md`/`REVC_MEMORY_ARCH.md`.
- **Use direct `Device` draw path instead of backend interface to avoid heap
  overhead** — rejected: must keep swappable backend/native path; references
  reduced the overhead substantially and left default parity unchanged.
- **Full 11 s / 650-tick drive_demo video render now** — deferred to the
  separate video-render pass; a 12-tick smoke (5 frames) compiled and ran
  against final sources with native backend (see below).

## Verification (all measured on final integrated tree)

Host: AMD Ryzen AI Max+ 395, 62 GiB RAM, Linux; release `hivm` built in
private worktree `target` (`export PATH="$HOME/.cargo/bin:$PATH"`).
Commands used:

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release --bin hivm
cargo test --release -p hivm -p ivm --lib       # hivm 32 + ivm 4 passed
cargo test --release --workspace --lib         # hivm 32, ivm 4, ivy 1, vine 8, vine-util 1 passed

./target/release/hivm vine-city/experiments/revc-slice/tests_buffer.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
./target/release/hivm vine-city/experiments/revc-slice/tests_assets.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless
./target/release/hivm vine-city/experiments/revc-slice/tests_collision_blob.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless
./target/release/hivm vine-city/experiments/revc-perf-arith/tests_arith.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
./target/release/hivm vine-city/experiments/revc-perf-runtime/tests_runtime.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
./target/release/hivm vine-city/experiments/librw-world/tests.vi \
  --lib vine-city/librw --lib hivm/hivm --headless
./target/release/hivm vine-city/experiments/revc-play/tests_play_input.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel \
  --lib play_input=vine-city/experiments/revc-play/play_input.vi --headless
python3 vine-city/experiments/librw-caps-scene/run_tests.py --skip-build
python3 vine-city/experiments/revc-raster-fast/run_tests_fast.py --skip-build

python3 vine-city/experiments/revc-slice/run.py
python3 vine-city/experiments/revc-slice/run_freeroam.py
python3 vine-city/experiments/revc-render-backend/run_experiment.py
python3 vine-city/experiments/revc-perf-tiled/verify.py --width 320 --height 180 \
  --flat-workers 1 --tiled-workers 16 --remove-ppm
python3 vine-city/experiments/revc-perf-tiled/verify.py --width 320 --height 180 \
  --flat-workers 1 --tiled-workers 16 --tiled-script verify_tiled_fast.vi --remove-ppm
python3 vine-city/experiments/revc-raster-fast/run_toggle.py \
  --tag integrated_toggle --only bench_quick
python3 vine-city/experiments/revc-play/run_play.py --headless --max-presents 1
```

### Test results

| suite/check | result |
|---|---|
| Rust `cargo test --release -p hivm -p ivm --lib` | **32 hivm + 4 ivm passed, 0 failed** (includes new buffer split/join, cursor, direct read, blob f32, loading/input/native render tests) |
| Rust workspace `--lib` | **46 passed total** (hivm 32, ivm 4, ivy 1, vine 8, vine-util 1, vine_cli/lsp 0), 0 failed |
| Vine `tests_buffer` | `ALL_REVC_BUFFER_TESTS ok=true` (cursor + growable + split/copy tests) |
| Vine `tests_assets` | `ALL_REVC_ASSET_TESTS ok=true` (IFP/pose/generic TXD parity) |
| Vine `tests_collision_blob` | `ALL_REVC_COLLISION_BLOB_TESTS ok=true` (parity/lifetime/tolerant peds) |
| Vine `tests_arith` | hash `3360704960`, identical across fused/unfused behavior |
| Vine `tests_runtime` | `ALL_RUNTIME_TESTS ok=true` |
| Vine `librw-world/tests` | `ALL_GTA_WORLD_TESTS ok=true` (after LF ByteCursor fix) |
| Vine `tests_play_input` | `ALL_REVC_PLAY_INPUT_TESTS ok=true` |
| `librw-caps-scene` | `VERIFICATION: OK (25/25 checks)`, screenshot checksum `128357165` exact reference |
| `revc-raster-fast/run_tests_fast` | `ALL_FAST_RASTER_TESTS ok=true` (canonical default off, opt-in on, fallbacks, alpha/Z/blend/wrap/clamp) |
| `run.py` V0 slice | **45/45 PASS**, state hash `1848565296`, golden hash match; slice 42.62 s, wall 53.65 s (combined note 111.33 s / 130.23 s) |
| `run_freeroam.py` | **62/62 PASS**, state hash `249653925`; 4/4 PPM SHA-256 byte-identical to combined/base (`shoot 727832b1…`, `run 9350d586…`, `drive eac591c0…`, `exit a07f5a87…`); freeroam 60.76 s, wall 111.77 s (combined note 127.14 s / 209.02 s) |
| Tiled verify baseline 320x180 | 3/3 frames 0 differing bytes (`eca5d3c8…`, `ae4e6db1…`, `71a6aa58…`) |
| Tiled verify fast (cache+parallel prep+split target) 320x180 | 3/3 frames 0 differing bytes, same hashes |
| Native backend `run_experiment.py` | `BENCH_DONE ok=true`; Vine vs native PPM SHA identical `e6101d9a…` (0 changed pixels); Vine steady 285.19 ms/frame, native steady 15.21 ms/frame, native setup 107.37 ms, **18.75×** |
| Play headless smoke | `python3 .../run_play.py --headless --max-presents 1` → `ALL_REVC_PLAY ok=true`; full city loaded (31 IDE/36 IPL/33 COL, 4418 models, 9114 placements), first frame `pixels=71419 tris=8456 vis=51`, 1 tick/1 frame |
| Drive demo smoke | temp copy of `drive_demo.vi` with only `OUT=/tmp/...` and `max_ticks=12` → `ALL_REVC_DRIVE_DEMO ok=true`, 5 frames captured (tick 8..12), 25.1 s wall incl. full-city load; original/video render deferred |

### Free-roam benchmark vs combined note

Same `freeroam.vi` scenario (full city + 216 ticks + 4 rendered frames,
320x180), release build, `--bench-raw` output committed as
`vine-city/experiments/revc-integrated/results/freeroam_bench_raw.json` and
summary in `.../results/summary.json`:

| metric | combined `exp/revc-perf-combined` [quoted] | **integrated [now]** |
|---|---:|---:|
| freeroam scenario wall | 127.14 s | **60.76 s** (normalize 57.32 s / process 60.52 s) |
| V0 slice wall | 111.33 s | **42.62 s** (process total 53.65 s) |
| IVM heap peak | 247.59 MiB (`259,613,680 B`, profiled scenario) | **203.68 MiB (`213,577,488 B`)** |
| IVM heap alloc/freed words | 14,920,692,776 each (profiled) | **7,429,473,210 each** |
| interactions / extrinsic | 5.82B / 1.40B (profiled) | **2.95B / 0.639B** |
| RSS peak | 1126.55 MiB | 1071.97 MiB (`1,124,106,240 B`) |
| linear Buffer/Blob stats | peak live 1.40M words, 202 blobs | peak live 1.35M words (1,296,405), 235 blobs / 2,805,960 words (10.7 MiB) |

Note: integrated heap peak is **~44 MiB higher than a direct-Device
diagnostic** (`freeroam_direct` temp copy = `166,109,296 B = 158.41 MiB`;
profiled direct variant `161.7 MiB`), remaining overhead from the generic
render backend command stream (`Array`/resource value copies in HUD/atomic
paths not fully converted to refs). Before the reference fix (`85bd9015`)
the backend command stream peaked at `330,218,080 B = 314.92 MiB`; after the
fix it is below the 256 MiB budget and lower than combined. `--no-fuse-alu`
was smoke-run successfully earlier in integration; final fused numbers above
are default.

Raster-fast opt-in toggle (`bench_quick`, same process alternating):
canonical median `151.056 ms`, fast median `144.582 ms`, **1.045×** median /
1.051× mean; final PPM SHA `67cc20d3…`. Canonical default path and full
freeroam/slice parity unchanged.

## Drive demo video result (`exp/revc-integrated` @ `59b29a43`)

Full-city driving demo rendered and published on the integrated branch:

- `python3 vine-city/experiments/revc-render-backend/run_drive_demo.py --keep-frames`
  completed with exit 0 in **`89.24 s`** render elapsed (down from
  `755.155 s` on `exp/revc-render-backend`, **~8.46× faster**).
- `drive_demo_report.json` (`ok: true`, all 17 checks true): `350` ticks,
  `343` frames, route Littleha `(-1094.50024,-447.617828,10.08323)` ->
  Little Haiti `(-1031.98181,-307.56427,10.0726385)` (`153.3739 m`,
  waypoints `14/14`, boundary waypoint `12`, first Little Haiti frame `319`
  at `tick=327`); streaming `24` sectors loaded / `10` unloaded, `10` initial
  -> `14` active sectors, models `87` loaded / `81` reused / `0` evicted,
  txds `37`, collision added `168` / removed `78` / active `90`, warnings
  `0`; vehicle health `1000.0`, contacts `4`.
- Media identical to the old demo (same SHA-256): MP4 H.264 yuv420p
  `640x360`, 30 fps, 343 frames, `11.4333 s`, `3,992,806` bytes
  (`8c4d2aeec436a7c0c15483a4de1829fef17237da7ca5fe7ee6319d4775c3900f`);
  GIF `480x270`, 10 fps, 114 frames, `11.4 s`, `7,974,459` bytes
  (`435fd3ee09326fdf9a62c97bfad5075834b26e2bfa40fef05a6768b26f61a38b`);
  contact sheet PNG `1956x858`, `7,257,738` bytes.
- Published link/artifacts:
  `/var/home/boris/Projects/vine/slop/screenshots/revc-drive/drive_littleha_haiti.mp4`
  (plus `.gif`, `_contact_sheet.png`, `drive_demo_report.json`), with
  worktree copies in `vine-city/experiments/revc-render-backend/out/drive/`
  and `out/drive/`; raw `frame_*.ppm` are not committed.
- No code fix was needed for the integrated render; the tracked report was
  refreshed with the new elapsed time and `collision_active` field. Loading
  screen window capture on `DISPLAY=:1` did not show the minifb window, so no
  loading PNG was published.

## Remaining caveats / next steps before/after video render

1. Render command stream still costs ~44 MiB/transient heap vs direct Device
   call path; next lever is references for remaining command payloads / HUD
   buffers or shared immutable cached geometry (so `Array` forks are not
   deep-copied by `Array.get` atomic/world draw paths; e.g. use `.at()`
   refs instead of `.get()` copies in hot world/atomic loops).
2. `Buffer::join` exists as host ExtFn + Rust tests; no Vine wrapper exposed
   yet (same as raster-parallel note). `Buffer::split` regions reject
   reserve/resize/append growth (`ERR_LEN`); `freeze` copies region range.
3. Parallel geometry prep remains opt-in and does not scale on IVM (see
   `REVC_RASTER_PARALLEL.md`); TiledCache/TiledTarget are verified but not
   wired into free-roam. Raster-fast remains opt-in (`fast_raster = false`
   default) with canonical parity required.
4. Full 343-frame `drive_demo` video render and `run_drive_demo.py` encoding
   have now been completed on this integrated branch (`89.24 s`, `ok: true`,
   media hashes identical to the old demo; see section above). `drive_demo.vi`,
   `run_drive_demo.py`, selectors, loading/input APIs, and native backend are
   intact.
5. `read_into_calls`/`cursor_*` counters in final `buffer_stats` are
   slot-local and may be 0/lower-bound after buffers are freed/reused (as
   documented in `REVC_DATA_DMA.md`); data-dma direct reads are covered by
   `tests_assets`/Rust caps tests and measured in the data-dma bench.
6. Long multi-district free-roam/streaming parity beyond the current 216-tick
   scenario and hardware/FPGA scanout are still future validation.

## Files/artifacts added/updated for integration

- `vine-city/experiments/revc-integrated/results/{summary.json,freeroam_bench_raw.json}`
- `slop/REVC_INTEGRATED.md` (this note; copied to main workspace `slop/`)
- `slop/REVC_DRIVE_DEMO.md` (updated with integrated rerun; copied to main workspace `slop/`)
- `vine-city/experiments/revc-render-backend/out/drive/{drive_demo_report.json,drive_demo.log,drive_demo_stats.json}` and published media copies in `slop/screenshots/revc-drive/`
- `vine-city/experiments/revc-slice/out/{timings.json,freeroam_timings.json,freeroam_verification.json,tests_buffer.log,tests_collision_blob.log}` + `freeroam_run.log` (current run results)
- `vine-city/experiments/revc-render-backend/out/{bench_raw.json,benchmark.json}`
- `vine-city/experiments/revc-perf-tiled/results/verification.json`
- `vine-city/experiments/revc-raster-fast/out/integrated_toggle_*` (small log/raw/summary; raw PPM removed)
