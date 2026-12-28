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

### Quick launch (parity branch)

The parity branch exposes a documented quick-launch path that jumps straight
into the map with the player on foot at Ocean Beach and a parked/driveable
Infernus directly in front of them, bypassing any main-menu/frontend flow
(there is no main menu in the play scenario yet):

```sh
# default: Ocean Beach quick launch (player (485,-115) facing +Y,
# Infernus 5 m ahead at (485,-110); ground z ~= 9.5295)
python3 vine-city/experiments/revc-play/run_play.py
python3 vine-city/experiments/revc-play/run_play.py --quick-launch ocean-beach

# legacy V0 slice spawn in Littleha (player (-1080,-550), car (-1080,-540))
python3 vine-city/experiments/revc-play/run_play.py --spawn littleha
```

Spawn presets live in `spawn_presets.vi` (single source of truth for player
and car coordinates/headings); `run_play.py` forwards `--spawn <preset>` to
`play.vi` through HIVM's generic trailing guest arguments (`hivm ... -- ...`,
read by `io.args()` in Vine). `play_spawn preset=...` and `play_ready
preset=...` in the console report the active preset and ground height. The
Ocean Beach preset is verified to load the visible road/ground tile, nearby
buildings/palms and collision (`sectors=6 col_active=122`) with the existing
55 m streaming radius (`play_first_frame ... status=0`).

By default this opens a decorated 640x360 window (`320x180` framebuffer
scaled 2x).  Resolution is controlled in one place — the runner's
`--width`/`--height` flags; `play.vi` reads the actual dimensions from the
Display capability (`display.params()`) and sizes its Surface, render target,
camera, HUD and native backend from that, so there is no second constant to
keep in sync:

```sh
# 480x360 framebuffer, 1x window
python3 vine-city/experiments/revc-play/run_play.py --width 480 --height 360 --scale 1
```

Loading the full VC city data (`gta_vc.dat` + 31 IDE/36 IPL/33 COL files)
takes roughly two to five minutes on this host before the first playable
frame; the window stays responsive and queues input events during load.

While startup runs, the host draws a responsive procedural loading screen
directly into the window (title/subtitle, animated `LOADING...` spinner/dots,
determinate progress bar, current phase/counts/percentage line, loading message
and controls hint). `play.vi` reports real startup progress through the generic
`#hivm::loading` wrapper (host ext `hivm:loading:progress`) at phase boundaries
and once per `gta_vc.dat` directive. Because IVM interactions have no implicit
source order, startup code uses `loading::report_after(token ^ phase_value,
stage, current, total)` to tie each report to prior work and chain ordering; the
standalone `loading::report(stage, current, total)` convenience remains for
single/independent reports. The host maps fixed stage codes to weighted overall
progress:

| Stage | Label | Weight | What is counted |
| --- | --- | --- | --- |
| 0 | `STARTUP` | 5% | `gta_vc.dat` manifest read/parse (`0/1` → `1/1`) |
| 1 | `CITY FILES` | 30% | manifest IDE/IPL/COL directives processed (`0/71` → `71/71`) |
| 2 | `BUILDING CITY` | 10% | placement DB build + sector grid build (`0/2` → `2/2`) |
| 3 | `LOADING ASSETS` | 15% | handling/weapon/HUD/IMG index/player/IFP/car/wheels/generic TXD milestones |
| 4 | `STREAMING CITY` | 20% | initial `streaming_update` (`0/1` → `1/1`) |
| 5 | `UPLOADING FRAME` | 15% | first native frame upload/present (`0/1` → `1/1`) |
| 6 | `READY` | 5% | startup complete (`1/1`, 100%) |

The bar fills proportionally to the overall percentage (monotonic and clamped;
e.g. `CITY FILES 18/71 LOADED - 53 LEFT  12%`). If no progress report has
arrived (other scripts/window probes), the loading screen falls back to the
animated spinner/dots and indeterminate ping-pong bar. Heavy phases such as
initial streaming and the first frame upload are reported at stage granularity,
so the bar holds at the stage boundary while those run.

The screen is rendered at ~15 fps animation cadence while OS input/close events
keep polling at 60 fps, and disappears as soon as the first real game frame is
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
| `F` or Enter | timed seat enter/exit with the Infernus when within 15 m (timed entrance/exit animation, drive-by weapon store/restore) |
| Left mouse | fire (on foot) or drive-by fire while in the Infernus |
| Right mouse | aim (on foot; switches camera to aim mode) |
| Shift | run (on foot) |
| Space | handbrake (vehicle) / jump (on foot) |
| `Q` / `E` | previous / next weapon |
| `C` | toggle crouch (crouch-fire/crouch-reload animations) |
| `R` | reload |
| Escape | close window and quit |

Spawn: default quick launch is Ocean Beach — player on foot at
`(485,-115)` facing the parked Infernus 5 m ahead at `(485,-110)` on the
beach road (verified collision ground z ~= 9.5295, clear 0.45 m capsule at
player/car and ±5 m, visible road/sidewalk/hotel/palms in the opening frame).
Use `--spawn littleha` for the legacy Littleha spawn: player `(-1080,-550)`
beside the Infernus at `(-1080,-540)`. Press `F`/Enter to get in; `WASD`
drive; `F`/Enter to get out.

## Tests

```sh
./target/release/hivm vine-city/experiments/revc-play/tests_play_input.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel \
  --lib play_input=vine-city/experiments/revc-play/play_input.vi \
  --lib spawn_presets=vine-city/experiments/revc-play/spawn_presets.vi --headless
```

Covers key/mouse event decoding, one-shot action edges, mouse delta
accumulation, cap ring overflow counters, `pad_from_input` / `ped_from_input`
mapping, and Ocean Beach/Littleha spawn preset lookup.

Rust host tests (`InputFeed`, key map, window input pump, loading progress
state/bar/stage text):

```sh
cargo test --release -p hivm --lib
```

## Files

- `play.vi` — interactive full-city free-roam scenario (R3 faithful `player_process_control` + `WeaponRuntime` via `GameplayRuntime`, timed vehicle seat transitions, weapon target/crosshair + collision/vehicle/object shot events, PedIK look/gun rig pose, damage/death/respawn hooks; capability input +
  display/surface present + native backend selector + quick-launch spawn
  argument parsing).
- `spawn_presets.vi` — pure spawn preset table (`ocean-beach` default,
  `littleha` legacy) shared by `play.vi` and tests.
- `play_input.vi` — pure input decoder and reVC `Pad`/`PedInput` builders
  over `#hivm::caps::{Keyboard, Mouse}` rings.
- `runtime_bridge.vi` — C-1 integration adapter: ported AnimManager/
  AnimBlendClumpData animation runtime -> librw HAnimRig pose bridge,
  ported CameraRig/CamTrack mode processors with explicit input/world-avoid
  contexts, and the persistent `HudRuntime` (CHud extra/flash state, aim
  camera snapshot, radar origin/range/heading, 64 real `gta3.img` radar tiles,
  per-weapon model-TXD icon loading/registration and an owned `ScriptRuntime`
  blip source synced to `RadarState.blips` each frame via
  `hud_runtime_sync_owned_script_blips`) used by `play.vi` and
  `revc-slice/freeroam.vi` with `hud_draw_ex`. `play.vi`/`freeroam.vi` also
  load `TEXT/american.gxt` into the HUD assets for the real frontend map
  legend/MAP_YAH text (`draw_radar_menu_overlay`); with no script missions
  running the owned blip pool is empty, matching the reference (no invented
  player/vehicle traces).
- `tests_play_input.vi` — deterministic input mapping checks.
- `run_play.py` — launcher wrapper (windowed or headless smoke).
- Host plumbing lives in `hivm/src/input.rs` (window event pump),
  `hivm/src/caps.rs` (`InputFeed` -> linear device rings),
  `hivm/src/loading.rs` (procedural 5x7-font loading screen, progress state
  `LoadingProgress`/`hivm:loading:progress`, weighted stages, determinate/
  indeterminate bar),
  `hivm/hivm/loading/loading.vi` (`loading::report(stage, current, total)`,
  ordered `loading::report_after(dep, stage, current, total)`, stage
  constants), `hivm/src/display.rs` (single-present polling per loop so
  input edges are never skipped; `WindowUpdate` loading -> first-present state
  machine) and `hivm/src/main.rs` (`--title`, `--windowed`, `--scale`,
  `--max-presents`, `--no-loading-screen`, `--loading-message`, plus generic
  trailing guest `args` forwarded via `io.args()`; progress state shared
  between window loop and IVM worker, also registered in headless).
