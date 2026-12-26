# revc-perf-arith — runtime builtin fast path & strict ALU fusion

Experiment directory for branch `exp/revc-runtime-arith` (note
`slop/REVC_RUNTIME_ARITH.md`).

Files:
- `fuse_bench.vi` — per-phase microbenchmark comparing unfused arithmetic
  chains with the FlatNet fusion pass (`--no-fuse-alu` vs default hivm).
- `tests_arith.vi` — semantic parity checks across fused/unfused/baseline;
  stdout must be byte-identical.
- `run_arith_bench.py` — runs quick or all suites for baseline/unfused/fused
  and writes `results/arith_summary.json`.
- `results/arith_summary.json` — committed small summary (counts + medians +
  exact commands; raw temporary JSONs are not committed).

Quick run:
```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release --bin hivm
python3 vine-city/experiments/revc-perf-arith/run_arith_bench.py \
  --skip-build --suite quick --reps 9
./target/release/hivm vine-city/experiments/revc-perf-arith/tests_arith.vi \
  --lib hivm/hivm --headless --workers 1 --no-fuse-alu
```
