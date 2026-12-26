# REVC_RENDER_PERF_MEMORY — per-phase memory, churn and 256 MiB FPGA budget

Status: **implemented, measured, parity-verified** on branch
`exp/revc-perf-memory` (based on `exp/revc-perf-profile` @ `174659d5`).
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-memory`.

Cross-links: `slop/REVC_RENDER_PERF_PROFILE.md` (phase timings/parity baseline),
`slop/REVC_RENDER_PERF.md` (perf workstreams), `slop/MEMORY.md`
(Buffer/Blob linear-memory design), `slop/VINE_TILED.md` (tiled worker memory),
`slop/REVC_FREEROAM_STREAMING.md` (residency/eviction policy),
`slop/RENDER_BENCH.md` (host `--bench-raw` metrics).

## Goal

Measure **where memory goes** in the 320x180 free-roam scenario, separating:

- (a) **retained/live** working-set memory vs (b) **cumulative allocation churn**,
- **IVM interaction heap** (`ivm::Stats`) vs **host linear Buffer/Blob memory**
  (`BufferRuntime`) vs **process RSS**,
- per startup phase, per tick sub-phase and per frame sub-phase,
- retained subsystem footprints using structural size queries and phase
  deltas,
- what fits and what does not fit in the **256 MiB DDR3** budget of the
  eventual HIVM FPGA target.

## Instrumentation (diagnostic, production behavior unchanged)

No production `revc`/`librw` Vine files changed. Production host behavior is
unchanged unless `hivm:bench:*` markers are invoked; the markers themselves
are only called by the experiment profile script.

### Host (`hivm/src/buffer.rs`, `hivm/src/bench.rs`, `hivm/src/main.rs`)

- `BufferRuntime` accounting extended (counters only; no hot-path locks added
  to slot load/store, allocation/free/freeze already take the small `alloc`
  mutex):
  - `alloc_words`, `free_words`, `freeze_words` (cumulative words),
  - `live_blobs`, `blob_words`,
  - `peak_live_words` (peak active mutable Buffer words),
  - `peak_total_words` (peak active Buffer + frozen Blob words).
  - Words are `Vec<u32>` words (4 bytes); active `live_words`/`live_buffers`
    are still computed from the slot table as before. Existing fields kept.
- `hivm:bench:begin` / `begin_dep` / `end` now run as runtime-aware ExtFns
  (`ExtFnRtInOut`) and snapshot at both ends of every marker:
  - IVM heap: `mem_alloc`, `mem_free`, `mem_heap`, derived live
    `alloc-free`, interactions and extrinsic interactions (`ivm::Stats`),
  - Buffer: active/frozen counts and words, cumulative alloc/free/freeze
    words, peak active/total words, Buffer ext call count, words read/written,
  - process RSS and VmHWM from `/proc/self/status` (0 on non-Linux).
- `--bench-raw` JSON keeps all existing keys (`frame_durations_ms`,
  process totals, `heap_*`, interaction breakdown) and adds:
  - `frame_memory`: ordered marker records with `frame`, `render_ms`,
    `begin` and `end` snapshots,
  - `buffer_stats`: final BufferRuntime stats,
  - `rss_final_bytes`, `rss_peak_bytes`.
- Markers remain data-dependency chained exactly like the baseline profile
  harness (`begin_dep` returns `dep+1`, `dep_zero` always returns 0, `end`
  consumes a phase result); added markers use zero-valued salts on real
  inputs (timer dt, velocities, focus coordinates, camera time step,
  render width/height) so the scenario is bit-identical when the markers are
  compiled/executed.

### Experiment harness (`vine-city/experiments/revc-perf-profile/`)

- `profile.vi` extended (experiment-only copy of the free-roam scenario):
  - marker `4` program-init baseline before `load_city`,
  - tick sub-markers `100000 + tick*16 + off`:
    `+0` timer/clock/pad/input/enter-exit setup,
    `+1` on-foot update (ground/world collision queries),
    `+2` vehicle physics (wheel/ground collision queries),
    `+3` `streaming_update` (scan/load/unload/cache evict as one unit),
    `+4` camera update (camera collision ray),
  - frame sub-markers `frame_base + 11` (`buffer_setup`: color/depth/stencil
    Buffer alloc + Device/config) and `+12` (`buffer_free`); existing `+0..+10`
    unchanged,
  - `PROFILE_SETUP.memory` adds structural size queries: HUD/font/player/car
    texture Blob bytes, player/car scene geometry/vertex/triangle/material
    counts, full CollisionDB primitive counts; `cache` and new
    `PROFILE_END_CACHE` add retained TXD texture Blob bytes,
  - markers `500` scenario end before final buffer frees and `501` post-free.
- `run_memory_profile.py`: runs the private release `target/release/hivm`
  with `--bench-raw`, captures `/usr/bin/time -v`, writes
  `results_memory/{bench_raw.json,profile.log,time.txt,summary.json,parity.json}`
  and verifies state hash + PPM SHA-256 against `revc-slice/out/`.
- `analyze_memory.py`: computes per-marker heap/Buffer/RSS deltas, tick/frame
  aggregates, checkpoints and `results_memory/analysis.json`.

### Exact commands (worktree root)

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release --bin hivm
python3 vine-city/experiments/revc-perf-profile/run_memory_profile.py
python3 vine-city/experiments/revc-perf-profile/analyze_memory.py
cargo test --release -p hivm --lib
```

`run_memory_profile.py` executes:

```sh
/usr/bin/time -v -o vine-city/experiments/revc-perf-profile/results_memory/time.txt \
  ./target/release/hivm vine-city/experiments/revc-perf-profile/profile.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi \
  --headless --width 320 --height 180 \
  --bench-raw vine-city/experiments/revc-perf-profile/results_memory/bench_raw.json
```

No shared target from another worktree was used; binary rebuilt privately in
this worktree. Host AMD Ryzen AI Max+ 395, 62 GiB, single IVM worker.

## Measurement definitions and limits (read first)

- **IVM heap**: `mem_heap` words *8 = bump high-water mark of the arena
  (monotonic, never shrinks; authoritative for FPGA arena sizing).
  `heap live = (mem_alloc - mem_free) *8` = live wire-word occupancy at the
  snapshot. `heap alloc/free` deltas = cumulative churn at 8 B/word.
- **Snapshot timing caveat**: Vine/IVM evaluation is demand-driven; a marker's
  end dependency usually forces only the fields it reads. Large decode/parse
  graphs can remain live across later markers and be freed when a later phase
  forces them (e.g. `placement_db_build` drops live 578 MB; `streaming_initial`
  + `PROFILE_SETUP` structural queries drop 1506 MB). Therefore:
  - **peak high-water (`heap peak`) is the reliable memory size metric**,
  - **live at markers** is measured actual occupancy at that point but not
    additive/attributable as "owned by subsystem" without care,
  - `hud_assets` / `streaming_initial` live deltas include deferred graph
    completion (`PROFILE_SETUP` structural queries are evaluated before the
    end of marker 409, as in the original profile harness where
    `PROFILE_SETUP` was already inside 409).
- **Buffer/Blob**: words are 4 bytes. `BufferRuntime::stats()` counts Buffer
  slot ops; `Blob::load_u32` reads are not counted by `BufferStats` (so
  `load_u32 = 0` here is not "no Buffer reads"; it reflects all reads happen
  through Blobs, whose reads are lock-free and untracked). Buffer allocation
  caller identities are not recorded; phase attribution comes from marker
  snapshots.
- **RSS**: `/proc/self/status` VmRSS/VmHWM at markers; `/usr/bin/time -v`
  max RSS used as authoritative process peak (VmHWM snapshot differed by
  ~2.5 MB / 0.1%). RSS includes host compiler/graft program memory held by the
  Rust `hivm` process, which is **not** IVM heap.
- Single run; memory values are for one host. Baseline profile parity was
  verified exact (see below). State/output parity is deterministic; timings
  vary run-to-run like the baseline note.
- `profile.vi` structural queries (new in this experiment) force all HUD/font/
  player/car/world texture Blobs and scene metadata during phase 409; compare
  peak with baseline `exp-revc-perf-profile`: ours `1,914,902,544 B` vs
  baseline `1,915,151,696 B` (-249,152 B, -0.013%), so peak/working-set
  conclusions are unaffected.

## Run result and parity

- Wall: **414.073 s** (time -v user 412.28 s, sys 0.85 s, 99% CPU);
  compile 2.810 s; normalize wall 410.938 s.
  Baseline branch was 444–457 s on the same class of host (host variance);
  use within-run ratios, not cross-branch absolute times.
- Parity: state hash **249653925** = expected; `ALL_REVC_FREEROAM ok=true`;
  4/4 PPM SHA-256 byte-identical:
  - shoot `727832b1…6094c`, run `9350d586…0ef1c`,
  - drive `eac591c0…353a`, exit `a07f5a87…a128f`.
- `cargo test --release -p hivm --lib`: 12/12 passed.

### Process totals (whole scenario)

| metric | value |
|---|---:|
| IVM heap high-water (`heap_peak_bytes`) | **1,914,902,544 B (1.915 GB / 1.784 GiB)** |
| IVM heap allocated words | 27,962,388,764 |
| IVM heap freed words | 27,962,388,764 (balanced; 0 final live) |
| cumulative heap churn (`alloc+free` words × 8) | **~447.4 GB** (223.7 GB allocated + 223.7 GB freed) |
| total interactions | 10,896,204,411 (extrinsic 2,687,581,588 = 24.7%) |
| Buffer cumulative alloc / free / freeze | 43,321,176 B / 38,560,152 B / 4,761,024 B |
| Buffer allocs / frees | 894 / 894 |
| Buffer peak active live words | 1,850,133 words = **7,400,532 B (7.06 MiB)** |
| Buffer peak active + frozen words | 2,051,178 words = **8,204,712 B (7.82 MiB)** |
| Buffer retained Blobs at end | 245 blobs, 1,190,256 words = **4,761,024 B (4.54 MiB)** |
| Buffer final active buffers/live words | 0 / 0 |
| Buffer ext calls | 6,318,447 (`store_u32` 6,315,913; `write_u32s` 734; fills 12) |
| Buffer words written | 11,401,519 words (45.6 MB cumulative; includes store_u32 count) |
| `/usr/bin/time -v` max RSS | **2,716,660 kB = 2,781,859,840 B (2.782 GB / 2.59 GiB)** |
| marker VmHWM max / final RSS | 2,784,428,032 B / 2,743,926,784 B |
| host compile+program baseline RSS (marker 4) | **823.77 MB** (VmHWM 887.89 MB) with IVM heap peak only 4.10 MB and ~0 Buffer memory |

Key separation: **host Buffer/asset Blob memory is tiny (<8.3 MB peak,
4.76 MB retained)** while the **IVM interaction heap high-water is 1.915 GB**
and **host static compiler/program RSS is ~0.82 GB**. RSS ≈ 0.824 GB baseline
+ 1.915 GB IVM heap + ~0.01 GB Buffer/other + allocator ≈ 2.78 GB.
A temporary diagnostic experiment (not kept in source) dropping the compile
`Table`/FlatNet maps after `Runner::new` only saved ~5 MB RSS, so the ~0.82 GB
baseline is dominated by the compiled graft program representation and/or
glibc-retained compiler arena, not the AST maps. Exact split between compiler
arena and runtime graft instructions was not isolated; see "Limits / needs".

## Startup phase memory table

All values measured from marker begin/end snapshots. `live` start/end are IVM
heap live MB at that marker; `peak growth` is new IVM bump high-water gained
inside the phase (monotonic; total growth sums to the 1914.90 MB peak).
`buffer` columns are host Buffer/Blob MB (alloc / free / freeze words*4).

| phase (marker) | s | heap live start→end MB | live Δ MB | peak growth MB | peak after MB | buffer alloc/free/freeze MB | interactions | extrinsic |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| program_init_baseline (4) | 0.000 | 3.83→3.83 | 0.00 | 0.00 | 4.10 | 0/0/0 | 9 | 5 |
| dat_manifest (1) | 0.022 | 3.83→3.88 | +0.05 | +0.07 | 4.17 | 0/0/0 | 569,491 | 151,190 |
| default_ide (2) | 0.014 | 3.88→9.02 | +5.14 | +5.03 | 9.20 | 0/0/0 | 312,522 | 67,842 |
| load_city_total (3) | 135.191 | 3.83→137.20 | +133.37 | **+685.86** | 689.96 | 18.67/18.67/0 | 4,469,197,284 | 1,148,256,636 |
| · placement_db_build (300) | 36.485 | 663.37→85.22 | -578.16 | 0.00 | 689.96 | 4.97/4.97/0 | 1,190,499,957 | 290,650,723 |
| · sector_grid_build (301) | 79.041 | 85.22→137.20 | +51.98 | 0.00 | 689.96 | 0/0/0 | 2,637,114,640 | 676,110,657 |
| handling_cfg (400) | 0.587 | 137.20→137.36 | +0.16 | 0.00 | 689.96 | 0.05/0.05/0 | 16,272,310 | 3,910,353 |
| weapon_dat (401) | 0.116 | 137.36→137.24 | -0.11 | 0.00 | 689.96 | 0.01/0.01/0 | 3,350,539 | 806,896 |
| hud_assets (402) | 10.794 | 137.24→1438.80 | +1301.56 | **+850.80** | 1540.76 | 6.37/1.19/0.45 | 164,953,666 | 42,120,225 |
| img_index (403) | 0.686 | 1438.80→1444.53 | +5.73 | 0.00 | 1540.76 | 0.39/0.39/0 | 22,322,475 | 6,300,905 |
| player_extract (404) | 0.362 | 1444.53→1444.42 | -0.12 | 0.00 | 1540.76 | 0.27/0.13/0 | 11,839,860 | 3,318,408 |
| player_decode (405) | 1.992 | 1444.42→1446.18 | +1.76 | **+194.26** | 1735.02 | 0.70/0.48/0.35 | 56,634,518 | 18,199,509 |
| ifp_pose (406) | 5.201 | 1446.18→1446.50 | +0.32 | 0.00 | 1735.02 | 4.40/2.20/0 | 172,007,964 | 47,583,404 |
| car_scene (407) | 3.270 | 1446.50→1613.64 | +167.14 | 0.00 | 1735.02 | 1.56/2.92/0.18 | 72,540,535 | 18,494,906 |
| streaming_setup (408) | 0.862 | 1613.64→1613.79 | +0.15 | 0.00 | 1735.02 | 0.61/0.26/0.08 | 28,881,893 | 8,905,258 |
| streaming_initial (409) | 32.550 | 1613.79→107.51 | -1506.27 | **+179.88** | 1914.90 | 6.02/8.19/3.48 | 606,554,033 | 182,940,617 |
| game_state_init (410) | 0.839 | 107.51→129.42 | +21.90 | 0.00 | 1914.90 | 0/0/0 | 16,087,075 | 554,204 |
| scenario_end (500) / post_free (501) | 0.000 | 67.46→67.46 | 0.00 | 0.00 | 1914.90 | 0/0/0 | 10/9 | 6/5 |

Per-file groups (peak growth is monotonic and sums cleanly; live deltas overlap
with deferred reductions):

| group | n | s | peak growth MB | heap alloc churn GB | heap live Δ MB | buffer alloc MB | interactions | extrinsic |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| IDE files | 31 | 0.207 | +59.12 | 0.18 | +72.86 | 0 | 4,517,031 | 973,190 |
| IPL files | 36 | 1.409 | **+521.60** | 1.26 | +523.52 | 0 | 30,569,115 | 6,551,146 |
| COL files | 34 calls (33 loaded) | 17.790 | +99.02 | 13.47 | +62.23 | 13.66 | 598,238,646 | 171,840,324 |

Peak growth accounting (exact, sums to 1910.80 MB above baseline 4.10 MB):

| driver | peak growth MB | share of peak | time s |
|---|---:|---:|---:|
| HUD + font TXD decode (`hud_assets`) | **850.80** | **44.4%** | 10.794 |
| IPL parsing (of which `paths.ipl` +281.17 MB / 0.753 s) | **521.60** | **27.2%** | 1.409 |
| Player TXD decode (`player_decode`) | **194.26** | **10.1%** | 1.992 |
| Initial streaming (`streaming_initial`) | **179.88** | **9.4%** | 32.550 |
| COL parsing | 99.02 | 5.2% | 17.790 |
| IDE files (31) | 59.12 | 3.1% | 0.207 |
| default.ide | 5.03 | 0.3% | 0.014 |
| manifest / other | ~0.07 | <0.1% | 0.022 |
| **sum above baseline** | **1910.80** | 100% | |

**All heap high-water growth occurs during startup/setup/initial streaming;
all 216 ticks and all 4 frames add 0 B to heap high-water and 0 to Buffer
peak.** Startup/streaming is the memory-budget problem, not steady-state
rendering.

## Tick sub-phase memory table (216 ticks)

Tick totals: **138.047 s**, mean 639.1 ms, median 429.1 ms, p95 1,408.9 ms,
max 4,133.9 ms; interactions 3,602,756,872, extrinsic 851,238,899; heap churn
**72.089 GB** (32.2% of all heap churn); Buffer alloc 1.498 MB / free 1.286 MB
(tiny); heap live stays ~129–135 MB (max live end 138.64 MB); no heap/Buffer
peak growth; Buffer peak unchanged at 8.205 MB.

| tick sub-phase | total s | mean ms | max ms | heap alloc churn GB | heap peak growth MB | buffer alloc MB | interactions | extrinsic |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| setup_timer_pad_enter_exit (+0) | 11.986 | 55.49 | 790.24 | 3.97 | 0 | 0 | 170,455,994 | 41,340,108 |
| player_update_on_foot (+1) | 1.421 | 6.58 | 288.70 | 0.61 | 0 | 0 | 31,336,700 | 6,759,421 |
| vehicle_physics (+2) | **105.752** | 489.59 | 1495.21 | **61.68** | 0 | 0 | 3,095,584,034 | 734,755,653 |
| streaming_update (+3) | 16.280 | 75.37 | 3770.31 | 4.57 | 0 | 1.50 | 241,613,007 | 53,503,798 |
| camera_update (+4) | 2.588 | 11.98 | 172.27 | 1.26 | 0 | 0 | 63,754,798 | 14,875,691 |

Streaming sub-parts (`scan` vs `load` vs collision add vs evict) are not split
by markers in this run; `streaming_update` is measured as one unit (its
Buffer alloc is the only tick Buffer allocation; heap live delta ~-407 MB is
eviction/free of deferred cache/stream graph and does not lower high-water).
`vehicle_physics` dominates both tick time (76.6% of sub-phase sum) and tick
churn (85.6%).

## Frame sub-phase memory table (4 frames, 320x180)

Frame totals: 79.637 s, mean 19.909 s; interactions 1,643,733,352, extrinsic
354,796,713; heap churn **34.228 GB** (15.3% of all heap churn); Buffer
alloc/frees **2.7648 MB** (4 × 691,200 B framebuffers); buffer peak growth 0;
heap peak growth 0; heap live boundary ~131–137 MB (max live end at a frame
sub-marker 184.17 MB, frame 3 HUD marker; peak high-water unaffected).

| frame sub-phase | mean ms | 4-frame sum s | heap alloc churn MB (sum) | peak growth MB | buffer alloc MB (sum) | interactions | extrinsic |
|---|---:|---:|---:|---:|---:|---:|---:|
| clear (+0) | 0.06 | 0.00025 | 0.03 | 0 | 0 | 1,476 | 304 |
| world_opaque (+1) | **13,431.42** | 53.726 | 22,431.77 | 0 | 0 | 1,069,257,199 | 225,359,905 |
| world_blend (+2) | 918.17 | 3.673 | 1,725.03 | 0 | 0 | 81,822,795 | 17,134,816 |
| player (+3) | 877.23 | 3.509 | 1,994.48 | 0 | 0 | 97,076,427 | 21,700,367 |
| car (+4) | 4,020.02 | 16.080 | 7,074.14 | 0 | 0 | 343,215,580 | 80,458,866 |
| hud (+5) | 377.11 | 1.508 | 893.67 | 0 | 0 | 40,426,501 | 5,455,634 |
| ppm_export (+6) | 284.91 | 1.140 | 109.29 | 0 | 0 | 11,932,320 | 4,686,331 |
| frame_total (+7) | 19,909.21 | 79.637 | 34,228.41 | 0 | 2.7648 | 1,643,733,352 | 354,796,713 |
| pose (+8) | 0.03 | 0.00013 | 0.00 | 0 | 0 | 422 | 202 |
| capture_bookkeeping (+9) | 0.01 | 0.00005 | 0.00 | 0 | 0 | 44 | 28 |
| inventory (+10) | 1.46 | 0.00583 | 0.03 | 0 | 0 | 40,168 | 20,084 |
| buffer_setup (+11) | 0.06 | 0.00023 | 0.00 | 0 | 2.7648 | 456 | 180 |
| buffer_free (+12) | 0.02 | 0.00007 | 0.00 | 0 | 0 | 80 | 36 |

Per-frame totals: 19,410/19,134/17,060/24,033 ms; live boundary
133.29→135.71, 135.00→131.22, 132.66→136.87, 133.49→136.94 MB.
Framebuffer Buffer memory for 320x180: color+depth+stencil =
3 × 320 × 180 × 4 B = **691,200 B per frame**; at 640x360 = 2,764,800 B;
960x540 = 6,220,800 B; reused/allocated per frame in this harness.

## Retained / working-set breakdown by subsystem

All numbers are measured unless marked estimate. Because demand-driven
evaluation defers some reductions across marker boundaries, "phase delta" and
"forced checkpoint" are reported separately; do not sum live deltas across
lazy phases.

### Forced checkpoints (IVM heap live + host Buffer/Blob + RSS)

| checkpoint | heap live MB | heap peak MB | Buffer live (active+blobs) MB | RSS MB | VmHWM MB |
|---|---:|---:|---:|---:|---:|
| program init baseline (4) | 3.83 | 4.10 | 0.00 | 823.77 | 887.89 |
| after load_city (3) | 137.20 | 689.96 | 0.00 | 1551.38 | 1555.88 |
| after hud_assets (402) | 1438.80 | 1540.76 | 5.17 (active 4.72 + blobs 0.45) | 2406.85 | 2406.85 |
| after player_decode (405) | 1446.18 | 1735.02 | 5.52 (active 4.72 + blobs 0.80) | 2602.09 | 2602.09 |
| after car_scene (407) | 1613.64 | 1735.02 | 6.37 (active 5.38 + blobs 0.98) | 2604.55 | 2604.55 |
| after streaming_initial + structural queries (409) | **107.51** | **1914.90** | 4.55 (active 0 + blobs 4.55) | 2784.43 | 2784.43 |
| after game_state_init (410) | 129.42 | 1914.90 | 4.55 | 2784.43 | 2784.43 |
| scenario end before final frees (500) | 67.46 | 1914.90 | 4.76 (245 blobs) | 2784.43 | 2784.43 |

Steady-state live working set proxy: **~130–137 MB IVM heap** (129.4 MB after
game init; 130–135 MB through ticks; 131–137 MB at frame boundaries; max live
at frame sub-marker 184.17 MB) + **~4.6–4.8 MB frozen Blobs** + 0 active
framebuffer buffers at frame boundaries + small host overhead. Current arena
high-water is 1.915 GB, so **current fragmentation/high-water overhead versus
steady live is ~1.78 GB**, and the remaining startup transient graph is the
reason.

### Subsystem structural measurements and phase-delta measurements

| subsystem | measured heap peak growth | measured heap live delta at phase | host Buffer/Blob bytes measured | structural counts (measured) |
|---|---:|---:|---:|---|
| full-city parsed data (`load_city`) | +685.86 MB | start 3.83 → end 137.20 MB (+133.37); pdb build 663.37→85.22 (-578.16); grid 85.22→137.20 (+51.98) | 18.67 MB alloc+free churn, 0 retained | directives 71; IDE 31 files/4,418 models; IPL 36 files/9,114 instances; placements 9,114; sectors 1,755; COL 33 files loaded/4,245 models |
| · collision DB (inside COL files) | +99.02 MB | COL markers sum +62.23 MB | 13.66 MB alloc+free churn, 0 retained | 3,566 spheres, 5,785 boxes, 0 lines, 184,144 vertices, 249,707 triangles; active collision world instances initially 75 (streaming) |
| · placement DB build | 0 (reuses free list) | 663.37→85.22 (-578.16; consumes deferred parse graph) | 4.97 MB alloc+free | 9,114 placements built in 36.49 s |
| · sector grid build | 0 | 85.22→137.20 (+51.98) | 0 | 1,755 nonempty sectors, max 118 placements/sector (streaming note) |
| · IDE/IPL parsing | IDE +59.12; IPL +521.60 | IDE sum +72.86; IPL sum +523.52 | 0 retained | `paths.ipl` alone +281.17 MB peak/live, 752.8 ms |
| HUD + fonts (`hud_assets`) | **+850.80 MB** | 137.24→1438.80 (+1301.56) | alloc 6.37 / free 1.19 / freeze 0.45 MB; final retained blob = **2,551,808 B** (48 HUD tex 454,656 B + 2 fonts 2,097,152 B); 7 used textures = **2,185,216 B** | 50 textures decoded (48+2); used 7 (`radardisc`,`radar_centre`,`radar_north`,`arrow`,`fist`,`font1`,`font2`); unused 43 ~366,592 B Blob (derived) |
| player scene | +194.26 MB peak (during decode) | extract -0.12; decode +1.76 | retained blob **349,524 B** | 1 geometry, 1,153 vertices, 1,355 triangles, 1 material, 1 texture; 1 rig/skin binding |
| IFP / player pose | 0 | +0.32 | alloc 4.40 / free 2.20 MB | ped.ifp parse/pose 5.20 s; lives churn 3.918 GB |
| car scene | 0 (under prior high-water) | +167.14 MB | retained blob **486,052 B** | 13 geometries (10 atomics incl wheels), 2,542 vertices, 2,025 triangles, 44 materials, 16 textures |
| streaming setup (`generic.txd`) | 0 | +0.15 MB | freeze 0.08 MB; generic 35 fast textures / 21,248 px = 84,992 B | generic.txd registered |
| streaming initial world cache | +179.88 MB | 1613.79→107.51 (-1506.27; deferred graph completion frees HUD/parse temporaries) | initial retained world TXD blobs **1,161,416 B**; final end-cache blobs **1,373,640 B** | initial: 21 models, 14 TXDs, 151 textures, 344 levels, 290,354 fast px, 23 geos, 5,090 v, 3,979 t, 84 mats, 34 IMG reads/2,471,936 B; final: 34 models, 18 TXDs, 178 tex, 371 levels, 343,410 px, 36 geos, 8,443 v, 6,517 t, 136 mats, 51 IMG reads/3,115,008 B |
| game state init | 0 | +21.90 MB | 0 | player/car/timer/clock/pad/camera state |
| renderer framebuffer buffers | 0 | negligible per frame | 691,200 B/frame peak active; 2,764,800 B total alloc/free over 4 frames | 320x180 color+depth+stencil; all freed after export |
| frozen Blobs retained at end | — | — | **4,761,024 B / 245 blobs** | HUD 2,551,808 + player 349,524 + car 486,052 + final world 1,373,640 = 4,761,024 B exact |

Structural Blob bytes are exact sums of `Blob::len()*4` queried in-profile.
Collision primitive counts are exact; the compact raw payload lower bound for
those counts (estimate: sphere ~20 B, box ~24 B, vertex 12 B, triangle index
data ~?) is roughly 2.2 MB vertices + 4–7 MB triangle/box/sphere raw data,
versus 99 MB measured peak growth / ~62 MB live delta and 13.47 GB churn for
the current IVM-heap representation. Placement/IDE/IPL overhead is likewise
dominated by persistent IVM arrays/strings/maps, not host Buffers.

## 256 MiB DDR3 (FPGA) budget analysis

### Verdict at 320x180 current implementation: **does not fit**

- IVM interaction-heap high-water: **1,914.9 MB = 7.48× the 256 MiB budget**.
- Process max RSS: **2,781.9 MB = 10.87× budget** (includes ~824 MB host
  compiler/program baseline, which is a separate host-only cost but also
  cannot be ignored for FPGA program storage).
- Even steady-state IVM heap live (~130 MB, ~136 MiB) is **~51–53% of 256
  MiB**, plus ~4.6 MiB frozen Blobs, ≤8.3 MiB host Buffer peak, framebuffers
  0.66 MiB/frame at 320x180, allocator/metadata/free-list overhead, stacks,
  and future tile/parallel buffers. Steady-state is *potentially* within
  256 MiB only if the high-water/transient amplification is removed and the
  working set is compacted; current startup peak is 7.5× over.
- Churn is not capacity by itself, but **223.7 GB allocated over the run**
  means the runtime repeatedly touches the arena and hits the high-water
  spikes above; startup transients, not steady frames/ticks, determine peak.
  Frames+ticks contribute 106.3 GB churn (47.5%) with zero peak growth;
  startup contributes ~117 GB churn (52.5%) and all 1.91 GB peak.

### Minimum plausible live working set for free-roam streaming

Measured steady live is ~130 MB IVM heap + ~4.6 MB Blobs + <1 MB active
framebuffer at frame boundaries (plus ≤8.3 MB host Buffer peak including
assets). That is the current representation's lower bound, not a compact
minimum. A 256 MiB target therefore has:

- ~130 MB steady heap + ~5 MB blobs + ~1 MB framebuffer ≈ 136 MB (~53%),
  leaving ~120 MB for allocator fragmentation, stacks, per-tile scratch,
  and streaming headroom, **if** startup high-water is capped and peak stays
  near live;
- peak must be reduced from **1,915 MB to below ~256 MB** (ideally <150 MB to
  leave room for allocator/tiling/DMA), i.e. **≥7.5× reduction** in heap
  high-water, or a redesign using compact linear storage for large data
  (slop/MEMORY.md) so large passes do not materialize large inet graphs.

### Largest reduction levers (ordered by measured peak/churn)

1. **HUD + font TXD decode (+850.8 MB peak, 44% of peak; 4.86 GB churn;
   1.30 GB live spike; 10.79 s; 50 textures decoded vs 7 used; blobs only
   2.55 MB).** Decode only the 7 used textures (or lazily decode on first
   use), use fast/blocked decoder writing directly to `Buffer`/`Blob` without
   per-texel graph/intermediate staging, avoid hashing/verification work in
   runtime path, and/or pre-pack HUD/font atlases offline. Biggest single
   peak drop; even though unused HUD Blobs are only ~0.37 MB, the decode
   graph/peak is the problem (fonts 2.10 MB Blob / 512x512 dominate).
2. **IPL parses (+521.6 MB peak, 27% of peak; `paths.ipl` alone +281.2 MB,
   0.753 s; 1.26 GB churn).** Stream lines/fields instead of materializing
   `Array[String]` for `buffer_lines`; skip entire ignored `path` sections
   (and `2dfx`/pickups if unused) without splitting/tokenizing every line;
   avoid per-line String/List/Array allocations; compact IPL DB.
3. **Player TXD decode (+194.3 MB peak; 1.13 GB churn).** Same texture decode
   fix as HUD; decode only used player texture; avoid per-pixel graph
   temporaries.
4. **Initial streaming (+179.9 MB peak; 10.68 GB churn; 32.55 s).** Reduce
   DFF/TXD decode transients (bulk Buffer writes/reads, compact geometry
   buffers, skip verification hashes, only used textures/mips); reduce cache
   retained footprint and streaming scan work; use faster/streamed IMG reads.
5. **Compact collision/placement/city data.** COL parse +99.0 MB peak,
   13.47 GB churn, 4,245 models/184k verts/250k tris currently stored in
   persistent IVM arrays/maps/strings; placement/IDE/IPL DB overhead drives
   the ~137 MB city checkpoint and 92.97 GB load_city churn. Move large
   numeric arrays to linear `Buffer`/`Blob` (flat SoA), intern/drop duplicate
   strings, avoid storing full parsed city when only active sectors need it
   (lazy COL/IDE/IPL), direct sector indexing (also removes
   `sector_grid_build` 79 s/53.7 GB churn and placement lookups).
   Estimated compact raw collision payload is only several MB (not fabricated
   as measured; counts are measured, size estimate is approximate).
6. **Frozen Blob lifetime / streaming cache bounds.** 245 Blobs / 4.76 MB
   retained in this short scenario; Blobs are pinned for runtime lifetime
   (`OnceLock`, no free) even when `WorldCache.txds` evicts entries; over
   full-city roaming this leaks every visited TXD's decoded Blob up to
   `MAX_BLOBS=4096`. Add Blob refcount/free or decode/evict policy; decode
   only used textures/mips; keep 320x180 framebuffers at 0.69 MB (or tile
   local buffers carefully; tiled/16-worker memory from VINE_TILED shows tiles
   add ~2× heap/RSS at high res).
7. **IVM interaction-heap representation & allocator high-water.** High-water
   1.915 GB vs ~130 MB live shows both transient graphs and arena/free-list
   behavior (monotonic bump high-water never shrinks; RSS stays 2.78 GB after
   peak). For 256 MiB: cap/stream large data through linear Buffers, avoid
   keeping deferred decode/parse graphs alive across phases, and adopt the
   page/extent allocator/unified pool design from slop/MEMORY.md rather than
   per-word interaction nodes for dense arrays. Need per-phase live-peak
   hooking on HIVM to validate inside-marker peaks (our snapshots see
   high-water at marker boundaries only; monotonic high-water still captures
   every bump allocation during a marker).
8. **Host static program/compile RSS (~824 MB baseline; VmHWM 888 MB).**
   Separate from IVM heap and not modeled by BufferRuntime. Dropping compile
   `Table`/FlatNets saved only ~5 MB; likely compiled graft instructions
   (`IVM.grafts` host Vecs) and/or glibc-retained compile arena. For HIVM this
   cannot simply be ignored: need a compact AOT/program image and measure
   static graft/instruction bytes and runtime code/data separately. This is
   a **host-side vs FPGA-side unknown**, not a proven 256 MiB component yet.
9. **Renderer/framebuffers and per-frame churn** are small in memory (0.69 MB
   buffers, 34.2 GB churn, 0 peak growth). Tiling/parallel workers will add
   per-tile buffers and workers' heaps (VINE_TILED 16-worker data), so keep
   tile count/granularity bounded and reuse buffers; not the first lever for
   256 MiB but needed after startup peaks are fixed.

### What fits / does not fit at 320x180 (current numbers)

| component | measured size | 256 MiB status |
|---|---:|---|
| Host Buffer/Blob peak active+retained | 8.20 MB peak / 4.76 MB retained | fits easily (~3%) |
| Framebuffers color+depth+stencil | 0.66 MiB (691,200 B) | fits easily |
| Steady-state IVM heap live | ~130 MB (max frame marker live 184.2 MB) | fits only with ~50% of budget, before allocator/tiling; tight |
| Startup IVM heap high-water | **1,914.9 MB** | **does not fit (7.5×)** |
| Host compile/program baseline RSS | **823.8 MB** (HWM 887.9 MB) | **does not fit as measured on host; needs separate HIVM program-image accounting** |
| Whole-process max RSS | **2,781.9 MB** | **does not fit (10.9×)** |

### Concrete measurement needs for FPGA planning

- Per-phase **peak live** (not just monotonic bump high-water) inside a marker
  via a small allocator hook / peak-live counter, to separate intra-phase
  transient from inter-phase retained; plus per-phase RSS in isolated
  processes (e.g. city-only, HUD-only, streaming-only) to remove lazy-graph
  cross-talk.
- HIVM static program image size (graft/instruction bytes) and runtime
  memory map: separate code/instruction storage from 256 MiB DDR heap; measure
  `Program`/`Graft` bytes and AOT compactness (host ~824 MB baseline is not a
  hardware memory plan).
- Full-city streaming sweep measuring cumulative pinned Blob bytes, max
  cached TXDs/models, collision active instances, and queue/broadphase
  memory; then choose cache bounds/eviction.
- Buffer/Blob caller tag or per-subsystem Buffer table in a diagnostic build
  (phase deltas are measured here; caller attribution is not).
- Split `streaming_update` inside `revc/core/streaming.vi` (scan vs load vs
  collision add vs evict) in an instrumented copy or isolated micro-scenario;
  current tick markers measure the whole call (16.28 s, 4.57 GB churn).
- Measure tiled/parallel (16-worker) peak memory at 320x180 and 640x360 with
  the same marker harness; include tile buffers, worker heaps, and
  framebuffer scaling.

## Alternatives considered / rejected / deferred

- **Add peak-live/caller tracking directly to IVM allocator/BufferRuntime hot
  paths** — deferred (kernel core change, overhead); instead snapshots use
  existing `Stats`, extend BufferRuntime counters under existing alloc lock,
  and use `/proc` RSS. Monotonic bump high-water already captures every new
  bump allocation; only intra-marker *live* peak (within already-bump-allocated
  free-list) is not captured.
- **Instrument production `revc`/`librw` Vine code with markers** — rejected
  to keep production sources untouched; experiment copy `profile.vi` adds
  markers around calls. Splitting internal `streaming_update` (scan/load/
  unload) deferred pending a profiled copy; original profile note had the same
  deferral for tick subparts, now resolved at top-level phases.
- **Per-marker allocations by caller/backtrace in BufferRuntime** — deferred;
  expensive and needs semantic hook; phase snapshots + structural queries give
  attribution. Blob read stats are not counted (note as limitation).
- **Use `/proc/self/status` VmHWM as per-phase peak RSS** — used as a snapshot
  HWM but recognized it is monotonic process-wide; authoritative peak RSS is
  `/usr/bin/time -v` and VmHWM checks; per-process isolated runs would be
  needed for phase peak RSS and are deferred (except existing
  `measure_phase408.vi` isolated streaming-setup check).
- **Sum marker live deltas as subsystem sizes** — explicitly rejected:
  demand-driven reduction makes live deltas include deferred graph completion
  (e.g. `placement_db_build` -578 MB, `streaming_initial` -1506 MB). Report
  high-water growth and forced checkpoints instead; note this in methodology.
- **Assume host Buffer/RSS is where assets live** — measurement disproved:
  BufferRuntime peak is only 8.2 MB; IVM heap + host compile baseline dominate
  RSS. (`Blob`s are pinned host memory; 4.76 MB retained; asset reads use
  temporary Buffers freed per chunk.)
- **Drop compiled `Table`/nested FlatNets to cut baseline RSS** — tested in a
  temporary diagnostic (not kept): saved ~5 MB of 688 MB (phase408 script);
  rejected as a sufficient explanation/lever; needs graft/program-size
  instrumentation and compact HIVM program image instead.
- **Decode all 50 HUD/font textures eagerly** — current behavior; measured
  peak cost 850.8 MB; alternative selective/lazy decoding or prebuilt atlas is
  the recommended lever, deferred as implementation in perf/assets stream
  (no gameplay semantics change; only 7 textures used).
- **Keep all decoded Blobs alive for runtime lifetime** — current
  `OnceLock` design in BufferRuntime (slop/MEMORY.md); acceptable for 4.76 MB
  short scenario but unbounded over full-city streaming; refcount/free or
  bounded blob arena deferred to memory/runtime workstream.
- **Store dense collision/geometry/city data in IVM `Array`/`String` trees** —
  existing representation; measured huge overhead/churn; compact linear
  Buffer/Blob/SoA layout proposed (matches slop/MEMORY.md); deferred as larger
  refactor, but required to comfortably fit 256 MiB and cut churn/time.
- **Use 640x360/960x540 tiled buffers for target** — deferred; framebuffer
  scale is 4×/9× (2.76/6.22 MB/frame) still small vs 256 MiB, but per-tile
  buffer/stack heuristic must be measured after peak fixes; 320x180 baseline
  is the memory target measured here.
- **Treat host compile RSS (824 MB) as an FPGA memory requirement or ignore it**
  — rejected both ways: it is not IVM heap, but HIVM program storage still
  needs measurement; flagged as open question.

## Files changed

- `hivm/src/buffer.rs` — BufferRuntime cumulative/capacity/peak counters.
- `hivm/src/bench.rs` — runtime-aware marker snapshots (heap/Buffer/RSS) and
  `--bench-raw` extended JSON (`frame_memory`, `buffer_stats`, RSS).
- `hivm/src/main.rs` — pass `&BufferRuntime` to bench extrinsics/writer.
- `vine-city/experiments/revc-perf-profile/profile.vi` — additional tick/
  frame/baseline/end markers and structural memory queries; scenario outputs
  unchanged.
- `vine-city/experiments/revc-perf-profile/run_memory_profile.py` — runner +
  parity checker for memory results.
- `vine-city/experiments/revc-perf-profile/analyze_memory.py` — delta/table
  analyzer.
- `vine-city/experiments/revc-perf-profile/results_memory/` — committed
  `bench_raw.json` (2.4 MB with marker snapshots), `profile.log`, `time.txt`,
  `summary.json`, `parity.json`, `analysis.json`.
- `slop/REVC_RENDER_PERF_MEMORY.md` — this note.

No production `revc`/`librw` Vine files or reference clones were changed.
