# REVC_PARITY_FIX_HUD — HUD/radar/MBlur parity fixes (C-3, C-4, H-12, M-2)

**Worktree:** `worktrees/vine-city/exp-revc-fix-hud`
**Branch:** `exp/revc-fix-hud` (based on `exp/revc-parity` @ `6e75a34e`)
**Date:** 2026-12-27
**Scope:** `vine-city/revc/renderer/{hud,radar,m_blur}.vi`,
`vine-city/experiments/revc-slice/tests_hud.vi`, new
`tests_hud_assets.vi`. `play.vi`/`freeroam.vi` and other rubric modules were
not edited (owned by the runtime integration agent).

References compared: reVC `renderer/Hud.cpp` (219-405, 446-523, 515-620,
1060-1083, 1979-2085), `core/Radar.cpp` (DrawMap/DrawRadarMap/
DrawRadarSection/DrawBlips/Draw*Blip/transforms/LimitRadarPoint/
CalculateBlipAlpha/GetTextureCorners/ClipRadarPoly/range+colour helpers),
`renderer/MBlur.cpp` (560-581), `core/config.h` (`ASPECT_RATIO_SCALE`,
`PROPER_SCALING`, `FIX_RADAR`), `weapon.dat` (AmmoAmount/slot defaults), and
retail `references/gtavc/models/gta3.img` (radar00..63.txd, colt45.txd).
Cross-links: `REVC_PARITY_AUDIT.md`, `REVC_FREEROAM_HUD.md`,
`REVC_PLAY_HUD_ANIM.md`, `REVC_PARITY_RENDERER_FX.md`.

Base `6e75a34e` already removed `draw_energy_bars` and added
`no_energy_bars`; that work was preserved (no bars reintroduced).

## Finding-by-finding fixes

### C-3 — authentic HUD behavior (`renderer/hud.vi`)

- **Invented weapon fallback removed.** Deleted
  `draw_weapon_fallback_icon` (bordered box, gun silhouette, short-name label)
  and `weapon_short_name`. Weapon icon now follows `Hud.cpp:481-523`:
  - unarmed (`weapon_type == 0`) draws the real `fist` HUD sprite (reVC
    `m_nModelId <= 0` -> `Sprites[WeaponType]`);
  - any weapon with a supplied texture draws that real texture at the exact
    `(right-99,27)-(right-35,91)` rect;
  - otherwise nothing is drawn (matching nil `weaponTxd`/`weaponIcon`).
  - `HudAssets` gained explicit optional weapon-icon storage:
    `weapon_icons: Array[Option[render::Texture]]` (per eWeaponType),
    `has_weapon_icon`, `weapon_icon_type`, `weapon_icon`, plus
    `hud_assets_set_weapon_icon` / `hud_assets_clear_weapon_icon`.
- **Health/armor reference flash/fade/gating.**
  - `HudExtraState` carries `frame_counter` (FRAMECOUNTER), `time_ms`,
    `time_step_ms`, `item_to_flash`, `time_last_health_loss`,
    `time_last_armour_loss`, and the four `HudFade` state machines
    (`energy/score/weapon/wanted`).
  - Pure helpers implement the exact gates:
    - health number visible iff `(item!=HEALTH && health>=10) || (FRAME&8)`;
    - heart/shield icon additionally requires `!lastLoss || time > last+2000
      || FRAME&4`;
    - armor number requires `(item!=ARMOUR || FRAME&8) && armor > 1.0`;
    - `hud_radar_visible` implements the `ITEM_RADAR && FRAME&8` window;
    - `hud_format_health`/`hud_format_armour` use `sprintf("%03d",
      int32(v+0.5))` semantics (no clamp, signed padding);
    - `hud_fade_draw_state` ports `CHud::DrawFadeState` (FADE_DISABLED default,
      START_FADE_OUT/FADING_IN/FADING_OUT/FADED_OUT, force-fade-in and >10s
      transition to 3s fade-out).
  - `draw_top_right` uses these helpers and fade states for money/score,
    health/armor, wanted, weapon/ammo; health/armor color alpha stays 255 as
    in the reference, with the fade state only gating visibility.
- **Ammo reference formatting/gating.**
  - `hud_format_ammo_text(weapon_type, ammo_in_clip, ammo_total,
    ammo_amount)` implements `Hud.cpp:446-475`: `AmmoAmount<=1 || >=1000` ->
    `"%d"` TotalAmmo; flamethrower divides clip and reserve by 10; otherwise
    `Ammo = Min(TotalAmmo-AmmoInClip, 9999)`, `Clip = AmmoInClip`, formatted
    `"{Ammo}-{Clip}"`.
  - `hud_ammo_draw_allowed` implements the `Hud.cpp:534-541` gate:
    `Min(9999, TotalAmmo-AmmoInClip) != 9999 && !frenzy && weaponSlot > 1 &&
    weaponType != DETONATOR`.
  - Default AmmoAmount/slot tables match Vice City `weapon.dat`
    (`hud_weapon_ammo_amount`, `hud_weapon_slot`); `HudExtraState` can override
    them for runtime `CWeaponInfo` values. `HudState.ammo_clip` is
    AmmoInClip and `HudState.ammo_reserve` is reserve ammo; the draw computes
    `TotalAmmo = clip + reserve` (matching existing `play.vi`/`freeroam.vi`
    adapters). Ammo text is centered at reference `right-66, y=90` with
    `(0.5s,0.8s)` scale.
- **Crosshair reference decision/asset sprites.**
  - Removed the four-arm procedural rectangle crosshair entirely.
  - `HudAimState` gives explicit camera mode, `Using3rdPersonMouseCam`,
    look-behind/garage, ped entering/carjack, player-present, 3rd-person
    chair mults, and laser-dot state.
  - `hud_crosshair_decision(weapon_type, &aim)` is a pure port of
    `Hud.cpp:219-405`: sniper/rocket/M16/helicannon/camera modes with
    non-melee gate; runabout direct PC modes; 3rd-person mouse and
    `MODE_1STPERSON_RUNABOUT` with colt45..ruger/M60/minigun/flamethrower
    gating; viewfinder sets `hides_hud`.
  - Real `hud.txd` sight sprites are decoded into `HudAssets`
    (`sitesniper`, `siteM16`, `sitelaser`, `siterocket`, `laserdot`,
    `viewfinder_128`) and drawn with the reference rects/UVs/additive rocket
    blend/quadrant sights/sprite brightness oscillation. Missing sprites draw
    nothing.
  - Default compatibility `hud_draw` uses `MODE_FOLLOWPED` without
    3rd-person mouse, so legacy `HudState.aiming` no longer invents a
    crosshair.
- **Compatibility/API:** `HudState` fields and `hud_draw` signature are
  unchanged (existing `HudState({...})` constructors in `play.vi`,
  `freeroam.vi`, `bench.vi` keep compiling). Full reference inputs use
  `hud_draw_ex(&dev,&color,&depth,&stencil,&assets,&state,&extra,&aim,&radar,
  &tiles,w,h)`. `hud_draw` constructs defaults and delegates to `hud_draw_ex`.

### C-4 — radar parity (`renderer/radar.vi`)

- **Removed invented dark disc + cardinal grid.** No procedural circle/grid
  is drawn. When no map tiles/disc are supplied nothing appears.
- **Reference radar pipeline ported:**
  - constants (`RADAR_MIN/MAX`, 8x8 500-unit tiles, min/max range 120/350,
    speed 0.3/0.9, FIX_RADAR 82x82 at 40px margins);
  - `radar_transform_world_to_radar(_sc)`,
    `radar_transform_radar_to_world(_sc)`, `radar_transform_radar_to_screen`
    with VC `SCREEN_SCALE_X` aspect cancellation (`a*H/480` for AR_AUTO) and
    `SCREEN_SCALE_FROM_BOTTOM`;
  - `radar_limit_point` (returns pre-clamp distance),
    `radar_calculate_blip_alpha`, `radar_trace_colour`;
  - `radar_get_texture_corners`, `radar_tile_texcoord`,
    `radar_origin_tile_indices`, `radar_clip_polygon` (4-plane convex clip to
    [-1,1]^2);
  - `radar_range_for_speed`;
  - `draw_radar_map` draws the 9 reference tile sections in order, each with
    the tile texture linear-filtered/clamped, transformed/clipped/UV-mapped;
  - `radar_disc_rect` grows the radar rect by 6s (FIX_BUGS) with black shadow
    offset +2s then white `radardisc` ring;
  - north marker = world `(origin.x, origin.y + sqrt2*range)` -> radar ->
    clamp -> screen; centre sprite uses reference rotating sprite formula
    (`player_heading - (PI + camera_forward_heading)` or topdown);
  - four-pass `CRadar::DrawBlips` ordering (property/phone -> save/hardware/
    spray/gun -> remaining entity -> remaining coord/contact), display and
    short-range gating, generic `ShowRadarTraceWithHeight` triangle/square
    shapes, icon sprites/arrow blip, colour/alpha.
- **Explicit pure tile/state API:**
  - `RadarTiles` (`radar_tiles_new`, `radar_tiles_set`, `radar_tiles_get`,
    `radar_tiles_count`, `radar_tiles_load_tile`).
  - `radar_tiles_load_from_img` is a pure `ByteSource` integration hook that
    extracts/decodes all 64 `radarNN.txd` tiles from a caller-provided IMG
    archive; verified against real `references/gtavc/models/gta3.img`
    (64 tiles, 128x128).
  - `RadarState`, `RadarBlip` (`radar_state_new`, `radar_blip_new`,
    `radar_blip_default`) carry origin/range/heading/cardinal flags/blip pool;
    `draw_radar_ex` takes explicit tiles/state/radar mode; legacy `draw_radar`
    remains as a no-tile compatibility wrapper (no invented fallback).
- **Tests:** synthetic 4-quadrant map render, no-tile/no-disc blank render,
  blip transform+draw pixel test, transform/round-trip/limit/alpha/range/tile
  corner/texcoord/indices/clipping/colour math, plus real 64-tile decode test.

### H-12 — tests (`experiments/revc-slice/tests_hud.vi` + `tests_hud_assets.vi`)

Removed assertions that locked in invented behavior:
- deleted dark-disc/rim/centre count expectations and replaced with radar
  tile/blip tests and blank-without-tiles check;
- removed fallback weapon bright/pink pixel expectation; now asserts
  `no_fallback_weapon_icon` (empty icon rect without texture) and draws a
  supplied synthetic icon only for the matching weapon type;
- removed white procedural crosshair expectation; now asserts
  `no_invented_crosshair` for default follow-ped aim and tests textured
  sniper sight + viewfinder hide-HUD;
- updated ammo checks to reference formatting/order/gating matrix.

Added reference-derived tests:
- `test_formatting`, `test_ammo` (normal, capacity<=1/>=1000, flamethrower,
  9999 clamp/boundary, frenzy, low slots, detonator vs detonate-grenade,
  weapon table), `test_health_armor` (flash windows, low-health, icon blink,
  armor >1, rounding/padding, radar flash, full `HudFade` transitions),
  `test_crosshair_matrix` (sniper/rocket/M16/helicannon/camera/1st-person/
  runabout/3rd-person mouse/look-behind/garage/entering/player/weapon matrix),
  `test_radar_math`, `test_m_blur_masks`, `test_hud_states` (pixel flash gates,
  per-weapon icon positive/negative, textured sight, viewfinder hide),
  `test_radar_draw` (synthetic tiles/blip/blank).
- Kept state-restore, hidden/no-pixels, show_radar toggle, blip toggle,
  unarmed fist/no ammo/no crosshair, clock-differs, determinism and
  per-resolution 640x360/480x270/1280x720 region checks.
- New `tests_hud_assets.vi` loads all 64 real radar tiles through
  `radar_tiles_load_from_img` and decodes real `colt45.txd` (64x64 icon).

### M-2 — MBlur masks (`renderer/m_blur.vi`)

- Added `blur_screen_scale_x` (VC `SCREEN_SCALE_X` with AR_AUTO aspect
  cancellation), `blur_screen_scale_y`, `blur_screen_scale_from_bottom`.
- `blur_add_render_fx` now matches `MBlur.cpp:569-581` per-axis quirks
  exactly:
  - radar: raw `x1=40.0`, `x2=40 + SCREEN_SCALE_X(94)` (not `40*s` x1),
    y from bottom `116` and `116-76=40`;
  - top-right HUD: raw `x1=400.0`, raw `y2=90.0` (not scaled);
  - vehicle/zone: raw `y1=350.0` (not scaled), `x1=SCREEN_WIDTH/2`.
- Tests cover 640x480, 1280x720 and 800x600 with distinguishing probes that
  fail the old all-`s` scaling (`raw radar x1`, `raw top-right x1/y2`, raw
  vehicle/zone y1), plus helper value checks.

## Alternatives considered (all options)

### HUD weapon icon
1. **Supplied per-weapon texture lookup (selected):** caller extracts/decodes
   model TXD (`colt45.txd` etc.); HUD draws only if present; unarmed uses real
   `fist`. Unlocks authentic icons without host IO in `revc`.
2. **Keep procedural fallback silhouette/label:** rejected as invented output;
   tests used to lock it in.
3. **Load model TXDs inside `hud.vi`:** rejected; would violate pure library
   boundary (no host paths/Asset capability in `revc`).
4. **Always use `fist`/generic icon:** rejected as misleading.

### HUD health/armor/flash/fade
1. **Separate `HudExtraState` + pure helpers (selected):** preserves
   `HudState` literal compatibility in `play.vi`/`freeroam.vi`, exposes exact
   FRAMECOUNTER/flash/fade/timer inputs.
2. **Add fields directly to `HudState`:** rejected because external
   `HudState({...})` constructors would break (strict field literal
   construction).
3. **Keep always-drawn clamped numeric HUD + bars:** rejected; bars already
   removed, and clamp/gating mismatched `Hud.cpp`.
4. **Only implement pixel gate without fade state:** rejected; reference
   `DrawFadeState` transition logic was specified, so it is ported/tested.

### HUD ammo
1. **Pure format + gate helpers using VC weapon.dat default table with
   optional overrides (selected):** testable without wiring `WeaponDB`;
   matches reference strings/edge cases.
2. **Take `&WeaponDB` in `hud_draw`:** rejected; would add coupling/API break
   and external constructors; overrides in `HudExtraState` cover runtime info.
3. **Show `clip-reserve` as before:** rejected; wrong order/limits/special
   cases.

### HUD crosshair
1. **Decision helper + real textured `hud.txd` sights (selected):** exact
   camera/weapon gating, no invented geometry; default compatibility path
   draws none.
2. **Procedural rectangle crosshair:** rejected; removed from code/tests.
3. **Add camera mode to `HudState`:** rejected (literal constructor break);
   `HudAimState` carries it explicitly instead.
4. **Untextured white sight quads:** rejected; missing sight sprite draws
   nothing.

### Radar rendering
1. **Real VC tile pipeline + `RadarTiles` + IMG hook (selected):** matches
   `CRadar::DrawMap`/`ClipRadarPoly`/transforms; verified with synthetic quad
   render and all 64 real tiles.
2. **Keep dark disc/grid fallback:** rejected as invented output; removed.
3. **Procedural fake road grid or transparent-only radar:** rejected
   (misleading/empty vs reference); when tiles absent nothing map-like is
   invented (disc/cardinals/blips still draw if enabled).
4. **Synthetic tile unit test only, defer IMG hook:** rejected; pure
   `ByteSource` hook was easy and real tiles exist in `gta3.img`.
5. **Loudly load tile TXDs inside `revc` via Asset capability:** rejected
   (boundary); generic `ByteSource` keeps `revc` pure.
6. **Full named radar icon sprite table in `HudAssets`:** deferred; caller
   supplies optional `RadarBlip.icon` per blip; `arrow` (RADAR_SPRITE_MAP_HERE)
   is built in. Generic blips draw reference colour/height shapes.
7. **Implement `DrawRadarMask` literally:** reference LIBRW path draws
   alpha-zero vertices with SRCALPHA/INVSRCALPHA (no visible mask effect);
   map clipping to [-1,1]^2 (`ClipRadarPoly`) and radardisc draw are ported,
   mask left out (documented below).

### MBlur masks
1. **Per-axis helpers + raw reference thresholds (selected):** matches the
   reference quirks; tests catch old uniform scaling regressions.
2. **Fix aspect-ratio scaling intentionally (cleaner):** tempting but not
   parity; reference has explicit TODO/quirks; rejected for this parity pass.
3. **Only adjust top-right y and leave radar x:** rejected; misses raw x1=40
   and raw vehicle/zone y=350 differences.

## Deferred / asset caveats and integration wiring

- **`play.vi` / `freeroam.vi` untouched** (owned by integration agent):
  - they still call `hud_draw` and construct `HudState` literals unchanged;
  - they get authentic no-bars/no-fallback/no-procedural-crosshair output,
    but to see full parity they need to call `hud_draw_ex` with:
    - `RadarTiles` populated via `radar_tiles_load_from_img(&img_asset,
      &idx, &tiles)`;
    - a `RadarState` built from player world origin, `radar_range_for_speed`,
      camera/player heading and blip descriptors;
    - real per-weapon icons loaded from model TXDs and registered with
      `hud_assets_set_weapon_icon(&assets, wt, tex)`;
    - `HudAimState` from active camera mode / 3rd-person-mouse / ped state;
    - `HudExtraState` from `CTimer` frame counter/time/step, `CHud`
      `m_ItemToFlash`, last health/armour loss times, and persistent fades.
  - `hud_draw` does not load tiles itself (no host IO), so its radar draws the
    real disc/cardinals/blip without the map layer. No dark disc/grid fallback.
- **Radar deferred items:** `DrawRadarMask` (no-op in LIBRW alpha path),
  stadium gray-tile path, menu-map active transforms/legends/waypoint
  animations, entity pool lookup (caller passes live `RadarBlip` descriptors),
  mission gating for contact points, named mission/radio icon textures beyond
  `arrow` (caller supplies `RadarBlip.icon`), reference down-triangle 4-vertex
  tip vs our triangle approximation (same geometry class/size).
- **HUD deferred items (unchanged scope):** help/zone/vehicle/big messages,
  pager, on-screen timers/counters, radio name, replay/wide-screen gating,
  full wanted min-level flash colour/last-change timing, non-EFIGS fonts,
  HUD scale aspect preferences (AR_AUTO used as in existing layout).
- **Standalone kernel HUD asset decode quirk:** minimal standalone scripts
  that only call `hud_assets_load_from_buffers` and exit can hit the known
  latent Vine net-cycle runtime message (reproduced identically with the
  base `hud.vi`); `tests_hud.vi` exercises the full render path and exits 0,
  and `tests_hud_assets.vi` intentionally tests real IMG tile/weapon-TXD
  extraction without constructing `HudAssets` in that minimal script.

## Verification

Commands run from worktree root:

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm

./target/release/hivm vine-city/experiments/revc-slice/tests_hud.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# ALL_REVC_HUD_TESTS ok=true
# frame hashes: 640x360=11859414698310397775,
# 480x270=7952462662215165744, 1280x720=17553194897840830544

./target/release/hivm vine-city/experiments/revc-slice/tests_parity_modules.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# ALL_REVC_PARITY_MODULE_TESTS ok=true

./target/release/hivm vine-city/experiments/revc-slice/tests_parity_renderer_fx.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# ALL_RFX_TESTS ok=true

./target/release/hivm vine-city/experiments/revc-slice/tests_assets.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless
# ALL_REVC_ASSET_TESTS ok=true

./target/release/hivm vine-city/experiments/revc-slice/tests_hud_assets.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless
# HUD_ASSET radar_tiles loaded=64 count=64
# HUD_ASSET radar_tile00 dims=128x128
# HUD_ASSET colt45 icon dims=64x64 found_name=true
# ALL_REVC_HUD_ASSET_TESTS ok=true
```

Boundary checks were executed by importing the checkers from
`experiments/revc-slice/verify.py` and `verify_freeroam.py`: all 5 boundary
assertions pass for both (`revc_files_present`, `no_raw_io_or_kernel_in_revc`,
`no_host_file_reads_in_revc`, `no_shared_mutable_or_threads`,
`no_placeholder_modules`). A `play.vi` headless quick-launch smoke was
started but did not finish within a 110s interpreter timeout during full-city
loading; `HudState`/`hud_draw` signatures and `HudAssets` loader API are
preserved and all library tests compile the full `revc` tree.
