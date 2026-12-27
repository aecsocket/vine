# REVC_PARITY_FIX_R2_RENDER_OBJECTS — round-2 renderer/object residuals

**Worktree:** `/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-r2-render-objects`
**Branch:** `exp/revc-fix-r2-render-objects` (based on `exp/revc-parity` @ `0db1578e`)
**Date:** 2026-12-27
**Audit:** `slop/REVC_PARITY_AUDIT_ROUND2.md` C-3 residual, C-4 residual,
M-4 residual, N-7, N-9, N-10.
**Related notes:** `slop/REVC_PARITY_FIX_HUD.md`,
`slop/REVC_PARITY_FIX_HUD_WIRING.md`, `slop/REVC_PARITY_FIX_AUDIO_OBJECTS.md`.

References read-only: reVC `src/renderer/Hud.cpp`, `src/core/Radar.cpp`,
`src/core/FrontEnd.cpp`, `src/objects/ParticleObject.cpp`,
`src/renderer/Particle.cpp`/`Particle.h`, `src/renderer/SpecialFX.cpp`,
`src/renderer/Skidmarks.cpp`, `src/control/Script2/3/7.cpp`, retail
`references/gtavc/models/hud.txd` (official radar sprite atlas + loose file
ship layout).

## Fixes landed (fix by fix)

### 1. C-3 residual — HUD wanted stars (`renderer/hud.vi`)

- Added explicit `HudExtraState.min_wanted_level` and
  `HudExtraState.last_wanted_level_change` (defaults `0`, matching
  `CWanted::Initialise`), plus `WANTED_COLOR_FLASH` rgb(62,141,181).
- Added pure decision helper `hud_wanted_star_kind(wanted, min_wanted, index,
  time_ms, last_change, frame_counter)` implementing `Hud.cpp:644-660`
  literally:
  - `wanted > i && (time > last_change + 2000 || frame & 4)` -> `WANTED_COLOR`
    (rgb 97,194,247);
  - else `min_wanted > i && frame & 4` -> `WANTED_COLOR_FLASH`
    (rgb 62,141,181);
  - else `wanted <= i` -> `NOTWANTED_COLOR` (rgb 27,89,130);
  - else draw nothing (newly increased star hidden until 2s elapsed or
    `FRAME & 4` blink).
- `draw_top_right` now gates each of the six star slots through the helper.
- Compatibility `hud_draw` (no game timer) sets default extra `time_ms = 2001`
  so legacy callers keep showing an active wanted level past the reference
  2000ms blink window; `hud_draw_ex` uses exact supplied timing. Existing
  `tests_hud.vi` pixel hashes remain unchanged
  (`640x360=11859414698310397775`, `480x270=7952462662215165744`,
  `1280x720=17553194897840830544`).
- Tests added: helper truth table (recent change hidden, `FRAME&4` blink,
  2000ms strict boundary, min-level flash, not-wanted), rendered frame0 hidden
  vs frame4 visible vs >2000ms visible active stars, rendered min-level flash
  colour/region hash difference vs unflashed not-wanted stars.

### 2. C-4 residual — radar atlas, legend, gating and ScriptBlip bridge

**`renderer/radar.vi`**

- **Official radar sprite atlas (`RadarIcons`)** with all 39 non-NONE
  eRadarSprite indices/names from `CRadar::LoadTextures`
  (`radar_centre`, `arrow`, `radar_north`, `radar_avery`..`RWave`).
  - `radar_sprite_texture_name`, `radar_icons_new/set/get/count`,
    `radar_icons_from_texture_set`, `radar_icons_load_from_buffer`,
    `radar_icons_load_from_source` (pure generic `ByteSource` loader),
    and `radar_icons_load_from_img` (IMG `hud.txd` hook if present; retail VC
    ships `hud.txd` loose, so the source loader is the real-path hook).
  - `HudAssets` now decodes all 39 atlas textures from the same `hud.txd`
    selected-texture set and owns `radar_icons` (real `gta3.img` test also
    verifies loose `models/hud.txd` through the ByteSource loader: 39
    textures, `gun=16x16`).
  - `draw_radar_ex_icons(...)` takes an optional atlas; named sprites beyond
    `arrow` draw the real texture, while missing atlas/texture draws nothing.
  - `draw_radar_ex(...)` keeps its old signature as a compatibility wrapper
    with an empty atlas/arrow fallback, so existing callers/tests compile.
  - `hud_draw_ex` now calls `draw_radar_ex_icons` with `assets.radar_icons`.
- **Legend lookup/recording** (`CRadar::MapLegendList/Counter/DrawLegend`):
  - `RadarState.legend` (75 slots), `legend_counter`, `arrow_blip_colour1/2`;
    `radar_state_reset_legend` (`InitFrontEndMap`), `radar_legend_add` unique
    append, `radar_legend_count/get`, and official `radar_legend_text_key`
    (`LG_01..LG_38`, `-1 -> LG_35`, `-2 -> LG_38`, etc.).
  - Menu-map DrawRadarSprite adds unique official sprite IDs; generic
    blips add `-1`/`-2` with first arrow colour.
- **Menu-map state/transforms/gating** (`FrontEndMenuManager` + `Radar.cpp`):
  - `RadarState` gained explicit `menu_map_active`, `map_center_x/y`,
    `map_size`, `time_ms`, `you_are_here_last_change/show`, `player_x/y`,
    `stadium`, `player_on_mission`.
  - `radar_transform_radar_to_screen_ex` and `..._state` implement the exact
    menu-map branch (`MENU_MAP_LENGTH_UNIT/WIDTH_SCALE/HEIGHT_SCALE/TOP_OFFSET/
    LEFT_OFFSET/LENGTH`); `radar_limit_point_ex` leaves points unclamped and
    `radar_calculate_blip_alpha_ex` returns 255 when menu map active.
    Existing non-menu helpers retain their signatures/behaviour.
  - Menu map forces cached `sin=0/cos=1`, skips radar map/disc, and **skips
    centre and north marker** (`Radar.cpp:548-568` fixed in `draw_radar_ex`).
  - Short-range blip suppression bypassed in menu map; contact-point blips are
    suppressed while `player_on_mission` (`Radar.cpp:1590`).
  - Stadium: radar tile sections draw flat grey `(204,204,204,255)` without
    requiring tile textures; menu map suppresses all blip passes while
    `stadium` (so `(!stadium || !menu_map_active)`) and draws `YouAreHere` at
    the fixed stadium world point `(-1302.5, 1332.8)`.
  - `DrawYouAreHereSprite`: 500ms/200ms blink using explicit `time_ms`,
    arrow sprite shadow+white rect `(x-8,y-40)-(x+40,y+8)`, legend `MAP_HERE`
    append. Font label `LG_01`/`MAP_YAH` is a documented deferred font/text
    hook (`radar.vi` owns no text/font asset).
- **`DrawRadarMask`**: official 4-corner × 8-point quarter-circle fan geometry
  (`radar_mask_segment_points`, `draw_radar_mask`), drawn before tile
  sections. In the LIBRW reference path `SetMaskVertices` writes
  RGBA(0,0,0,0) and blend is SRCALPHA/INVSRCALPHA, so the exact transparent
  path is emitted without inventing a visible mask (pixel no-op verified).
  `draw_radar_map` now calls it before the 9 sections.
- **Tiles**: unchanged real `RadarTiles` decode/draw; menu transform/mask/
  stadium additions do not bypass real tile textures.

**`experiments/revc-play/runtime_bridge.vi`**

- `radar_blip_from_script(&ScriptRuntime, &ScriptBlip) -> RadarBlip`:
  converts active script blips (`blip_type`, `sprite`, `colour` trace,
  `brightness -> dim` (`brightness != 1`), `scale`, `display`, `short_range`,
  active/in_use); entity blips resolve current position from explicit
  `ScriptRuntime` vehicle/ped/object slots, coord/contact use `sb.pos`.
  Inactive/blip_none produce an out-of-use default blip.
- `hud_runtime_sync_script_blips(&HudRuntime, &ScriptRuntime) -> N32`: clears
  and rebuilds `rt.radar.blips` from active script blips (`Array` clear is
  emulated with `pop_back` because this root `Array` has no `clear` method).
- `hud_runtime_update` also mirrors player origin into `radar.player_x/y`.
- **Runtime wiring caveat:** play/freeroam still have no `ScriptRuntime` /
  script pool running, so no blips are fabricated into their radar; reference
  also has no player/vehicle radar trace. The bridge is ready for the script
  runtime/`COMMAND_ADD_BLIP_*` source when wired; tests exercise conversion and
  sync with explicit script blips.

### 3. M-4 residual + N-9 — particle fountain/hydrant trig and splash order (`objects/particle_object.vi`)

- `POBJECT_WATER_FOUNTAIN_VERT` and `POBJECT_FIRE_HYDRANT` now use
  `cp_particle_cos/sin(angle)` with integer table index `180 * i`
  (`Particle.h:53-57`, `Particle.cpp:321-327`) instead of raw degree
  `cos_f32/sin_f32(180*i)`. For fountain `i=1` index 180 maps to
  `360*180/1024 ≈ 63.28°`, not `cos(180°)=-1`.
- All four 4-position splash loops (ped main, ped post, car main, car post)
  now emit reference unrolled order per angle:
  `(+,+)`, `(+,-)`, `(-,+)`, `(-,-)`, instead of the old bit-mask order
  `(+,+)`, `(-,+)`, `(+,-)`, `(-,-)`.
- Preserved particle counts (ped 28 = 12 rubber smoke + 16 car splash; car
  28 = 12+16; fountain 8 splash), all parameters and RNG draw counts
  (ped 52, car 49, fountain 16 draws), so deterministic RNG sequence is
  unchanged in draw count and only correctly mapped to positions.
- Tests added:
  - `po.ped_splash_unrolled_order` / `po.ped_splash_post_order` (all four
    unrolled positions + fixed velocity signs per angle);
  - `po.car_splash_unrolled_order` / `po.car_splash_post_order` (all four
    positions, velocity ranges);
  - `po.fountain_index_180_trig` (i=1 table trig positive values, not -1),
    `po.fountain_unrolled_order_and_vel` (four positions/velocities, type/
    frame/life metadata), `po.fountain_rng_sequence` (16 draws),
    `po.fountain_rng_deterministic` (repeat seed/size/z identical).

### 4. N-7 — SpecialFX marker arrow replacement (`renderer/special_fx.vi`)

- `marker3d_place` arrow recycle fallback no longer tracks the stale
  `best_range = -1` and overwrites through the loop; it now selects the first
  eligible arrow marker (`dist < camera_range && type == MARKERTYPE_ARROW`)
  and stops, per `SpecialFX.cpp:826-836`.
- Tests added in `tests_parity_renderer_fx.vi`: `specialfx.marker_multi_arrow_first_eligible`
  (all 32 slots arrow; slot 0 ineligible range 5; first eligible slot 1
  selected, last slot 31 untouched) and
  `specialfx.marker_multi_arrow_second_first_eligible` (next placement picks
  slot 2, preserves earlier slots).

### 5. N-10 — Skidmarks replay playback suppression (`renderer/skidmarks.vi`)

- Added explicit `Skidmarks.replay_playing` state (default `false`) and
  `skidmarks_set_replay_playing`; `skidmarks_register_one` is a complete no-op
  returning `(-1, is_bloody_in)` while true (`Skidmarks.cpp:175-181`).
  `skidmarks_register_one_flags` shares the same gate.
- Added explicit-input variants `skidmarks_register_one_with_replay` and
  `skidmarks_register_one_flags_with_replay` (authoritative per-call replay
  bool; restores stored state after call); legacy signatures remain
  compatible.
- Tests added: `skidmarks.replay_baseline`, `skidmarks.replay_state_noop`
  (same-id continue, new-id start, flags overload all no-op; slot point/type/
  state/id unchanged), `skidmarks.replay_input_noop` and
  `skidmarks.replay_input_override_registers` (explicit input true no-op;
  explicit false registers and restores stored replay state).

## Alternatives considered

| Topic | Option | Why selected/rejected/deferred |
|---|---|---|
| Wanted stars | Put min-level/last-change in `HudState` | **Rejected:** breaks existing external `HudState({...})` literal constructors in play/freeroam/bench. Added to `HudExtraState` + pure helper (selected). |
| Wanted stars | Keep compatibility `hud_draw` exact time 0 | **Rejected:** existing legacy sample wanted=3 test/render would hide all active stars (reference 0ms since change); compatibility wrapper treats level as elapsed (`time_ms=2001`) while `hud_draw_ex` is exact. |
| Wanted stars | Always draw active stars / only clamp | **Rejected:** misses reference new-star blink/2s and min-level second colour (`WANTED_COLOR_FLASH`) findings. |
| Radar atlas | Build only per-blip caller texture | **Rejected:** C-4 residual requires official named icon atlas/legend beyond arrow. Decoded all 39 official names from existing `hud.txd` selected set and exposed `RadarIcons`. |
| Radar atlas | Hardcode textures/pixels in radar module | **Rejected:** homomorphic to invented HUD fallback and violates asset separation; atlas uses real decoded textures, absent textures draw nothing. |
| Radar atlas | Change `draw_radar_ex` signature to require icons | **Rejected for compatibility:** kept old wrapper with empty atlas/arrow fallback; new `draw_radar_ex_icons` used by `hud_draw_ex`, preserving existing tests/callers. |
| Radar assets | Load `hud.txd` from inside `revc` | **Rejected:** purity boundary (no kernel/Asset/host IO in `revc`); generic `TextureSet`/`ByteSource`/buffer hooks live in `radar.vi`, experiment opens asset. |
| Radar menu map | Always use HUD radar transform | **Rejected:** menu map has distinct formula and unclamped limit/alpha; added explicit state + `_ex` helpers and gating. |
| Radar menu map | Keep drawing centre/north in menu map | **Rejected:** audit specifically caught missing `!FrontEndMenuManager.m_bMenuMapActive` gate at `Radar.cpp:548-568`. |
| Radar mask | Invent visible dark mask | **Rejected:** LIBRW reference path is alpha-zero transparent geometry; implemented exact 4x8 fan geometry + transparent render (pixel no-op verified). |
| Radar stadium | Skip tile draws / fake outline | **Rejected:** reference draws grey flat polygons without tile textures; implemented `stadium` tile grey path and blip/YouAreHere gating. |
| Radar legend | Only maintain icon texture map | **Incomplete:** added official 75-slot legend state, unique append/reset, negative generic entries and official `LG_*` text key mapping; visual menu-map legend text/font layout deferred (no font/text asset in radar module). |
| Radar icons | Draw missing named sprites as generic squares | **Rejected:** reference only draws generic shape for `RADAR_SPRITE_NONE`; missing named texture draws nothing. |
| Script blips | Put `ScriptBlip` import into `renderer/radar.vi` | **Rejected:** avoids renderer->control dependency coupling; conversion bridge lives in experiment `runtime_bridge.vi`, consuming explicit `ScriptRuntime` + `ScriptBlip`. |
| Script blips | Fabricate demo/player blips in play/freeroam | **Rejected:** no script runtime source in play/freeroam and reference has no player/vehicle trace; helper can sync explicit source when available. |
| Particles | Add `renderer/particle.vi` table dependency | **Rejected:** existing local `cp_particle_cos/sin` table index helper is sufficient, no dependency cycle; used for fountain/hydrant too. |
| Particles | Change splash counts/RNG engine | **Rejected:** requirement preserves counts/RNG draw counts; only table index semantics and inner position/order fixed. |
| SpecialFX | Track real `best_range` and select max-range arrow | **Rejected:** reference breaks on first eligible arrow; its extra range clause is unreachable before break. Implemented first-eligible scan. |
| Skidmarks | Add only caller gate / no API change | **Rejected:** audit asks explicit input/state; implemented `replay_playing` state + setter + `_with_replay` explicit-input variants while keeping old signatures compatible. |
| Skidmarks | Change existing signature to require replay bool | **Deferred/rejected for compatibility:** old callers keep compiling; explicit-input variants available where caller has live replay state. |

## Deferred / caveats / true hooks

- **Radar / frontend:** menu-map background/map sprites, mouse pan/zoom/crosshair
  (`FrontEnd.cpp` `PrintMap`), legend text rendering/font layout, `MAP_YAH`
  text label, `MapLegendList` reset timing (caller calls
  `radar_state_reset_legend`), entity pool live lookup (caller feeds blip
  x/y/z or uses script bridge), debug marker radius (`ShowRadarMarker` /
  `Draw3dMarkers` 3D markers), full menu-map mouse/legend interactions are
  deferred. `radar_icons_load_from_img` finds an IMG-embedded `hud.txd` if
  present; retail VC ships `models/hud.txd` loose, so
  `radar_icons_load_from_source` (tested with kernel Asset) is the real path.
- **Blip runtime source:** play/freeroam have no `ScriptRuntime`/SCM pool, so
  `hud_runtime_sync_script_blips` is not called there yet; no invented blips.
  When script runtime is wired, call it after script blip commands.
- **Wanted runtime:** play/freeroam currently pass `wanted=0`; no `CWanted`
  state source is wired in experiment bridge, so new fields stay defaults
  (min=0, last change=0). Pure library supports exact inputs.
- **Particles:** water hydrant latent table-index issue fixed alongside
  fountain; particle update itself remains existing explicit emitter/event log
  (no renderer particle spawn side effects outside events).
- **Skidmarks:** callers must set `replay_playing` from
  `replay_is_playing_back(&Replay)` or pass `_with_replay`; no automatic
  global Replay import in pure module.
- **HUD:** unchanged deferred help/zone/big-message/counters/radio/pager,
  non-EFIGS fonts, etc. from `REVC_PARITY_FIX_HUD.md`.

## Verification

Build:
```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
```
Result: clean release build (existing hivm warnings only).

Tests (exact commands / results):
- `tests_hud.vi` -> `ALL_REVC_HUD_TESTS ok=true`; added wanted + radar
  gating/atlas/mask/legend/menu/stadium/contact tests all ok=true; legacy
  frame hashes unchanged.
- `tests_hud_assets.vi` -> `HUD_ASSET radar_icons count=39`,
  `radar_icon gun dims=16x16`,
  `HUD_ASSET radar_icons.load_official_atlas_from_source ok=true`,
  `ALL_REVC_HUD_ASSET_TESTS ok=true`.
- `tests_parity_renderer_fx.vi` -> `ALL_RFX_TESTS ok=true` including
  `specialfx.marker_multi_arrow_*` and `skidmarks.replay_*`.
- `tests_parity_weapons_objects.vi` -> `ALL_REVC_PARITY_WEAPONS_OBJECTS ok=true`
  including ped/car/fountain unrolled order/RNG tests.
- `tests_runtime_integration.vi` -> `ALL_REVC_RUNTIME_INTEGRATION ok=true`
  including `hud.script_blip_bridge_sync` and `hud.script_blip_bridge_clear`.
- Purity boundary (`verify.py::check_boundary`): all 5 checks pass
  (`revc_files_present=262`, no raw IO/kernel/caps, no host file reads, no
  shared mutable/threads, no placeholder modules).
- `tests_parity_modules.vi` -> `ALL_REVC_PARITY_MODULE_TESTS ok=true`.
- `run_freeroam.py` -> `exit=0`, **76/76 PASS** including
  `runtime.hud_draw_ex_radar_tiles_icons_wired`,
  `runtime.freeroam_hud_authentic_assets_log`,
  `gameplay.golden_hash :: obs=3887357173 exp=3887357173`, all boundary checks
  and frame nonblank checks; rendered freeroam frames stayed at baseline
  nonbg/color counts (50330/20085, 43724/15103, 41020/15445, 46497/16527).
- Quick-launch play smoke: `python3 .../run_play.py --headless --max-presents 4
  --quick-launch ocean-beach` -> `ALL_REVC_PLAY ok=true`, spawn/collision
  unchanged, `play_first_frame pixels=58026` (unchanged), `status=0`;
  `tris=43154` vs pre-change `43130` (+24) is the official `DrawRadarMask`
  4 transparent 8-vertex trifans (24 triangles) now emitted before tiles;
  destination pixels unchanged.

## Verification results (final)

Freeroam:
```
wrote .../vine-city/experiments/revc-slice/out/freeroam_verification.json ok=True (76/76)
PASS gameplay.golden_hash :: obs=3887357173 exp=3887357173
PASS runtime.hud_draw_ex_radar_tiles_icons_wired
PASS runtime.freeroam_hud_authentic_assets_log
```
Sequential targets:
```
ALL_REVC_HUD_TESTS ok=true
ALL_REVC_HUD_ASSET_TESTS ok=true
ALL_RFX_TESTS ok=true
ALL_REVC_PARITY_WEAPONS_OBJECTS ok=true
ALL_REVC_RUNTIME_INTEGRATION ok=true
ALL_REVC_PARITY_MODULE_TESTS ok=true
```
`git diff --check` on source/test edits clean (tracked generated `out/`
snapshots restored after test runs). Purity boundary checks 5/5 PASS.

Quick-launch play:
```
play_spawn preset=ocean-beach player=(485.0,-115.0,9.52950859) ...
play_first_frame pixels=58026 tris=43154 vis=84 status=0
play_end ticks=4 frames=4 ... in_vehicle=false ...
ALL_REVC_PLAY ok=true
```
The only reflected delta is `tris 43130 -> 43154` from the official transparent
`DrawRadarMask` geometry; pixels/status/spawn/golden gameplay hash unchanged.
