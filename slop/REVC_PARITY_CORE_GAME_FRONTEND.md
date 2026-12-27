# REVC_PARITY_CORE_GAME_FRONTEND — boot/frontend/menu/widget/controller/RNG/INI/file-loader and expanded camera parity

Branch/worktree: `exp/revc-parity-core-game-frontend`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-core-game-frontend`)
based on `exp/revc-parity` @ `bc3ed3e7` ("Merge modelinfo/entities/buildings
parity port").

References read-only under `vine-city/references/reVC/src/core`,
`src/extras/frontendoption.cpp` and `src/control/FileMgr.cpp`; GTA VC data
read-only under `vine-city/references/gtavc`.  All new code is pure
`vine-city/revc` library code (no raw `&IO`, host file paths/IO, caps, shared
mutable globals, threads or spawn).  Global reVC singletons
(`FrontEndMenuManager`, `ControlsManager`, `CGame` statics, `g_SlowMode`,
`aScreens`, `CFileLoader` state, `CCamera` statics) become explicit owned
records/arguments; deferred platform/render/audio/file effects become explicit
event ids, request records, callback ids or caller-supplied hooks.

Cross-links: `slop/REVC_PARITY.md` (parity conventions/plan),
`slop/REVC_PARITY_COLLISION_MATH_TEXT.md` (collision/math/text),
`slop/REVC_PARITY_MODELINFO_ENTITIES.md` (modelinfo/entities/buildings),
`slop/REVC_STRUCTURE.md`, `slop/REVC_PORT_INDEX.md`.

## 1. Coverage / ports added

| New/expanded module | reVC source | Faithful coverage | Deferred / explicit hook |
|---|---|---|---|
| `core/menu_screens.vi` (new, 704 lines) | `core/MenuScreens.h/.cpp` + `MenuScreensCustom.cpp` base `CMenuScreen`/enums | `MENUPAGE_*` enum values (PC_MENU including custom/legacy/controller pages = 41), `MENUACTION_*`, align/save-slot/control-method/language/radio/hover enums, `MenuEntry`/`MenuScreen`, full non-CFO default screen/entry table (start, options, pause, sound/display/controller/graphics, load/delete/save/confirm slots, stats/briefs/map/exit, language, mission retry), `menu_option_count`, screen lookup/entry helpers. | Screen drawing/hover animation geometry; dynamic text rendering; platform video modes/audio detection. |
| `core/menu_screens_custom.vi` (new, 910 lines) | `core/MenuScreensCustom.cpp`, `extras/frontendoption.cpp/.h` | `CustomMenuScreen`, `CustomMenuEntry`, `CustomScreenLayout`, `CustomValueStore` for every `CFO_VALUE_*` variable, exact default custom screen/layout/entry tables (display settings sliders/toggles/restore, graphics settings resolution/widescreen/screen mode/multisampling/frame sync/limit/AAS/island loading/2P/clouds/mipmap/restore/back, controller/detect joystick/mission retry), `CFO_*` callback ids, runtime `FrontendOptionSetCursor`/`RegisterNewScreen`/`RegisterNewOption` (negative cursor resolution, insertion shift, overwrite), `AddBuiltinAction`/`AddSelect`/`AddDynamic`/`AddScreen`, registry-owned select/step mutations with `onlyApplyOnEnter` and value-store writeback, default dynamic callbacks/restore/reset values. | Drawing callbacks/slider drag/controller drawing; actual mode/audio side effects (callback ids returned); platform joystick detection. |
| `core/front_end_controls.vi` (new, 948 lines) | `core/FrontEndControls.h/.cpp` | `TriggerCaller` edge/one-shot semantics, all widget kinds (`DUMMY`, `PICTURE_AND_TEXT`, `MULTICHOICE` variants incl. `TWO_LINES`/`TRIGGERED`/pictured/any-move, `ONOFF`, `SLIDER`, `LINELISTER`), option add/cap (16), text/picture caps (20/5), on/off title/position/toggle, slider value/clamp/step/trigger, line-lister 50/65 storage/reset/add/scroll/alpha/fade, page `AddMenu`/max 10/activate/GoNext/Prev/Left/Right/Up/Down/menu-wrap/any-move move tabs, page-owned widget writeback + inspection accessors. | Rendering/fonts/textures/colors; trigger function pointers become integer callback ids recorded in `last_trigger`; sprite drawing. |
| `core/frontend.vi` (new, 1601 lines) | `core/Frontend.h/.cpp` + `FrontEndControls` integration subset | `FrontendManager` state/defaults, prefs/sliders/radio/widescreen/frame-limiter/screen mode/controller/audio/saves/skins/slots/bindings/helper/scroll/fade fields, `Initialise` (radio validation, mission-retry and only-save branches), `SwitchToNewScreen` (including `-2` prev-page, `0` target, choose-save option 8, scrolling setup), `GetPreviousPageOption`, `ThingsToDoBeforeLeavingPage`, `ChangeRadioStation`, `CheckSliderMovement` clamps/events, on/off menu options, language/radio/check-save/load/delete/save/new-game/reload/restart/controller-method/speaker/restore-default actions, `ProcessUserInput` (down/up label skip/wrap, fade-gated selection, back binding gate, change-amount branches), `ProcessFileActions` (load/delete/save with waited-for-fade gating and failure paths), menu fade update, `ProcessList` list/native-list subset, menu on/off/activate-save/shutdown/startup requests, `DoSettingsBeforeStartingAGame`, `UnloadTextures`, quick-launch bypass, `CheckCodesForControls` presence/conflict result, save-slot events/population. | Actual menu drawing/hover glow/map texture/skin rendering; host audio/control/INI/save-file operations (explicit `FRONTEND_EVT_*` events); controller rebind mutation is delegated to `controller_config`; screenshot/map details. |
| `core/controller_config.vi` (new, 1425 lines) | `core/ControllerConfig.h/.cpp` | `ControllerConfig` explicit per-action/controller-type key+set-order settings and sim checkers; `RsKeyCodes`; all action ids/types/set orders/sim ids; `MakeControllerActionsBlank`, `ClearSettings`, `ResetSettingOrder`, `SetControllerKey`, `SetMouseButton`, `Get*`, `GetIsKeyBlank`, PC default keyboard bindings (exact table incl. `BIND_VEHICLE_FIREWEAPON`, optional extra, `FIX_BUGS` sprint), default mouse buttons, generic (non-GIC) joypad default branch; `AffectButtonDown` driving / first-person / third-person / first-third / vehicle-third / all-state mappings, sim checker axis alternation, `ButtonUp` menu gate, `AffectPadFromKeyboard`/`Mouse` loops, joy-button edge state, `DeleteMatchingActionInitiators` category clearing; key/mouse GXT names, setting text/order/command key formatting, action table for `messages_insert_player_control_keys_with`. | Real host SDL/Win32/XInput detection; controller INI file IO (provided by `re3` codec); display name localization beyond fallback GXT keys; generated controller layout drawing. |
| `core/game.vi` (new, 589 lines) | `core/Game.h/.cpp` | `GameState` statics/enums (`LEVEL_*`, `AREA_*`), area predicates/water/outside/interior/visibility, `InitialiseOnceBeforeRW`, `InitialiseRenderWare` failure/rollback hooks, `ShutdownRenderWare`, `InitialiseOnceAfterRW`, `FinalShutdown`, `Initialise(dat)` ordered boot hook stream (pools, TXD, loaders, world/anim/script/audio/etc, `pads_clear`/start positions), `Process` ordering/gating (`cutscene_processing`, `timer_code_paused`, `timer_paused`, teleport, population full/limited and random-car thresholds, replay/cutscene gates), `ReInitGameObjectVariables` conditional cranes/scripts/train/plane, `ShutDownForRestart`, `InitialiseWhenRestarting` success/failure paths, `ShutDown` ordered subsystem shutdown, `InitAfterFocusLoss` flags. | Real RenderWare/audio/streaming/script subsystem calls become ordered `GameHookEvent` records; actual mission/timer/console operations deferred; world/audio creation hooks are caller-applied. |
| `core/re3.vi` (new, 779 lines) | `core/re3.cpp/.h` | CodeWarrior RNG (`seed = seed*1103515245+12345`, `(seed>>16)&0x7fff`) with exact first outputs; `Re3Ini` parser/serializer preserving order (comments/whitespace/duplicate-key last wins); typed getters int/float/bool (including `strtol`-like non-numeric→0); settings defaults/load/store over INI; controller binding INI codec (controller type tokens, keyboard names incl. `NULL`/`SPC`, mouse names, joystick numbers, set-order formatting with trailing comma removed, all action entries stored including empty, load clears action then sets tokens in order); `MORE_LANGUAGES` language select callbacks; debug/trace/assert formatting records. | Host INI file read/write and debug menu registration externalized (explicit `Re3Ini`); actual OS abort/message box returned as error info (no host process termination). |
| `core/main.vi` (new, 459 lines) | `core/main.cpp/.h` | `MainState` phase/frame/loading-screen/splash/version/rng fields; `SystemInit` (language/french/german/nasty flags), `GetRandomSplashScreen` six-pair table/cycle (`loadsc*`), `GetLevelSplashScreen`, `LoadingScreen` chunk progress/disabled/quit semantics, `ResetLoadingScreenBar`, `ValidateVersion` decoded Buffer one-byte-per-100-byte expression/`vX.Y` extraction, `GameInit` called-once vs re-init request, `InitialiseGame` request order, `AppEventHandler` bootstrap/RW init/idle/frontend-idle/activate flow, `TheGameIteration` normal/frame-fail/demo-timeout/restart flow, `RestartContinue`, `FrontendIdle` requests, `ProcessSlowMode` time-scale hold behavior. | Real host window/event loop, loading-screen drawing/timing, actual version buffer file read (decoded `Buffer` input), process exit, platform audio/input acquisition (explicit `MainPlatformRequest` records). |
| `core/file_loader.vi` (new, 377 lines) | `core/FileLoader.h/.cpp`, `control/FileMgr.cpp` subset | Filename basename extraction + loading-screen text, line normalization (CR/LF strip, whitespace/comma→space, trim), `LoadLevel` directive interpreter (comments, `IMAGEPATH`, `TEXDICTION`→loading text+request, `COLFILE`, `MODELFILE`, `HIERFILE`, `IDE`, `IPL` pre-object init/colstore/streaming requests, `SPLASH`, `CDIMAGE`, `EXIT` stop, post cleanup/bbox/world/colstore requests), `Load2dEffect` token parsing (light with quoted corona/shadow + fog flag mask, particle, attractor probability clamp, ped attractor). | Actual file/IMG/COL/IDE/IPL loading and world placement (emitted as ordered `FileLoaderRequest`s); TXD/model/col format parsers live in existing modules; full `LoadScene` instance/zone/cull/occl/pick/path parsing deferred (existing world/streaming modules retain theirs). |
| `core/camera.vi` (expanded, 1784 lines) | `core/Camera.h/.cpp` (`CCamera` state/lifecycle subset kept existing `FreeCamera` APIs) | Existing `FreeCamera`/`CameraTarget` APIs/tests preserved; new `CameraRig`/`CamTrack` explicit state with init/defaults, mode constants/enums, target/control/take-control/no-entity/spline/restore/jump-cut, fixed camera source/up, transition start/timing, interpol value storage, fade colour/status/direction/music fade volume, shake set/no-pos/offset decay/motion-blur alpha, motion blur state, first-person weapon mode, 3rd-person target vector/quick-aim pitch (reference pitch/clamp), matrix build (`view_matrix` world matrix) and inverted `camera_matrix`, derived frustum planes/normals/orientation/front XY normalization, point/sphere/box visibility, explicit-hit `AvoidTheGeometry`, `CamShake` decay formula, frame timing/speed accounting. | Full transition interpolation per camera mode, bumpy/boat/garage/cutscene special paths, real collision ray/world probes (explicit hit hooks), render camera matrix orthonormalization/PS2 VU paths, real motion blur rendering, some MODE_* processors remain deferred in `cam.vi` (documented below). |
| `core/cam.vi` (expanded, 1219 lines) | `core/Cam.cpp` + `Camera.cpp` Process look/tracking subset | Existing `FreeCamera` update/aim/vehicle/camera collision APIs preserved; new `CamInput` snapshot and `CamTrack` processors: `LimitRadianAngle`/`MakeAngleLessThan180`, `WellBufferMe` (angle/non-angle, speed clamping, `Min(10,dt)`), FollowPed classic (orbit/beta/recenter, reset statics, zoom-ground/zoom-Z targets/WellBuffer, height buffers, distance easing, avoid hit hook, vectors ready), FollowPedWithMouse (mouse/stick look, clamps, camera distance/turn, walk-state height), BehindCar (min/max 8.5/9.95 horizontal clamp, target -0.2/+0.8, 25° alpha, fixing-beta rotation), CamOnAString (base dist dimensions/bike*1.45, CA max/min = base+0.1+carZoomSmooth / min(.6base,3.5), unobscured clamp, WorkOutCamHeight alpha-offset tables/height, rotate-fix gate), Fixed, 1st person ped/vehicle, Sniper, LookBehind/LookLeft/LookRight for vehicle/ped/1st-person branches, mode dispatch/fallback/topdown no-op, look direction tracking/just-switched, explicit avoid hook, full `camera_rig_process_frame` (mode process, view/camera matrices, frustum normals, orientation, LOD multiplier, timing, shake application, fade/music fade). | World line-of-sight/vertical-line collision probes, camera-vs-ped sphere iterations (hook-deferred), full `Process_FollowPedWithMouse` ped orientation/strafe writeback, boat/heli/rocket/syphon/flyby/etc dedicated mode processors, crouch/cutscene/garage/obbe special handling, `Process_1rstPersonPedOnPC` full matrix head/aim path, auto-camera/widescreen/cull-zone systems. |

Umbrella `core/core.vi` adds all nine new modules (`menu_screens`,
`menu_screens_custom`, `front_end_controls`, `frontend`, `controller_config`,
`game`, `re3`, `main`, `file_loader`) next to existing `timer, clock, pad,
pools, world, camera, cam, streaming, references, surface_table`.

## 2. Semantics notes, deliberate behavior and deferred hooks

- **Vine value semantics**: `struct*` records are copied by value; there are no
  shared C++ pointers.  `MenuPage` owns its widgets (like a page-owned arena)
  and provides `menu_page_get_widget`/`menu_page_current_widget` plus internal
  writeback after every operation.  Callers add widgets to the page and
  operate through page APIs; external copies are snapshots.  Registry-specific
  `custom_registry_select_change/step` mutate stored entries and value stores
  in place and write back.
- **No `else if` / signedness / collections**: use nested `if`/`else`; `I32`
  fields/args are explicit for values that can go negative (`slider_value`,
  `option_cursor`, key callback ids, settings versions); N32 bit patterns are
  used for sentinel `0xFFFFFFFF` (`CFO_VALUE_NONE`, `CURSOR_NONE`,
  `FRONTEND_SCREEN_PREV`, `CUSTOM_GO_BACK_SCREEN`).  `List` has no `.clear()`
  (use `[]`); array literals are lists and are converted with `Array::empty` +
  `push_back`.
- **Explicit input snapshots**: `InputSnapshot` (keyboard chars/specials,
  mouse down/up, joy buttons old/now) replaces all `CPad` polling in
  `controller_config` and frontend list code; `CamInput` replaces camera ped
  control/read calls.  `FrontendInput`/`CamInput` are caller-owned records.
- **No raw host effects**: frontend actions emit `FRONTEND_EVT_*` events;
  `GameState` boot/frames emit ordered `GameHookEvent` hook records;
  `main` emits ordered `MainPlatformRequest`s; `file_loader` emits
  `FileLoaderRequest`s; controller rebind/display effects return GXT strings;
  `re3` reads/writes explicit `Re3Ini` values; `CamInput.has_avoid_hit /
  avoid_hit_point` and `camera_rig_avoid_the_geometry_with_hit` are explicit
  geometry-query hooks.
- **Shared `(&x, x.field)` caveat**: hivm/IVM evaluation can corrupt/free a
  record when a call passes `&x` (or `&x` param) and reads `x.field` in the
  same call; all new modules hoist fields into locals before borrowing
  (`frontend.vi`, `menu_screens_custom.vi`, `front_end_controls.vi`).
- **Reference quirks preserved intentionally**:
  - `re3` INI duplicate keys keep last value; non-numeric bool parses as false;
    save stores all action keys including empty strings; joystick tokens format
    `joy:<n>`.
  - `DeleteMatchingActionInitiators` clears the target action itself when its
    new key matches (reference `CLEAR_ACTION_IF_NEEDED` does not exclude
    `action`), and only clears bindings of the specified controller type.
  - `controller_config_init_default_joypad(buttons)` follows the generic
    switch/fallthrough mapping (buttons=16 covers all 16..1; buttons=8 sets
    8..1).  `XINPUT`/GIC-USB layout is not compiled (reference PC branch uses
    the generic layout for our target).
  - Camera `GetPosition/GetForward/GetUp/GetRight` return the world/view matrix
    (reference `GetMatrix()`), while `camera_matrix` is `Invert(view_matrix)`
    used for world→camera visibility checks.  `CalculateDerivedValues` uses
    `atan2(front.x, front.y)` for `orientation` and normalizes front XY.
  - `BehindCar` target z is `target - 0.2 + 0.8` (net `+0.6`) before
    `source.z = target.z + CA_MAX*sin(25°)`; `true_alpha = atan2(source.z -
    target.z, horizontalDist) = atan2(sin25°) ≈ 0.3998 rad` and `true_beta =
    atan2(target.y-source.y, target.x-source.x)`.
  - `CamOnAString` ResetStatics scales source away from target by
    `CA_MAX+1`, clamps horizontal length to `CA_MAX = baseDist + 0.1` (no
    zoom yet), initializes alpha offset (0.045 for car zoom 2), and sets
    `source.z = target.z + sin(alpha+alpha_offset)*length + closeInZ`;
    test expects those exact computed values.
  - `LookLeft`/`LookRight` vehicle orbit uses
    `GetATanOfXY(fwd.x,fwd.y)` heading (`+Y` forward → orientation `π/2`), so
    LookLeft places source at `+X` (`cos(π/2-π/2)=1`) and LookRight at `-X`;
    height clamp keeps `source.z` at `min(max(fudgeZ, vehicleTop)+0.1,
    originalSourceZ)`.
  - Camera `CamShake` compares `clamp(mult*(force - elapsedSec),0,2) <
    mult*strength`; shake decay offset strength is `max(0, force -
    0.28*elapsedSec)` per reference `Process`; nibble offsets are
    `(rand & 0xF) - 7` etc.  `LimitRadianAngle` uses F64 normalization so exact
    `±3π` wraps to `∓π` instead of stopping at `+π` due F32 rounding.
  - `FollowPedWithMouse` stick look-up/down subtracts from alpha so positive
    `look_up_down` clamps at `-89.5°` (the sign used for the pad stick input);
    mouse path uses reference mouse accel and FOV ratio; distance eases via
    `(0.97^dt)` and reset statics turns off after one frame.
  - `controller_config_affect_pad_from_keyboard` retains reference
    `sim_checker` cross-action carry (tests isolate scenarios with fresh
    config where needed); `Game.Process` random-car generation only when
    `processTime < 2`, population `full` only when `processTime > 2` (reference
    `FIX_BUGS` threshold).
  - `Frontend` menu activation via `frontend_initialise` on `MENUPAGE_NONE`
    with `game_not_loaded=true` and start-button gating followed reference
    conditions (`REGISTER_START_BUTTON`); `DoSettingsBeforeStartingAGame`
    sets shutdown/want-restart flags and emits start-new-game event.
  - `RequestFrontEndShutDown/StartUp` only set request flags (consumed by menu
    toggling), matching reference; events are not artificially emitted.
  - `Back`/`DONTCANCEL` `SwitchToNewScreen(-2)` uses static screen
    `previous_page` (e.g. OPTIONS previous page `MENUPAGE_NONE`) plus
    `GetPreviousPageOption` special option index.

## 3. Alternatives considered

| Option | Idea | Pros | Costs/risks | Verdict |
|---|---|---|---|---|
| A. Explicit records + hooks (selected) | Replace every reVC singleton with owned `*State` records, explicit input snapshots, event/request arrays and callback ids. | Pure Vine library rules; deterministic; testable without host IO/audio/render; multiple instances possible. | Larger argument lists and caller must apply events/requests; some platform side effects are only modeled as records. | **Selected.** |
| B. Global mutable records/statics | Transliterate globals (`FrontEndMenuManager`, `ControlsManager`, `CGame`, `aScreens`) as module statics. | Fewer parameters/signatures closer to C++. | Violates pure library constraints/no shared mutable globals; breaks determinism/isolation and parallel benches. | **Rejected.** |
| C. Host file/audio/render calls inside modules | Call `&IO`, file APIs, save/audio platform hooks directly from `frontend`/`re3`/`main`. | Fewer caller steps. | Violates no raw `&IO`/caps/host paths in `vine-city/revc`; couples library to experiment runtime. | **Rejected.** |
| D. Keep menus as static arrays only | Represent menu tables as immutable constants without custom registry/value store. | Simpler. | Loses `CUSTOM_FRONTEND_OPTIONS` runtime insertion, negative cursor, onlyApplyOnEnter, slider/value mutations, save/restore dynamic screens. | **Rejected**; both base and custom registries ported. |
| E. Shared pointers for page widgets (C++ pointer parity) | Try to store references/handles to external widget variables in `MenuPage`. | Exact aliasing of `AddMenu(widget)` pointers. | Vine `struct*` values copy and `&` refs cannot be stored safely; mutable cross-record aliasing/self-reference creates IVM net cycles. | **Deferred/rejected**; page owns widgets + accessors/writeback; documented as portable behavior difference. |
| F. Use `I32` everywhere vs bit-pattern N32 sentinels | Model all C++ ints/ints fields as signed. | Simpler signed arithmetic/comparisons. | Existing revc APIs/tests use N32 enums/keys; Vine rejects some negative N32 literals; interface churn. | **Selected hybrid**: I32 for signed-valued state/args (`slider_value`, option cursor, key ids, SE-typed fields), N32 bit patterns for enum sentinels; casts at boundaries. |
| G. Keep INI parser in `frontend`/read files directly | Parse settings files inside frontend. | One module. | Mixes platform IO with pure codec; duplicates parsing for controller bindings. | **Rejected**; pure `Re3Ini` in `re3`, callers supply decoded text. |
| H. Implement custom frontend mutations as copy-return APIs only | Return modified entry/screen instead of mutating registry in place. | No aliasing confusion. | Hard to mirror imperative `SetControllerKey`/Insert/CFO behavior; callers would manually rebuild tables and value stores. | **Rejected** for registry-owned operations; low-level entry helpers also available. |
| I. Use full `Game` boot hook per tiny call vs grouped hooks | Either one hook per transform or only 39 condensed hooks. | Fewer hooks = smaller lists; many hooks = inspectable ordering. | Too condensed hides subsystems (first test caught missing hooks); too many creates huge test churn. | **Selected** expanded ordered hooks (~80) covering each meaningful subsystem call; ids stable for tested hooks (pools=17, script_start_test=51, last audio=53). |
| J. Port all camera modes in `Cam.cpp` at once | Implement boat/heli/rocket/syphon/flyby etc. beyond core asked modes. | Broader coverage. | Massive scope; many depend on world/vehicle/script subsystems and geometry probes not yet portable. | **Deferred**; core/fixed/follow/mouse/behind-car/string/1st-person/sniper/look helpers ported; unknown/other modes keep deterministic vectors/no-op documented. |
| K. Ignore reference quirks to make cleaner formulas | e.g. `BehindCar` +0.6 z, `LookLeft` +X, `DeleteMatchingActionInitiators` self-clear, INI counts/bool parse, `A`/`D` no-op in snippet. | Cleaner intuition. | Loses faithful reVC behavior; tests must mirror reference not guesses. | **Rejected**; implementation and test expectations corrected against reference source (affected: INI entry count 6, non-numeric bool false, joypad 16-button layout, behind-car z 4.8050517, look side signs, shake decay time sample, `LimitRadianAngle` ±3π, FollowPed zoom init, camera matrix getters, cam-on-string CA_MAX/offset). |
| L. Use camera_matrix for `GetPosition`/`GetForward` | Reuse inverse matrix for convenience. | Getters return transformed camera frame directly. | Wrong: reference `GetMatrix()`/`GetPosition()` return world/view matrix; inverse is only for visibility and orientation math. | **Rejected**; fixed getters to `view_matrix`; `camera_matrix` stays inverse for visibility/derived values. |
| M. Bypass quick-launch / menu tests as out-of-scope | Only unit-test helpers. | Less work. | Leaves integration compile risk with play scenario. | **Rejected**; quick-launch compile/smoke rerun (see §5). |

## 4. Files touched/added

- New: `vine-city/revc/core/{menu_screens,menu_screens_custom,front_end_controls,frontend,controller_config,game,re3,main,file_loader}.vi`.
- Expanded: `vine-city/revc/core/camera.vi`, `vine-city/revc/core/cam.vi`.
- Updated: `vine-city/revc/core/core.vi` (umbrella adds all new modules; existing modules unchanged).
- New test: `vine-city/experiments/revc-slice/tests_parity_core_game_frontend.vi` (2910 lines, 246 checks).
- This note (copied to main workspace `slop/REVC_PARITY_CORE_GAME_FRONTEND.md`).

## 5. Verification

| Command | Result |
|---|---|
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_core_game_frontend.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | **246/246 checks ok=true**, final line `ALL_REVC_PARITY_CORE_GAME_FRONTEND_TESTS ok=true` |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_core.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | final line `ALL_REVC_CORE_TESTS ok=true` (all old checks unchanged) |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_camera.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | final line `ALL_REVC_CAMERA_TESTS ok=true` (old FreeCamera APIs/tests unchanged) |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_modules.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | final line `ALL_REVC_PARITY_MODULE_TESTS ok=true` |
| `./target/release/hivm vine-city/experiments/revc-play/tests_play_input.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel --lib play_input=vine-city/experiments/revc-play/play_input.vi --lib spawn_presets=vine-city/experiments/revc-play/spawn_presets.vi --headless` | final line `ALL_REVC_PLAY_INPUT_TESTS ok=true` |
| `python3 vine-city/experiments/revc-play/run_play.py --headless --max-presents 1 --quick-launch ocean-beach` | exit=0; `ALL_REVC_PLAY ok=true`; `play_spawn preset=ocean-beach ... sectors=6 col_active=122`; `play_first_frame pixels=70454 tris=43144 vis=83 status=0`; `play_end ticks=1 frames=1 ... in_vehicle=false ...` |

Exact new-suite final output lines (full per-check log is 246 `CGF <name> ok=true` lines + summary; no `ok=false` lines):
```
CGF camera.target_vector_helpers ok=true
CGF camera.avoid_geometry_hook ok=true
CGF camera.process_frame ok=true
CGF camera.fixed_special_train_fov ok=true
ALL_REVC_PARITY_CORE_GAME_FRONTEND_TESTS ok=true
```

New suite covers: base/custom menu tables/enums/layouts/options + custom
registry runtime insert/overwrite/cursor/screen add/onlyApplyOnEnter
step/select/value-store writeback; trigger caller, multichoice/triggered/two-line,
on/off, slider clamp/step/trigger, line-lister cap/reset/scroll, picture/text
limits, page add/max10/activate/wrap/menu move/any-move/move-tab + owned widget
writeback; frontend defaults/init/retry/radio validate/screen switches (-2, 0,
choose-save)/previous-page/leaving hooks/scroll helpers/fade/nav label skip/
selection fade gate/new-game/reload/back binding gate/on-off toggles/language/
radio/sliders/speaker/controller method/file load+delete+save/menu toggle/
requests/activate-save/helper+unload/quick-launch/change-amount/codes; controller
defaults/action types/rebind conflict/clear/blank/default restore/mouse+joypad
defaults/joy edge/driving mapping/turret axis toggles/on-foot 3rd/1st person/
classic/button up/pad-from-keyboard/mouse/display GXT+setting text+messages
action substitution; game defaults/area predicates/boot before-rw/renderware
failure+success/shutdown/after-rw/full initialise hooks/process gates+hooks/
population threshold/reinit conditional/restart success+fail/shutdown for
restart/focus loss/final shutdown; RNG known output/INI parse/typed getters/
roundtrip/settings defaults+load+roundtrip/binding tokens+store+load+custom
roundtrip/language callbacks/debug format; main defaults/system+game init/
initialise requests/splash sequence/level splash/loading screen progress/version
buffer validation/app event/iteration/frame failure/demo timeout/restart
continue/frontend idle/slow mode; file loader filenames/normalize/load-level
directives/2dEffect light/particle/attractor/ped attractor/short input; camera
rig/track defaults/init/control take/restore/spline/fixed/transition/queries/
fade/music fade/shake/motion blur/weapon modes/fixed process+matrix+visibility/
follow-ped classic+zoom+avoid+mouse+clamp/behind-car/string/1st-person/sniper/
look-behind+left/right/mode dispatch+fallback/top-down no-op/look input tracking/
well buffer/limits/target vector+aim pitch/avoid hook/full process frame.

Existing-unit regression gate confirms old modules and `FreeCamera` APIs remain
compatible; quick-launch play scenario compiles and runs headless for one
presented frame (see result row).
