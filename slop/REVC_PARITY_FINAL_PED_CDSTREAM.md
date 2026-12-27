# REVC_PARITY_FINAL_PED_CDSTREAM — PedDebug port; scope change on CdStream

Branch/worktree: `exp/revc-parity-final-ped-cdstream` @
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-final-ped-cdstream`
based on `exp/revc-parity` @ `40691bc4`.

References: read-only `vine-city/references/reVC/src/peds/PedDebug.cpp`
(349 lines) and `Ped.h` debug declarations.  Cross-links:
`slop/REVC_PARITY.md` (overall plan/status), `slop/REVC_PARITY_PEDS.md`
(peds subsystem port status; previously noted `PedDebug.cpp` unported).

## 0. Scope change (authoritative)

Mid-task the user narrowed scope: **skip `core/CdStream_posix.cpp` and
`core/CdStream_win.cpp` entirely** (platform CD-ROM/host file IO backends are
not needed for the HIVM target).  Only `peds/PedDebug.cpp` is ported,
tested, noted and committed.  No `cd_stream*.vi` modules exist in the tree or
in the commit; `core/core.vi` is unchanged from base.

Initially a pure-Vine CdStream port (shared `cd_stream.vi` header/queue +
POSIX/Win state machines with synthetic virtual images, explicit buffers,
semaphores and cooperative worker begin/finish) was drafted and unit-tested,
then removed completely at the user's request.  The design kept only as a
record under "Alternatives considered" below; do not resurrect it without a
new scope decision (it belongs with the platform/streaming backend, not the
pure core library).

## 1. Files ported / added

| File | Reference | Coverage |
|---|---|---|
| `vine-city/revc/peds/ped_debug.vi` (new, 637 lines) | `peds/PedDebug.cpp`, debug declarations in `peds/Ped.h`, `CPlayerPed::bDebugPlayerInfo` option in `PlayerPed.cpp` | Exact four debug text tables (`ObjectiveText[55]`, `StateText[64]`, `PersonalityTypeText[33]` with `FIX_BUGS` duplicate `Tramp`, `WaitStateText[36]`); `nDisplayDebugInfo` `SwitchDebugDisplay`/`GetDebugDisplay` 0..1..2..0 wrap; player-debug flag get/set; active `CPed::DebugRenderOnePedText` distance gate, projection through `CSprite::CalcScreenCoors` farclip true, line-height/font-scale math, screen-scale helpers (`SCREEN_SCALE_X/Y`, `PROPER_SCALING`/`ASPECT_RATIO_SCALE`), 4 line commands + seek safe-distance 5th line; caller display gate (`GetDebugDisplay()!=0 && !IsPlayer()`) and `render_if_enabled`; all FINAL/TODO debug draw stubs; vision-range loop iteration calculation; `renderer/font.vi` command executor helper. |
| `vine-city/revc/peds/peds.vi` | umbrella | Adds `pub mod ped_debug;` (all other declarations untouched). |
| `vine-city/experiments/revc-slice/tests_parity_final_ped_cdstream.vi` (new, 289 lines) | tests | 20 substantive PedDebug checks (see §4). Filename retained from the original task request even though CdStream is now out of scope; contents are PedDebug only. |

## 2. Faithful coverage vs deferred/explicit seams

Faithful / exact:
- Text tables copied row-for-row from reference, including punctuation/case,
  the `FIX_BUGS` duplicate "Tramp" at indices 23 and 24 (keeping
  `PEDSTAT_TOURIST=25` aligned), out-of-range returns empty string in this
  pure bounded port instead of UB indexing.
- `SwitchDebugDisplay`: `++nDisplayDebugInfo; if > 2 -> 0`.
- `DebugRenderOnePedText`:
  - `< sq(30.0f)` camera-distance test using explicit ped/camera positions;
  - `bitAbove = position + (0,0,2.0f)`;
  - `CSprite::CalcScreenCoors(bitAbove, ..., farclip=true)` via existing
    `sprite_calc_screen_coors`;
  - `lineHeight = SCREEN_SCALE_Y(min(height/100, 0.7) * 22)`;
  - `xScale = min(width/240, 0.7)`, `yScale = min(width/80, 0.7)` (note the
    reference comment says both were originally /60; code uses 240/80);
  - `CFont` state mapped into command fields: prop on, background on,
    `SetScale(SCREEN_SCALE_X(xScale), SCREEN_SCALE_Y(yScale))`, centre on,
    centre size `SCREEN_WIDTH`, justify off, colour `CRGBA(255,255,0,255)`,
    background-only-text on, font style 1 (`FONT_STANDARD`);
  - text lines: State, Objective, PersonalityType, WaitState; 5th
    `"Safe distance to target: %.2f"` only for `PED_SEEK_POS` /
    `PED_SEEK_ENTITY`.
- Debug draw stubs under `#ifndef FINAL`/mobile TODO:
  `DebugDrawPedDestination`, `DebugDrawPedDesiredHeading`,
  `DebugDrawCollisionRadius`, `DebugDrawVisionRange` (preserves the
  `for (int i = a1.x - 90; i < a1.x + 89; i += 30)` iteration count calculation;
  body was TODO/FINAL so emits no commands), `DebugDrawVisionSimple`,
  `DebugDrawLook`, `DebugDrawPedPsyche`, `DebugDrawDebugLines`,
  `DebugDrawLookAtPoints`, `DebugRenderClosePedText`.
- `CPlayerPed::bDebugPlayerInfo` represented as explicit state flag
  (defaults false; VarConsole registration remains host/debug-menu seam).

Explicit seams / deferred:
- No process globals: `nDisplayDebugInfo`/`bDebugPlayerInfo` become
  `PedDebugState`; `TheCamera`/`RsGlobal`/`CDraw`/`CFont` globals become
  caller-supplied `CameraRig` + `SpriteState` + `PedDebugScreen`; output is
  ordered `PedDebugCommand` records consumed by
  `ped_debug_execute_text_command` through existing `renderer/font.vi`
  `draw_std_text_center`/`draw_std_text`.
- `CFont` background rect fill/`DefinedState`/render-state side effects are
  represented by command flags (`background_on`, `background_only_text_on`,
  `prop_on`, `font_style`, etc.) and left to renderer call sites like the
  existing HUD/font module; text drawing itself routes through existing font
  APIs.
- `PedDebug.cpp` itself has no caller gate; the actual `SetupLighting` /
  `Renderer.cpp` `GetDebugDisplay()!=0 && !IsPlayer()` gate is provided as
  `ped_debug_should_render_text` / `ped_debug_render_if_enabled` and tested.
- `AsciiToUnicode`/`gUString`/`sprintf` become plain `String` + local
  `%.2f` formatter (`ped_debug_format_f32_2`), no globals/IO.
- Camera matrix seam: project `CameraRig.view_matrix` is world axes
  `(right, forward=front, up)`; reVC `TheCamera.m_viewMatrix` is the RW view
  matrix where z is forward/depth, y is up (used by `CSprite`).  A
  `ped_debug_rw_view_matrix` helper swaps forward/up before `mat4_invert` so
  the projection matches the reference; tested geometry (depth 5 -> width/
  height 96 -> lineHeight 15.4, scale (.4,.7), y offsets 0/15.4/30.8/46.2/
  61.6).

## 3. Alternatives considered (all, including removed CdStream work)

1. **PedDebug: direct RenderBackend/font drawing in module** vs command
   records.  Direct drawing would need CFont global state (scale/color/centre/
   background flags don't exist in stateless `font.vi`) and a font texture at
   calculation time; records keep calculations pure/testable and still offer
   an executor helper using existing `draw_std_text*`.  **Selected**:
   `PedDebugCommand` array + executor.
2. **Static module arrays for the four text tables** vs `when` lookup
   functions.  Vine pure library has no mutable globals and string array
   constants are awkward; `when` functions mirror the static C tables
   exactly, are immutable and bounded.  **Selected**.
3. **Use `CameraRig.camera_matrix` directly with `sprite_calc_screen_coors`**
   vs RW-axis conversion.  Existing `camera_matrix` is inverse of the
   project's y-forward world matrix, giving depth on y/up on z, while
   `CSprite` expects z-depth/y-up; direct use would reject visible points or
   project wrong.  Converting front/up into RW order before inversion gives
   exact reference projection.  **Selected conversion**; tests assert exact
   projected geometry.
4. **Implement invented line geometry for FINAL/TODO debug draw stubs** vs
   faithful empty command emission.  Reference body is TODO or compiled out
   under FINAL; inventing draws would be unfaithful.  Preserved the loop
   calculation count for `DebugDrawVisionRange` and return empty commands for
   all stubs.  **Selected faithful no-op**.
5. **Globals / thread-local statics for `nDisplayDebugInfo` / font settings**
   vs explicit `PedDebugState` / screen state.  Pure-library rules forbid
   shared mutable globals and multiple contexts; explicit state is consistent
   with the rest of `revc/`.  **Selected explicit state**.
6. **CdStream platform port (removed at user request)**:
   - Drafted pure explicit state: shared `CdStream.h` constants/queue +
     POSIX/Win variants; in-state virtual image files, buffer handle table,
     deterministic worker begin/finish/step replacing threads/ReadFile,
     explicit semaphore count/max state; preserved POSIX flush/`STREAM_WAITING`
     hack, POSIX fd numbering (`gImgFiles=fd+1`), Win probe overlapped/sync
     fallback, Win busy `hFile` assignment quirk, Win sync-branch failure
     status quirk, Win FIX_BUGS semaphore initial counts/flags.
   - Attractive: kept real algorithms and platform differences testable
     without host IO.
   - Why removed/deferred: user scope change — CD-ROM/host file/overlapped IO
     backend is not needed for HIVM and should not sit in pure `revc/core`;
     zero cd_stream files/tests/note references remain in tree/commit.  Any
     future streaming backend should own this behind an explicit capability
     hook rather than in the pure core port.
7. **Tests load real asset files / host IO** vs synthetic state.  PedDebug
   tests build `Ped` via `ped_type_table_new` (no file IO), construct camera
   transform and `SpriteState` synthetically, and assert command records;
   consistent with pure library boundary.  **Selected synthetic tests**.

## 4. Verification

Built with `export PATH="$HOME/.cargo/bin:$PATH"; cargo build --release --bin hivm`
(ok, existing warnings only).  Ran with
`./target/release/hivm <test> --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless`:

| Suite | Result |
|---|---|
| `tests_parity_final_ped_cdstream.vi` (new) | **20/20 `FINAL ... ok=true` checks pass**, `ALL_REVC_PARITY_FINAL_PED_CDSTREAM_TESTS ok=true` |
| `tests_ped.vi` | `ALL_REVC_PED_TESTS ok=true` |
| `tests_parity_peds.vi` | `ALL_REVC_PARITY_PED_TESTS ok=true` |
| `tests_core.vi` | `ALL_REVC_CORE_TESTS ok=true` |
| `tests_parity_modules.vi` | `ALL_REVC_PARITY_MODULE_TESTS ok=true` |

New suite coverage highlights: state defaults; display cycle 0->1->2->0;
player-debug flag; table counts/boundaries/selected exact strings including
FIX_BUGS Tramp/Tourist; vision-range loop count (0/-100/1000 -> 6);
no-op debug draw stubs; screen scale formulas 640x480 + 1280x720 aspect +
proper-scaling toggle; safe-distance formatting; projected seek text command
layout (5 lines, texts, y positions, scale, font/colour flags); idle 4-line
and seek-entity 5-line; distance >=30 and behind-camera rejection; display/
player gating (`should_render` / `render_if_enabled`) vs direct
`render_one_ped_text`.

Quick-launch smoke was not completed (headless `run_play.py --max-presents 1`
timed out at 120 s in this environment); this pure PedDebug module does not
touch the play loop or frame path.

## 5. Open questions / next experiments

- Wire `PedDebugCommand` emission at the renderer's `CPed::SetupLighting`/
  `CRenderer` call site using `ped_debug_render_if_enabled` +
  `ped_debug_execute_text_command`, once the renderer has a `CFont` background
  rect pass to match `SetBackgroundOn`/`SetBackgroundOnlyTextOn`.
- Confirm `bDebugPlayerInfo` stays a documented no-op (reference only
  registers a VarConsole variable and never reads it in PedDebug.cpp).
- Keep CdStream/CD-ROM streaming backend explicitly deferred with platform
  capability hooks; no cd_stream modules committed in this pass per scope
  change.
