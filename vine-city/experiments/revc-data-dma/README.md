# REVC_DATA_DMA — direct Asset -> Buffer DMA and packed sequential BufferCursor

Experiment branch: `exp/revc-data-dma` (base `exp/revc-port` @ `b2bba3fc`).
Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-data-dma`.

This directory contains the generic data-movement microbenchmark harness:

- `bench_data_dma.vi` — Vine checks + timed phases (wrapped in host
  `hivm:bench` `begin_dep`/`end` markers):
  1. `Asset::read_into_buffer` direct packed read vs legacy
     `Asset::read` + Vine byte pack + `write_u32s` for loose assets
     (`handling.cfg`, `weapon.dat`, `hud.txd`, `fonts.txd`, `ped.ifp`,
     `generic.txd`, wheels DFF/TXD) and an IMG entry (`Infernus.DFF`) through
     `img::source_read_all`; all paths assert equal FNV-1a word hashes.
  2. Packed `BufferCursor` sequential write/read/seek vs existing
     `store_u32`/`load_u32` and `write_u32s`/`read_u32s` List bulk APIs,
     plus an arithmetic-loop control, all asserting identical data/hashes.
- `run_bench.py` — builds `--bench-raw` JSON, verifies all Vine assertions,
  runs 3 median samples and writes `results/summary.json` + `results/bench.log`.
- `results/` — committed `summary.json`, `bench.log`, `bench_raw.json`
  (small; 26 markers, one run).

Reproduce from the worktree root:

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release --bin hivm
cargo test --release -p hivm --lib
./target/release/hivm vine-city/experiments/revc-slice/tests_buffer.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
python3 vine-city/experiments/revc-data-dma/run_bench.py --runs 3
```

Results and design notes live in [`slop/REVC_DATA_DMA.md`](../../../slop/REVC_DATA_DMA.md).
