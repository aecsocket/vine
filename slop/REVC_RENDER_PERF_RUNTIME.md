# REVC_RENDER_PERF_RUNTIME — HIVM/IVM runtime overhead audit & speedups

Status: **implemented, tested, benchmarked** on branch
`exp/revc-perf-runtime` (base `exp/revc-port` @ `ec2ce4cb`), worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-runtime`.

Cross-links: `slop/REVC_RENDER_PERF.md` (workstream index / constraints),
`slop/VINE_TILED.md` (Vine-side tiling + Blob/Buffer memory), `slop/MEMORY.md`,
`slop/RENDER_BENCH.md`, `slop/HANDOFF.md`.

## Hypothesis

The software renderer spends ~7–10 s per 320×180 free-roam frame and ~17 s
for the 320×240 three-view Infernus bench while doing only ~2–11 k triangles.
The suspicion was that the IVM interaction-combinator reducer + generic
host-extrinsic protocol (not raster math) dominates. Profiling confirmed it:
the baseline spent nearly all runtime samples in `ivm::Runtime::{link,
link_wire, graft, interact}` and tiny host wrappers, and every Vine value op /
`Buffer` / `Blob` access crosses an ExtFn node (often with extra `ivm:pair`,
`ivm:unpair`, `ivm:ref`, `ivm:branch` ext calls).

Runtime-only hypothesis tested here:

1. Single-worker mode (default `--workers 1`) does not need atomic RMWs on
   wires/pairs; `xchg`/`lock cmpxchg` in `link_wire`, `free_wire`, `take_pair`
   dominate even in the single-worker path (which normally still runs inside a
   spawned single worker thread).
2. Generic `Buffer`/`Blob` wrapper arity/Result decoding adds avoidable ext
   interactions (Blob load was 5 ext interactions per word; Buffer load/store
   5; raw scalar access can be 1–3).
3. Link dispatch and free-list bookkeeping can be tightened in the reducer.
4. Worker infrastructure (`--workers N`) has heap-splitting and stats
   aggregation edge cases; parallel scaling should be measured separately.

## Profiling method / data

Host: AMD Ryzen AI MAX+ 395 (16 cores / 32 threads), Linux, 62 GiB RAM.
`perf` is not installed and `perf_event_paranoid=2`; used:

- `eu-stackprof` 1 kHz sampling + GNU `gprof` symbol histogram (2-frame unwind;
  treat callgraph arcs as approximate, flat symbol shares as useful).
- `hivm --bench-raw` host timers + `Runtime::Stats` counters. Extended
  `hivm/src/bench.rs` so each `hivm:bench:begin_dep`/`end` frame entry reports
  `render_ms`, `interactions`, and `extrinsic` deltas; this made per-phase VM
  attribution possible without changing program semantics.
- Reproducible microbenchmarks in
  `vine-city/experiments/revc-perf-runtime/` (`micro_ops.vi`, `op_probe.vi`,
  `tests_runtime.vi`, `native_ceiling.c`, `run_bench.py`).
- `eu-stackprof` baseline HUD sample (≈5.5 s of 40 s run): time concentrated in
  `Runtime::link`/`link_wire` (inlined wire follow/swap/free + atomic ops),
  `Runtime::graft` (executes static template instruction lists per loop
  iteration), `Runtime::interact`, and `do_fast`; host callbacks
  (`BufferRuntime::*`, ext closures) were tiny in comparison.
- Baseline HUD 1w: 937,283,759 interactions / 207,781,387 extrinsic in 39.9 s
  = 23.5 M interactions/s, 5.2 M ext/s; 1.23 B heap words allocated/freed
  (~30 M nodes/s); heap peak 1.80 GiB, RSS 2.62 GiB.
- Baseline flat 320×240 3-view 1w: 331,327,849 interactions / 72,822,643
  extrinsic in 17.27 s = 19.2 M IPS; breakdown annihilate 131.66 M,
  copy 66.88 M, erase 29.25 M, graft 19.62 M, extrinsic 72.82 M,
  commute 11.09 M. Heap peak 96.9 MB; 867.5 M words allocated = freed.
- Baseline tests_assets 1w: 304.4 M interactions / 87.0 M extrinsic in 9.84 s
  normalize (12.14 s process incl. 2.28 s Vine compile); heap peak 233 MB,
  RSS 927 MB.
- Per-op probe (N=100k iterations; 1 ext interaction = one completed ExtFn
  call; merge-ext partial interactions are not counted by `Stats.extrinsic`):
  - empty `while` iteration: 8 interactions, 3 ext, ~85–109 ns;
  - + one N32 add: +2 interactions, +1 ext, ~15–25 ns; f32 add similar;
  - Buffer `load_u32` Result API + `or_use`: 5 ext (pair input + ext +
    unpair + branch + caller branch), `Buffer::load_u32` alone 4 ext;
  - Buffer `store_u32` Result API + `or_use`: 5 ext (2 pair + ext + unpair +
    branch);
  - `Blob::load_u32` before change: 5 ext (pair + ext + unpair + branch +
    extra wrapper match branch, double-decoding `Result`); after change:
    1 ext (raw `u32` merge by-value copyable Blob);
  - Buffer raw load: 2 ext (pair + raw ext, no Result decode);
    raw store: 3 ext (2 pair + raw ext).
- `graft` is substantial: Vine compiles every loop iteration body to a
  `Graft` template; `Runtime::graft` allocates/link-wires nodes instruction by
  instruction. Flat 320×240 executes 19.6 M graft interactions (one per loop
  iteration / function expansion), each with an instruction list.

### Per-phase microbenchmarks (ms; release; N=200k loops, P5/P6 = 6×57,600 pixels)

Micro_ops phases are runtime-bound (using bench gate salt) to avoid Vine's
constant-loop compile-time evaluation (see "Compile/startup" below).

| phase | baseline (ec2ce4cb) | after this branch | speedup |
|---|---:|---:|---:|
| P0 pure N32 loop (2.8 M inter / 1.0 M ext) | 87.6 ms | 33.3 ms | 2.63× |
| P1 F32 add+sqrt chain (2.4 M / 1.0 M) | 63.0 ms | 24.4 ms | 2.58× |
| P2 F32 mul/add chain (2.2 M / 1.0 M) | 60.9 ms | 24.4 ms | 2.50× |
| P3 Buffer load+store Result API (8.4 M / 3.4 M) | 247.3 ms | 116.7 ms | 2.12× |
| P4 Blob load chain (before: 4.8 M / 2.0 M; after 3.0 M / 1.2 M) | 146.6 ms | 34.5 ms | 4.25× |
| P5 per-pixel math, 345.6 k iters (20.7 M / 13.1 M) | 532.3 ms | 225.9 ms | 2.36× |
| P6 per-pixel math + depth/color Buffer traffic (27.9 M / 10.1 M) | 753.7 ms | 318.0 ms | 2.37× |
| P7 bulk fill/copy 1M words × 50 (host memcpy/fill) | 15.5 ms | 12.7 ms | 1.22× |
| P8 raw Buffer load+store roundtrip (4.6 M / 2.4 M) | (new API) 57.4 ms | vs P3 116.7 ms | 2.03× |

Numbers above are one earlier near-idle run; the committed full-suite
`results/summary.json` run under light shared-host load gives proportionally
higher ms (P0 38.0, P1 27.1, P2 27.1, P3 133.2, P4 39.6, P5 245.1, P6 348.0,
P7 12.1, P8 66.8 ms; ratios unchanged ~2.2–2.4× for P0–P6, P8/P3 = 2.00×).
Interaction/extrinsic counts are deterministic.

Raw op probe (100k iterations each, after branch, `results/op_probe_raw.json`):
Q0 empty 8.5 ms / 8 inter / 3 ext per iter; Q1 N32 add 11.0 ms / 10 / 4;
Q2 xor 12.6 ms / 11 / 4; Q3 f32 add 11.0 ms / 10 / 4; Q4 Blob load
16.9 ms / 15 / 6; Q5 Buffer Result load 31.1 ms / 24 / 10; Q6 Buffer Result
store 25.1 ms / 19 / 10; Q7 raw load 19.3 ms / 16 / 7; Q8 raw store 20.4 ms /
18 / 8. (The probe's load/store loops include loop/and/add ops, hence >1 ext
per load/store.)

### Native host ceiling (measurement only, NOT a solution)

`native_ceiling.c` runs the same P5/P6 pixel loops natively with `cc -O3`
(host CPU, raw arrays; parity: `s5=1540443768`, `color0=2763274` match Vine):

| kernel (6 × 57,600 px) | native C -O3 | native C -O0 | Vine after branch | ratio (O3 / O0) |
|---|---:|---:|---:|---:|
| pixel math (P5) | 0.88 ms | 2.65 ms | 225.9 ms | ~257× / ~85× |
| pixel math + depth/color buffers (P6) | 0.62 ms | 1.88 ms | 318.0 ms | ~513× / ~169× |

Caveat: C compiler auto-optimizes constant W/DIV and vectorizes; this is an
order-of-magnitude ceiling, not a like-for-like optimized-raster comparison.
Even conservatively, <1–2% of Vine wall time is algorithmic work; >98% is
interaction-net + extrinsic protocol overhead. That is why runtime-level
fixes yield ~1.6–4× without touching renderer algorithms, and why remaining
ceiling is large.

## Changes implemented (all in `hivm/**`, `ivm/**`, experiment dir)

1. **Single-thread non-atomic wire/pair fast path** (`ivm/src/runtime.rs`,
   `runtime/wire.rs`, `runtime/interact.rs`, `runtime/allocator.rs`,
   `runtime/parallel.rs`):
   - `Runtime::single_threaded` is true when only one worker can access the
     heap (`--workers 1` / single-worker normalize; false for `threads > 1`).
   - `link_wire` uses plain load+store (`swap_target_single`) instead of
     `xchg`; `take_pair` uses load+store instead of `xchg`; `free_wire` skips
     `lock cmpxchg` and checks the other half before storing the free marker
     (one store on push, one marker store otherwise).
   - Safety invariant unchanged: one linear access chain per Buffer/port and
     no concurrent access in single-worker mode; parallel mode keeps all
     atomics.
   - This single change gave ~2.4–2.5× on pure math micro loops, ~2.1× P6,
     ~1.8× P3, ~1.5× flat 1w, ~1.6× HUD 1w.
2. **Fast link tag dispatch** (`ivm/src/runtime/interact.rs`): explicit tag
   priority for Wire ports, single tag reads, `#[inline]` on `link`; ~6–7%
   further micro improvement.
3. **Raw `Blob` reads** (`hivm/src/buffer.rs`,
   `hivm/hivm/buffer/buffer.vi`): `Blob` is copyable; `.len` and `.load_u32`
   now take Blob by value and call 1→1 / 2→1 host ext fns returning raw
   `N32` (0 on error), removing `ivm:pair`, `ivm:unpair`, two `ivm:branch`
   decodes. Blob load per loop went 10→6 ext (5→1 for the load itself),
   327→188 ns/iter in probe; P4 4.25× with (1).
4. **Raw generic Buffer scalar API** (`load_u32_raw`, `store_u32_raw`):
   Result-free scalar load/store for generic linear Buffers (0 on load error;
   0/error-code on store), no host/raster semantics. P8 vs P3 shows 2.03× for
   generic roundtrip; recommended for hot renderer loops (raster/tiled
   workstreams) because existing Result API costs 2–3 extra ext interactions
   per access. Existing public Result API unchanged.
5. **Worker infrastructure fixes** (`ivm/src/runtime/allocator.rs`,
   `runtime/parallel.rs`):
   - Fallback heap growth via 512 MiB chunks when a worker exhausts its static
     slice, instead of `expect("OOM")` panic/hang (leaks chunks for process
     lifetime; single-shot host). `--workers 16` HUD now completes instead of
     panicking.
   - Always aggregate worker stats, even if a worker's `interactions()==0`
     (merge-ext partial interactions are uncounted but allocate/free wires;
     skipping them drifted `mem_alloc`/`mem_free`).
6. **Benchmark instrumentation** (`hivm/src/bench.rs`): per-frame
   `interactions` and `extrinsic` deltas in `--bench-raw` JSON (timing/fields
   unchanged; additive keys). `hivm/src/main.rs`: trailing `-- args` forwarded
   to Vine `io.args()` for phase-selectable benchmarks; writes raw JSON on
   failed runs too (useful diagnostics).
7. **Experiment artifacts** in
   `vine-city/experiments/revc-perf-runtime/`: `micro_ops.vi`, `op_probe.vi`,
   `tests_runtime.vi`, `native_ceiling.c`, `run_bench.py`, `README.md`,
   `results/`.

## Before/after on real workloads (sequential runs; update with full suite)

All "after" numbers below are from `results/summary.json` (full suite,
same host, quiet-ish; a few percent run-to-run variance from other parallel
experiments on the shared host). Baselines are either earlier same-host runs
before changes or baseline binary + base `hivm/hivm` lib at `ec2ce4cb`.

- `tests_assets.vi` 1w: process wall 12.14 s → 6.90 s (1.76×), normalize
  9.84 s → 4.54 s (2.17×); interaction/ext counts identical
  (304,409,088 / 87,013,192); process compile ~2.27 s unchanged; all asset
  checks pass.
- `tests_hud.vi` 1w: process wall 42.21 s → 26.37 s (1.60×), normalize
  39.91 s → 24.02 s (1.66×); interactions 937.28 M → 934.68 M (-2.6 M from
  raw Blob loads), extrinsic 207.78 M → 206.48 M; deterministic hash
  `15138585940584535651` unchanged; RSS 2.62 GiB, heap peak 1.80 GiB.
- `mesh-bench-flat` 320×240 3-view 1w: baseline wall 17.51 s / normalize
  17.14 s (frames 4.37/5.54/5.63 s; 331.33 M inter / 72.82 M ext);
  after branch wall 11.41 s / normalize 11.02 s (1.54× / 1.56×; frames
  2.64/3.68/3.78 s); interactions/extrinsic counts identical; heap peak
  96.9 MB unchanged. Repeat same-session run: 11.73 s / 11.36 s (1.51×).
- `mesh-vine-tiled` 64×64 320×240 (uses Blob atlas + per-tile Buffers):
  baseline 1w wall 6.56 s / normalize 6.15 s (136.28 M inter / 32.66 M ext)
  → after 1w wall 4.18 s / normalize 3.76 s (1.57× / 1.64×; 134.81 M inter
  / 31.98 M ext; frames 2.71/1.71/1.73 s → 1.72/1.01/1.04 s).
  16w baseline 2.66 s / 2.24 s normalize → after 2.61 s / 2.19 s (~1.02×,
  neutral: parallel mode keeps atomic wire ops and is dominated by tile
  scheduling/atomics; our raw Blob change reduces its ext count but total
  wall is unchanged within noise).
- `tests_hud.vi --workers 16`: normalize ~4.7 s (5× faster than 1w 24.0 s)
  but currently exits with `vicious circle` (alloc-free = 4 words; see limits;
  the residual reproduces with the original `link` code too).
- Full `run_freeroam.py` (all unit suites + full-city free-roam scenario):
  **exit 0, 60/60 verify PASS, state hash `249653925`, 4/4 PPM frame checks**;
  wall 5:47.7 (user 343.5 s) vs baseline ~10.5 min (user/wall ~1.8× faster).
  Suite timings before → after: core 4.64→3.77 s, script 2.27→2.24 s,
  vehicle 5.41→3.71 s, collision 4.82→3.42 s, weapon 2.23→2.27 s,
  ped 2.45→2.37 s, **HUD 41.71→25.29 s**, camera 2.22→2.23 s,
  assets 11.73→6.40 s, **streaming 151.67→71.56 s**, **freeroam
  402.38→224.04 s** (1.80×; README post-restructure 386.35 s → 1.72×).
  `results/freeroam_run.log`, `results/freeroam_timings.json`,
  `results/freeroam_scenario.log` preserved in the experiment dir.
- Cross-check with profile workstream (`exp/revc-perf-profile` note
  `slop/REVC_RENDER_PERF_PROFILE.md`): baseline 446.5 s instrumented wall
  split ~199 s startup/load, 157.7 s 216 ticks, 86.5 s 4 frames
  (21.6 s/frame; world_opaque 14.65 s, car 4.49 s, blend 1.05 s, player
  0.92 s, HUD 0.45 s, PPM 0.044 s); 10.88 B interactions / 2.69 B extrinsic
  (24.7%), heap peak 1.915 GB, 27.93 B allocated = freed heap words
  (~527 M interactions/frame, ~17.8 M/tick). Our runtime speedups apply to
  all phases (interaction/extrinsic-heavy loops), consistent with the
  1.6–2.2× whole-scenario reduction; the remaining time is still ~80–90%
  VM interaction/extrinsic overhead (native ceiling below), so native
  arithmetic fast paths / AOT remain the largest single-runtime lever.

## Alternatives considered / rejected / deferred

1. **Keep atomic wire operations everywhere** (baseline; rejected): `xchg`
   and `lock cmpxchg` in the hot `link_wire`/`free_wire`/`take_pair` paths cost
   ~60–65% of runtime even in the default single-worker mode. Single-thread
   plain memory accesses are semantically identical; parallel mode retains
   atomics.
2. **Make `Runtime` parallel flag const-generic / duplicate runtime**
   (considered; not selected): a runtime `single_threaded` branch is predicted
   and cheap; avoids duplicating `Runtime` type/monomorphization; measured
   gain already captured. Could revisit for last few % if code-size allows.
3. **Inlining `link`/`link_wire`/`follow`/`free_wire` with
   `#[inline(always)]`** (tested, rejected): slowed micro from ~771 ms to
   ~790–811 ms (code bloat/register pressure); kept `#[inline]`.
4. **Rewriting `link_wire` as an iterative loop to avoid recursion**
   (tested, rejected): 5–13% slower across micro phases; reverted.
5. **Explicit tag `match` rewrite of `Runtime::interact`** (tested,
   rejected): ~3% slower than the original pattern match; reverted; kept only
   the `link` rewrite.
6. **Raw `Blob` via by-value copyable ExtVal** (selected): Blob has `Fork`/
   `Drop` already; by-value methods remove the borrow `Result` wrapper and
   pair/ref protocol. Existing `&Blob` call sites still compile/verified
   (`mesh-vine-tiled` verify, `tests_assets`, HUD). Alternative of keeping
   `&self` and only changing host return shape left 4–5 ext/word (rejected).
7. **Raw generic Buffer scalar methods** (selected as additive API): existing
   `Result`-returning methods preserved for compatibility/error tests; adding
   `load_u32_raw`/`store_u32_raw` lets hot raster loops avoid 2–3 ext
   interactions per access. Renderer call sites weren't changed here to stay
   inside runtime workstream scope and avoid merge churn with raster/tiled
   workstreams; integration is recommended next.
8. **Host fused Buffer pixel/span ops or host rasterizer** (rejected):
   violates architecture constraints (generic linear Buffer + immutable Blob
   only, no raster/tile/depth/blend/sampler semantics; only generic
   memcpy/fill allowed). Bulk `fill`/`copy` already uses host memcpy/fill
   (P7 shows 1M-word fill+copy ×50 in ~12.7 ms vs per-word VM costs).
9. **Arbitrary-arity ExtFn nodes / removing pair packing in IVM** (rejected):
   would change the binary interaction-combinator node model and HIVM ISA;
   kept binary model. Pair packing remains the main residual cost of
   multi-input Buffer ops (`store_u32_raw` still 2 pair ext calls).
10. **Native arithmetic builtins in IVM dispatch (pre-encoded native op IDs
    for `vi:n32:*`, `vi:f32:*`, bitwise/shifts/conversions)** (deferred):
    generic ext call closure/dyn dispatch + type checks + unwrap/wrap are
    measurable (~15–25 ns/op; P5 13.1 M arithmetic ext calls in 225.9 ms).
    Native op enum table in `call` could skip dyn closure/ExtVal type decode
    and reduce P5 further; but merge-ext partial interaction/node allocation
    still dominates and changing `vine_util::arithmetic` `Define` impls is
    cross-crate work. Next high-leverage runtime step if more single-thread
    speed is needed.
11. **JIT / AOT compile Vine nets to native code** (deferred): would remove
    interpreter/graft overhead for pure loops/templates but is a major new
    backend, diverges from interaction-net/HIVM model unless AOT targets HIVM
    instruction graph; host native rasterizer is forbidden. Quantified ceiling
    (C P6 0.62–1.88 ms vs Vine 318 ms) shows large theoretical headroom but
    this is a separate long-term workstream (HIVM machine lowering).
12. **Vine compiling constant-bounded pure loops at compile time** (observed,
    not exploited): micro P5 with constant `PIXELS` folded/compiled to ~11 ms
    / 346 k interactions (extra 2.5 s compile) vs 536 ms runtime-bound;
    renderer loops use runtime dimensions so this doesn't apply; benchmarks
    use runtime-gate salt to avoid misleading numbers. Compile-time cache or
    selective evaluation deferred.
13. **Worker pool / dynamic heap sharing** (partial): static 8 GiB split into
    equal worker slices caused HUD 16w OOM panic/hang; fallback 512 MiB chunks
    added. Full shared/dynamic heap slice pool and worker reuse across runs
    deferred; fallback chunks intentionally leaked for process lifetime.
14. **Parallel HUD residual `vicious circle` (alloc-free 2–4 words)**:
    reproduced with original `link` code after our rewrite was reverted, so
    pre-existing in parallel IVM reduction, not caused by these changes;
    interaction counts exactly match 1w (934,679,543); all active queues are
    empty at worker exit. Left documented; default 1w is exact and flat/
    tests_assets parallel runs are exact. Suspect rare lock-free wire
    link/free race/accounting in multi-worker mode; fixing needs dedicated
    concurrency work.
15. **Host locks/atomics in Buffer data path** (rejected): Buffer/Blob hot
    paths remain lock-free (slot table + OnceLock Blob, single linear owner);
    only alloc/free metadata uses a short Mutex.
16. **Worker count in Vine/library semantics** (rejected per architecture):
    `--workers` stays a host HIVM flag; Vine libraries assume nothing about
    worker count/threads.

## Limits / open questions

- Single-thread fast path gives no speedup in multi-worker mode; parallel
  gains depend on workload parallel structure (HUD 16w ~5×, flat 16w only
  ~1.05× due to linear color/depth dependency chain and imbalance; tiled
  renderer parallelizes tiles on disjoint Buffers).
- Full free-roam parity/timing must come from the full `run_freeroam.py`
  run; compile time per process (~2.2 s for revc libraries, ~0.3–0.4 s for
  mesh experiments) is unchanged/not optimized.
- Native arithmetic fast path, better ext call ABI, and parallel residual
  race remain open; raw Buffer API needs adoption in hot renderer code to
  benefit frames (Blob raw already used by render textures).
- Measurements vary a few percent run-to-run; benchmark on an idle machine
  (avoid concurrent heavy jobs) and compare same-host release builds.

## Next steps (priority order)

1. Raster/tiled workstreams: switch hot per-pixel color/depth buffer
   `load_u32`/`store_u32` loops to `load_u32_raw`/`store_u32_raw` (generic
   Buffer API, preserves linear ownership) — expected ~2× on Buffer roundtrips
   and removes ~3 ext interactions/pixel-load.
2. Native builtin fast-path for `vi:n32:*`/`vi:f32:*` arithmetic ext ops in
   IVM `call()` (or table of direct fn pointers + pre-checked type ids) to cut
   ext overhead in both current and tiled renderers.
3. Investigate multi-worker `vicious` residual (2–4 words) and dynamic/shared
   heap slices; then evaluate `--workers 16` on full free-roam once parity is
   clean.
4. Profile full free-roam phases (load/stream/tick/frame) with the new
   per-frame interaction deltas; fold runtime findings with workstreams 1–4.
5. Longer term: AOT/HIVM instruction lowering for hot loops/templates if the
   interaction-net interpreter remains the bottleneck.
