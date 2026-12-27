# REVC_INPUT_WINDOW — real minifb window + keyboard/mouse input for reVC play

Branch: `exp/revc-input` (worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-input`), based on
`exp/revc-render-backend` @ `4fc093f9` (swappable backend + opt-in native HIVM
software rasterizer), which is based on `exp/revc-port` @ `b2bba3fc`.

Status: input window implemented and committed on `exp/revc-input`;
host loading screen added on `exp/revc-loading` (based on `exp/revc-input` @
`4bca763a`), uncommitted.

## Goal / outcome

Make the reVC port playable from the user's PC: open a real `minifb` window,
feed real keyboard/mouse events into the HIVM input capabilities, and run the
full-city free-roam slice interactively (on-foot player + Infernus, collision,
streaming, chase/aim camera, HUD) through the fast native HIVM rasterizer.

Before this work, `hivm` could open a real `minifb` window and present frames
via `Display`/`Surface`, and had linear `Keyboard`/`Mouse` capability rings,
but the window loop only checked `Escape` and never forwarded OS key/mouse
events into those rings. `freeroam.vi` was deterministic/scripted only.

## Implementation

### Host window input pump (`hivm/src/input.rs`, `hivm/src/caps.rs`, `main.rs`)

- New `caps::InputFeed` (bounded host/OS input queue) feeds the existing linear
  `Keyboard`/`Mouse` device rings. The platform window loop pushes real events;
  caps extrinsic handlers drain the feed into active device rings on
  `input:split` / `keyboard:{pop,len,overruns,dropped}` /
  `mouse:{pop,len,overruns,dropped}`. Ring capacity, overwrite/drop accounting,
  and linear capability ownership are unchanged.
- New `hivm::input::WindowInput` polls an `hivm::Window` after minifb processes
  OS events, diffs current-held keys/buttons against the previous poll, and
  enqueues:
  - keyboard `kind=1`, `code=stable key code`, `value=1 down / 0 up`;
  - mouse `kind=1` move (`code=x`, `value=y`, coordinates unscaled/clamped),
    `kind=2` button (`code`: 0 left, 1 middle, 2 right, 3 back, 4 forward;
    `value=down`), `kind=3` wheel (`code=dx ticks`, `value=dy ticks`).
  - Key codes: printable keys use ASCII (`W`=87, `A`=65, `S`=83, `D`=68,...);
    arrows keep the codes used by existing `librw::caps::input` tests
    (Left=37, Up=38, Right=39, Down=40), Space=32, Enter=13, Tab=9, Backspace=8,
    Delete=127, Shift/Ctrl/Alt=16/17/18, Escape=27, F1..F12=0x120..0x12B.
- `main.rs` creates an `InputFeed`, passes a clone to
  `caps::extrinsics_with_feed` in the IVM worker thread, and owns a
  `WindowInput` in the host window loop.
- `display::update` now handles **at most one pending present per call**; when
  no present is queued it calls `minifb::Window::update()` so the window stays
  responsive/events keep flowing during startup and long ticks. The main loop
  polls `WindowInput` after every `display::update` call.
  - Finding: initially `display::update` drained all queued presents in a
    `while` loop before the caller polled input; with up to 16 queued frames,
    `update_with_buffer` could process a press+release inside that drain and
    the input pump would observe only the released state, losing a quick tap.
    One-present-per-loop + per-iteration poll fixed it (verified with an XTest
    key tap).
- Added host CLI options: `--title`, `--windowed` (default remains borderless
  for compatibility), `--scale` (1/2/4/8/16/32), `--max-presents N` (0 =
  unlimited; used for deterministic smoke tests). Play wrapper opens a
  decorated 640x360 window from a 320x180 framebuffer (`--scale 2 --windowed`).
- Window loop exits once the worker finishes (`JoinHandle::is_finished()`), so
  a game loop that returns (e.g. `--max-presents` reached) does not leave a
  window-only process running forever.

- **Bulk Buffer->Surface upload**: per-pixel `write_span` upload from Vine
  (`present::upload_buffer`, 57,600 pixels in 3,600 spans) cost ~0.49 s CPU
  per 320x180 frame. Added coarse `hivm:surface:write_buffer` ext taking
  `(Surface, Buffer, w, h, format)` (display holds a `&BufferRuntime` shared
  with buffer extrinsics; host copies words/format in one call) and Vine
  `Surface::write_buffer`; `librw::caps::present::upload_buffer` keeps its
  prechecks/error codes then uses one capability call. 100-frame empty present
  probe dropped from 49.26 s to 4.98 s; caps-scene checksum/parity tests still
  pass 26/26.

### Host loading screen (`hivm/src/loading.rs`, `display.rs`, `main.rs`)

- `hivm` opens the minifb window **before** the IVM worker starts normalizing
  and loading the full city. Previously the window stayed blank/black for the
  multi-minute full-city startup until the first `Present`. Added an isolated,
  host-side procedural loading screen (`hivm/src/loading.rs`) rendered into the
  same `Window.width/height` buffer (e.g. 320x180, scaled by minifb when
  `--scale 2`; works at general sizes).
- Visuals: dark vertical gradient background; compact built-in 5x7 bitmap font
  (A-Z, 0-9, punctuation; no external font files/crates; uppercase display);
  centered title `VINE CITY`, subtitle `REVC HIVM`, animated
  `LOADING... <N>S` status with `| / - \` spinner every ~150 ms and animated
  ellipsis every ~350 ms, elapsed seconds from `Instant`, indeterminate
  ping-pong progress bar (~2.4 s sweep), default detail line
  `Loading city, assets and first frame...`, and controls hint
  `WASD MOVE  MOUSE LOOK  F ENTER CAR  ESC QUIT`.
- Timing/CPU: `LoadingScreen::frame(now)` quantizes redraws to 66 ms ticks
  (~15 fps animation) and returns `Some(buffer)` only when the tick changes;
  `render_at(elapsed)` is the deterministic/test renderer. `display::update`
  blits the loading buffer only on `Some`, otherwise calls `window.update()` to
  keep polling OS events/minifb rate limiting without re-blitting every loop.
  The window target FPS stays 60 for input/close responsiveness; measured idle
  loading-screen loop cost was ~1% of one core while the worker was blocked.
- State transition: `display::WindowUpdate` is a pure, unit-tested state machine
  (`mode_for(present_available) -> UpdateMode::{Present, Loading, Idle}`)
  initialized with whether loading is enabled. It stays `Loading` until the
  first real `WindowCommand::Present` arrives; seeing any present permanently
  sets `presented = true`, so later present-less loops are `Idle` and only call
  `window.update()`. Loading drawing therefore can never overwrite real game
  frames. `display::update(window, rx, state, loading)` still handles at most
  one present per call and default `WindowUpdate::new(false)` / no loading
  behaves as before.
- CLI options (defaults non-breaking):
  - `--no-loading-screen`: disable the host loading screen.
  - `--loading-message <text>`: override the detail line (default
    `Loading city, assets and first frame...`).
  - `vine-city/experiments/revc-play/run_play.py` exposes both and passes them
    through; windowed mode gets the loading screen by default.
- **Update (`exp/revc-loading-progress`)**: the loading screen now shows real
  startup progress (weighted phases/counts, determinate bar, e.g.
  `CITY FILES 18/71 LOADED - 53 LEFT  12%`) driven by `play.vi` reports through
  `hivm:loading:progress` / `#hivm::loading` (`report` / ordered
  `report_after`); the indeterminate bar is retained only as fallback when no
  progress report arrives. See `slop/REVC_LOADING_PROGRESS.md`.
- Scope/isolation: only host windowed mode uses it (`--headless` returns before
  the window path). `--screenshot` still only writes real worker `Present`
  frames; loading frames are not counted as presents and never written as
  screenshots. Worker/game/librw/reVC/Vine code (`play.vi`, render backend,
  capability interface) is unchanged; no `&IO` added to librw/revc and no
  rendering semantics changed.

### Interactive play scenario (`vine-city/experiments/revc-play/`)

- `play_input.vi`: pure input decoder over `#hivm::caps::{Keyboard,Mouse}`.
  Maintains held key/mouse state, per-frame accumulated mouse delta and wheel
  ticks, one-shot edges (F/Enter/Space/R/Q/E/mouse buttons) and cap
  overrun/dropped diagnostics. Also builds reVC `ControllerState` (`pad_from_input`)
  and `PedInput` (`ped_from_input`).
- `play.vi`: full-city free-roam interactive scenario. Loads the same real
  `gta_vc.dat` city (31 IDE/36 IPL/33 COL), real player/HUD/Infernus assets,
  full-city streaming and collision, renders through the same generic
  command-stream backend interface using the native selector, allocates
  RGB/depth/stencil Buffers once, and presents each frame through
  `Surface` + `Display` (`librw::caps::present::present_buffer`).
- `run_play.py`: launcher (`--headless --max-presents N` for smoke tests).
- `tests_play_input.vi`: deterministic checks for event decoding, edges,
  mouse deltas, overflow counters, and pad/ped mapping.
- Controls:
  - `W/S` or Up/Down: accelerate / brake-reverse (vehicle), forward / back (on foot)
  - `A/D` or Left/Right: steer (vehicle), strafe (on foot)
  - Mouse move: orbit/look chase/aim camera (`right_stick_x/y` from accumulated delta)
  - `F` or Enter: enter Infernus when within 15 m, else exit vehicle
  - Left mouse: fire (on foot); Right mouse: aim (on foot, `CAM_MODE_AIM`)
  - Shift: run; Space: handbrake (vehicle) / jump edge (on foot)
  - `Q`/`E`: previous/next weapon; `R`: reload; Escape closes window.
- Steering sign follows reVC: `left_stick_x = -128` for left => vehicle
  `steer = -pad_get_steering_left_right()/128 = +1` (+steer = left / +heading);
  right = `+128`. Mouse look maps pixel delta `* 1500` clamped to I32 ±32767.

## Options / alternatives considered

- **Store raw `Keyboard`/`Mouse` handles in host window loop** (call existing
  `keyboard.inject` ext directly from host or expose handles): rejected — host
  does not own linear capability handles; handles are minted inside Vine via
  `Input::take`/`split`, and stashing them in a host table would break linear
  ownership/order and duplicate the ring machinery.
- **New per-frame host `input:poll` ext returning packed key bitfield**:
  considered and rejected for the main path; it bypasses the existing bounded
  event rings, loses timestamp/order/overrun semantics, and would require
  shared state between worker and window threads. `InputFeed` reuses the exact
  existing linear `Keyboard`/`Mouse` rings instead (and keeps synthetic
  `inject` tests working). A packed-state ext remains a possible optimization.
- **Direct host-to-device ring hook in `WindowInput` by cloning ring storage**:
  rejected — device rings are created after `input.split`; `InputFeed` queues
  host events until the capability exists, then drains through the normal ring
  policy.
- **Input polling once per drained present batch** (initial implementation):
  rejected after XTest probe showed fast key tap could be missed; fixed by
  one-present-per-loop and polling after each `display::update`.
- **Mouse relative capture/pointer lock**: not implemented; minifb exposes
  clamped/absolute mouse position (`get_unscaled_mouse_pos`) and wheel deltas,
  so the game computes per-poll deltas from absolute positions. Cursor can hit
  window edges; arrow keys / continuous motion still work. Wayland/X11 backend
  pointer lock would be a future host feature.
- **Base play on pure-Vine renderer**: not usable interactively (~0.2 FPS
  measured in benchmark); chose native opt-in backend selector for play while
  keeping the same command-stream interface and pure Vine backend available.
- **Slice-only Littleha world vs full-city freeroam**: chose full-city
  free-roam for a real playable slice (streaming/collision/player/HUD all
  active); known cost is ~2.5 min full city load on this host. Could add a
  smaller/faster Littleha-only play variant later if startup is too slow.
- **Present path**: initially used existing `Surface::write_span` +
  `Display::present`; measured ~0.49 s CPU/frame for the 3,600-span Vine upload
  loop, making play ~1-2 FPS. Replaced with a coarse
  `Surface::write_buffer(&Buffer,...)` capability op (still generic linear
  memory -> surface, no render/game types leak to host) while keeping
  `Display::present` and the existing test/checksum path. Further alternative:
  present directly from native backend internal framebuffer / bypass Surface,
  rejected for now to preserve the capability boundary and parity path.
- **Fixed tick timestep**: kept reVC 33.333 ms per rendered frame like
  free-roam; if simulation/render is slower than real time, the game runs in
  slow motion rather than skipping physics. Alternative real-time accumulator
  is deferred.
- **Host procedural loading screen vs Vine-side progress/status**: selected
  host procedural drawing (`hivm/src/loading.rs`) rendered directly into the
  minifb window while no game `Present` exists. The IVM worker cannot present a
  loading frame before startup finishes (it is busy normalizing/loading the full
  city), and a Vine-rendered loading surface would need new capability/status
  plumbing before any useful progress exists. Host-side is independent of
  game/assets/renderer/backends and works from the first millisecond the window
  exists. Vine-side coarse progress messages (e.g. `play.vi` reporting load
  phases) remain a possible future enhancement (deferred, not needed for this
  task) and would only drive the detail/progress text once wired.
- **Built-in 5x7 bitmap font vs asset/crate font**: selected a compact built-in
  5x7 glyph table (A-Z, 0-9, punctuation; uppercase display). No external font
  file/crate is needed before assets load, and it adds no host dependency; an
  asset font would require loading game resources before the loading screen
  exists and couple host drawing to game asset formats (rejected).
- **Spinner + animated dots + indeterminate bar vs real progress bar**: exact
  load progress is not exposed by the worker, so an indeterminate ping-pong
  bar plus spinner/dots and elapsed seconds conveys liveness without lying
  about percentage. A real progress bar is deferred until coarse Vine-side
  status/progress reporting exists.
- **State tracking in `display::WindowUpdate` state machine vs ad-hoc booleans
  in `main`**: centralized pure `UpdateMode::{Present, Loading, Idle}` state
  machine with `presented` permanently latching on the first real present.
  Unit-tested without creating a minifb window, and prevents loading frames
  from ever overwriting game frames or racing the first present. Ad-hoc flags
  were rejected as easier to invert/forget on extra paths.
- **Quantized 15 fps loading redraw + 60 fps event polling vs redraw/blit every
  loop**: `LoadingScreen::frame` returns `Some` only on 66 ms animation ticks;
  `display::update` blits only then and otherwise calls `window.update()` at
  the existing 60 fps target so input/Escape/window-close stay responsive
  without re-blitting the same buffer 60 times/s (measured ~1% of one core).
  Blitting every loop was simpler but wasted CPU/X11 traffic; a pure 15 fps
  loop would hurt input responsiveness. A full worker-rendered Surface overlay
  was rejected (couples loading to capability/render path and could mask real
  present timing).
- **Loading screen only windowed, with opt-out**: `--headless` returns before
  window setup and `--screenshot` only records real worker `Present` frames, so
  defaults do not change headless tests or screenshot output. `--no-loading-screen`
  disables the overlay and `--loading-message` customizes the detail line.

## Verification / measurements

Environment: host Linux, 32 CPUs, `target/release/hivm` built with
`native-render`; X11 display `:1` for window probes.

- Rust host tests: `cargo test --release -p hivm --lib` -> **25/25 pass**
  (includes input/caps/display/native tests plus new loading screen tests:
  `loading::tests::{background_and_text_render_at_320x180,
  animation_spinner_dots_and_bar_advance, animation_redraw_is_quantized_to_tick,
  general_sizes_and_custom_message, glyphs_cover_default_strings}` and
  `display::tests::{window_update_shows_loading_until_first_present,
  window_update_with_loading_disabled_is_idle_until_present}`;
  `cargo build --release --bin hivm` succeeds).
- Play input Vine tests:
  `tests_play_input.vi` -> **20/20 checks ok**, `ALL_REVC_PLAY_INPUT_TESTS ok=true`
  (event decode, overlap, edges, mouse delta/buttons/wheel, pad accel/steer,
  look axis, ped move/run/aim/fire, ring overrun/drop stats).
- Real window probe on `DISPLAY=:1`: a minimal Vine script opened a
  `--windowed --scale 2` minifb window (title "Input Probe"), presented blank
  frames through `Surface`/`Display`, and polled real OS events. Focusing the
  window and injecting `q` via XTest produced
  `WINDOW_PROBE frames=347 saw_q=true keys=1 mice=1 dx=0.0 dy=0.0` and clean
  exit; proves real window + keyboard/mouse piping and input feed.
- Headless play smoke (`run_play.py --headless --max-presents 2`):
  `play_city directives=71 ides=31 ipls=36 ... placements=9114 sectors=1755 col_models=4245`,
  `play_spawn grounds player=10.0997639 car=10.2698441 sectors=6 col_active=75`,
  `play_ready W=320 H=180 ...`, `play_end ticks=3 frames=3 ... key_dropped=0 mouse_dropped=0`,
  `ALL_REVC_PLAY ok=true`. Confirms full asset load, native render/present path,
  surface upload, and clean capability release.
- Fast present probe: 100-frame `present_buffer` loop went from 49.26 s CPU
  (old 3,600-span Vine upload) to 4.98 s total process time after
  `Surface::write_buffer`. `librw-caps-scene` suite: **26/26 PASS**
  (`display.checksum_matches_surface`, `display.matches_scene_reference`
  exact=True, `render.draw_and_present`, input ring events).
- Interactive windowed run with real XTest input on `DISPLAY=:1` (title
  "Vine City Play", `--windowed --scale 2`): focused window, sent `F` tap;
  `play_first_frame` status=0; the game entered the Infernus
  (`in_vehicle=true`, `key_events=6`); a later held `W` produced
  `key_events=7` and the car moved/speed became nonzero
  (`car=(-1080.0,-539.6960,10.7455) speed=0.0603` while held), proving real
  host key events reach the game loop and drive the vehicle.  Caveat: full-city
  simulation/render still runs around ~1 tick/s in the interpreter while the
  occupied vehicle physics + streaming are active on this host; on-foot/empty
  present path is fast. Further simulation optimization (or a lighter play
  physics mode) is needed for real-time driving.
- `run_play.py` windowed and `--headless --max-presents` smoke paths compile
  and run; host exit now closes window when worker finishes.
- Pure-Vine selector path remains unaffected (host input changes additive;
  `Display::update` now handles one present per loop call for input polling).
- Loading screen window probe on `DISPLAY=:1` with a temporary Vine script
  (`/tmp/opencode/loading_probe2.vi`) that busy-waits briefly, clears a 320x180
  surface to green `0x33CC55`, presents it, then blocks on stdin so the process
  stays alive; captured via ImageMagick `import -window <id>`:
  - default loading screen captured before first present: corner pixels
    `(10,14,22)` top and `(14,20,32)` center (dark gradient), 43 colors (text,
    spinner, progress bar, gradient), title/subtitle/status/bar/detail/hint
    visually legible at 640x360 scaled window from 320x180 buffer.
  - two loading captures ~0.7 s apart had different MD5/PNG bytes (spinner/dots/
    bar animation advances while displayed); rendered frame is quantized to
    ~15 fps while window event polling remains at 60 fps.
  - after first present, window pixel became solid green `(51,204,85)` and
    stayed solid green at a later capture (loading screen never overwrote the
    real frame; `WindowUpdate` moved `Present` -> `Idle`).
  - with `--no-loading-screen`, early capture was solid black `(0,0,0)` as
    before; after present it became green.
  - idle loading window (worker blocked on stdin, never presenting): measured
    3 CPU ticks over 3 s (~1% of one core) for the host window/loading loop.
  - XTest `Escape` sent to the loading window exited the process promptly.
  - `run_play.py --max-presents 1` windowed capture during startup showed the
    same loading screen (integrated full play scenario).
- Windowed full play smoke check (`run_play.py --max-presents 1`, `DISPLAY=:1`,
  ~3m50s total): loading screen captured during startup (loading frame 43
  colors, later capture different animation; both title etc visible), then
  worker logged `play_city ...`, `play_spawn ...`, `play_first_frame
  pixels=71419 tris=8456 vis=51 status=0`, `play_ready ...`, `play_end
  ticks=1 frames=1 ... key_dropped=0 mouse_dropped=0`, `ALL_REVC_PLAY ok=true`
  and exited cleanly. Confirms the integrated full-city startup shows the
  loading screen and the first real game Present takes over cleanly.

## Known limits / next steps

- Full-city load ~2.5 minutes before first frame (window stays responsive and
  queues input events). Native renderer is needed for interactive frame rate;
  simulation/streaming still runs in the Vine interpreter and may run below
  real time (slow motion). Streaming every N ticks or reducing active work is
  the next performance option if needed.
- No audio (out of scope), no gamepad mapping, no pointer lock; mouse look is
  window-clamped absolute-position delta; wheel recorded but not bound.
- Wheel/extra buttons/keys beyond mapping are queued/reported in stats but
  unused. Mouse look reuses right-stick path with fixed 33 ms tick budget.
- Host `InputFeed` queue bounds 65536 events; drops counted into device
  overrun/dropped stats on drain.
- Loading screen shows elapsed seconds/spinner/indeterminate bar only; worker
  does not expose real load percentage or phase (optional future Vine-side
  status plumbing). It is not a real render/game frame: not written to
  `--screenshot`, not counted by `--max-presents`, and not available in
  `--headless` (no window). It disappears instantly on first real `Present`
  (no fade/crossfade).
- Loading screen font is a built-in uppercase 5x7 bitmap; custom message
  characters outside A-Z/0-9/supported punctuation render as `?`. Layout scales
  for arbitrary window widths/heights with minimum-size fallbacks.
- Loading screen relies on minifb/X11 preserving the last blitted buffer between
  quantized animation ticks (validated on X11 `:1`); on a backend that clears
  the window between blits, blit every loop would be needed instead (not
  observed on this host).
- Native backend remains an opt-in prototype exception; pure Vine backend is
  still the canonical FPGA target. This branch is stacked on
  `exp/revc-render-backend`; integration path is the same as that note.

## Dependency update: minifb 0.29.1

Bumped workspace `minifb` from `0.29.0` to `0.29.1` (crates.io, 2026-12-10).
Upstream 0.29.1 fixes the Wayland keyboard keymap failure seen on other hosts:
it now parses keymaps with `xkb_keymap_new_from_buffer` instead of requiring a
NUL terminator at `size-1` (`Compositor sent an unterminated keymap` on
compositors such as niri), and also fixes an X11 early-window-creation double
free, X11 missing-input-method window failure, and numpad NumLock-off mapping.
`Cargo.lock` updated (`minifb 0.29.1`, `orbclient 0.4.6`); `cargo build
--release --bin hivm` and `cargo test --release -p hivm --lib` pass (32/32).
The `env -u WAYLAND_DISPLAY ... DISPLAY=:0` workaround is still useful when a
host has no usable Wayland session, but the keymap bug should no longer appear
on Wayland hosts with 0.29.1.

## Resolution sync (single source of truth)

Previously `play.vi` had compile-time `const W = 320; const H = 180;` while
`run_play.py` separately passed `--width 320 --height 180`; changing only one
(especially the runner CLI) created a Surface/Display size mismatch on the
first frame (`Display::present` returns `ERR_MISMATCH`). `play.vi` now reads
`Display::params()` at startup and derives `width`/`height` from the
capability, passing them through camera, render target Buffers, scene config,
native backend sizing, HUD and `present_buffer`; `run_play.py` exposes
`--width` / `--height` (defaults 320x180) as the single CLI source of truth.
Loading screen already uses the same CLI dimensions. Alternatives considered:
parsing `const W/H` in `run_play.py` (rejected: still two artifacts to edit),
keeping duplicate constants with a mismatch check (rejected: still easy to
desync), fixed compile-time W/H only (rejected: no runtime resolution option).
Verified `python3 vine-city/experiments/revc-play/run_play.py --headless
--width 480 --height 360 --max-presents 1` with no edit to `play.vi`:
`play_first_frame pixels=222024 tris=8356 vis=50 status=0`,
`play_ready W=480 H=360`, `ALL_REVC_PLAY ok=true`; default 320x180 path also
unchanged.

## Cross-links

- `slop/REVC_RENDER_BACKEND.md` — swappable command stream + native backend
- `slop/REVC_LOADING_PROGRESS.md` — determinate startup progress phases/weights
- `slop/REVC_FREEROAM*.md` — free-roam world/player/camera/HUD/streaming
- Host input code: `hivm/src/input.rs`, `caps.rs`,
  `display.rs`, `main.rs`; play experiment `vine-city/experiments/revc-play/`.
