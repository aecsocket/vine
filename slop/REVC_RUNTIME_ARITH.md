# REVC_RUNTIME_ARITH — IVM runtime builtin fast paths & strict ALU fusion

Status: **implemented, tested, benchmarked** on branch
`exp/revc-runtime-arith` (worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-runtime-arith`, based
on `exp/revc-perf-runtime` @ `1d3f7daa`).

Cross-links: `slop/REVC_RENDER_PERF_RUNTIME.md` (previous runtime work: single-
thread wire ops, raw Blob/Buffer APIs; this note follows its deferred item 10
and the fusion/AOT discussion), `slop/REVC_RENDER_PERF.md` (workstream index),
`slop/REVC_RENDER_PERF_MEMORY.md` / `slop/REVC_MEMORY_ARCH.md` (heap peak/churn
and FPGA 256 MiB budget), `slop/NOTES.md` (interaction-combinator model),
`slop/MEMORY.md`, `slop/VINE_TILED.md`.

## Goal / hypothesis

Previous profiling showed most wall time in interaction-net reduction and
extrinsic calls, not raster math. The analysis left two generic runtime levers:

1. **Direct builtin dispatch / raw-op fast path** — `vi:n32:*` / `vi:i32:*` /
   `vi:f32:*` operations are registered through the generic type-erased
   `ExtFn` wrapper chain (`ExtFnInOut` → tuple `ExtInputs`/`ExtOutputs` →
   type checks/`ExtVal` payload decode/encode → `Box<dyn ExtFnMerge/Split>`),
   and every curried binary merge ext call allocates a swapped `ExtFn` node
   via three generic `link_wire` calls.
2. **Strict pure-arithmetic fusion prototype** — lower closed strict
   `ExtVal -> ExtVal` arithmetic/bit subgraphs to one fused node/bytecode
   sequence, cutting interactions, ext calls, and heap churn without changing
   language semantics (generic arithmetic only; no game/graphics semantics).

Both changes are generic IVM runtime/compiler work. References remain
read-only; `revc`/`librw` Vine sources are untouched.

## Implemented

### 1. Direct arithmetic builtin registration + partial-merge fast path

- `ivm/src/host/ext/builtin.rs` (new): when `Host::register_ext_fn` sees a
  primitive arithmetic path (`vi:n32:*`, `vi:i32:*`, `vi:f32:*`, including
  unary `sqrt`/conversions), it registers a **single monomorphized closure**
  instead of the nested generic wrappers. The closure compares the two
  `ExtTyId` tag bits directly, reads the raw 32-bit payload with
  `ExtVal::payload_u32`, runs the selected Rust operation (inlined through a
  generic closure parameter), and writes the result with
  `ExtVal::from_payload_u32`. Type mismatch / division-error behavior is
  identical to generic registration (erase output wire and set
  `flags.ext_generic`).
- `ivm/src/runtime/ext.rs`: added `ExtVal::{payload_u32, from_payload_u32}`
  and `ExtTyId::bits` helpers, plus a `merge_alu: Vec<Option<AluBinOp>>` side
  table for compiler fusion metadata (not used on the hot call path).
- `ivm/src/runtime/allocator.rs` / `interact.rs`: `new_node_with` initializes
  a fresh binary node's two auxiliary target words directly; the merge partial
  application path now installs the first argument and output link in one step
  instead of three generic `link_wire` calls.
- Note: the generic type-erased closure was already well inlined by rustc.
  An earlier prototype that added a `Builtin` enum lookup/match inside
  `Runtime::call` measured **2–5% slower** (extra load/branch/register pressure
  and code size in the huge inlined `interact` function); it was replaced by
  registration-time specialization above. Direct builtin registration and the
  partial-merge fast path change **CPU time only** (interaction/extrinsic/heap
  counters are unchanged).

### 2. Strict pure-arithmetic chain fusion prototype

- `ivm/src/alu.rs` (new): generic `AluBinOp` descriptors for all 32 binary
  arithmetic/comparison ops (n32/i32/f32) with exact semantics, plus a compact
  register bytecode `AluProgram { inputs, out_reg, instrs }` where
  `AluInstr { op, a: Reg|Const, b: Reg|Const, dst }`; max 32 registers, fixed
  stack array evaluation (no per-call allocation).
- `ivm/src/fuse.rs` (new): compile-time pass over IVM `FlatNet`s immediately
  before graft encoding. It finds maximal linear chains of primitive
  `ivm:ext:merge` (and `ext:merge:swap`) nodes where each node's output feeds
  the next node's input. Inputs are classified as:
  - internal previous result,
  - compile-time literal `ivm:n32` / `ivm:f32` constant (baked into
    bytecode; the now-unused constant node is removed),
  - dynamic external wire.
  Greedy segments keep at most **2 distinct dynamic inputs** and ≤32 registers.
  Each segment becomes one new dynamically registered ext fn:
  - 1 dynamic input → `ivm:ext:split[fused]` (output aux + eraser aux),
  - 2 dynamic inputs → `ivm:ext:merge[fused]` (dynamic arg1 aux + output aux),
  with the fused program stored in the registered closure and a synthetic
  `ivm:fused_alu#N` name mapped in the host merge/split lookup. Error/type
  mismatch behavior matches primitive ops (set `flags.ext_generic`, erase
  output).
- `ivm/src/program.rs`: `Program::{new_fused, build_fused}` run the fusion pass
  and encode fused nets; ordinary `Program::{new, build}` remain non-fused for
  CLI/test snapshot compatibility.
- `ivm/src/host/runner.rs`: `Runner::new` (used by CLI `ivm`/`vine` tests)
  stays non-fused; `Runner::new_fused` enables fusion. `hivm` uses
  `Runner::new_fused` by default and adds `--no-fuse-alu` for same-binary A/B.
- This is intentionally a **coherent minimal prototype**, not full Vine-level
  fusion: it only sees IVM FlatNets, so chains separated by grafts/function
  calls (`N32::add`, `F32::mul` helper nets) or by unary split ops/f64 are not
  merged across those boundaries. Many real program chains already inline
  into loop nets (e.g. pixel math and HUD/asset decode loops), so it still
  reduces real-workload counts/heap; full compiler fusion still needs
  Vine/Ivy inlining + DAG/register lowering (see alternatives/design notes).

## Benchmark evidence

Host: AMD Ryzen AI Plus / 395-class 32-thread Linux host, 62 GiB; **shared host
with varying background load** (load average ~2–25 during sessions). All
counters (interactions, extrinsic, heap peak/alloc words) are deterministic and
identical across repetitions; wall/normalize times are medians of 5–9 reps for
quick suites and 3 reps for real workloads (baseline real-workload times single
run). Exact reproduction commands:

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release --bin hivm
# quick suite, same binary A/B; optional baseline binary from 1d3f7daa
python3 vine-city/experiments/revc-perf-arith/run_arith_bench.py \
  --skip-build --suite quick --reps 9 --baseline-bin /path/to/hivm-baseline
# all workloads (adds assets/hud/flat/tiled; ~5 min)
python3 vine-city/experiments/revc-perf-arith/run_arith_bench.py \
  --skip-build --suite all --reps 3 --baseline-bin /path/to/hivm-baseline
# direct micro phase selection
./target/release/hivm vine-city/experiments/revc-perf-runtime/micro_ops.vi \
  --lib hivm/hivm --headless --workers 1 --bench-raw /tmp/m.json -- 5
./target/release/hivm vine-city/experiments/revc-perf-arith/fuse_bench.vi \
  --lib hivm/hivm --headless --workers 1 --no-fuse-alu --bench-raw /tmp/f.json
```

Committed summary (small JSON, all tables/commands): 
`vine-city/experiments/revc-perf-arith/results/arith_summary.json`.
Variants:
- `baseline` = `1d3f7daa` binary (no direct builtin registration, no partial
  merge fast path, no fusion),
- `unfused` = this branch same binary with `--no-fuse-alu` (direct builtins +
  partial merge fast path only),
- `fused` = this branch default (all changes).

### `fuse_bench.vi` quick medians (9 reps)

`fuse_bench.vi` has explicit `safe $ivy` strict chains in runtime loops:
F0 = 4-op unary f32 chain + constants; F1 = 5-op binary n32 chain with 2
dynamic inputs + constants; F2 = 5-op binary f32 chain with 2 dynamic inputs +
constants. (Phase labels in `fuse_bench` output are F0/F1/F2; the source
comment still calls them chain4/mix6/blend5 from an earlier draft.)

| phase | baseline ms | unfused ms | fused ms | off→on ms | interactions base/fused | extrinsic base/fused | heap alloc words base/fused |
|---|---:|---:|---:|---:|---:|---:|---:|
| F0 f32_chain4 | 53.65 | 44.96 | 42.97 | -4.4% | 4,000,025 / 3,600,024 | 2,200,008 / 1,600,007 | (total below) |
| F1 n32_mix5 | 41.79 | 41.37 | 34.55 | -16.5% | 3,600,033 / 2,800,031 | 2,000,011 / 1,200,009 | |
| F2 f32_blend5 | 40.63 | 40.22 | 34.98 | -13.0% | 3,600,631 / 2,800,630 | 2,000,182 / 1,200,171 | |
| **total** | **137.19** | **126.83** | **113.30** | **-10.7%** | **11,205,313 / 9,205,305 (-17.8%)** | **6,201,272 / 4,001,249 (-35.5%)** | **26,013,982 / 21,613,928 (-16.9%)** |

Heap high-water is tiny in this synthetic loop (12,528 → 12,512 B, allocation
churn is the signal). All stdout values are identical to baseline/unfused.

### `micro_ops.vi` quick medians (9 reps)

| phase | baseline ms | unfused ms | fused ms | interactions (all) | extrinsic (all) |
|---|---:|---:|---:|---:|---:|
| P0 pure n32 loop | 37.89 | 34.46 | 35.13 | 2,800,027 | 1,000,008 |
| P1 f32 add+sqrt | 26.36 | 25.36 | 25.70 | 2,400,676 | 1,000,215 |
| P2 f32 mul/add chain | 26.04 | 25.63 | 25.31 | 2,205,001 | 1,001,079 |
| P3 Buffer load/store | 127.34 | 117.68 | 118.46 | 8,410,381 | 3,402,207 |
| P4 Blob load | 37.79 | 36.97 | 37.88 | 3,000,756 | 1,200,231 |
| P5 per-pixel math | 237.32 | 230.81 | **193.59** | 20,736,787 | 13,133,043 |
| P6 per-pixel + buffers | 341.10 | 327.38 | **310.81** | 27,879,322 | 10,080,269 |
| P7 bulk fill/copy | 12.28 | 12.61 | 12.67 | 2,295 | 964 |
| P8 raw Buffer roundtrip | 62.94 | 59.32 | 59.97 | 4,600,739 | 2,400,213 |
| **total normalize** | **912.90** | **876.89** | **823.44** | **72,054,828 → 65,891,609 (-8.6%)** | **33,225,344 → 26,862,040 (-19.2%)** |

Totals: `heap_peak_bytes` **171,424,192 → 132,717,008 (-22.6%)**;
`heap_allocated_words` **171,653,614 → 157,314,190 (-8.4%)**. Outputs identical
(`MICRO_OPS ok=true`, same acc/facc values). Direct builtin/partial fast path
gives ~4% normalize improvement (baseline→unfused) with identical
counters/heap; fusion adds ~6% time and reduces P5/P6 chains substantially.
`op_probe.vi` (per-op loops) shows baseline 176.4 → unfused 171.9 ms (-2.5%)
with identical counts; fusion barely changes it (no multi-op chains to fuse).

### Real workloads (deterministic counters + median normalize/wall)

Commands are the same ones recorded in `arith_summary.json`; assets/HUD outputs
and deterministic checks match baseline logs exactly (`ALL_REVC_ASSET_TESTS
ok=true`, `ALL_REVC_HUD_TESTS ok=true`, HUD hash
`15138585940584535651` unchanged; flat/tiled stdout identical).

| workload | variant | normalize ms | wall s | interactions | extrinsic | heap peak B | heap alloc words |
|---|---|---:|---:|---:|---:|---:|---:|
| tests_assets 1w | baseline | 4515.47 | 6.870 | 304,409,088 | 87,013,192 | 233,288,480 | 836,768,052 |
| | unfused | 4354.48 | 6.623 | 304,409,088 | 87,013,192 | 233,288,480 | 836,768,052 |
| | **fused** | **4165.66** | **6.425** | **297,216,871 (-2.4%)** | **78,800,635 (-9.5%)** | **195,535,152 (-16.2%)** | **819,006,230 (-2.1%)** |
| tests_hud 1w | baseline | 24412.29 | 26.853 | 934,679,543 | 206,479,279 | 1,884,465,696 | 2,457,417,570 |
| | unfused | 23492.16 | 25.905 | 934,679,543 | 206,479,279 | 1,884,465,696 | 2,457,417,570 |
| | **fused** | **22637.27** | **25.005** | **906,196,835 (-3.0%)** | **171,040,875 (-17.2%)** | **1,542,961,232 (-18.1%)** | **2,378,648,816 (-3.2%)** |
| flat320_1w | baseline | 11180.72 | 11.561 | 331,327,849 | 72,822,643 | 96,896,912 | 867,505,734 |
| | unfused | 10199.69 | 10.572 | 331,327,849 | 72,822,643 | 96,896,912 | 867,505,734 |
| | **fused** | **10149.27** | **10.524** | **328,496,119 (-0.9%)** | **66,763,162 (-8.3%)** | **91,379,152 (-5.7%)** | **855,637,098 (-1.4%)** |
| tiled320_1w | baseline | 4117.64 | 4.542 | 134,806,165 | 31,978,442 | 101,293,520 | 362,989,146 |
| | unfused | 3519.40 | 3.935 | 134,806,165 | 31,978,442 | 101,293,520 | 362,989,146 |
| | **fused** | **3507.83** | **3.931** | **132,752,408 (-1.5%)** | **29,101,798 (-9.0%)** | **95,773,952 (-5.5%)** | **357,444,212 (-1.5%)** |

Interpretation/caveats:
- Deterministic counts show fusion cuts extrinsic calls 8–17% and heap peak
  6–18% on real asset/HUD/raster graphs, with tiny interaction reductions on
  flat/tiled (because many arithmetic ops are split by calls/casts and only
  same-net chains fuse). Wall-time medians on shared host were noisy for
  flat/tiled (earlier isolated run showed flat ~4–5% faster; committed medians
  show near-neutral), while assets/HUD ~3–4% and micro/fuse bench ~6–11%.
- `tests_hud` heap peak drop 1.884 GB → 1.543 GB is from removing intermediate
  arithmetic ext nodes in decode/render graphs; steady-state live/heap
  high-water still needs the memory-stream workstreams (selective HUD decode,
  linear buffers, compact data).
- HUD/assets raw counts match the `1d3f7daa` logs exactly for `unfused`;
  direct builtin specialization preserves interaction/heap counts by design.

## Correctness / tests

- `cargo test --workspace --lib`: pass — ivm 4/4 (new `alu` tests:
  path mapping/signatures, integer/float semantics, error cases, register
  bytecode evaluation), hivm 12/12, ivy 1/1, vine 8/8, vine-util 1/1.
- Debug `hivm` (debug assertions in `Encoder`/flat-net wiring) runs
  `fuse_bench.vi` and `tests_arith.vi` cleanly.
- `tests_arith.vi` (new): exercises fused n32/i32/f32 chains (add/sub/mul/div/
  rem, bit shifts/rotates/and/or/xor, high-mul/add, signed ops/comparisons,
  f32 arithmetic/comparison, recurrence with runtime inputs); stdout is
  byte-identical across baseline binary, `--no-fuse-alu`, and fused runs.
- Division-by-zero chain test (`/tmp` ad hoc): fused and unfused both exit 1
  with the same `no_io` error flag (`flags.ext_generic` set; no valid IO).
- `tests_runtime.vi` logs identical fused vs unfused; `tests_assets.vi` log
  matches existing `results/tests_assets.log`; `tests_hud.vi` log byte-identical
  to existing result (hash unchanged); flat/tiled stdout logs identical.
- CLI `vine run tests/programs/invalid_extrinsics.vi -d` matches snapshot
  interaction stats (70 total, 1 extrinsic), confirming non-fused CLI path and
  builtin type-mismatch semantics are preserved.
- Full `run_freeroam.py` (all suites + 4-frame full-city scenario) was **not**
  rerun in this worktree (time budget); individual HUD/assets/streaming-size
  workloads and raster benchmarks were measured instead. Recommend running it
  after merge for full scenario parity/timing.

## Alternatives considered / rejected / deferred

1. **`Builtin` enum lookup + match in `Runtime::call`** (implemented first;
   rejected): added a branch + table lookup on every merge ext call and a large
   match in `interact`; measured 2–5% slower than generic closures even after
   `#[inline(always)]`, skipping type checks, and removing instrumentation.
   The generic wrapper closures were already inlined except one dyn call, so
   the new lookup/matching overhead outweighed removed checks. Replaced by
   registration-time monomorphized closures.
2. **Skip type checks in fast path under static type assumption** (experimented;
   rejected): preserved safety requires dynamic `ExtTyId` checks for
   `invalid_extrinsics` semantics; skipping saved too little/regressed code
   layout and would change error behavior.
3. **Change `Extrinsics` to raw fn pointers / remove `Box<dyn>`** (considered;
   deferred): all generic extrinsics capture host state (types, recorders,
   BufferRuntime), so conversion needs a trait-object arena redesign; measured
   remaining dyn-call overhead is small compared with interaction memory work.
4. **Fusion at runtime by recognizing active pair chains** (rejected): would
   add per-interaction tag/pattern checks to the interpreter, hurt non-fused
   paths and HIVM determinism; static FlatNet pass is simpler and measurable.
5. **Full Vine/Ivy compiler fusion with inlining** (deferred; recommended next):
   flatten/inline small numeric method nets (`N32::add`, `F32::mul`, ...) and
   lower arbitrary DAG subgraphs into fused register bytecode with multiple
   outputs/branches; current FlatNet pass is linear-chain, same-net only and
   misses chains split by function calls (explains flat/tiled modest
   interaction reduction).
6. **New node tag / HIVM ISA fused-ALU instruction** (deferred design):
   dynamic `ExtFnId` + closure bytecode is easiest host prototype; an FPGA/HIVM
   lowering could encode fused ALU sequences as a compact instruction stream
   in program ROM (or a dedicated `ALU_SEQ` node/opcode with immediates) rather
   than `Box<dyn>` closures; avoids the interpreter match per instruction and
   host heap `Vec`. Not attempted here because it changes the node model /
   graft encoding / HIVM ISA.
7. **Compile fused programs into unrolled specialized host closures** (deferred):
   would remove per-instruction `match op` in `AluProgram::eval`; feasible with
   fixed templates (e.g. 2/4/8-op common combos) or AOT codegen, deferred for
   prototype scope/simplicity.
8. **Constant folding of all-constant chains** (deferred): attractive
   interaction/heap win for literal expressions, but needs nullary/constant
   node replacement, NaN/canonicalization and division-error edge-case
   semantics, and pruning; current pass skips 0-dynamic-input segments.
9. **Fusing unary split ops and f64** (deferred): unary `sqrt`/casts are already
   direct specialized closures; including split nodes inside chains needs
   eraser-aux handling and f64 uses non-copy `Boxed`/pair representation; keep
   pass limited to copyable 32-bit binary merge ops.
10. **Host raster/vector/JIT native code for chains** (rejected for constraint
    reasons): host rasterizer/JIT is outside interaction-net/HIVM target; fused
    bytecode stays in generic runtime and maps to future ISA instructions.
11. **Tune `active_fast` queue/Nursery policy** (deferred; see below): local
    BRAM queue requires bounding queue depth/spill architecture, not just
    changing host Vec.

## BRAM local-nursery findings (for FPGA note; optional measurement)

Temporary diagnostic counters (reverted after measurement) recorded `active_fast`
/ `active_slow` stack peak depth and push counts (each entry is 16 B = two
8-byte `Port`s):

| workload | interactions | active_fast pushes | active_slow pushes | max active_fast | max active_slow | peak pair bytes (fast+slow) |
|---|---:|---:|---:|---:|---:|---:|
| fuse_bench.vi | 9.21 M | 9.00 M | 0.60 M | 6 | 21 | 432 B |
| micro_ops.vi | 65.89 M | 61.82 M | 3.96 M | 1,025 | 1,034 | ~32.9 KiB |
| flat320_1w | 328.50 M | 272.27 M | 31.31 M | **13,952** | **30,231** | **~707 KiB** |
| tests_hud.vi | 906.20 M | 762.09 M | 69.58 M | **786,449** | **786,462** | **~25.2 MiB** |

Findings:
- `active_fast` dominates: it handles ~87–98% of reductions; `active_slow` is a
  small fraction but has comparable peak depth. The queue is a LIFO stack
  drained to empty by `do_fast` between slow interactions, so normal single
  interaction bursts are tiny (fuse bench max 6; simple loops ~1 K).
- However bulk **graft expansion / large net bursts** (HUD TXD decode, per-frame
  graph setup) push hundreds of thousands of pairs before `do_fast` drains:
  HUD peak ~786 K fast + ~786 K slow = ~1.57 M pairs ≈ **25 MiB** if all pairs
  stored as 16-byte entries. A small dedicated BRAM nursery (e.g. 4–64 KiB)
  **cannot hold the whole active queue** if the architecture requires queues to
  live locally; flat already needs ~700 KiB peak, micro ~33 KiB.
- Recommendation for HIVM/FPGA: treat `active_fast`/`active_slow` as a bounded
  local ring/chunk stack (e.g. 1–4 K pairs in BRAM ≈ 16–64 KiB) with chunked
  overflow to DDR/scratch, or change the evaluator to drain/bound queues during
  graft expansion. Local BRAM should cache the hot front chunk / current nodes,
  not the full graph frontier. The numbers above are measured on the **fused**
  build (all changes enabled); unfused runs have slightly more interactions/nodes
  and likely equal-or-larger queue peaks (not separately measured). Add this to
  the FPGA profiling backlog alongside HUD selective decode + linear-buffer
  migration.

## Files changed

- `ivm/src/alu.rs` (new): generic ALU ops/specs/eval + register bytecode +
  unit tests.
- `ivm/src/fuse.rs` (new): FlatNet strict arithmetic chain fusion pass.
- `ivm/src/host/ext/builtin.rs` (new): monomorphized builtin closure
  registration.
- `ivm/src/host/ext.rs`: call builtin registration before generic wrappers;
  module wiring.
- `ivm/src/host.rs`: expose `extrinsics` crate-internally for fusion
  registration.
- `ivm/src/host/runner.rs`: `Runner::new_fused` / `new_with_fusion` (default
  `new` remains non-fused for CLI/test snapshots).
- `ivm/src/program.rs`: `new_fused`/`build_fused` + fusion pass hook.
- `ivm/src/runtime/allocator.rs`: `new_node_with` direct-init node allocation.
- `ivm/src/runtime/interact.rs`: merge partial-application direct init.
- `ivm/src/runtime/ext.rs`: raw `ExtVal` payload helpers/`ExtTyId::bits`,
  `merge_alu` metadata side table.
- `ivm/src/lib.rs`: module declarations.
- `hivm/src/main.rs`: use fused runner by default; add `--no-fuse-alu` A/B flag.
- `vine-city/experiments/revc-perf-arith/{fuse_bench.vi, tests_arith.vi,
  run_arith_bench.py, results/arith_summary.json}` (new experiment + results).
- `slop/REVC_RUNTIME_ARITH.md` (this note; copy also placed in main tree).

## Limits / next steps

- Full free-roam scenario parity/timing not rerun here; run `run_freeroam.py`
  after integrating.
- Fusion only covers same-net linear chains of binary 32-bit merge ops; DAG
  chains, split/unary ops, f64, cross-graft chains remain. Full compiler fusion
  / inlining is the next large win (especially for flat/tiled raster loops
  where function wrappers split chains).
- Fused bytecode still interprets one `match` per instruction; HIVM/AOT should
  lower to compact ALU instructions/immediates. Host expected just to validate
  interaction/heap savings.
- Specialized builtin closures still use `Box<dyn ExtFn*>` at the call site;
  further collapse needs ext-fn ABI/node redesign.
- Error-path net shape/stats for fused failing chains differ from unfused
  (same error flag/output behavior; no valid output), not addressed for
  diagnostic stats snapshots.
- Timings are shared-host noisy; use deterministic counters and rerun on an
  idle machine for final speedup claims.
