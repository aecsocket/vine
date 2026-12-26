# REVC_MEM_BULK — move bulk TXD decode / IPL parse off the interaction heap

Status: **implemented, measured, parity-verified** on branch
`exp/revc-mem-bulk` (based on `exp/revc-perf-memory` @ `cee4847e`).
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-mem-bulk`.

Cross-links: `slop/REVC_RENDER_PERF_MEMORY.md` (baseline per-phase memory
profile and 256 MiB budget), `slop/REVC_RENDER_PERF_PROFILE.md` (timing/parity
harness), `slop/MEMORY.md` (Buffer/Blob/Shared linear-memory design),
`slop/REVC_FREEROAM_STREAMING.md`, `slop/VINE_TILED.md`.

## Hypothesis

The 1.915 GB IVM heap high-water was dominated by lazy interaction graphs for
bulk decode/parse work, not by retained data: host Buffers/Blobs were only
~8 MB peak / 4.76 MB retained, and steady-state heap live was ~130 MB.
`decode_core_texture` wrote pixels one `store_u32` at a time into a temporary
level Buffer, copied them per pixel and computed two verification hashes in
Vine loops; `parse_ipl` materialized `Array[String]` for every line + every
field, including `paths.ipl`'s large ignored `path` section; all 50 HUD/font
textures were decoded while only 7 are drawn.

Moving the bulk pixel/line output to linear `Buffer` rows with **forced**
bulk writes (`write_u32s` per row band, consumed by a loop dependency), using
a generic host bulk checksum/scan helper, selecting only referenced HUD
textures, and streaming IPL lines (skipping ignored sections without
tokenizing) should sharply cut heap high-water/churn/time while producing
byte-identical pixels, hashes and scenario state.

## Implemented changes

### 1. Selective TXD texture decode

- `vine-city/librw/scene/texture.vi`: new exported API
  `load_txd_textures_selected(&src: &Buffer, len: N32, source: String, &wanted: &Array[String]) -> TextureSet`
  (re-exported in `vine-city/librw/scene/scene.vi`). It parses the TXD
  dictionary and decodes only textures whose names match `wanted`
  (case-insensitive); unused textures allocate no decode graph / Blob.
  `load_txd_textures` remains unchanged for full-loader callers/tests.
- `vine-city/revc/renderer/hud.vi`: `hud_assets_load_from_buffers` now selects
  the 7 used names: `radardisc`, `radar_centre`, `radar_north`, `arrow`,
  `fist` from `hud.txd` and `font1`, `font2` from `fonts.txd`.
  `hud_assets_from_sets` remains API-compatible. `hud_count` is now 5
  (decoded selected textures; was 48); `fonts_count` stays 2.
  Retained HUD/font Blobs drop from 2,551,808 B to **2,185,216 B**
  (`hud_hud_texture_blob_bytes` 454,656 -> 88,064 B; fonts unchanged
  2,097,152 B).

### 2. Banded linear-Buffer TXD decode (direct RW output)

- `vine-city/librw/raster/raster.vi`: `decode_dxt` now uses
  `decode_dxt_banded`, which decodes one 4-pixel-row band into up to four
  short per-row `List[N32]`s and writes each row with `Buffer::write_u32s`.
  The write `Result` feeds the loop continuation (`mut_ok` / `mut_by`) so each
  band is **forced before the next band is built**; without that dependency
  the lazy row-write chain still accumulated to ~505 MB on one 512x512 font.
  Added `decode_dxt_rw_at(..., out_off)` writing RenderWare-order
  `0xAABBGGRR` words directly and returning `(ok, alpha_kind)` with alpha
  classification tracked during decode (no extra full-buffer scan).
- `vine-city/librw/texture/texture.vi`: added `decode_level_rw` which decodes
  directly into the destination Buffer at `dst_off` (D3D8/D3D9 DXT uses the
  banded decoder; other formats fall back to the canonical decoder into a
  temporary level Buffer and row-band convert to RW order).
- `vine-city/librw/scene/texture.vi`: `decode_core_texture` now allocates the
  final packed level Buffer once and decodes all levels directly into it
  (no per-level `tmp` Buffer, no per-pixel copy loop). Level metadata hashes
  (`fnv1a32_canonical`, `fnv1a64_rgba`) are computed with the new generic
  bulk checksum helpers, preserving exact hash values.
- `vine-city/librw/gta/texture_fast.vi`: quarter-resolution world-cache DXT
  decode now writes one block row at a time directly into the final Buffer
  (`decode_dxt_quarter_into`) with forced `write_u32s`, instead of building
  a whole-level `List[N32]`.

### 3. Minimal generic linear-Buffer primitives

- `hivm/src/buffer.rs` / `hivm/hivm/buffer/buffer.vi`:
  - `Buffer::find_u8(offset, len, needle) -> Result[N32, N32]`: bulk byte scan
    returning absolute byte offset (or `offset+len` if absent). Generic text/
    stream scanning without per-byte ExtFn calls.
  - `Buffer::hash_fnv1a32_words(offset, len) -> Result[N32, N32]` and
    `hash_fnv1a64_words(offset, len) -> Result[List[N32], N32]` (`[lo, hi]`
    because N64 does not fit the 45-bit ExtVal payload). Both hash the
    little-endian bytes of the word range; generic checksum primitives.
  - Rust unit test `linear_scan_and_checksum_helpers` in `hivm/src/buffer.rs`.
  These are intentionally generic linear-memory operations (no rasterizer/
  GPU/tile semantics). See "Recommended primitives" for what BUFFERS/PAGES
  should own permanently.

### 4. Streamed IPL parse with ignored-section skip

- `vine-city/librw/gta/ipl.vi`: `parse_ipl` no longer calls `buffer_lines`
  (which built the whole file's line array before parsing). It walks line
  spans directly from the Buffer using `find_u8` for `\n`, builds one line
  string/field array at a time for `inst`/`zone`/`cull`/`pick`/`occl`, and
  skips bulk ignored `path` (section 5) and `2dfx` (section 7) bodies by
  scanning only for a first-token `end` (case-insensitive) without
  allocating strings or splitting fields. `paths.ipl` (+281 MB, 0.753 s
  baseline marker) now adds ~0 peak and parses ~8 MB isolated in ~0.19 s;
  city instance/placement/state parity is exact.

## Exact commands

From the worktree root (private `target`, no shared symlink):

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release --bin hivm
python3 vine-city/experiments/revc-perf-profile/run_memory_profile.py
python3 vine-city/experiments/revc-perf-profile/analyze_memory.py
cargo test --release -p hivm --lib
```

The profile runner executes:

```sh
/usr/bin/time -v -o vine-city/experiments/revc-perf-profile/results_memory/time.txt \
  ./target/release/hivm vine-city/experiments/revc-perf-profile/profile.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi \
  --headless --width 320 --height 180 \
  --bench-raw vine-city/experiments/revc-perf-profile/results_memory/bench_raw.json
```

Host: AMD Ryzen AI Max+ 395, 62 GiB, single IVM worker. The measured run was
executed while two sibling worktrees ran their own profiles on the same host;
wall/phase times are therefore noisier than the memory/state numbers (phase
ratios for the optimized decode paths are large and robust; overall wall
should be treated as approximately -5%).

## Results (baseline `exp/revc-perf-memory` -> new)

Baseline numbers are the committed `results_memory/analysis.json` at
`cee4847e`; new numbers are the committed run in this branch.

### Process totals

| metric | baseline | new | change |
|---|---:|---:|---:|
| IVM heap high-water (`heap_peak_bytes`) | 1,914,902,544 B (1.915 GB) | **471,712,416 B (471.7 MB)** | **-75.37% (4.06x lower)** |
| Startup high-water (after `load_city` / `game_state_init`) | 1,914.9 MB | **193.1 MB** | **-89.9% (9.9x lower)** |
| Process max RSS (`/usr/bin/time -v` / marker peak) | 2,781,859,840 B (2.782 GB) | **1,298,550,784 B (1.299 GB)** | **-53.32%** |
| IVM heap allocated+free churn | 447.40 GB | **431.72 GB** | -3.51% |
| IVM heap allocated bytes | 223.70 GB | **215.86 GB** | -3.51% |
| interactions total | 10,896,204,411 | 10,498,524,058 | -3.65% |
| extrinsic interactions | 2,687,581,588 | 2,538,855,355 | -5.53% |
| normalize wall (`--bench-raw`) | 410.938 s | **389.935 s** | -5.12% (see timing caveat) |
| `/usr/bin/time -v` wall | 414.073 s | **392.891 s** | -5.11% |
| Buffer peak active words | 1,850,133 (7.40 MB) | **1,379,434 (5.52 MB)** | -25.4% |
| Buffer peak active+Blob words | 2,051,178 (8.20 MB) | **1,401,450 (5.61 MB)** | -31.7% |
| Buffer retained Blobs / words at end | 245 / 1,190,256 (4.76 MB) | **202 / 1,098,608 (4.39 MB)** | -7.69% |
| Buffer ext calls | 6,318,447 | 4,635,218 | -26.6% |
| Buffer `store_u32` calls | 6,315,913 | **4,622,221** | -26.8% |
| Buffer `write_u32s` calls | 734 | **11,499** | +14.7x (row-band bulk) |
| Buffer words written | 11,401,519 | 10,463,025 | -8.23% |

Churn only fell 3.5% overall because ticks (`72.09 GB`, dominated by
`vehicle_physics` 61.68 GB) and frames (`34.23 GB`, dominated by
`world_opaque` 22.43 GB) are unchanged and account for ~106 GB; startup
churn dropped substantially (e.g. HUD phase 4.86 -> ~2.54 GB alloc+free,
player decode ~2.26 -> ~0.81 GB, IPL line/field materialization ~1.26 GB ->
<0.1 GB).

### Startup phase table (before -> after)

Baseline values from `slop/REVC_RENDER_PERF_MEMORY.md`; new from
`results_memory/analysis.json`. `alloc` is heap bytes allocated inside the
marker (≈ half of alloc+free churn for closed phases).

| phase | ms before → after | peak growth MB before → after | heap alloc MB before → after | heap live Δ MB before → after | interactions before → after |
|---|---:|---:|---:|---:|---:|
| `load_city_total` | 135,191 → 129,660 (-4.1%) | 685.9 → **189.0** | 92,975 → 87,872 | +133.4 → +133.4 | 4.469B → 4.220B |
| · `placement_db_build` | 36,485 → 28,995 (-20.5%) | 0 → 26.6 (new HWM) | 24,196 → 20,349 | -578.2 → -54.7 | 1.190B → 0.971B |
| · `sector_grid_build` | 79,041 → 82,472 (noisy) | 0 → 0 | 53,698 → 53,698 | +52.0 → +52.0 | 2.637B → 2.637B |
| IDE files (31) | 207 → 205 | 59.1 → 59.1 | 180 → 180 | +72.9 → +72.9 | 4.52M → 4.52M |
| IPL files (36) | 1,409 → 21 (parse forced/streamed) | **521.6 → 0.0** | 1,257 → **0.7** | +523.5 → +0.02 | 30.57M → 0.03M |
| COL files (34) | 17,790 → 17,696 | 99.0 → 97.1 | 13,469 → 13,469 | +62.2 → +62.2 | 598M → 598M |
| `hud_assets` | 10,794 → **2,088 (-80.7%)** | **850.8 → 0.0** | 4,863 → **1,272** | +1,301.6 → **+2.5** | 165.0M → 56.1M |
| `player_decode` | 1,992 → **652 (-67.3%)** | **194.3 → 0.0** | 1,129 → **407** | +1.8 → +1.8 | 56.6M → 20.3M |
| `car_scene` | 3,270 → 2,844 (-13.0%) | 0 → 0 | 1,659 → 1,746 (noisy) | +167.1 → +5.8 | 72.5M → 83.7M |
| `streaming_initial` | 32,550 → **27,319 (-16.1%)** | **179.9 → 0.0** | 10,679 → 12,158 | -1,506.3 → -46.0 (deferred graph gone) | 606.6M → 592.0M |
| `ifp_pose` | 5,201 → 5,788 (noisy) | 0 → 0 | 3,918 → 3,918 | +0.3 → +0.3 | 172.0M → 172.0M |

Startup peak accounting after the change is now **193.1 MB above baseline**
(4.1 MB program baseline + 189.0 MB `load_city_total`: COL 97.1 MB, IDE
59.1 MB, placement DB 26.6 MB, default.ide 5.0 MB, other ~1 MB). HUD, player,
IPL and streaming no longer add high-water.

### Remaining 471.7 MB peak decomposition

- Startup / city load: **193.1 MB** (COL 97.1, IDE 59.1, placement 26.6,
  default.ide 5.0, baseline 4.1).
- First tick (`setup_timer_pad_enter_exit`): **+6.7 MB** (deferred init).
- `world_opaque` frame render: **+271.9 MB** (4 frames; baseline hid this
  under the 1.915 GB startup high-water since `world_opaque` growth was 0 MB
  when HWM was already huge; after startup dropped, faces are now the dominant
  high-water driver). `world_blend`/`player`/`car`/`hud` add 0 peak growth.

### Retained Buffer/Blob footprint

| item | bytes |
|---|---:|
| HUD selected 5 + fonts 2 Blobs | 2,185,216 (was 2,551,808; unused 43 = 366,592 B no longer decoded/retained) |
| player scene texture Blob | 349,524 (unchanged) |
| car scene texture Blobs | 486,052 (unchanged) |
| world cache end TXD Blobs (18 TXDs, 178 tex) | 1,373,640 (unchanged) |
| total frozen Blobs at scenario end | **4,394,432 B in 202 blobs** (was 4,761,024 B / 245 blobs) |

`setup_cache`/`end_cache` counts (models, TXDs, textures, fast-tex pixels,
IMG reads, reused models/txds) and collision/player/car scene counts are
byte-for-byte identical to baseline; only HUD texture count/blob bytes changed
(5 selected vs 48 decoded).

## Parity and tests

- `run_memory_profile.py`: state hash **249653925** = expected, `ALL_REVC_FREEROAM ok=true`;
  4/4 PPM SHA-256 byte-identical to `revc-slice/out/`:
  shoot `727832b1…6094c`, run `9350d586…0ef1c`, drive `eac591c0…353a`,
  exit `a07f5a87…a128f`.
- `tests_hud`: `ALL_REVC_HUD_TESTS ok=true` (region/hash assertions and
  deterministic/repeated render pass with selected loader; hud_count=5 >0,
  fonts_count=2).
- `tests_assets`: `ALL_REVC_ASSET_TESTS ok=true` (IFP/player pose/generic TXD
  pavement override).
- `tests_core`: `ALL_REVC_CORE_TESTS ok=true`;
  also `tests_script`, `tests_vehicle`, `tests_collision`, `tests_weapon`,
  `tests_ped`, `tests_camera`, `tests_streaming` all `ok=true`.
- `vine-city/experiments/librw-scene/tests.vi`:
  `mip_render_data hash_match=true`, `scene_load SAMPLES/mip metadata ok=true`,
  `ALL_SCENE_TESTS ok=true` (confirms FNV32/FNV64 metadata hashes preserved
  exactly by the host bulk checksum helpers).
- `cargo test --release -p hivm --lib`: **13/13 passed** (including new
  `linear_scan_and_checksum_helpers`).
- Private build: `cargo build --release --bin hivm` succeeded; no shared
  target symlink used; references untouched.

## Alternatives considered / rejected / deferred

1. **Lazy TextureSet decode on first use** — considered (keep all metadata and
   decode on `find_texture`/draw). Attractive for arbitrary TXDs, but requires
   retaining source TXD Buffer/Blob lifetime/aliasing and a mutable cache in
   the texture set; selected-name loader is simpler, linear, and covers the
   actual HUD 7-texture requirement. Deferred as general lazy texture API.
2. **Prebuilt/offline HUD/font atlas** — attractive for FPGA image size and
   startup, but changes the asset pipeline and loses direct loose-TXD parity;
   deferred.
3. **Quarter-resolution fast DXT path for HUD/fonts/player** — rejected: it
   changes pixels; quarter-res is only valid for the existing world cache
   (`texture_fast`) and its exact output was preserved (world cache pixel
   counts/bytes unchanged).
4. **Keep per-pixel `store_u32` and just remove hashes/temp copy** — measured
   font1 alone still 399-886 MB peak and ~2.5-4.1 s, because lazy per-pixel
   store graphs retain the whole level. Rejected.
5. **Row-band `write_u32s` without forcing each write** — measured font1
   still ~505 MB peak (all row lists/graphs deferred to end), only ~35 MB
   less. Rejected; forcing via a loop-control dependency on the write result
   dropped font1 from ~505 MB to **~4 MB** peak (and HUD all-7 decode to
   **~6.8 MB** in an isolated harness). Key finding: in Vine/IVM, a row-band
   bulk write must be sequenced into the loop condition or the entire lazy
   chain accumulates.
6. **Verification hashes in Vine loops over decoded pixels** — rejected:
   accumulator chains kept peak high and cost time; moved FNV-1a 32/64 to
   generic host Buffer word-range checksums, exact results verified.
7. **Host-side pixel format/DXT codec extension** — rejected by architecture
   constraint (generic linear Buffer only, no rasterizer/GPU/tile semantics);
   codec stays in `librw`, only generic scan/hash helpers added to `hivm`.
8. **Banded row writes for uncompressed raster decoders** — deferred. Current
   D3D8/D3D9 DXT direct path covers HUD/fonts/player/world fast path; non-DXT
   formats use the canonical temp+row-convert fallback. GL3/PS2/Xbox banded
   paths deferred (VC PC assets use D3D8 DXT here).
9. **IPL byte-level numeric tokenizer (no per-line String/Array)** — deferred.
   Streaming + skipping `path`/`2dfx` already removed IPL peak growth; remaining
   `placement_db_build` (~29 s, 20.3 GB alloc) still tokenizes/allocates
   per-line strings/fields and remains a churn/time target.
10. **COL/IDE/placement linear Buffer SoA** — deferred (largest remaining
    startup peak: COL 97 MB, IDE 59 MB, placement 26.6 MB; COL dominant churn
    13.5 GB). Not in this focused pass; next agent lever.
11. **Renderer `world_opaque` banded/row-chunked pixel output** — deferred; now
    the single largest high-water contributor (+271.9 MB) after startup was
    fixed. Likely same lazy per-pixel fusion/store accumulation pattern as
    decode; needs a renderer-side row/tile chunking or generic bulk write
    primitive.
12. **Buffer append/resize/growable helper** — not needed: packed TXD output
    size is known up front and offsets are written by `write_u32s(offset,row)`.
    Still recommended as a BUFFERS/PAGES primitive for unknown-size streams.
13. **Blob refcount/eviction** — unchanged/deferred (`OnceLock`, pinned runtime
    lifetime); current short scenario retains 4.39 MB, but full-city roaming
    can grow up to `MAX_BLOBS`.

## Limits / open questions

- The measured run was one run under sibling-worktree CPU contention; memory
  and parity numbers are exact, wall-time deltas are approximate. Isolated
  microbench HUD decode dropped 9.5 s -> 5.0 s (and font1 4.1 -> ~2.4 s);
  full-profile HUD phase 10.79 -> 2.09 s.
- Host Buffer stats count `ext_calls`/`read_u32s` inconsistently: new
  `find_u8`/FNV hash reads do not increment `words_read`/`ext_calls`, matching
  existing `read_u32s`/Blob-read accounting. Treat Buffer read counts as lower
  bounds.
- `load_txd_textures_selected` still parses dictionary metadata for all
  textures (`parse_txd`), only skipping pixel decode/Blobs for non-selected
  names; metadata for 48 HUD textures is small, but a metadata-only/lazy
  dictionary scan could avoid the `TextureLevel`/`PluginChunk` arrays for
  huge discarded TXDs.
- Banded decode reduces peak dramatically but still emits the same per-pixel
  Vine arithmetic interactions per band (~75M for font1 vs 113M baseline
  including removed copy/hash/scan); further speedup would need vectorized/
  bulk arithmetic or intrinsic ops.
- `find_u8` is byte-at-a-time Rust loop (fine for text MBs); hardware/HIVM
  should provide intrinsic word-level scan/memchr and bulk hashing.
- Remaining startup peak 193.1 MB is dominated by IVM-heap `Array`/`String`/
  object graphs for COL/IDE/placement, not linear Buffers.
- `world_opaque` +271.9 MB means the full scenario still exceeds 256 MiB
  even though startup alone now fits.

## FPGA 256 MiB / 64 MiB implications

- **256 MiB DDR3**: startup high-water is now **193.1 MB (~184 MiB)**, plus
  4.4 MB retained Blobs and ~0.69 MB framebuffers at 320x180 -> ~198 MB
  (~189 MiB), leaving ~58-67 MiB for allocator metadata/free-list, stacks,
  tiling/streaming headroom. Startup **now fits** the 256 MiB budget (was
  7.5x over). Full scenario peak is still **471.7 MB (~450 MiB)** because
  `world_opaque` adds 271.9 MB; renderer row/tile chunking is the next
  required fix before end-to-end 256 MiB.
- **64 MiB stretch**: not yet. Even startup 193 MB is ~3x over; steady-state
  heap live (~129 MB) plus Blobs (~4.4 MB) also exceeds 64 MiB unless city
  data/collision/placement and geometry are compacted into linear Buffers
  (measured raw collision payload is only a few MB vs 97 MB peak growth /
  62 MB live delta; COL+IDE+placement startup peak is ~183 MB) and renderer
  per-frame peaks are bounded. Host static program baseline RSS (~819 MB) is
  a separate host-only accounting issue (needs AOT/HIVM program-image
  measurement).
- Required next levers for 64 MiB: (a) COL/IDE/IPL/placement compact SoA in
  linear `Buffer`/`Blob` with direct sector indexing, (b) renderer tiled/row
  banded pixel writes without lazy fragment graph accumulation, (c) Blob
  refcount/free/eviction, (d) compact program image.

## Recommended primitives for BUFFERS/PAGES and next paths

- Provide first-class **bulk linear primitives** on `Buffer`/`Blob` (and
  HIVM intrinsics): byte/word `find`/memchr, bulk FNV/checksum, sparse/
  range load/store, row/tile `write_u32s`/`append`, and ideally linear fold/
  map or codec-friendly transform kernels. The branch currently adds
  `find_u8`, `fnv1a32_words`, `fnv1a64_words` as minimal generic stopgaps.
- Add **append/resize/growable Buffer** or chunked `write` for unknown-size
  streams (parsers/builders) and explicit forced-write semantics so a Vine
  loop cannot accidentally defer an unbounded chain of bulk writes (maybe
  `write_u32s` result must be consumed/threaded, or a `flush`/token op).
- Consider a **paged/page-table Blob** with refcount/free for streaming asset
  eviction; current flat Buffer + pinned Blobs work for this scenario but
  not full-city roaming.
- Next implementation paths (ordered by measured leverage):
  1. Renderer `world_opaque` row/tile-banded Buffer output (+271.9 MB peak;
     also `world_opaque` 22.4 GB churn).
  2. COL parser/DB linear SoA (97.1 MB startup peak, 13.5 GB churn, 17.7 s).
  3. IDE/placement/ipl compact parse (59.1 + 26.6 MB startup peak; placement
     build ~29 s / 20.3 GB alloc).
  4. Direct byte-level IPL/IDE tokenizer (no per-line String/Array) or stream
     into linear fields; reuse `find_u8` and add numeric parse from byte range.
  5. Extend banded decode to uncompressed/GL3/PS2/Xbox formats and consider
     optional lazy/selected decode for world cache TXDs based on DFF material
     references.

## Files changed

- `hivm/src/buffer.rs` — generic `find_u8`, `hash_fnv1a32_words`,
  `hash_fnv1a64_words` extrinsics + unit test.
- `hivm/hivm/buffer/buffer.vi` — Vine bindings for the new Buffer helpers.
- `vine-city/librw/raster/raster.vi` — banded DXT decoder (`decode_dxt`,
  `decode_dxt_rw_at`) with row-band forced `write_u32s` and alpha tracking.
- `vine-city/librw/texture/texture.vi` — `decode_level_rw` direct RW linear
  destination + fallback row conversion.
- `vine-city/librw/scene/texture.vi` — `load_txd_textures_selected`, direct
  packed Buffer decode in `decode_core_texture`, bulk hash helpers.
- `vine-city/librw/scene/scene.vi` — re-export selected loader.
- `vine-city/librw/gta/texture_fast.vi` — row-banded quarter-res DXT decode
  directly into final Buffer.
- `vine-city/librw/gta/ipl.vi` — streamed line parse via `find_u8`, skip
  `path`/`2dfx` bodies without tokenizing.
- `vine-city/revc/renderer/hud.vi` — decode only 7 used HUD/font textures.
- `vine-city/experiments/revc-perf-profile/results_memory/` — new measured
  run (`analysis.json`, `bench_raw.json`, `parity.json`, `profile.log`,
  `summary.json`, `time.txt`).
- `slop/REVC_MEM_BULK.md` — this note.
