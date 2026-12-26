# reVC render performance — runtime/VM investigation

Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-perf-runtime`
Branch: `exp/revc-perf-runtime` (base `exp/revc-port` @ `ec2ce4cb`)
Note: `slop/REVC_RENDER_PERF_RUNTIME.md`

## What is measured

The Vine/IVM "VM" is an interaction-combinator reducer. Every arithmetic op,
Buffer/Blob access and `Result`/product conversion is an interaction; most
non-trivial values cross host extrinsics. This directory isolates that runtime
cost from algorithmic raster work:

- `tests_runtime.vi` — semantics tests for generic `Buffer` raw scalar ops and
  immutable `Blob` reads (bounds/error behavior).
- `op_probe.vi` — per-iteration cost of empty loops, N32/F32 arithmetic,
  `Blob::load_u32`, `Buffer` Result and raw scalar load/store (host bench JSON
  reports ms + interactions + extrinsic calls per frame).
- `micro_ops.vi` — isolated phases: pure loop, F32 sqrt/muladd chains, Buffer
  load+store, Blob load, per-pixel raster-like math, per-pixel math with
  depth/color Buffer traffic, bulk fill/copy, raw Buffer roundtrip.
- `native_ceiling.c` — host-C execution of the same pixel kernels, used only as
  a measurement ceiling for runtime overhead (not part of HIVM and not a
  renderer).
- `run_bench.py` — runs the quick suite (default) or `--suite full` (adds
  `tests_assets`, `tests_hud`, flat 320×240 1w, Vine-tiled 64×64 320×240 1w/16w)
  and writes `results/summary.json` plus raw JSON/log artifacts.

## Quick reproduction

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/revc-perf-runtime/run_bench.py --skip-build
# or one phase directly:
./target/release/hivm vine-city/experiments/revc-perf-runtime/micro_ops.vi \
  --lib hivm/hivm --headless --workers 1 --bench-raw /tmp/micro.json -- 5
```

`hivm` now forwards trailing arguments after `--` to the Vine program
(`io.args()`), used by `micro_ops.vi` to select a single phase.

## Key results (this branch)

See `slop/REVC_RENDER_PERF_RUNTIME.md` for full profiling data, before/after
tables, alternatives considered and limits.
