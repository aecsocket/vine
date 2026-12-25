# HANDOFF — Vine City renderer / RenderWare port

Status: active experiment branch **`exp/mesh-vine-tiled`** at commit
`7511ead4` (plus `0c6bd934`, `ba9e6d08`; base `exp/mesh-bench-flat` @
`62dbd97c`).  Worktree:
`/var/home/boris/Projects/worktrees/vine-city/exp-mesh-vine-tiled`.

Read this first, then the topic notes below (same `slop/` directory):
- `slop/VINE_TILED.md` — current Vine-native tiling architecture, host
  Buffer/Blob memory, benchmark/tile-size sweep, alternatives considered.
- `slop/TILED.md` — earlier host `TiledRuntime` experiment (now superseded;
  host runtime was deleted on `exp/mesh-vine-tiled`).
- `slop/RENDER_BENCH.md` — controlled flat vs tiled benchmarks.
- `slop/MESH.md`, `slop/DISPLAY.md`, `slop/MEMORY.md` — parser/mesh,
  display/capability, and linear-memory history/alternatives.

Game assets are read-only through git-ignored symlink
`vine-city/references/gtavc` (infernal assets `extracted/infernus.{dff,txd}`,
`models/generic/wheels.{DFF,TXD}`; full VC install under that symlink).
Reference clones `vine-city/references/reVC` and `librw` are read-only. Never
commit assets/references.

---

## Authoritative user architecture decisions (updated Dec 2026)

These answers override older prototype assumptions in earlier notes:

1. **Inets are the async runtime.** An interaction does not run until both
   ports are fulfilled; a wire with no value is a pending future and the
   interaction is not queued. Use this for frame timing/blocking:
   `acquire()` / next-frame waits are just unresolved wires resolved when it
   is time (like atomics). Do **not** build a blocking Condvar host frame
   loop or a host-side future mechanism; represent pending events as dangling
   wires / inet interactions.
2. **Split coarse `&IO` into capabilities**: `Asset`, `Display`, `Input`
   (`Keyboard`/`Mouse`, ...), etc. RenderWare/Vine City does **not** receive
   the raw `&IO`; the kernel/HIVM takes `&IO`, mints capabilities, and passes
   them to the RenderWare library / Vine City.
3. **Display/surface**: a linear buffer is fine for now, but keep the layer
   abstract enough to swap later (e.g. tiled scanout, page flip, different
   memory layouts). Do not bake row-major linear presentation into
   RenderWare/UI code.
4. **Blob / shared lifetime**: use the linear type system like `Shared` — a
   Blob is basically a Shared linear/read-only object. Keep explicit
   lifetime/ownership semantics; no VM-level atomic refcount hooks.
5. **Workers/parallelism**: Vine assumes nothing about threads/parallelism;
   that is a host/HIVM scheduling choice. For benchmarks use **16 threads**;
   do not encode 16 workers into language/library semantics.
6. **No hardware acceleration** except `memcpy` and `fill` for `Buffer`s (and
   only for Buffers). No raster units, GPU fixed-function units, or hardware
   tile/depth/blend/sampler in the Rust host. All rendering semantics stay in
   Vine; host memory layer is generic.
7. **References allowed, mutable aliasing not.** Refs (`&T`) are fine, but a
   reference to a shared mutable RenderWare item (e.g. `Buffer`) must **not**
   be cloneable/fan-out-able in a way that creates concurrent mutable
   aliasing. Shared mutable state is forbidden; use linear ownership or
   immutable shared/read-only objects.
8. **No concept of processes** (no protection domains/process model for now).
9. **RenderWare is just a library** — it is not a process/domain. Kernel/HIVM
   mints caps; the game/RenderWare library consumes them.
10. **IO details**: think ring buffers for Input/etc., but keep interfaces
    abstract so we can revisit/replace them.

Consequence: do not reintroduce `Arc<Mutex<...>>` around render state,
Buffers, or tile data. Host storage is generic linear memory; concurrency
comes from disjoint linear ownership + immutable read-only fan-out + inet
scheduling.

---

## Current implementation state

### Host (`hivm`) — generic linear memory only

Files: `hivm/src/buffer.rs`, `hivm/hivm/buffer/buffer.vi`,
`hivm/src/main.rs`, `hivm/src/lib.rs`, `hivm/hivm/hivm.vi`.

- **Removed** `hivm/src/tiled.rs`, `hivm/hivm/tiled/tiled.vi`,
  `TiledRuntime`, tile keys/page table/pool, fused `tile_frag`/`tile_blend`,
  host `--tiled-stats`, and all host tiling semantics.
- `Buffer`: linear ExtVal handle `(slot, generation)` in a fixed 4096-slot
  host table. `BufferRuntime` owns slots; ExtFn closures borrow
  `&'ivm BufferRuntime` (no `Arc<Mutex<BufferState>>`). Slot data lives in
  `UnsafeCell<SlotData>`; safety rests on the `Buffer` linear invariant
  (one active access chain per slot; disjoint slots may be concurrent).
  Reads (`len`, `load_u32`, `load_u8/u16/u32_le`, `read_u32s`, `export_ppm`)
  use immutable shared access; mutating ops use exclusive slot access.
  Fixed capacities: `MAX_SLOTS = 4096`, `MAX_BLOBS = 4096`.
  `Buffer::alloc/free` take a small allocator mutex (metadata only); hot
  `load/store/fill/copy` do not.
- `Blob`: copyable ExtVal (`COPY=true`) handle to an immutable word slice.
  `Blob::freeze(buffer)` consumes a linear `Buffer`, moves its `Vec<u32>` into
  a `OnceLock<Box<[u32]>>` slot; `Blob::load_u32` is lock-free and safe for
  concurrent reads/fan-out. Blobs are currently pinned for runtime lifetime
  (no free/refcount yet) — next evolution should model explicit Shared-style
  lifetime, no VM atomic hooks.
- `hivm --workers N` (default 1) passes `N` to
  `Runner::normalize(false, N, StdHooks)` (IVM `normalize_parallel`).
  Benchmarks use `--workers 16`. IVM `normalize_parallel` splits the 8 GiB
  heap across workers (512 MiB/worker at 16) and dynamically shares
  `active_slow` pairs.
- `hivm --bench-raw` now also reports `workers_spawned`, `workers_used`,
  `worker_min`, `worker_avg`, `worker_max`, `work_move`, `time_clock_ms`,
  `time_total_ms` (commit `0c6bd934`).

### Vine native tiled renderer

Files:
`vine-city/experiments/mesh-vine-tiled/vine_tiled_lib.vi` (main lib),
`main.vi` (32×32 timed bench), `verify.vi` (32×32 verify export),
`main_ts{1,2,4,8,16,32,64,128,256}.vi` (tile-size variants),
`bench_tiles.py`, `run_bench.py`, `verify.py`, `README.md`.

- Parses/preprocesses Infernus + wheels using `mesh-tiled/mesh_lib.vi`
  (corrected `_dam`/`_vlo`/`_lo` filtering, wheels.DFF/TXD merged 16 textures,
  `wheel_rim_l0` scaled 0.74 attached to four wheel dummy frames).
- Decodes 16 textures into a linear Buffer then freezes to an immutable atlas
  `Blob`.
- Per view: prepares screen-space triangles (same math as corrected flat
  renderer), packs each triangle into 29 words in a frozen `Blob`; bins into
  `bin_offsets` + `bin_indices` frozen `Blob`s; creates `Array[N32]` tile ids;
  `Array::map_unordered` fans out **independent tile tasks**.
- Each tile task owns its own mutable linear tile `Buffer` (`2*ts*ts + 8`
  words: color, depth, 8 stats words), reads tri/bin/atlas `Blob`s
  lock-free, does depth/cutout/smooth-alpha/shading in Vine against its own
  Buffer, returns the Buffer. Results are composited sequentially into the
  row-major final color `Buffer` and tile Buffers freed; composite is inside
  timed view.
- `ViewStats` returned to caller includes prep/bin/fragment/blend/rows/end_dep
  counts; `render_view_vine_tiled(..., ts)` now takes tile size parameter.
- Default `main.vi` / `tile_size` constant is still **32** (must update to
  64; see next actions).

### Verification

- `verify.py --workers 16`: **byte-identical** tiled vs flat for all 3 views
  (`rear34`, `top`, `front34`) at **320×240, 480×360, 960×540**; 320 also
  matches corrected `mesh-tiled` screenshots. `results/verification.json` ok.
- 64×64 tiled verified byte-identical at 320×240 via `verify_ts64.vi`
  (temporary one-off run; add permanent verify variants if needed).
- `cargo test -q -p hivm -p ivm --release` passes.
- `run_bench.py` flat vs tiled 16-worker results (default 32 tile):
  - 320×240: flat 10.90 s / 144.7 MiB heap / 275.5 MiB RSS vs tiled 2.50 s /
    277.6 MiB / 422.6 MiB → 4.36×
  - 480×360: 16.42 s vs 3.19 s → 5.15× (heap 144.3 vs 538.7 MiB; RSS
    276.6 vs 686.7 MiB)
  - 960×540: 24.27 s vs 5.44 s (constant-32 pre-param build; parameterized
    32 measured 6.18 s) → ~4× (heap 188.7 vs 1,328 MiB; RSS 323 vs 1,469 MiB)
- Tile sweep at **960×540, 16 workers** (`bench_tiles.py`,
  `results/tiles_w16/960x540/summary.json`):
  - 256×256 (4×3=12 tiles): 5.53 s, heap 396 MiB, RSS 579 MiB, active 2.49
  - 128×128 (8×5=40): 4.34 s, heap 405 MiB, RSS 569 MiB, active 3.50
  - **64×64 (15×9=135): 4.33 s, heap 475 MiB, RSS 634 MiB, active 4.32**
  - 32×32 (30×17=510): 6.18 s, heap 1,328 MiB, RSS 1,483 MiB, active 5.58
  - 16×16 and below (8/4/2/1): **panic OOM** in worker `allocator.rs:93`
    on >512 MiB per-worker heap slice, then process hangs until timeout.
    **1×1 = 518,400 tile tasks/Buffers** — infeasible with this
    Buffer-per-tile/map architecture; pixel-level parallelism would need a
    different design (row/span tasks, shared read-only geometry, disjoint
    output regions).
- User preference: **64×64 is a good spot** (128 trades memory slightly;
  64 is fastest / near-best and lower overhead than 32).
- Worker profile at 960×540 (32 tile): 16 spawned/used, average only ~6
  workers active, per-worker interactions min/avg/max = 25.0M/49.6M/71.4M
  (1.44× imbalance); ~32 s summed worker time over ~5 s wall. Main limits:
  serial prep/bin/pack/composite/clear, tile task tail/imbalance, per-tile
  linear chain, limited IVM work-sharing exposure, and huge per-word
  ExtFn/interaction counts (793M interactions, 204M extrinsic, 2.19B words
  allocated at 960).

### RenderWare / VC support status

Implemented subset: basic DFF clump/frame hierarchy/geometry/materials/
atomics/NodeName; TXD D3D8 DXT1/3/5 + basic uncompressed level-0 decode;
textured Vine rasterizer with depth/cull/perspective UV/nearest/flat light/
two-pass alpha; corrected Infernus wheels preprocessing; flat and tiled
backends; RenderWare-style Device/trace experiment exists separately on
`exp/mesh-device-trace` @ `2e761ef8` (not merged).

Still missing (renderer roadmap; mostly pure implementation unless marked):
- **Core RenderWare/object layer**: RwStream/chunk IO/plugins/lifetimes;
  full DFF geometry formats (multiple UVs, prelit vertex colours, native
  streams, strips/more index formats, morphs, older versions); TXD/raster
  full formats + mipmaps + filtering/addressing + cube/volume/render targets;
  cameras/lights; RwCamera/RwLight/RwRaster/RwTexture/RwMaterial/RwWorld
  runtime objects; plugin registry.
- **Render states/material pipeline**: ztest/zwrite/compare/z-bias, cull
  none/front/back, full blend functions, alpha test/ref, fog enable/color/
  density, stencil states, shade modes, per-texture filter/addressing,
  vertex alpha/colors, surface properties, render-state validation,
  pipeline callbacks/stages/sorting.
- **Lighting/clipping**: ambient/directional/omni/spot lights, per-vertex
  lighting/specular, prelit world, timecycle lights; full frustum/all-plane
  clipping or guard band, scissor/viewport/clear, ortho/2D projection.
- **Animation/skinning/FX**: `rpSkin`, anim/HAnim, morph/UV animation,
  MatFX (env maps/dual tex/UV transforms/bump), 2dfx, primitives/FX.
- **2D immediate mode/UI**: im2d sprites/rects/lines/triangles, im3d lines/
  primitives, fonts/charset, HUD/radar/menus/text/credits/console.
- **World/streaming & GTA integration** (needs inet/IO architecture, see
  decisions): WorldSector/world streaming/LOD/culling/visibility plugins;
  IMG/IDE/IPL/gta.dat/TxdStore/model stores/collision; generic vehicle/world
  model preprocessing; CRenderer/CInstance/visibility/alpha ordering;
  vehicles/peds/buildings/props/weapons; shadows/skidmarks/glass/particles/
  water/clouds/weather/timecycle/coronas/pointlights/post effects/2dfx.
- **Parallel/perf work**: parallelize prep/bin/pack/composite, use 64×64
  default (static constant), load balancing/only nonempty tiles, preallocate/
  reuse tile buffers, add generic Buffer `split/join`/views or mapped/bulk
  spans, maybe explicit tile-major scanout (abstraction per decision #3).
- **IO architecture to implement per user answers**: split `&IO` capabilities
  (`Asset`, `Display`, `Input`, ...); kernel/HIVM mints and passes caps;
  RenderWare/Vine City does not see `&IO`; ring-buffer abstraction for
  input/IO; frame timing via unresolved wires (no blocking host loop);
  Blob/Shared linear lifetime; no processes.

### Other branches / alternatives (preserve, don't delete)

- `exp/mesh-base` @ `6687386d`: flat Buffer reference + 1080p band/tile chunk
  path, heap/allocator fixes.
- `exp/mesh-shared-explicit` @ `46b84277`: selected explicit-refcount
  `Shared<T>` linear-handle approach; library Surface over Buffer; no VM
  hooks. `exp/mesh-shared-copyable` @ `cd100f93`: VM-hook copyable/atomic
  refcount prototype — **deferred/rejected** because user does not want
  atomics in VM; retain notes/control results.
- `exp/mesh-tiled` @ `f1c0aa5a`: old host `TiledRuntime` + fused fragment
  ops; superseded by `exp/mesh-vine-tiled`; historical only.
- `exp/mesh-device-trace` @ `2e761ef8`: RenderWare object/Device seam +
  RecordingDevice/SoftDevice/traces; likely foundation for the RenderWare
  library/Device boundary later.
- `exp/mesh-bench-flat` @ `62dbd97c`: flat 16-worker benchmark.

### Immediate next actions for the next agent

1. **Switch default tiled path to 64×64** (change `tile_size` constant /
   compile-time constant in `vine_tiled_lib.vi`; remove dynamic parameter
   overhead if possible, keep main_ts variants for sweep). Re-run
   `run_bench.py`/`verify.py` and commit updated summary/verification.
2. Fix worker OOM/fault behavior: small-tile OOM panics a thread and hangs
   the process; propagate failure (at least document / use larger/shared heap
   for experiments). Per decision #5, don't make 16 workers part of the
   language; keep it a bench/host scheduling parameter.
3. Profile/timing breakdown of tiled view stages (prep, pack, bin, map/
   raster, composite) to target serial phases; parallelize prep/bin and
   composite or adopt tile-major scanout abstraction (decision #3).
4. Continue RenderWare core/Device library work (RwStream/plugins, full
   material states/lighting/clipping/mips, then 2D/immediate/fonts, then
   world/streaming/skinning/FX) while respecting the IO/capability/linear
   memory decisions above.
5. Keep `slop/` updated and preserve rejected alternatives; don't reintroduce
   `Arc<Mutex>` render state or host tile semantics.
