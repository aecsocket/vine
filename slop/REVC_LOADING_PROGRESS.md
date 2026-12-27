# REVC_LOADING_PROGRESS — real startup progress for the host loading screen

Branch: `exp/revc-loading-progress` (worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-loading-progress`), based
on `exp/revc-integrated` @ `59b29a43`.

Status: implemented and verified; host loading screen now shows a determinate
weighted progress bar driven by real `play.vi` startup phases, with the old
indeterminate animation retained only as a fallback when no progress reports
arrive.

## Goal

Previously `hivm/src/loading.rs` drew `LOADING... Ns`, an indeterminate
ping-pong bar and the message/hint while the full-city `play.vi` startup ran
(~1 minute on the integrated branch, variable). That proved liveness but gave
no sense of what had loaded or how much was left. Goal: replace it with a real
progress bar driven by actual startup phases, without coupling the host to
game/render semantics and without breaking other scripts/probes that never
report progress.

## Design

### Host progress state and generic ext (`hivm/src/loading.rs`, `main.rs`)

- `LoadingProgress` is a cheaply cloneable `Arc<Mutex<ProgressState>>` shared
  between the IVM worker extrinsics and the host window loop's
  `LoadingScreen`.
- `ProgressSnapshot { active, stage, current, total, overall_permille }` is read
  by the renderer each frame; `active == false` means no report has arrived yet.
- Host ext `hivm:loading:progress(dep, stage, current, total) -> u32` (returns
  `dep + 1`) accepts only integers; no strings/lists in the hot path and no
  game/render types cross the boundary. Registered in both headless and windowed
  extrinsic tuples (headless uses the same state as a harmless no-op).
- `LoadingProgress::report` clamps `stage` to `0..=6`, clamps `current <= total`
  (treats `total == 0` as 0 fraction), and keeps `overall_permille` as a
  monotonic high-water mark (`max(previous, computed)`) so overlaps or
  out-of-order reports cannot move the bar backwards.
- Vine wrapper `hivm/hivm/loading/loading.vi` (exported from
  `hivm/hivm/hivm.vi` as `pub mod loading`) exposes pure-integer
  `loading::report(stage, current, total)` plus ordered
  `loading::report_after(dep, stage, current, total)` and `STAGE_*` constants;
  game experiment code has no raw ext calls, IO, or host types.
- **Ordering finding (important)**: IVM interactions have no implicit source
  order. The first instrumented build ignored report return values; the
  literal-input `STAGE_READY (1,1)` report (and other phase-boundary reports)
  fired immediately at normalization start, jumping the monotonic bar to 100%
  while the window label later showed the last-arriving `CITY FILES 71/71`
  report. Verification captured `CITY FILES 71/71 LOADED - 0 LEFT  100%`
  instead of phases advancing. Fix: reports carry an ordering dependency token.
  `report_after(dep, ...)` takes a dependency integer (`previous_token ^
  value_produced_by_the_phase_work`) and returns `dep + 1`; `play.vi` threads
  `prog` through `load_city` (returned in `CityData.progress`) and `play_main`,
  tying every report to both the previous report and actual phase results
  (manifest length, loop counters, placement/sector counts, buffer/count handles,
  streaming active sectors, first-frame pixels/status). `report(stage, current,
  total)` is `report_after(0, ...)` for standalone/single-report scripts. This
  restored real phase progression and never showed premature 100%.
- Host UI labels/weights stay generic startup-status policy in the host (no
  game logic in the Rust state machine).

### Stage mapping / weights

Weights are in permille (sum = 1000) and chosen so the phases that dominate
observed startup wall time also dominate the bar:

| Stage | Label | Weight | Reports in `play.vi` |
| --- | --- | --- | --- |
| 0 | `STARTUP` | 5% | `load_city`: manifest read/parse `0/1` → `1/1` |
| 1 | `CITY FILES` | 30% | before directive loop `0/N`, after each directive `i/N` (`N = manifest.directives.len()`, 71) |
| 2 | `BUILDING CITY` | 10% | `placement_db_build` and `sector_grid_build` `0/2` → `1/2` → `2/2` |
| 3 | `LOADING ASSETS` | 15% | 10 milestones: handling.cfg, weapon.dat, HUD/fonts TXD, IMG index, player DFF/TXD scene, ped.ifp, Infernus body DFF/TXD, wheels DFF/TXD, vehicle scene build, generic.txd |
| 4 | `STREAMING CITY` | 20% | initial `streaming_update` `0/1` → `1/1` |
| 5 | `UPLOADING FRAME` | 15% | just before first native `play_render_frame` `0/1` → `1/1` after |
| 6 | `READY` | 5% | after first frame, before `play_ready`: `1/1` (100%) |

Cumulative band starts (permille): 0, 50, 350, 450, 600, 800, 950, 1000.
Within a stage progress is `base + weight * min(current,total)/total`, so city
file counting visibly advances across 71 directives (5% → 35%).

### Rendering (`hivm/src/loading.rs`)

- Determinate mode (any report received): bar fills inner width proportionally
  to `overall_permille` with a leading highlight marker, plus a centered phase
  line under the bar (`CITY FILES 18/71 LOADED - 53 LEFT  12%`; compact/tiny
  variants if the window is too narrow). Existing title/subtitle, spinner +
  `LOADING... Ns`, custom `--loading-message` detail line and controls hint are
  kept.
- Fallback mode (no report received): old indeterminate ping-pong bar and
  spinner/dots animation, no phase line, so scripts/probes that report nothing
  still display the prior animated loading screen.
- `LoadingScreen::with_progress(...)` shares the state; `new(...)` keeps its own
  private state for existing tests/probes.
- Redraws remain quantized to the existing ~15 fps animation tick; elapsed
  seconds/spinner continue updating. Heavy phases hold at the stage boundary
  until their report arrives.
- `--no-loading-screen`, `--headless`, `--screenshot` semantics unchanged.

## Alternatives considered

- **Elapsed-time-only estimate** (e.g. fake bar based on seconds since window
  opened): rejected — lies about progress, regresses/saturates arbitrarily on
  slower/faster runs, and gives no phase/count information. Real phase reports
  use actual `play.vi` boundaries.
- **Indeterminate animation only** (previous state): kept as fallback for
  scripts without reports, but rejected as the play startup UI because the
  multi-minute/variable full-city load needs to show what is loaded/left.
- **String/List progress messages** (e.g. `report_text("CITY FILES ...")` or
  phase labels from Vine): rejected for the hot path — string marshalling and
  host parsing couple UI formatting to game code and waste interactions on
  per-directive updates. Integer `(stage, current, total)` keeps the boundary
  generic and tiny; host owns labels/weights/formatting. A future optional
  custom label ext could be added if needed.
- **Per-sector/per-mesh instrumentation inside `streaming_update` and native
  upload**: deferred/rejected for this pass — those loops are in `revc`/librw
  and per-item reporting would add many ext interactions and touch lower
  layers; stage-level `0/1` → `1/1` reports keep overhead negligible. The bar
  therefore holds during those heavy stages (documented limitation).
- **Vine-side rendered progress UI**: rejected — the worker is busy loading and
  cannot present before startup finishes; a rendered loading screen would need
  capability/status plumbing before any progress exists. Host-side drawing
  remains independent and responsive from the first millisecond.
- **Weighting stages equally vs measured-ish weights**: equal weights understate
  the long city-file loop compared with asset setup; selected weights emphasize
  city files (30%), initial streaming (20%) and first frame upload (15%), with
  smaller bands for manifest/build/assets/ready.
- **Stage weight from actual timing automatically**: deferred — would require
  calibration state/bench feedback and risk non-deterministic monotonic jumps;
  fixed documented weights are simple and predictable.
- **Rely on source order / host stage gating instead of dependency tokens**:
  rejected after the first verification showed early literal reports firing out
  of order. Host gating cannot distinguish an early `READY` from a real one, and
  literal-input reports can all fire at normalize start. Threading an opaque
  dependency token through the Vine wrapper is the standard IVM pattern (same
  idea as `bench_begin_dep`/`dep_zero`) and guarantees each report waits for
  its phase's work. The dependency token is an integer input only, so the UI
  state stays generic.
- **Extra host CLI/progress dump**: not added; deterministic `render_at` tests
  and window probe captures verify behavior, and `play.vi` keeps its existing
  `play_city`/`play_spawn`/`play_first_frame`/`play_ready` prints intact.

## Verification

Environment: host Linux, `target/release/hivm` built with default
`native-render`; X11 display `:1` for window probes/captures.

- Host build/tests:
  - `cargo build --release --bin hivm` -> succeeds (existing dead-code warnings
    only).
  - `cargo test --release -p hivm -p ivm --lib` -> **hivm 37/37 pass**, **ivm
    4/4 pass** (was 25 hivm tests; added 7 loading tests plus existing
    buffer/caps/display/input/native tests). Loading tests cover stage weights
    summing to 100% / boundary values, monotonic high-water and count/stage
    clamping, status text (`CITY FILES 18/71 LOADED - 53 LEFT  12%`, compact/tiny
    width variants, `STREAMING CITY 0/1  60%`, `READY 1/1  100%`), direct
    determinate bar pixel counts at 0/50/100% and over-100% clamp
    (`determinate_bar_fill_matches_permille`), screen render at 0/50/100% +
    fallback indeterminate motion, and existing 320x180/160x90/640x360/400x300
    rendering tests updated for the new layout.
  - Play input Vine tests: `tests_play_input.vi` -> **20/20 checks ok**,
    `ALL_REVC_PLAY_INPUT_TESTS ok=true`.
- Generic ext/wrapper probe (`/tmp/opencode/loading_progress_probe.vi`, uses
  `#hivm::loading` and `loading::report(loading::STAGE_CITY_FILES, 18, 71)` then
  blocks on stdin): window capture on `DISPLAY=:1` rendered
  `CITY FILES 18/71 LOADED - 53 LEFT  12%` with a ~12%-filled determinate bar,
  confirming the Vine wrapper/ext argument mapping and renderer.
- Full play headless smoke (`run_play.py --headless --max-presents 2`): compiles
  instrumented `play.vi` and exits 0 (~22.8 s wall) with original logs intact:
  `play_city ...`, `play_spawn ...`, `play_first_frame pixels=71419 tris=8456
  vis=51 status=0`, `play_ready ...`, `play_end ticks=2 frames=2 ...`,
  `ALL_REVC_PLAY ok=true`.
- Full play windowed capture (`run_play.py --max-presents 1`, `DISPLAY=:1`,
  window captured every ~1.5 s): observed real progression through phases:
  - at 0 s before any report: indeterminate fallback bar + `LOADING. 0S` (no
    phase line), so the fallback path works in the real window;
  - `CITY FILES 42/71 LOADED - 29 LEFT  22%` → `CITY FILES 47/71 ... 24%` →
    `CITY FILES 55/71 ... 28%` (bar filling proportionally);
  - `BUILDING CITY 0/2 LOADED - 2 LEFT  35%` → `BUILDING CITY 1/2 ... 40%`
    (held while placement/sector build ran);
  - `STREAMING CITY 0/1  60%` (held during initial streaming);
  - then the first real game frame replaced the loading screen (full color
    rendered scene), worker logs `play_first_frame ... status=0`, `play_ready`,
    `play_end ticks=1 frames=1 ...`, `ALL_REVC_PLAY ok=true`, exit 0.
  - Caveat: `LOADING ASSETS`/`UPLOADING FRAME`/`READY` were too brief to appear
    in the 1.5 s captures (assets + streaming + first frame happened quickly on
    this run; `READY` 100% is reported after the first real Present retires the
    loading screen anyway); unit tests cover their render/string/percent values
    and the dependency chain forces stage order (no premature 100% after the
    ordering fix, unlike the first failed instrumented run which showed
    `CITY FILES 71/71 ... 100%` early).
- Clean-up: no spawned probe/play windows or helper processes left running;
  captures/probe scripts stayed in `/tmp/opencode` and were not committed.

## Limitations / next steps

- Stages 4 (initial streaming) and 5 (first native frame upload) are reported
  at stage granularity, not per-sector/per-mesh; the bar holds at 60%→80% and
  80%→95% boundaries respectively while those run.
- Stage 6 (`READY` 100%) is reported after the first real `Present` returns, so
  the loading screen has usually already been retired by the first game frame;
  the progress state still reaches `100%` (verified by unit/state tests) and the
  window transition is unchanged.
- `LOADING ASSETS` milestones are fixed points in `play.vi`; if assets are added
  there, update the `10` total and reports (or refactor to named constants).
- Loading screen font is the existing uppercase 5x7 bitmap; phase text is
  formatted uppercase and falls back to compact/tiny text at very narrow widths.
- Indeterminate fallback remains for non-progress scripts/probes; smooth
  interpolation between reports (easing) is not implemented beyond the 15 fps
  redraw cadence and proportional fill.

## Cross-links

- `slop/REVC_INPUT_WINDOW.md` — host window/input and original loading screen
- `slop/REVC_INTEGRATED.md` — integrated full-city startup context
- `vine-city/experiments/revc-play/README.md` — loading screen/phase docs
- Host: `hivm/src/loading.rs`, `hivm/src/main.rs`,
  `hivm/hivm/loading/loading.vi`; game instrumentation:
  `vine-city/experiments/revc-play/play.vi`.
