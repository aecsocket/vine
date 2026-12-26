# REVC_INPUT_WINDOW — real minifb window + keyboard/mouse input for reVC play

Branch: `exp/revc-input` (worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-input`), based on
`exp/revc-render-backend` @ `4fc093f9` (swappable backend + opt-in native HIVM
software rasterizer), which is based on `exp/revc-port` @ `b2bba3fc`.

Status: implemented and committed on `exp/revc-input` (based on `exp/revc-render-backend`).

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

## Verification / measurements

Environment: host Linux, 32 CPUs, `target/release/hivm` built with
`native-render`; X11 display `:1` for window probes.

- Rust host tests: `cargo test --release -p hivm --lib` -> **18/18 pass**
  (includes new `caps::tests::input_feed_drains_os_events_into_device_rings`,
  `input::tests::key_codes_cover_game_keys`, existing caps/display/native tests).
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
- Native backend remains an opt-in prototype exception; pure Vine backend is
  still the canonical FPGA target. This branch is stacked on
  `exp/revc-render-backend`; integration path is the same as that note.

## Cross-links

- `slop/REVC_RENDER_BACKEND.md` — swappable command stream + native backend
- `slop/REVC_FREEROAM*.md` — free-roam world/player/camera/HUD/streaming
- Host input code: `hivm/src/input.rs`, `caps.rs`,
  `display.rs`, `main.rs`; play experiment `vine-city/experiments/revc-play/`.
