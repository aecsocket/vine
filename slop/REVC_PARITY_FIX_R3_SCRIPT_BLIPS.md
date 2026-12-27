# REVC_PARITY_FIX_R3_SCRIPT_BLIPS — live script-blip wiring + radar menu/legend residuals

**Worktree:** `/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-r3-script-blips`
**Branch:** `exp/revc-fix-r3-script-blips` (based on `exp/revc-parity` @ `b7cc86c5`)
**Date:** 2026-12-27
**Audit input:** `REVC_PARITY_AUDIT_ROUND2.md` C-4 residual (`REVC_PARITY_AUDIT_ROUND2_RESOLUTION.md`).
**Related notes:** `REVC_PARITY_FIX_HUD.md`, `REVC_PARITY_FIX_HUD_WIRING.md`,
`REVC_PARITY_FIX_R2_RENDER_OBJECTS.md`, `REVC_PARITY_FIX_R2_SCRIPT.md`.

## Scope delivered

1. **Live script-blip source wired end-to-end.**
   - `HudRuntime` (`experiments/revc-play/runtime_bridge.vi`) now owns an
     explicit `script: ScriptRuntime` + `script_blips_synced` counter.
   - `play.vi` and `freeroam.vi` call `hud_runtime_set_player_z` and
     `hud_runtime_sync_owned_script_blips` every frame (startup + loop) so the
     owned script blip pool is converted to `RadarState.blips` before
     `hud_draw_ex`. With no script engine running the pool is empty
     (`script_blips=0`), matching the reference (no invented player/vehicle
     trace).
   - Explicit external-runtime hooks retained:
     `hud_runtime_sync_script_blips(&HudRuntime, &ScriptRuntime)` and
     `hud_runtime_sync_script_blips_at(&HudRuntime, &ScriptRuntime, player_z)`.
2. **Full ScriptBlip -> RadarBlip field mapping.**
   - `radar_blip_from_script_at` handles entity (car/ped/object; ped-in-vehicle
     uses vehicle position), coord/contact and waypoint/sprite blips; missing
     entity slots produce no blip (no phantom origin trace).
   - Copies type, sprite (incl. `RADAR_SPRITE_WAYPOINT=40`), colour,
     dim/brightness (`m_bDim` fixed: `sb.brightness != 0` now feeds
     `GetRadarTraceColour(color, m_bDim)` exactly like reVC; previous bridge
     inverted it), scale, radius, display, short_range, source/entity handles,
     and live `player_z` for height mode.
   - Height mode helper `radar_blip_height_mode`: `z - player_z > 2` up,
     `< -4` down, else square (Radar.cpp DrawEntity/CoordBlip).
   - Script gating: `stadium` copied from `ScriptRuntime.player_in_stadium`;
     contact-point mission gate continues to use `RadarState.player_on_mission`.
3. **Radar frontend/menu-map residuals feasible with real assets.**
   - **Legend/icon integration:** `RadarIcons` keeps the official 39-sprite
     atlas count (`radar_icons_count==39`, `RADAR_SPRITE_COUNT==40` unchanged)
     and adds a separate synthesized 16x16 `RADAR_SPRITE_WAYPOINT` texture
     identical to reVC's `MAP_ENHANCEMENTS` fallback pattern (or `radar_waypoint`
     from TXD if supplied). `radar_legend_text_key` maps waypoint -> `LG_38`.
   - **Waypoint/target marker:** `RadarState` gained target-marker fields +
     `radar_toggle_target_marker` / `radar_target_marker_clear` /
     `radar_target_marker_blip`; draws as `BLIP_COORD`, gray, dim=0, scale 5,
     `BLIP_DISPLAY_BLIP_ONLY`, `RADAR_SPRITE_WAYPOINT` in the coord pass and
     enters the menu-map legend like reVC `ToggleTargetMarker`.
   - **Menu-map pan/zoom/crosshair hooks:** pure `radar_menu_map_clamp`,
     `zoom`, `drag`, `pan_step`, `wheel_zoom`,
     `crosshair_to_world`, `menu_x_left/menu_x/menu_y` reproducing
     FrontEnd.cpp MAP_ENHANCEMENTS `ZOOM`/pan/waypoint transforms.
   - **Legend blink state:** `RadarState.legend_blink_mode/last_change` with
     the 600ms DrawLegend pulse for -1/-2 arrow entries.
   - **YouAreHere / MAP_YAH / legend text layout:** `radar.vi` now draws the
     real frontend map overlay (`draw_radar_menu_overlay`, called by
     `hud_draw_ex` when `menu_map_active`): `MAP_YAH` heading beside the
     blinking YouAreHere arrow, black 190-alpha legend panel, centered
     `FE_MLG` heading (font1 Pricedown half-texture path + 2px shadow),
     two-column `LG_*` labels using real font1 proportional widths (full
     210-entry FONT1 table incl. lowercase) and real `hud.txd` legend icons /
     pulsing negative emblem; `MAP_ENHANCEMENTS` crosshair lines. Real GXT
     decoding reuses `#revc::text` (`text_load_gxt`/`text_get_opt`); HUD
     assets gained optional `text` + `hud_assets_load_text_gxt` (no change to
     `hud_draw_ex`/`hud_draw` signatures). `play.vi`/`freeroam.vi` load
     `TEXT/american.gxt` into `HudAssets` and free the source buffer.
   - `draw_radar_ex_icons` resets legend/colours at the start of every menu-map
     draw (equivalent to `CRadar::InitFrontEndMap`, matching PrintMap).
4. **Backwards compatibility:** `draw_radar_ex`, `draw_radar_ex_icons`,
   `hud_draw`, `hud_draw_ex`, existing `RadarState` default constructor and
   existing struct literals remain source compatible; no renderer module
   outside owned `hud.vi`/`radar.vi` edited; `control/script*.vi` untouched.
   Slice V0 untouched; freeroam gameplay state hash unchanged.

## Alternatives considered

| Topic | Option | Why selected / rejected / deferred |
|---|---|---|
| Blip source ownership | Add `ScriptRuntime` field to `HudRuntime` (selected) | Explicit owned live source in process; play/freeroam sync every frame without new module flags; external engine can still call `hud_runtime_sync_script_blips_at`. |
| Blip source ownership | Lightweight `ScriptBlipPool` only | Cheaper allocation but cannot host a live `ScriptRuntime` or reuse script creation defaults directly; rejected. |
| Blip source ownership | Run full SCM/script engine in play/freeroam | Not safe: main.scm startup still stops at unsupported commands and would destabilize quick-launch/golden; default empty owned runtime + explicit hook selected. |
| Blip source ownership | Leave empty blips (round 2) | Audit C-4 residual explicitly requires live source wiring; rejected. |
| Blip source ownership | Invent demo/player/vehicle blips | Reference creates no player/vehicle radar trace and no mission blip until script adds one; rejected. |
| Bridge brightness/dim | Keep old `dim = brightness != 1` | Wrong: ScriptBlip.brightness is reference `m_bDim` (`bright != 1` stored by `script_blip_change_brightness`); Draw passes it to `GetRadarTraceColour`. Fixed to `brightness != 0`; updated tests assert both bright (0) and dim (1) plus both palettes. |
| Missing entity blip | Fall back to ScriptBlip.pos (0,0) | Would draw phantom blip at origin; reference only draws when entity exists. Return unused default so sync omits it. |
| Entity resolution | Ignore ped-in-vehicle | Reference `DrawEntityBlip` switches CHAR to vehicle when ped is in vehicle; implemented from `ScriptPed.in_vehicle/vehicle_handle`. |
| Height mode | Keep hardcoded player_z=0 in conversion | Wrong for elevated blips/player; added live `player_z` in RadarState + sync hooks and tested boundary thresholds. |
| Waypoint texture | Put waypoint at index 40 in official atlas / change count to 41 | Would break official 39-icon count and existing API tests; kept `RADAR_SPRITE_COUNT=40` table + separate `RadarIcons.waypoint` accessed through `radar_icons_get(WAYPOINT)`. |
| Waypoint texture | Always draw generic shape / skip waypoint | Reference MAP_ENHANCEMENTS synthesizes exact 16x16 pattern when TXD lacks it; implemented that, plus TXD override. |
| Legend text | Hardcode English strings in radar.vi | Not asset-driven and wrong for other GXT languages; rejected. |
| Legend text | Load GXT inside `revc/radar.vi` | Violates purity boundary (host IO/caps); radar only consumes explicit `Text`; experiment loads `TEXT/american.gxt` via kernel asset / test `Buffer::from_file`. |
| Legend text | Extend `hud_draw_ex` signature with Text | Breaks callers/tests; instead options live in `HudAssets` populated by `hud_assets_load_text_gxt`, preserving signatures. |
| Legend text | Reuse existing `draw_std_text` only | Existing helper's width table covers only codes 0..63 (uppercase/space) and default 15 for lowercase GXT labels ("Player position", "Ammu-Nation"); added full FONT1 width lookup + real glyph draw in radar.vi, without editing font.vi. |
| Legend reset | Caller resets legend | Reference PrintMap calls InitFrontEndMap each frame; doing reset inside menu-map radar draw prevents stale/overflowed legend and matches reference; existing tests still pass. |
| Menu pan/zoom | Skip (deferred) | Feasible pure formulas from FrontEnd.cpp MAP_ENHANCEMENTS; implemented hooks + tests; input wiring in a real frontend screen remains out of scope (no frontend map screen in play/freeroam). |
| Menu background sprites | Draw 3x3 `mapTop/Mid/Bot` frontend TXDs | Deferred: no frontend TXD loader/sprite layout wired in play/freeroam; legend-blip map still draws via radar tiles/hooks. |
| 3D markers | `Draw3dMarkers` arrow/cylinder markers | Deferred: requires 3D marker renderer/entity hooks; radar blip/display filtering remains reference-correct. |

## Deferred / caveats (honest remaining C-4 items)

- **No frontend map screen in play/freeroam:** pan/zoom/crosshair/waypoint are
  exposed as pure hooks + radar state, not bound to live mouse/wheel/pad input
  in a menu; `PrintMap` background 3x3 map sprites not drawn.
- **No full mission/script engine in play/freeroam:** owned `ScriptRuntime`
  blip pool is empty by default (reference-consistent); no mission-created
  blips appear until a caller registers script blips / runs a script subset.
  `on_mission` flag requires an engine; `RadarState.player_on_mission` remains
  an explicit caller input (contact gate itself is wired/tested).
- **Entity live state:** bridge resolves entity blips from script runtime
  vehicle/ped/object slots (including ped-in-vehicle); play/freeroam default
  pool has no entities.
- **3D markers / debug radius:** `RadarBlip.radius` is mapped and preserved
  from `ScriptBlip.radius`; `Draw3dMarkers` marker placement/radius decrement
  remains deferred (no 3D marker renderer in experiment).
- **Legend/MAP_YAH fonts:** real font1 + GXT EFIGS layout implemented and
  pixel-tested; non-EFIGS/other language fonts, text wrapping/wrap-width
  subtleties and full `FrontEnd.cpp` title/background chrome deferred.
- **Radar stats:** no wanted/player blip; no police chase blip source.

## Verification evidence (exact commands/results)

Build (`export PATH="$HOME/.cargo/bin:$PATH"`):
```sh
cargo build -q --release --bin hivm
# clean release build (existing hivm warnings only)
```

Required suites (from worktree root):
```sh
./target/release/hivm vine-city/experiments/revc-slice/tests_hud.vi   --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# new checks all ok=true:
#   radar.waypoint_icon_synth_and_official_39
#   radar.target_marker_toggle_and_draw
#   radar.blip_height_mode_thresholds
#   radar.menu_pan_zoom_hooks
#   radar.gxt_text_loaded_for_legend
#   radar.legend_and_map_yah_text_layout
#   radar.legend_negative_arrow_pulse
#   radar.menu_target_marker_waypoint_legend
# legacy hashes unchanged: 640x360=11859414698310397775
#   ALL_REVC_HUD_TESTS ok=true

./target/release/hivm vine-city/experiments/revc-slice/tests_hud_assets.vi   --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel   --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless
# HUD_ASSET radar_tiles loaded=64 count=64 ...
# HUD_ASSET radar_icons count=39
# HUD_ASSET radar_icon gun dims=16x16
# ALL_REVC_HUD_ASSET_TESTS ok=true

./target/release/hivm vine-city/experiments/revc-slice/tests_parity_renderer_fx.vi   --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# ALL_RFX_TESTS ok=true

./target/release/hivm vine-city/experiments/revc-slice/tests_parity_modules.vi   --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# ALL_REVC_PARITY_MODULE_TESTS ok=true

./target/release/hivm vine-city/experiments/revc-slice/tests_runtime_integration.vi   --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel   --lib provider=vine-city/experiments/librw-world/asset_source.vi   --lib runtime_bridge=vine-city/experiments/revc-play/runtime_bridge.vi --headless
# RUNTIME hud radar_tiles loaded=64 count=64
# RUNTIME hud weapon_icons loaded=20 colt45=true
# RUNTIME hud.script_blip_bridge_sync ok=true
# RUNTIME hud.script_blip_bridge_clear ok=true
# RUNTIME hud.script_blip_missing_entity_omitted ok=true
# RUNTIME hud.script_blip_live_add_update_remove ok=true
# RUNTIME hud.script_blip_explicit_player_z_sync ok=true
# RUNTIME hud.gxt_text_loaded_for_map_legend ok=true
# ALL_REVC_RUNTIME_INTEGRATION ok=true
```

Live ScriptRuntime test details (`hud.script_blip_live_add_update_remove`):
- owned `HudRuntime.script` starts empty -> `hud_runtime_sync_owned_script_blips` = 0;
- add `BLIP_COORD` (pos 485,-115,13; YELLOW; brightness=0; scale 3; radius 2.5;
  display BLIP_ONLY; sprite GUN; player_z 10) -> sync=1, RadarBlip fields all
  match, height mode UP (`13-10 > 2`);
- update same ScriptBlip handle (pos 480,-120,5; RED; brightness=1; scale 2;
  radius 4; display 3; sprite PHONE; `script.player_in_stadium=true`) -> sync=1,
  updated fields match, height mode DOWN (`5-10 < -4`), `radar.stadium=true`;
- remove blip -> sync=0, `radar.blips.len()==0`, `script_blips_synced==0`,
  no invented player/vehicle blip;
- missing entity handle (`BLIP_CAR`, handle -1) -> omitted (sync=1 only coord),
  no phantom origin blip.

Full free-roam suites + integrated scenario + verification:
```sh
python3 vine-city/experiments/revc-slice/run_freeroam.py
# ... 15 unit suites green ...
# freeroam_hud_runtime ... frames=216 radar_range=120.0 camera_mode=4 mouse_cam=false script_blips=0
# freeroam_state car=(...) hash=1392906524
# PASS runtime.script_blip_source_and_owned_runtime_wired
# PASS runtime.freeroam_script_blips_empty_reference_consistent
# PASS boundary.no_raw_io_or_kernel_in_revc / no_host_file_reads /
#      no_shared_mutable_or_threads / no_placeholder_modules / revc_aligned_tree
# PASS gameplay.golden_hash :: obs=1392906524 exp=1392906524
# PASS frames.0..3_nonblank (nonbg=50330/43724/41015/48493)
# wrote .../out/freeroam_verification.json ok=True (78/78)
```

Quick-launch Ocean Beach smoke:
```sh
python3 vine-city/experiments/revc-play/run_play.py --headless   --max-presents 4 --quick-launch ocean-beach
# play_hud radar_tiles=64 count=64 weapon_icons=20 colt45_icon=true text=true
# play_spawn preset=ocean-beach player=(485.0,-115.0,9.52950859) ...
# play_first_frame pixels=58026 tris=43154 vis=84 status=0
# play_end ticks=4 frames=4 ... key_dropped=0 mouse_dropped=0 script_blips=0
# ALL_REVC_PLAY ok=true
```

Purity boundary (`verify_freeroam.py::check_boundary`): 5/5 PASS
(`revc_files_present=262`, no raw IO/kernel/caps, no host file reads, no shared
mutable/threads, no placeholder modules). `git diff --check` on edited sources
clean; tracked generated `out/` artifacts restored before commit. `slice.vi`
untouched. No gameplay logic changed (golden hash preserved).
