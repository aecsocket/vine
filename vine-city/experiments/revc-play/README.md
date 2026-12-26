# revc-play — interactive reVC free-roam on the native HIVM backend

Real window + keyboard/mouse playable free-roam slice: full-city streaming,
on-foot player (movement/aim/shoot/weapons), Infernus vehicle physics/collision,
chase/aim camera, and HUD, rendered through the opt-in native HIVM software
rasterizer and presented into a real `minifb` window.

## Requirements / build

From the worktree root (or the repo if this branch is integrated):

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release --bin hivm
```

The native render backend module must be built into `hivm` (default Cargo
feature `native-render`). The scenario also works with the pure-Vine backend by
swapping `select_native.vi` for `select_vine.vi`, but the Vine interpreter
rasterizer is far too slow for interactive play; use the native selector for
playing.

## Run

```sh
python3 vine-city/experiments/revc-play/run_play.py
```

This opens a decorated 640x360 window (`320x180` framebuffer scaled 2x).
Loading the full VC city data (`gta_vc.dat` + 31 IDE/36 IPL/33 COL files)
takes roughly two to five minutes on this host before the first playable
frame; the window stays responsive and queues input events during load.

While startup runs, the host draws a responsive procedural loading screen
directly into the window (title/subtitle, animated `LOADING...` spinner/dots,
indeterminate progress bar, elapsed seconds, loading message and controls hint).
It is rendered at ~15 fps animation cadence while OS input/close events keep
polling at 60 fps, and disappears as soon as the first real game frame is
presented (the loading screen never overwrites game frames). It is host-only
and independent of game assets/renderer, and is disabled automatically for
`--headless` / not included in `--screenshot` output.

Loading screen options (also passed through by `run_play.py`):

```sh
# disable the loading screen (shows the old blank window until first frame)
python3 vine-city/experiments/revc-play/run_play.py --no-loading-screen

# customize the detail line under the animation
python3 vine-city/experiments/revc-play/run_play.py \
  --loading-message "Warming up the city..."
```

Headless smoke test (exit after 3 presented frames):

```sh
python3 vine-city/experiments/revc-play/run_play.py --headless --max-presents 3
```

Quick controls (also printed when the scene becomes ready):

| Input | Action |
| --- | --- |
| `W`/`S` or Up/Down | accelerate / brake-reverse (vehicle), forward / back (on foot) |
| `A`/`D` or Left/Right | steer (vehicle), strafe (on foot) |
| Mouse move | orbit/look the chase/aim camera |
| `F` or Enter | enter the Infernus when within 15 m, or exit when driving |
| Left mouse | fire (on foot) |
| Right mouse | aim (on foot; switches camera to aim mode) |
| Shift | run (on foot) |
| Space | handbrake (vehicle) / jump (on foot) |
| `Q` / `E` | previous / next weapon |
| `R` | reload |
| Escape | close window and quit |

Spawn: player on foot at `(-1080,-550)` beside the parked Infernus at
`(-1080,-540)` in Littleha. Press `F`/Enter to get in; `WASD` drive; `F`/Enter
to get out.

## Tests

```sh
./target/release/hivm vine-city/experiments/revc-play/tests_play_input.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel \
  --lib play_input=vine-city/experiments/revc-play/play_input.vi --headless
```

Covers key/mouse event decoding, one-shot action edges, mouse delta
accumulation, cap ring overflow counters, and `pad_from_input` /
`ped_from_input` mapping.

Rust host tests (`InputFeed`, key map, window input pump):

```sh
cargo test --release -p hivm --lib
```

## Files

- `play.vi` — interactive full-city free-roam scenario (capability input +
  display/surface present + native backend selector).
- `play_input.vi` — pure input decoder and reVC `Pad`/`PedInput` builders
  over `#hivm::caps::{Keyboard, Mouse}` rings.
- `tests_play_input.vi` — deterministic input mapping checks.
- `run_play.py` — launcher wrapper (windowed or headless smoke).
- Host plumbing lives in `hivm/src/input.rs` (window event pump),
  `hivm/src/caps.rs` (`InputFeed` -> linear device rings),
  `hivm/src/loading.rs` (procedural 5x7-font loading screen/animation/bar),
  `hivm/src/display.rs` (single-present polling per loop so input edges are
  never skipped; `WindowUpdate` loading -> first-present state machine) and
  `hivm/src/main.rs` (`--title`, `--windowed`, `--scale`, `--max-presents`,
  `--no-loading-screen`, `--loading-message`).
