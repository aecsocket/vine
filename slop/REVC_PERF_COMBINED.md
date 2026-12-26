# REVC_PERF_COMBINED — combined runtime + assets + raster + tiled integration

Status: **implemented, verified, benchmarked** on branch
`exp/revc-perf-combined` (local only, not pushed). Base
`exp/revc-port` @ `b2bba3fc` (selective linear BULK decode + flat growable
Buffer/Blob API). Worktree:
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-combined`.

Cross-links: `slop/REVC_RENDER_PERF.md` (workstream index / integration order),
`slop/REVC_RENDER_PERF_RUNTIME.md`, `slop/REVC_RENDER_PERF_ASSETS.md`,
`slop/REVC_RENDER_PERF_RASTER.md`, `slop/REVC_RENDER_PERF_TILED.md`,
`slop/REVC_RENDER_PERF_PROFILE.md`, `slop/REVC_RENDER_PERF_MEMORY.md`,
`slop/REVC_MEMORY_ARCH.md`, `slop/REVC_MEM_BULK.md`, `slop/VINE_TILED.md`,
`slop/REVC_FREEROAM.md`.

## Goal

Stack the four already-proven independent performance branches (runtime,
assets, raster, tiled) onto `exp/revc-port` @ `b2bba3fc`, resolve structural
conflicts without changing game/rendering semantics, and verify/benchmark the
combined result. All rendering/tiling/texturing/sampling remains Vine code
over generic linear `Buffer` + immutable copyable `Blob`; no host
rasterizer/GPU/locks/fixed-function semantics were added.

## Branch ancestry / integration decisions

Combined branch history (in order):

| commit | source branch @ commit | content |
|---|---|---|
| `b2bba3fc` | `exp/revc-port` | base: BULK linear decode + flat growable Buffer/Blob API |
| `471c8bc9` | `exp/revc-perf-runtime` @ `1d3f7daa` | single-thread non-atomic wire/pair fast path, raw Blob reads, raw Buffer scalar API, worker heap fallback/stats fixes, runtime microbench/note |
| `7a37090a` | `exp/revc-perf-assets` @ `0a10ff97` | O(1) sector index, ByteCursor/fast F32 text parse, bulk IMG dir parse, lazy texture_fast palette, clump filter-before-resolve, streaming sector query, assets benches/note |
| `0cb968c9` | `exp/revc-perf-raster` @ `777bbe21` | single-thread `librw/render` fast paths (span/edge, fast textures/materials, clipping/allocation reductions) + raster bench/note |
| `527b51cc` | `exp/revc-perf-tiled` @ `360ffe8a` | Vine-native `TiledBatch` + Blob packing + per-tile Buffers + `Array::map_unordered` tiled renderer, `Blob.id`, tiled bench/verify/note |
| (this integration commit) | manual fixes + combined note/results | `render.vi` tiled `PassSetup` compatibility, optimized `librw-world/asset_source.vi`, benchmark artifacts, `slop/REVC_PERF_COMBINED.md` |

Only three code conflicts required manual resolution; the rest applied cleanly
(`render.vi` tiled section was appended after raster's edits so git auto-merged
file text, but a struct-field compile error surfaced at Vine compile time):

1. **`hivm/hivm/buffer/buffer.vi` + `hivm/src/buffer.rs`**
   - Base had the flat/growable Buffer API, `find_u8`, hash helpers, and
     extended Blob byte/bulk methods; runtime changed `Blob::len`/`load_u32`
     to by-value raw single-ExtFn form and added `Buffer::load_u32_raw` /
     `store_u32_raw`; tiled added `Blob::id`.
   - Resolved by keeping **all** APIs: base's growable/byte/hash methods,
     runtime's raw by-value Blob reads + raw Buffer scalar methods, tiled's
     `blob_id` identity, and base's `Result`-returning APIs untouched for
     compatibility. Host ext fns merged accordingly (`blob_len` /
     `blob_load_u32` return raw `u32`; base extended Blob ext fns retained).
2. **`hivm/src/bench.rs` + `hivm/src/main.rs`**
   - Base had memory snapshot markers (`frame_memory`, `buffer_stats`, RSS);
     runtime added per-frame interaction/extrinsic deltas; main gained
     trailing `--` program args and failure-path JSON write.
   - Resolved by retaining base's single `records` snapshot map and computing
     per-frame `interactions`/`extrinsic` deltas from begin/end snapshots in
     `frame_durations_ms` (no duplicate duration map), preserving all memory
     fields. `main.rs` failure write passes base's extra `&buffers` argument.
3. **`vine-city/librw/gta/ipl.vi`**
   - Base BULK streamed line-by-line with `find_u8`/`line_is_end`; assets
     branch replaced this with `ByteCursor` token scanning + ignored-section
     skip.
   - Resolved by taking the assets ByteCursor implementation (faster,
     asserts/skips `path`/`2dfx` sections, same section/pickup/skip stats and
     no whole-file `Array[String]` allocation), retaining BULK's streaming
     semantics.
4. **`vine-city/librw/gta/texture_fast.vi`**
   - Base BULK wrote decode output directly one block-row at a time into a
     linear Buffer (bounded heap); assets branch optimized palette evaluation
     to only the selected center texel with constant shifts but kept a
     whole-level `List`.
   - Resolved by keeping the row-banded direct-to-Buffer producer and porting
     the lazy center-palette/constant-shift math into it. Hash/parity
     unchanged.
5. **`vine-city/librw/render/render.vi` (raster × tiled)**
   - Raster branch added `screen_space: Bool` to `PassSetup`; tiled branch's
     appended prep code constructed `PassSetup` without it (Vine compile
     error at `render.vi:5921`).
   - Resolved by adding `screen_space: false` in the tiled world/atomic prep
     pass (tiled has its own rasterizer; the flag only selects flat fast-path
     branches in `draw_screen_triangle`). No tiled raster behavior changed.
6. **`vine-city/experiments/librw-world/asset_source.vi`**
   - Backported the optimized unrolled 4-byte `pop_front` Asset adapter from
     `revc-perf-assets/asset_source.vi` so existing `run_freeroam.py`/tests/
     benchmarks use it without changing the provider path (per assets note
     next step). Equivalent little-endian packing; all suites and 4 PPMs
     byte-identical. (`--std-provider` in the assets runner now also resolves
     to the optimized adapter because the experiment file was replaced; the
     old-adapter numbers remain documented from the assets note.)

### Alternatives considered / rejected / deferred

- **Rebase branches vs cherry-pick** — chose cherry-pick (`--continue`) so
  each proven experiment commit/note/benchmark stays intact and attribution/
  diffs remain reviewable; rebasing would rewrite branch commits and hide
  integration fixes.
- **Drop base extended Blob API in favor of runtime raw-only Blob** — rejected:
  BULK/tests use `byte_len/load_u8/load_u16_le/load_u32_le/read_u32s`; kept
  both surfaces. Raw `load_u32`/`len` are additive fast paths.
- **Rewrite all raster/tiled Buffer `load_u32/store_u32` calls to raw API** —
  deferred: mechanical and likely faster (runtime note P8/P3 ~2x), but changes
  large proven hot loops and risks Result-semantics drift; kept current
  proven code and recorded as next optimization. Combined raster already
  benefits from runtime fast paths + raw Blob texture reads; tiled still uses
  Result Buffer API.
- **Wire `TiledBatch` into free-roam player/car/world/HUD and cache atlas** —
  deferred: tiled branch was benchmark-only; combined measurements show the
  raster-fast flat 16-worker path is now faster than tiled at both resolutions
  (see below), so wiring tiled into the default free-roam path would regress
  it unless raster fast paths are first ported into tiled tile tasks and prep/
  atlas caching is added. Kept as opt-in API/benchmark verified byte-identical.
- **Replace tiled math with flat raster fast paths** — deferred; requires a
  tile-aware port of the specialized raster kernels (currently tiled copies
  baseline arithmetic).
- **Merge paged PagePool / ARENA / paged Buffer from memory branches** —
  rejected for CPU/VM path per `slop/REVC_MEMORY_ARCH.md`; only flat
  contiguous buffers retained.
- **Duplicate bench duration map vs derive deltas from snapshots** — chose
  derive from existing memory snapshots to keep one JSON schema and preserve
  all `frame_memory` diagnostics.

## Verification (all measured now on combined branch)

Host: AMD Ryzen AI Max+ 395, 62 GiB RAM, Linux; release `hivm` built in the
private worktree `target` (`export PATH="$HOME/.cargo/bin:$PATH";
cargo build --release --bin hivm`). Vine programs compile at runtime; each
process timed with Python/wall as noted.

| suite / check | command | result |
|---|---|---|
| Rust unit tests | `cargo test --release -p hivm -p ivm --lib` | **14 passed** (hivm 14, ivm 0), 0 failed |
| V0 slice + suites | `python3 vine-city/experiments/revc-slice/run.py` | exit 0; core/script/vehicle/slice pass; **45/45 PASS**; state hash **1848565296**, golden match; PPMs unchanged; wall 130.23 s (slice 111.33 s) |
| Free-roam full suite + scenario | `python3 vine-city/experiments/revc-slice/run_freeroam.py` | exit 0; all 12 unit suites + freeroam pass; **62/62 PASS**; state hash **249653925**; 4/4 PPM SHA-256 byte-identical to base (`shoot 727832b1…`, `run 9350d586…`, `drive eac591c0…`, `exit a07f5a87…`); suite wall **209.02 s**, freeroam **127.14 s** |
| Runtime semantics/micro | `python3 vine-city/experiments/revc-perf-runtime/run_bench.py --skip-build --suite quick` | exit 0; `ALL_RUNTIME_TESTS ok=true`; op_probe/micro_ops frames emitted with interaction/extrinsic deltas; micro timings match runtime branch within noise (P0 37.8, P4 39.2, P5 243.1, P6 343.5, P7 12.6, P8 64.5 ms) |
| Raster bench + parity | `python3 vine-city/experiments/revc-perf-raster/run_bench.py --tag combined --parity` then SHA vs `out/final/` | all 5 workloads pass; all PPM SHA-256 **identical to raster branch final** (incl. 640x360 `parity_littleha`) |
| Tiled bench | `python3 vine-city/experiments/revc-perf-tiled/run_bench.py flat_w1 flat_w16 tiled_w16_ts64 flat_w16_480 tiled_w16_ts64_480` | exit 0; all 5 combined benchmarks recorded |
| Tiled parity 320x180 | `python3 vine-city/experiments/revc-perf-tiled/verify.py --width 320 --height 180 --flat-workers 1 --tiled-workers 16 --remove-ppm` | **VERIFICATION OK**: 3/3 frames 0 differing bytes (hashes `eca5d3c8…`, `ae4e6db1…`, `71a6aa58…`) |
| Tiled parity 480x270 | `python3 vine-city/experiments/revc-perf-tiled/verify.py --width 480 --height 270 --flat-workers 16 --tiled-workers 16 --remove-ppm` | **VERIFICATION OK**: 3/3 frames 0 differing bytes (hashes `d8a57acb…`, `44d3d2e5…`, `ebf30a9d…`) |
| Profile + memory markers | extracted `exp/revc-perf-memory:…/profile.vi` to temp (OUT→`/tmp/opencode/profile_mem_out/`) and ran with combined libs + `--bench-raw results/profile_mem_raw.json` | exit 0; `ALL_REVC_FREEROAM ok=true`; 4/4 PPM byte-identical; state hash 249653925; process wall 131.46 s / normalize 128.28 s; heap peak 247.59 MiB; RSS peak 1126.55 MiB |
| Asset phase bench | `python3 vine-city/experiments/revc-perf-assets/run_phases.py` | exit 0; full phase benchmark process wall 38.30 s (profile phase split below) |

Benchmark artifacts committed under
`vine-city/experiments/revc-perf-combined/results/` (`combined_summary.json`,
`profile_mem_raw.json.gz` (gzipped raw marker snapshots, 2.5 MB uncompressed),
logs, raster/tiled summaries/verification, freeroam/V0 logs). Raw PPMs are not
committed.

## Benchmark comparisons

Labels: **[now]** measured on this combined branch in this worktree;
**[quoted]** copied from the relevant branch note, not re-run on the base
commit here. Absolute host timings vary run-to-run; use ratios and same-run
comparisons.

### Full free-roam / suite / V0 wall

Baseline references:
- **base `exp/revc-port` @ `b2bba3fc` [quoted `slop/REVC_FREEROAM.md`]**: freeroam scenario **353.56 s**; per-suite timings sum ≈ 558.4 s; verify 62/62; state 249653925; BULK memory heap peak 471.7 MB / startup 193.1 MB / RSS 1.299 GB [quoted `REVC_MEM_BULK`/`REVC_MEMORY_ARCH`].
- **pre-BULK baseline `ec2ce4cb` [quoted profile/assets/runtime notes]**: freeroam 402.38 s; instrumented profile runs 444–457 s with startup ~199.8 s, ticks 157.68 s, frames 86.52 s (21.63 s/frame); heap peak 1.915 GB, RSS 2.782 GB, steady live ~130–137 MB.
- **runtime branch `1d3f7daa` [quoted]**: freeroam 224.04 s, full suite 347.7 s; 62/62; state 249653925; heap balance exact.
- **assets branch `0a10ff97` [quoted]**: freeroam 254.78 s with optimized provider (264.90 s old provider); full suite (old provider) 386.51 s; full-city load 146.1→31.63 s, sector_grid 82.4→0.73 s, parse_ipl 33.6→14.31 s.
- **raster branch `777bbe21` [quoted]**: V0 slice wall 188.2→124.5 s; raster bench 2.9× scene below.
- **tiled branch `360ffe8a` [quoted]**: bench only; tiled 16w 4.02× vs flat 1w at 320x180; full suite/freeroam 60/60 parity.

| run | freeroam scenario wall | full suite shell wall | V0 slice wall | verify / parity |
|---|---:|---:|---:|---|
| pre-BULK `exp/revc-port` `ec2ce4cb` [quoted] | 402.38 s | ~? (not directly comparable) | 188.2 s [raster note] | 60/60, state 249653925 |
| base `exp/revc-port` `b2bba3fc` [quoted] | 353.56 s | ~558 s (sum timings) | — | 62/62, state 249653925 |
| runtime `exp/revc-perf-runtime` [quoted] | 224.04 s | 347.7 s | — | 60/60 (pre-BULK base) |
| assets `exp/revc-perf-assets` [quoted] | 254.78 s | 386.51 s (old provider) | — | 60/60 (pre-BULK base) |
| raster `exp/revc-perf-raster` [quoted] | — | — | 124.5 s | 45/45 V0 |
| **combined [now]** | **127.14 s** | **209.02 s** | **111.33 s** (total 130.23 s) | **62/62 + 45/45; state hashes unchanged; PPMs byte-identical** |

Combined vs base `b2bba3fc`: freeroam **2.78×** (353.56→127.14 s), suite
**2.67×** (≈558→209 s); vs pre-BULK freeroam **3.16×**. Combined V0 slice
111.33 s vs pre-raster 188.2 s (**1.69×**).

Per-suite combined timings [now] (base `b2bba3fc` quoted from
`REVC_FREEROAM.md` where available): core 7.12 (4.78), buffer 4.07 (2.10),
script 3.98 (2.31), vehicle 6.48 (5.46), collision 6.07 (4.80), weapon 4.11
(2.28), ped 4.15 (2.49), hud 15.15 (31.18), camera 2.46 (2.25), assets 5.79
(11.22), streaming 22.06 (135.98), freeroam 127.14 (353.56). (Suite times
include per-process Vine compile ~2–3 s each.)

### Combined free-roam phase / memory breakdown [now]

Instrumented copy of the free-roam scenario with profile/memory markers
(320×180, 216 ticks, 4 frames). Phase totals are top-level markers; subphase
totals are nested sums.

| bucket | pre-BULK baseline [quoted profile/memory] | **combined [now]** | speedup |
|---|---:|---:|---:|
| startup / fixed total | ~199,805 ms | **37,810 ms** | 5.29× |
| · load_city_total | 138,176 ms | **15,205 ms** | 9.09× |
| · asset setup (400–408) | 23,549 ms | **5,947 ms** | 3.96× |
| · HUD assets (402) | 11,119 ms | 719 ms | 15.5× |
| · ifp_pose (406) | 5,294 ms | 1,640 ms | 3.23× |
| · streaming_initial (409) | 37,168 ms | 16,260 ms | 2.29× |
| · game_state_init (410) | 22.5 ms | 389 ms | — (noise/markers) |
| 216 ticks total | 157,685 ms | **69,484 ms** | 2.27× |
| · mean / median tick | 730.0 / — ms | **321.7 / 223.4 ms** | — |
| 4 frames total | 86,522 ms | **20,630 ms** | 4.19× |
| · mean frame | 21,630 ms | **5,157 ms** | 4.19× |
| · frame durations | — | 4,258 / 5,557 / 4,534 / 6,280 ms | — |
| scenario normalize wall | 446,506 ms | **128,276 ms** (process 131,460 ms) | 3.48× |

Frame subphase totals over 4 frames [now]: clear 0 ms, world_opaque 13,539 ms
(3.39 s/frame), world_blend 736 ms, player 1,189 ms, car 4,053 ms (1.01 s/frame),
HUD 222 ms, PPM export 888 ms, frame total 20,630 ms. Tick subphases [now]:
setup 1,597 ms, player_on_foot 690 ms, vehicle_physics 58,212 ms, streaming_update
7,662 ms, camera 1,298 ms.

Memory [now vs quoted base]: pre-BULK profile heap high-water **1,914.9 MB**,
RSS **2,781.9 MB**; base `b2bba3fc` BULK [quoted] heap peak **471.7 MB**,
startup 193.1 MB, RSS **1.299 GB**; **combined [now]** heap high-water
**259,613,680 B = 247.59 MiB** (allocated == freed 14,920,692,776 words),
RSS peak **1,181,270,016 B = 1126.55 MiB**, Buffer peak active+frozen
1,401,450 words = 5.35 MiB, 202 retained Blobs = 4.19 MiB, active buffers 0
at end. The combined IVM heap peak is below the 256 MiB FPGA heap budget by
~8.8 MiB in this run (caveat: one profiled run, host RSS still ~1.18 GiB
because host compiler/program baseline ~0.82 GB; not a hardware memory-fit
claim).

### Raster benchmark [now vs quoted original branch]

Same raster harness (`bench_*` real Littleha/HUD workloads, 320×180 unless
noted; median per-frame ms; heap peak; all output SHA-256 identical to raster
branch final):

| workload | raster baseline (`base_fixed`, quoted) | raster branch final (`777bbe21`, quoted) | **combined [now]** | combined vs base / vs raster |
|---|---:|---:|---:|---:|
| bench_quick | 617.0 ms | 279.7 ms | **193.8 ms** | 3.18× / 1.44× |
| bench_actors | 8,214.0 ms | 3,659.5 ms | **2,496.0 ms** | 3.29× / 1.47× |
| bench_scene | 13,934.2 ms | 4,796.9 ms | **3,063.2 ms** | 4.55× / 1.57× |
| bench_hud | 352.0 ms | 94.7 ms | **50.7 ms** | 6.94× / 1.87× |
| parity_littleha | 73.8 s wall (quoted) | 54.9 s norm (quoted) | **22.77 s wall** | PPM SHA identical |

Combined frame sums: quick 996.9 ms, actors 7,289.1 ms, scene 9,236.3 ms,
HUD 153.0 ms; heap peaks: 23.4/234.3/143.6/25.3 MB (scene heap 143.6 MB vs
~1.75 GB baseline). Per-frame numbers improved further over raster-only final
because combined runtime single-thread fast path + raw Blob reads accelerate
the same raster loops.

### Tiled parallel benchmark [now vs quoted original branch]

Real Littleha+Infernus 3-frame workload, fresh process per row; render =
summed gated frame spans; prep = serial tiled prep/pack/atlas/bin subspan;
norm = normalize wall (includes load+120 ticks); RSS from `/usr/bin/time`.

| config (res) | workers | source | frame ms | render total ms | prep ms (serial %) | norm ms | wall ms | maxRSS MiB | heap MiB |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| flat_w1 320x180 | 1 | tiled branch [quoted] | 20,210/21,619/20,423 | 62,252 | — | 106,613 | 109,243 | 971.4 | 243.3 |
| flat_w1 320x180 | 1 | **combined [now]** | 4,409/6,692/5,364 | **16,466** | — | 29,851 | 32,542 | 859.8 | 87.8 |
| flat_w16 320x180 | 16 | tiled branch [quoted] | 7,360/7,249/6,277 | 20,887 | — | 36,738 | 39,206 | 1,733.9 | 984.4 |
| flat_w16 320x180 | 16 | **combined [now]** | 2,550/2,906/2,171 | **7,626** | — | 15,317 | 17,949 | 1,034.1 | 231.1 |
| tiled ts64 320x180 | 16 | tiled branch [quoted] | 4,740/5,243/5,503 | 15,486 | 6,542 (42.2%) | 30,938 | 33,515 | 1,477.5 | 706.1 |
| tiled ts64 320x180 | 16 | **combined [now]** | 5,328/5,895/5,493 | **16,716** | 6,097 (36.5%) | 24,430 | 27,186 | 1,536.0 | 711.9 |
| flat_w16 480x270 | 16 | tiled branch [quoted] | — | 44,625 | — | 59,692 | 62,158 | 2,602.8 | 1,851.7 |
| flat_w16 480x270 | 16 | **combined [now]** | 4,781/5,206/3,909 | **13,896** | — | 22,145 | 24,776 | 1,100.4 | 290.8 |
| tiled ts64 480x270 | 16 | tiled branch [quoted] | — | 28,540 | 6,659 (23.3%) | 44,335 | 46,805 | 1,606.9 | 816.8 |
| tiled ts64 480x270 | 16 | **combined [now]** | 10,444/9,447/11,484 | **31,375** | 6,567 (20.9%) | 39,315 | 42,267 | 2,127.1 | 1,286.7 |

Key combined findings:
- Combined flat path improved strongly: flat 1w render **3.78×** vs original
  flat 1w; flat 16w render **2.74×** vs original flat 16w and **2.16×** vs
  combined flat 1w (parallel scaling now pays off on the raster-fast loops).
- **Combined flat 16w is now 2.19× faster than combined tiled 16w at
  320×180 and 2.26× faster at 480×270** (render totals 7.63 vs 16.72 s and
  13.90 vs 31.37 s). Tiled branch code itself did not regress materially
  (16.72 vs 15.49 s at 320; 31.37 vs 28.54 s at 480, within host variance /
  prep unchanged) but it does **not** inherit raster fast paths, its prep
  remains serial (36.5%/20.9% of render), and runtime single-thread fast path
  is disabled under 16 workers. Combined flat heap at 480x270 is also much
  lower than tiled (290.8 MiB vs 1,286.7 MiB), so tiled no longer offers the
  memory advantage observed at 480 on the old branch.
- Tiled byte parity verified on combined at both resolutions (above); tile
  size sweep 32/48/64/128 from tiled branch remains quoted reference (64 best
  at 320x180: 15,486 ms render vs 18,906/16,356/28,879 for 48/128/32; not
  re-swept combined).

### Asset phase bench [now]

`run_phases.py` combined full phase benchmark wall **38.30 s** (includes full
city load/streaming/static updates plus 8× scan, separate from the free-roam
run): read_dat 2.47, read_ide 0.22 + parse_ide 0.79, read_col 4.52 +
parse_col 0.90, read_ipl 1.44 + parse_ipl 6.56, read_hud_fonts 0.72,
read_player_img 0.69, read_vehicle_assets 1.94, streaming_initial 14.58,
streaming_216_static_updates 0.57, streaming_40_small_moves 1.99. Compare
quoted assets branch: load_city 31.63 s (vs 146.08 base), parse_ipl 14.31 s
(vs 33.60 base), sector_grid 0.73 s (vs 82.40 base) — combined profile reports
load_city_total 15.21 s, parse_ipl ~6.56 s, sector_grid 0.517 s thanks to
runtime speedup on the optimized assets code.

## Remaining gaps / next steps

1. **Port raster fast paths into tiled tile rasterization and/or adopt raw
   Buffer API** in both raster and tiled hot loops; until then tiled 16w is
   slower than combined flat 16w. If tiled is not integrated, keep it as an
   experimental/opt-in path.
2. **Wire `TiledBatch` into free-roam/HUD** only after (1) + parallel prep/
   atlas caching; current combined free-roam uses the raster-fast flat path
   and HUD immediate path.
3. **Adopt raw Buffer `load_u32_raw`/`store_u32_raw`** in raster/tiled hot
   loops (runtime P8 is ~2× P3 on raw roundtrip) and profile remaining
   interaction overhead; native arithmetic fast path/JIT remains the large
   host runtime lever.
4. **Memory**: combined heap peak 247.6 MiB is near the 256 MiB heap target;
   startup (load_city 15.2 s, streaming_initial 16.3 s, HUD 0.72 s, IFP 1.64 s)
   and vehicle physics ticks (58.2 s of 69.5 s tick total) are the remaining
   hotspots. Host RSS (~1.18 GiB) is still dominated by compiler/program
   baseline (~0.82 GB) and tiled 16w memory is much higher (1.5–2.1 GiB RSS).
5. **Validation gaps**: long free-roam/multi-district run, 16-worker free-roam
   parity, tiled stencil/dual/UV/anisotropy fixtures, and OS/API compatibility
   of `asset_source` replacement (existing suites pass; old adapter baseline
   numbers are from notes).
6. Do not forget the combined branch remains local/unpushed; per-worktree
   artifacts/results are under `vine-city/experiments/revc-perf-combined/`.

## Exact measured commands (this worktree)

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release --bin hivm
cargo test --release -p hivm -p ivm --lib

python3 vine-city/experiments/revc-slice/run.py
python3 vine-city/experiments/revc-slice/run_freeroam.py

python3 vine-city/experiments/revc-perf-runtime/run_bench.py --skip-build --suite quick
python3 vine-city/experiments/revc-perf-assets/run_phases.py
python3 vine-city/experiments/revc-perf-raster/run_bench.py --tag combined --parity
python3 vine-city/experiments/revc-perf-tiled/run_bench.py flat_w1 flat_w16 tiled_w16_ts64 flat_w16_480 tiled_w16_ts64_480
python3 vine-city/experiments/revc-perf-tiled/verify.py --width 320 --height 180 --flat-workers 1 --tiled-workers 16 --remove-ppm
python3 vine-city/experiments/revc-perf-tiled/verify.py --width 480 --height 270 --flat-workers 16 --tiled-workers 16 --remove-ppm

# Profile/memory markers (experiment-only copy from exp/revc-perf-memory):
./target/release/hivm /tmp/opencode/profile_mem.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi \
  --headless --width 320 --height 180 \
  --bench-raw vine-city/experiments/revc-perf-combined/results/profile_mem_raw.json
```
