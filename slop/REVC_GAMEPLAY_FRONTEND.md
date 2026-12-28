# REVC_GAMEPLAY_FRONTEND — frontend/menu flow harness + full HUD/messages/UI parity

**Worktree:** `/var/home/boris/Projects/worktrees/vine-city/exp-revc-gameplay-frontend`
**Branch:** `exp/revc-gameplay-frontend` (based on `exp/revc-parity` @ `1f20b696`)
**Date:** 2026-12-28
**Scope owned files:** `vine-city/revc/core/{frontend,controller_config}.vi`,
`vine-city/revc/renderer/{hud,font}.vi`,
`vine-city/experiments/revc-play/frontend_harness.vi` (new),
`vine-city/experiments/revc-slice/{tests_hud,tests_parity_core_game_frontend}.vi`.
`play.vi`, `freeroam.vi`, `runtime_bridge.vi`, `control/script*`, `peds/*`,
`vehicles/*`, `audio/*`, `save/*`, `core/cam.vi`, `core/camera.vi` were not
edited.  References read-only: reVC
`renderer/Hud.cpp`/`Hud.h`, `renderer/Font.cpp`, `text/Messages.cpp`,
`text/Pager.cpp`, `audio/MusicManager.cpp` (`DisplayRadioStationName`),
`core/Frontend.cpp`/`Frontend.h`, `core/MenuScreens.cpp`,
`core/FrontEndControls.cpp`, `core/ControllerConfig.cpp`, `core/Game.cpp`,
`core/main.cpp`, `core/re3.cpp`, `control/OnscreenTimer.cpp`, retail
`references/gtavc/TEXT/american.gxt`, `models/hud.txd`, `models/fonts.txd`.
Cross-links: `REVC_PARITY_CORE_GAME_FRONTEND.md`, `REVC_PARITY_FIX_HUD.md`,
`REVC_PARITY_FIX_HUD_WIRING.md`, `REVC_PARITY_FIX_R2_RENDER_OBJECTS.md`,
`REVC_PARITY_FIX_R3_SCRIPT_BLIPS.md`, `REVC_PARITY_FIX_R3_PLAYER_WEAPON.md`.

## 1. Summary of what landed

| Area | Status | Files |
|---|---|---|
| Frontend/menu harness + boot/re3 boot flow | Done | `experiments/revc-play/frontend_harness.vi` |
| Frontend reference mismatch fixes (draw head, previous option, fade gate, radio sync, bindings, native list tab, widescreen, DoSettings, etc.) | Done | `core/frontend.vi` |
| Controller binding mutation + setup-screen action table | Done | `core/frontend.vi`, `core/controller_config.vi` |
| HUD help/zone/vehicle/subtitles/big messages/OddJob/title | Done | `renderer/hud.vi` |
| HUD on-screen timer/counters + flash edges + `OnscreenTimer` sync | Done | `renderer/hud.vi` |
| HUD radio station name (GXT `FEA_FM*`, `FEA_MP3`, 60-frame display) | Done | `renderer/hud.vi` |
| HUD replay/wide-screen/user-pause/3D-marker gating | Done | `renderer/hud.vi` |
| Token-colored/wrapped/background styled text (`~r~`, `~n~`, etc.) | Done | `renderer/font.vi` (+ uses existing `text/text.vi` colors) |
| Tests (state + pixel, reference-derived) | Done | `tests_hud.vi`, `tests_parity_core_game_frontend.vi` |

Existing `HudState`, `hud_draw`, `hud_draw_ex` signatures and default outputs
are unchanged; new `HudExtraState` fields default to inert values so legacy
pixel hashes stayed identical (`640x360=11859414698310397775`,
`480x270=7952462662215165744`, `1280x720=17553194897840830544`).

## 2. Frontend / menu flow

### 2.1 Runnable explicit-state harness

`vine-city/experiments/revc-play/frontend_harness.vi` is a headless runner
using only real library modules (no host window required):

- Boot: `GameState`/`MainState`, `main_system_init`,
  `main_app_event(RS_EVENT_INITIALIZE/RW_INITIALIZE)`,
  `main_initialise_game`, `game_initialise` hook stream (checks messages,
  radar, script-start hooks), `main_frontend_idle` request list,
  `game_initialise_when_restarting`.
- Boot settings/controller codec: `Re3Ini` parse, `ControllerConfig` default
  load, `re3_ini_load_controller_bindings`/`store_controller_bindings`
  round-trip, `Re3Settings` INI round-trip, `Re3Rng` seed-1 output.
- Menu flow through real `frontend_process`/`frontend_draw_frontend`/
  `frontend_update_fade_at` and `FrontendInput` snapshots:
  start `just_down` opens menu and fades in; start screen down/down/up/up
  navigation; options; display slider change (`brightness` 256→280), HUD
  toggle, widescreen changeAmount; controller method toggle; keyboard
  controls screen + `front_end_controls` `MenuPage`/`MenuWidget` mirror +
  `controller_config` action table/`no_empty_binding`; waiting-for-key-bind;
  explicit config-aware key apply/clear/ESC/combo error; native list back to
  controller page; back to options/start; New Game → `NEW_GAME_RELOAD` special
  start path with `START_NEW_GAME`; pause screen with Map/Stats/Briefs/Options
  subpage round-trips and Resume via pause `EnterJustUp`; Quit → Exit confirm
  (leading label skipped) → `MENUPAGE_OUTRO`; and explicit
  `frontend_open_quick_launch_bypass` → Ocean Beach spawn preset
  (`(485,-115)` player, `(485,-110)` Infernus) from `spawn_presets.vi`.
- Output: 31 `HARNESS ... ok=true` checks plus launch line and
  `FRONTEND_HARNESS ok=true`.

Run from worktree root:
```sh
./target/release/hivm vine-city/experiments/revc-play/frontend_harness.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib spawn_presets=vine-city/experiments/revc-play/spawn_presets.vi \
  --headless
```

### 2.2 Frontend reference mismatches fixed (with citations)

1. **`DrawFrontEnd` head missing** (`Frontend.cpp:2263-2287`): added
   `frontend_draw_frontend(&m)` resolving `MENUPAGE_NONE` →
   `START_MENU` (game not loaded) / `PAUSE_MENU` (loaded), invoking
   `SETUP_SCROLLING`, skipping a leading `MENUACTION_LABEL` row, and clearing
   `menu_change_ongoing` once both fade values hit 255.  Harness calls it each
   render step.
2. **`GetPreviousPageOption` simplified** (`Frontend.cpp:354-374`): now
   resolves `PAUSE_MENU` when loaded, `MENUPAGE_DISABLED` (-1) → 0, and scans
   the previous page entries for `target_menu == curr_screen` (including the
   reference's zero-filled unused-entry target-0 quirks: loaded STATS finds
   PAUSE entry 0 `RESUME` target 0; unloaded STATS finds zero entry row 3).
3. **Fade logic wrong** (`Frontend.cpp:2325-2328, 2432-2452`): replaced
   simplified +4/+1 fade with `frontend_update_fade_at(now_ms)`: 30 ms gate,
   `fadeAlpha += 20`, `firstStartCounter += 20` min 255, and when fade ≥255
   both set to 255 (matching `DrawBackground` light-off path).  Legacy
   `frontend_update_fade` is a 31 ms slice wrapper.  `allow_navigation` is
   only armed in `frontend_user_input` when `firstStartCounter == 255`
   (`Frontend.cpp:4277-4278`).
4. **Radio first-open sync/MP3 range** (`Frontend.cpp:608-620`): explicit
   `radio_synced_once`/`radio_in_car` state implements the `FIX_BUGS`
   `firstTime` behavior (first open seeds from prefs; later opens read live
   radio-in-car) and allows `USERTRACK` only when `prefs_mp3_available`.
5. **Controller rebind behavior incomplete**
   (`Frontend.cpp:636-695`):
   - added `frontend_check_codes_for_controls_with_config` and
     `frontend_apply_control_binding_with_config` implementing
     `KEYBOARD` vs `OPTIONAL_EXTRA` type selection when primary key exists,
     ESC/F1/F2/F3/F9/LWIN/RWIN/RALT rejection, FIX_BUGS
     `ClearSettingsAssociatedWithAction` even on combo-error path,
     `DeleteMatchingActionInitiators` for keyboard/optional/mouse/joy,
     `SetControllerKeyAssociatedWithAction`/mouse button, waiting flag clear,
     and `SAVE_SETTINGS`/`CONTROLLER_SAVE` events;
   - legacy config-less `frontend_check_codes_for_controls` kept compatible;
   - added `controller_config_setup_action`/`setup_num_options` porting the
     `DrawControllerBound` switch table (`Frontend.cpp:1713-1818`, PC
     standard 27 rows / classic 32 rows, `-1` unused, `-2` combo);
   - added `frontend_current_control_action`, `frontend_refresh_control_action`,
     `frontend_update_no_empty_binding`.
6. **Native list Tab cycle bug** (`Frontend.cpp:4039-4115`):
   `HOVERLIST` alias was equal to `HOVEROPTION_LIST`, so Tab stayed on LIST.
   Now cycles `BACK → LIST → USESKIN → BACK`, and keyboard controller page
   forces `USESKIN → BACK`; emits highlight sound event.
7. **Widescreen changeAmount missing under ASPECT_RATIO_SCALE**
   (`Frontend.cpp:5084-5098`): added `AR_AUTO/AR_4_3/AR_5_4/AR_16_10/AR_16_9/AR_21_9`
   state cycling through `AR_MAX` and save event.  `MENUACTION_RESTOREDEF`
   also resets `prefs_vsync=1`/`prefs_use_widescreen=AR_AUTO`.
8. **Control method/camera flag** (`Frontend.cpp:5000-5010, 5140-5143`):
   added `use_mouse_3rd_person` and toggled alongside `control_method`
   (classic = false, standard = true; restored default true).
9. **`MENUACTION_LOADRADIO`** (`Frontend.cpp:4797-4804`): now emits explicit
   `FRONTEND_EVT_AUDIO_PLAY_FRONTEND_TRACK` (new event id 38) plus existing
   frontend sound event instead of only generic sound.
10. **`DoSettingsBeforeStartingAGame`** (`Frontend.cpp:908-925`): syncs
    `prefs_vsync_disp → prefs_vsync`, sets want_to_restart, emits
    `START_NEW_GAME`, closes menu through `frontend_switch_menu_on_and_off`
    (deactivate/unload/save/controller/timer events) and emits timer update.
11. **Native list navigation sound/show-mouse**: mouse-wheel vs key up/down
    now distinguishes `show_mouse` (`Frontend.cpp:4118-4148`) and Tab emits
    sound.

### 2.3 Integration contract for `play.vi` / `freeroam.vi` / `runtime_bridge.vi`

`play.vi`/`freeroam.vi`/`runtime_bridge.vi` were intentionally not edited.
To adopt in play (outside this workstream):

- Keep quick-launch path: existing `spawn_presets` selection is equivalent to
  `frontend_open_quick_launch_bypass(&frontend)` (`game_not_loaded=false`,
  `menu_active=false`) then boot into Ocean Beach; the harness demonstrates
  the same bypass and normal New Game both land on the Ocean Beach preset.
- Normal play integration: own a `FrontendManager` in the runtime; each frame
  call `frontend_process(&fm, &input_snapshot, now_ms, camera_fade_status)`,
  `frontend_draw_frontend(&fm)`, `frontend_update_fade_at(&fm, now_ms)` while
  menu is active; consume `fm.events` for audio/settings/save/controller
  side effects, and act on `fm.want_to_restart`/`fm.want_to_load`/
  `fm.curr_screen == MENUPAGE_OUTRO` (quit) from the boot state machine.
  Convert pad edges to `FrontendInput`; mouse coordinates use raw screen
  pixels.
- Pause: after game loaded set `fm.game_not_loaded=false`, start/escape open
  menu via `frontend_switch_menu_on_and_off`/`frontend_process`; pause row 0
  Resume relies on `EnterJustUp`/`CrossJustUp` (as reference).
- Controller rebinding UI: maintain `ControllerConfig` alongside frontend;
  on `MENUPAGE_KEYBOARD_CONTROLS` call `frontend_refresh_control_action`/
  `frontend_update_no_empty_binding`; when waiting for key call
  `frontend_apply_control_binding_with_config(&fm, &cfg, type, key)` (ESC/
  invalid/F-key canceled, combo error surfaces `display_combo_button_err_msg`
  and GXT combo text via `controller_config_button_combo_gxt`).
- Settings persistence: load/store `Re3Settings`/`Re3Ini` and bindings with
  existing `re3_settings_*` / `re3_ini_*_controller_bindings`; map settings to
  frontend prefs explicitly.

## 3. HUD / messages / UI completion

### 3.1 State and APIs (`renderer/hud.vi`)

All new state was appended to `HudExtraState` (constructed by
`hud_extra_default()`), preserving existing constructors and `hud_draw`/
`hud_draw_ex` signatures.  New public helpers:

- messages: `hud_get_rid_of_all_hud_messages`, `hud_initialise_extra`,
  `hud_set_help_message`, `hud_set_help_message_ex` (with explicit
  `KeyAction` substitution), `hud_is_help_message_being_displayed`,
  `hud_set_zone_name`, `hud_set_vehicle_name`, `hud_set_message`,
  `hud_set_subtitle`, `hud_set_big_message`, `hud_reset_wasted_text`,
  `hud_set_pager_message`;
- timer/counters: `hud_extra_set_clock`, `hud_extra_set_counter`,
  `hud_extra_sync_onscreen_timer` (snapshot from real
  `control/onscreen_timer.vi` `OnscreenTimer`);
- gating: `hud_3d_markers_visible`;
- radio: `hud_draw_radio_ex` (also called inside `hud_draw_ex`);
- after-fade pass: `hud_draw_after_fade_ex` (new; reference `CHud::DrawAfterFade`).

`HudExtraState` fields encode explicit timer/language/gating inputs:
`replay_playing`, `wide_screen_on`, `user_paused`, `in_stadium`,
`wants_3d_markers`, `prefs_show_subtitles`, `cutscene_running`,
`prefs_language`, `french_game`, `german_game`, help/zone/vehicle/big-message/
OddJob state, timer/counter snapshot/flash arrays, radio state
(`radio_player_in_car`, `radio_track`, `radio_mp3_available`, `radio_retune`,
display track/frame counter), and `pager_message`.

### 3.2 Implemented HUD features (reference mapping)

- **Help message** (`Hud.cpp:1225-1334, 1876-1918`): setter reset/copy/
  control-key substitution, non-forever state-0 handoff into draw (state 2→1
  fade-in, display time `len*0.05+3` s), states 0–4 including interrupt
  (state 4 → 2), quick 1500 ms expiry, displayForever, replay setter block,
  wide-screen freeze/hide/clear, wrapped background text at `(34*s, y)` with
  `PagerXOffset` and standard font.
- **Zone name** (`Hud.cpp:716-808`): state 0–4, auto fade-in/fade-out timers,
  rename interrupt state 4, vehicle/zone mutual exclusion, subtitle/big1/big2
  gating, stadium suppression, green bank-font right/bottom text.
- **Vehicle name** (`Hud.cpp:815-919`): state 0–4, rename interrupt, timer,
  blue bank-font right/bottom text, nil clear.
- **Subtitles** (`Hud.cpp:1170-1220`): `m_Message` draw with shadow/size in
  normal mode, widescreen mode with `prefs_show_subtitles`/cutscene gate,
  clears message on leaving widescreen, suppresses zone/vehicle.
- **Big messages** (`Hud.cpp:1340-1430, 1440-1645, 1845-1874`):
  - style 0 mission complete/failed: in-use rejection in setter, slide/fade
    state (`BigMessageInUse/Alpha/X` with `GetTimeStep()=dt_ms/20`),
    heading center, 590 px center width, panic language scale variants;
  - style 2 wasted/busted: alpha ramp, right/bottom heading, resets zone/
    vehicle on first draw, cleared by `hud_reset_wasted_text`;
  - style 3/4 oddjob: standard center texts, style 4 gated by style 1;
  - style 5 oddjob result: offTimer, state machine 0→1→2→3→0 with x offset
    steps 40/30 and 1500 ms hold, blue center text;
  - style 1 mission title (after fade): init offscreen x/InUse=1, slide/
    alpha ramp, 2.4s hold then fade, bank font right/bottom, language scale.
- **On-screen timer/counters** (`Hud.cpp:945-1065`,
  `control/OnscreenTimer.cpp`): clock flash edge (first processed frame
  flash=1, increments to 0 after 50, draw when `frame & 4 || flash==0`),
  right-justified heading timer at right-37 / y=110 and GXT label at
  right-117; counters 0..2 with flash edges, number type heading text at
  right-37 / y=132+25i, bar type shadow/background/fill rect geometry at
  left+4s/right+4s/top/8+11 height, label right-98s.
- **Radio station name** (`MusicManager.cpp:1407-1539`): pause/wide/replay/
  player-in-car gates, GXT `FEA_FM0..8` and `FEA_MP3` (requires MP3 available),
  pointer-equivalent track change resets 60 logical frame display counter,
  decays by 1 per draw, suppresses at 0, shadow + colored center standard
  font at `width/2, 22s`, retune color vs normal color.
- **Wanted min-level/timing**: existing R2 helper `hud_wanted_star_kind`
  (2s hold + frame&4 blink + min-level flash color) preserved and covered by
  existing tests; no regressions.
- **Replay/wide-screen/pause gating** (`Hud.cpp:229-232, 1089, 1096, 1438`):
  `replay_playing` returns 0/no draw for main and after-fade; `wide_screen_on`
  suppresses main HUD (crosshair/top-right/zone/vehicle/timers/radar) and
  help/radio; `user_paused` suppresses subtitles/help/big messages and
  after-fade; `hud_3d_markers_visible` helper implements
  wants && !wide && !big0 && !big2.
- **Styled text (`renderer/font.vi`)**: added token-aware width/layout/draw
  (`FONT_STYLE_BANK` uses real `font2` + FONT2 width table, `FONT_STYLE_STANDARD`
  uses `font1` + full FONT1 EFIGS 210-entry table incl. lowercase, heading
  half-texture glyph mapping), `~b/g/h/l/o/p/q/r/t/w/x/y~` colors via existing
  `text_color_for_token`, `~n~` newline, word-wrap, shadow/background/alpha
  fade, `~B~` bold and `~f~` flash approximation.  Existing font helpers
  untouched.
- **Pager note**: `text/pager.vi` already implements `CPager::Process`/Display;
  reference `CHud::SetPagerMessage` stores `m_PagerMessage` but `CHud::Draw`
  never renders it (verified grep across reVC tools), so `pager_message` is
  retained as state only; no invented pager rendering added.
- **Credits/console note**: existing `renderer/credits.vi` and
  `renderer/console.vi` already port layout/draw records; they are not wired
  into a HUD screen here (not part of `CHud::Draw`; play/freeroam have no
  credits/console screen flow yet) — documented as remaining integration, not
  duplicated.

### 3.3 Tests added

`tests_hud.vi` (`test_hud_ui`): 28 new checks covering help state machine
(non-forever, quick 1500, forever, wide hide, replay setter block, clear),
pixel draw of help, zone/vehicle state+pixel+expiry+stadium suppression,
subtitle normal/wide/cutscene/clear, big message 0 in-use/alpha/pixels, style
2 wasted reset/pixels, style 3 pixels, style 4 gated by style 1, style 5
state machine/pixels, style 1 title state/pixels, timer/counter pixels+bar+
flash edge gate, `OnscreenTimer` snapshot sync, radio GXT/60-frame counter/
suppression/pause/not-in-car/MP3 gating/pixels, replay/wide/user-paused
gating, and 3D marker gate.  Also writes PPM captures
(`help_message`, `zone_name`, `subtitle`, `big_message0/2`, `mission_title`,
`onscreen_timer_counters`, `radio_station`) for inspection (untracked
generated output).

`tests_parity_core_game_frontend.vi`: added `frontend_reference_fix_tests`
(10 checks) covering DrawFrontEnd head/leading label, loaded/disabled previous
option, 30ms fade gate/firstStart completion, radio first sync/MP3, config
aware check/apply bindings (optional vs primary, clear, ESC/F1 invalid, combo
error/clear), setup action table/no_empty_binding/refresh, native list Tab
cycle, control method/widescreen wrap/load-radio event/pause EnterUp/
DoSettings side effects; updated 3 legacy assertions that locked the old
simplified behavior (radio validate after sync input, previous option scan
quirk, fade +20 behavior).

## 4. Alternatives considered (kept/rejected/deferred)

### Frontend

| Option | Idea | Verdict |
|---|---|---|
| Put harness state logic into `frontend.vi` | Add flow/launch orchestration to library | **Rejected**: `frontend.vi` should remain pure menu state; library additions are limited to real reference helpers (`draw_frontend`, binding apply, action mapping), harness owns orchestration/launch demo. |
| Edit `play.vi` to integrate frontend | Wire directly in play | **Rejected**: ownership restriction; APIs/harness + note provided instead. |
| Make `frontend_initialise` always honor prefs radio | Simpler validation test | **Rejected**: reference FIX_BUGS firstTime syncs from live radio and back; implemented exact with explicit `radio_synced_once`/`radio_in_car`; updated test. |
| Change `frontend_get_previous_page_option` to return parent_entry | Simpler | **Rejected**: reference scan includes target matches/PAUSE mapping/unused-zero entry quirk; implemented literal scan and documented quirk. |
| Clamp Up at row 0 | Avoid N32 underflow when pressing Up on first row | **Deferred**: reference does `m_nCurrOption--` (int32 -1); current N32 wraps; harness avoids top Up. Could later expose signed curr_option or guard if UI requires; not changed to preserve reference behavior. |
| Keep old config-less binding mutation events only | Minimal changes | **Rejected**: explicit `_with_config` API performs real `ControllerConfig` mutation (clear/delete/set) and returns applied bool; legacy wrapper preserved. |
| Separate new module for controller setup table | `core/frontend_bindings.vi` | **Rejected**: `controller_config.vi` already owns action ids/type helpers; exported `setup_action`/`setup_num_options` there. |
| Add `use_mouse_3rd_person`/radio fields as globals | Fewer frontend fields | **Rejected**: pure explicit state; fields appended to `FrontendManager`. |
| Implement map pan/zoom mouse interactions in harness | More menu coverage | **Deferred**: map screen opens/returns; `AdditionalOptionInput` map pan/zoom not ported this pass (static radar map transforms already exist in radar.vi). |

### HUD

| Option | Idea | Verdict |
|---|---|---|
| Extend `HudExtraState` vs new state arg to `hud_draw_ex` | Add `HudUiState` parameter | **Rejected**: breaks all callers/tests; appended fields preserve `hud_draw_ex` signature and existing wrappers, integration sets fields via helpers. |
| Put after-fade messages into `hud_draw_ex` | Single call draws everything | **Rejected**: reference separates `CHud::Draw` and `CHud::DrawAfterFade` around the fade overlay; added `hud_draw_after_fade_ex`; documented callers must call it after fade (play untouched). Could add optional combined wrapper later. |
| Draw no font when assets lack text | Fail silently | **Selected** (matches real asset requirement); tests load real GXT/fonts; timer labels fall back to raw text when not GXT key, radio requires GXT. |
| Implement generic styled font engine in `hud.vi` | Keep font.vi untouched | **Rejected**: token parsing/wrapping/bank widths belong in font; added standalone `draw_font_text` helpers leaving old glyph/text functions byte-identical. |
| Implement full CFont slant (`SetSlant`) | Exact italics for zone/vehicle/big title | **Deferred**: our text helper omits shear; position/scale/color/fade drawn; noted as visual debt. |
| Implement flash token `~f~` exact timer | Exact 300ms blink | **Partial**: uses `time_ms/300` parity approximation instead of per-detail render static; documented. |
| Hardcode pager draw | Make pager visible | **Rejected**: reVC Hud.cpp never draws `m_PagerMessage`; reference-consistent state only. |
| Draw credits/console inside HUD | “full UI” | **Deferred**: modules already port layout; no screen flow in play/freeroam; wiring requires boot/script integration outside ownership. |
| Port media chase stat (`CHSE`) | Extra HUD item seen in Hud.cpp:668-711 | **Deferred**: not in task list; needs stats/media attention source; safe to add later in `HudExtraState` using same pattern. |
| Copy GXT labels directly in radar/ui | Avoid GXT load | **Rejected**: use real `Text`/`american.gxt` from `HudAssets.text`; tests verify actual GXT keys (`FEA_FM0`, `FEA_MP3`). |
| Pixel-only tests | No state machine checks | **Rejected**: both state transition tests and rendered pixel region checks added; legacy hashes still checked. |

## 5. Remaining debt / integration notes

1. **play/freeroam/runtime_bridge not wired** (ownership): current play still
   calls `hud_draw_ex` same as before, so existing HUD unaffected.  To render new
   UI in play, pass explicit `HudExtraState` fields each frame:
   timer `frame_counter/time_ms/time_step_ms`; `wide_screen_on` from camera
   wide-screen status; `replay_playing` from replay; `user_paused` from
   `Timer::GetIsUserPaused`; language from frontend prefs; help/zone/vehicle/
   big values from script/runtime text commands (`rt.text_commands`/user
   display) using `hud_set_help_message`/`hud_set_big_message`/etc; timer/
   counter snapshot from `ScriptRuntime.onscreen_timer` via
   `hud_extra_sync_onscreen_timer`; radio state from `MusicManager`/vehicle
   radio channel + `Text`; call `hud_draw_after_fade_ex` after fade.  Script
   command agent can map `COMMAND_PRINT_BIG*`/`PRINT_HELP*`/`PRINT*` to setters.
2. **Slant italic** (zone/vehicle/mission title) and exact `~f~` blink state,
   non-EFIGS font glyph tables/widths, right-justify wrap subtleties, and
   `CFont::PrintString` background per-line wrap rect details are approximated.
3. **Media chase stat** (`CHSE` attention meter) not implemented.
4. **Credits/console** drawing wrappers not wired to HUD/game loop.
5. **Map frontend** panning/zoom mouse/pad input not ported into
   `frontend_user_input`; radar map transforms exist in `radar.vi`.
6. **Old controller legacy screens** mapping beyond `OLD3`/`DEBUG` relies on
   simple `GetStart + option`; `DrawControllerBound` old screen columns not
   fully modeled; legacy controller setup screen drawing remains deferred.
7. **Frontend screen rendering** (background/sprites/radio selector/slider
   graphics/controller setup text drawing) is still library-state-only (as
   documented in core game/frontend parity note); harness validates state and
   `front_end_controls` widgets, not host window drawing.
8. **`frontend_user_input` Up at top row** wraps N32 (`curr_option -1`); reference
   int32 decrements to -1; UI should avoid/guard.
9. **After-fade integration**: unless callers invoke `hud_draw_after_fade_ex`,
   mission-title/OddJob styles 1/3/4/5 won't appear in play; main HUD/help/
   subtitles/big0/big2/timer/counters/radio are inside `hud_draw_ex`.
10. **Default `hud_draw` compatibility wrapper** uses `hud_extra_default()` so
    none of the new UI appears (legacy hashes unchanged); callers needing full
    HUD use `hud_draw_ex` + explicit fields.

## 6. Verification

Build (`export PATH="$HOME/.cargo/bin:$PATH"`):
```sh
cargo build -q --release --bin hivm   # clean, existing hivm warnings only
```

Tests (all from worktree root, `--lib vine-city/revc --lib vine-city/librw
--lib hivm/hivm --headless` unless noted):
- `tests_hud.vi` → `ALL_REVC_HUD_TESTS ok=true`; 28 new `ui.*` checks pass;
  legacy hashes unchanged `640x360=11859414698310397775`,
  `480x270=7952462662215165744`, `1280x720=17553194897840830544`.
- `tests_hud_assets.vi` (+ kernel/provider) → `ALL_REVC_HUD_ASSET_TESTS ok=true`
  (39 radar icons, colt45 64x64, real assets).
- `tests_parity_core_game_frontend.vi` → `ALL_REVC_PARITY_CORE_GAME_FRONTEND_TESTS ok=true`
  (existing + 10 new `frontend.*` checks).
- `tests_parity_modules.vi` → `ALL_REVC_PARITY_MODULE_TESTS ok=true`.
- `tests_core.vi` → `ALL_REVC_CORE_TESTS ok=true`.
- `tests_parity_save_skel_extras.vi` → `ALL_REVC_PARITY_SAVE_SKEL_EXTRAS_TESTS ok=true`.
- `tests_runtime_integration.vi` (+ kernel/provider/runtime_bridge/play_input/
  spawn_presets) → `ALL_REVC_RUNTIME_INTEGRATION ok=true`.
- `frontend_harness.vi` (+ `spawn_presets`) → 31 `HARNESS * ok=true` checks,
  `HARNESS launch normal=new-game quick=quick-launch preset=ocean-beach
  player=(485.0,-115.0) car=(485.0,-110.0)`, `FRONTEND_HARNESS ok=true`.
- Purity boundary via `verify.py::check_boundary` and
  `verify_freeroam.py::check_boundary`: 5/5 PASS both (`revc_files_present=262`,
  no raw IO/kernel, no host reads, no shared mutable/threads, no placeholders,
  aligned tree).
- Quick-launch play smoke (`python3 vine-city/experiments/revc-play/run_play.py
  --headless --max-presents 1 --quick-launch ocean-beach`) → exit 0,
  `play_city ... placements=9114 sectors=1755 col_models=4245`,
  `play_hud radar_tiles=64 count=64 weapon_icons=20 colt45_icon=true text=true`,
  `play_spawn preset=ocean-beach player=(485.0,-115.0,9.52950859) ...
  sectors=6 col_active=122`,
  `play_first_frame pixels=58026 tris=43154 vis=84 status=0`,
  `play_end ticks=1 frames=1 ... in_vehicle=false ... script_blips=0`,
  `ALL_REVC_PLAY ok=true` (play.vi/runtime_bridge unchanged; first-frame
  pixels/tris/status match baseline quick-launch).
