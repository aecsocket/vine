# REVC Free-Roam HUD (V0)

Status: **implemented and verified** on branch `exp/revc-port`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-port`).

Owned files:
- `vine-city/revc/renderer/hud.vi`
- `vine-city/experiments/revc-slice/tests_hud.vi`
- `slop/REVC_FREEROAM_HUD.md`

Related notes: [REVC_FREEROAM.md](REVC_FREEROAM.md) (workstream tracker),
[REVC_VERTICAL_SLICE.md](REVC_VERTICAL_SLICE.md),
[LIBRW_RENDER.md](LIBRW_RENDER.md), [LIBRW_SCENE.md](LIBRW_SCENE.md).

## Public API (`vine-city/revc/renderer/hud.vi`)

Library boundary is preserved: no `&IO`, no file paths, no globals, no host
rendering. Assets arrive as decoded buffers/values; drawing goes through
`#librw::immediate` / `#librw::render::Device`.

- `HudAssets` (`pub struct*`) — retained `hud`/`fonts` `TextureSet`s plus
  counts/flags (`hud_count`, `fonts_count`, `loaded_ok`, `has_radar_disc`,
  `has_radar_centre`, `has_radar_north`, `has_arrow`, `has_fist`, `has_font1`,
  `has_font2`) and cached real textures with clamp addressing + HUD filtering
  (`radar_disc`, `radar_centre`, `radar_north`, `arrow`, `fist`, `font1`,
  `font2`).
- `hud_assets_load_from_buffers(&hud_txd: &Buffer, hud_len: N32,
  &fonts_txd: &Buffer, fonts_len: N32) -> HudAssets` — decodes the real loose
  `models/hud.txd` + `models/fonts.txd` through
  `#librw::scene::load_txd_textures` and finds the named sprites/fonts.
- `hud_assets_from_sets(hud: TextureSet, fonts: TextureSet) -> HudAssets` —
  integration hook for capability-loaded `TextureSet`s.
- `HudState` (`pub struct*`) — plain explicit state (no dependency on
  concurrent `ped`/`weapon` modules):
  `health: F32`, `armor: F32`, `money: I32`, `hours: N32`, `minutes: N32`,
  `weapon_type: N32`, `ammo_clip: N32`, `ammo_reserve: N32`, `wanted: N32`,
  `radar_x: F32`, `radar_y: F32`, `radar_heading: F32`, `aiming: Bool`,
  `show_radar: Bool`, `show_blip: Bool`, `show_hud: Bool`.
  - `weapon_type` follows reVC `eWeaponType` numbering (`0` unarmed, `17`
    pistol, `29` M4 ...). Firearms (`17..38`) show ammo/crosshair policy;
    melee/unarmed hide crosshair.
  - `radar_x`/`radar_y` are target/waypoint blip world deltas from the player
    in radar-range units (x east, y north), rotated by `radar_heading`,
    clamped to the rim and gated by `show_blip`.
  - `radar_heading` is radians, 0 = north/up, positive turns left (reVC
    `CPlaceable` heading convention).
- `hud_state_default() -> HudState` — healthy unarmed player, noon, radar on.
- `hud_screen_scale(height: N32) -> F32` — uniform `height / 480` scale.
- `HudRect` + `hud_radar_rect(width, height)` + `hud_weapon_icon_rect(width,
  height)` — layout helpers (same anchors used by tests).
- `hud_format_clock(hours, minutes) -> String` — `HH:MM` (`%02d:%02d`,
  modulo 24/60).
- `hud_format_money(money: I32) -> String` — reVC `$%08d` style (`$00012345`,
  negative `$-0000123`).
- `hud_draw(&dev: &render::Device, &color: &Buffer, &depth: &Buffer,
  &stencil: &Buffer, &assets: &HudAssets, &state: &HudState, width: N32,
  height: N32) -> N32` — draws all elements (if `show_hud`), returns `0`.

Render-state contract: `hud_draw` saves the incoming `render::RenderState` and
restores it at exit. While drawing it sets `ZTEST=0`, `ZWRITE=0`,
`CULL_NONE`, `FOG=0`, `STENCIL=0`, `ALPHATEST=0`, `VERTEXALPHA=1`,
`BLENDENABLE=1`, `SRCALPHA`/`INVSRCALPHA`, smooth shading, texture `None`.
Textured draws use clamped textures (`ADDRESS_CLAMP`), nearest filtering for
font atlases/radardisc, linear for small markers/arrow/fist.

## Real asset findings (`hud.txd`, `fonts.txd`)

Decoded with `#librw::scene::load_txd_textures` (all `decode_ok=true`):
- `hud.txd`: **48 textures**, including the 5 used:
  - `radardisc` 128x128, mask `radardiscm`, smooth alpha (pink/white ring;
    transparent center).
  - `radar_centre` 16x16, mask `radar_centre_mask` (player centre pointer).
  - `radar_north` 16x16, mask `radar_north_mask` (N marker).
  - `arrow` 32x32, mask `arrowA` (pink blip/arrow).
  - `fist` 64x64, mask `fistA` (unarmed weapon icon).
  - Other HUD sprites present: weapon sights (`sitesniper`, `siteM16`,
    `sitelaser`, `siterocket`, `laserdot`, `viewfinder_128`), radio/contact
    blips, mission blips, `radar_strip`, `radar_save`, `hardware`, `gun`,
    `R*` logos. **No** health/armor/money/clock sprites and **no** weapon
    icons other than `fist` are in loose `hud.txd`.
- `fonts.txd`: **2 textures**, `font1` 512x512 and `font2` 512x512 (C4444,
  smooth alpha). Layout is reVC's 16-column atlas with 32x40 glyph cells:
  `u = (glyph % 16) / 16`, `v = (glyph / 16) / 12.8`; reVC `PrintChar` draws
  the cell at `32*scaleX` wide and `40*scaleY*0.5` high.
  - `FONT_HEADING` in reVC (`SetFontStyle` maps to style `FONT_STANDARD` +
    `bFontHalfTexture`) uses the lower Pricedown glyph bank of `font1` through
    `FindNewCharacter`: digits `0..9` -> glyphs `144..153`, `:` -> `154`,
    `A..Z`/`a..z` -> `155..180`, `$` (code 4) -> glyph `93`, heart `{`
    (code 91) -> glyph `91`, shield `<` (code 28) -> glyph `28`,
    wanted star `>`/code 30 in standard font1 -> glyph cell 30.
  - Non-proportional heading advance is reVC `Size[1][209] = 20` units *
    `scaleX`; `FONT_STANDARD` ammo uses proportional EFIGS width table for
    the subset (`space`, punctuation, digits, `A..Z`).
  - `font2` is loaded/reported but not currently drawn; `font1` supplies both
    heading (half-texture) and standard ammo/label text.

### Asset fallbacks / absent assets
- **Radar map tiles**: real VC map tiles `radar00..radar63` exist inside
  `models/gta3.img` (not loose files and not passed to this HUD API). Fallback:
  dark filled circle + faint cardinal cross + real `radardisc` ring, real
  rotated `radar_centre` player pointer, real `radar_north` marker rotated
  with heading, and real `arrow` target blip clamped inside the disc.
- **Health/armor icons**: real VC icons are actually glyphs in `font1`
  (heart and shield) rather than sprites; uses those real glyphs + numeric
  values, plus slim pink/gray health/armor bars under the top-right cluster.
- **Weapon icons**: only `fist` is in `hud.txd`; other weapon icons live in
  per-model TXDs inside `gta3.img`. Unarmed (`weapon_type == 0`) draws the real
  `fist` texture. Other types draw a coloured silhouette + short weapon name
  fitted inside the reVC 64x64 icon box. Ammo shows `clip-reserve` in pink
  `font1` standard text with black drop shadow.
- **Text if fonts missing**: `loaded_ok` becomes false and text drawing is
  skipped (placeholder white 1x1 textures substituted for missing sprites).
  Real `fonts.txd` is required for text; no VGA `Charset` fallback is wired.

## Layout / scaling

Uses reVC `PROPER_SCALING` semantics: uniform `s = height / 480` (not
anisotropic stretch), anchors from the virtual 640x480 HUD with right edge
`W - a*s` and bottom edge `H - a*s`. Radii/glyphs use `*s`. This matches reVC
anchors:
- Radar: `(40, 40)` from left/bottom, 82x82 (`FIX_RADAR` square).
- Clock: right-111, y=22.
- Money: right-110, y=43, `$%08d`.
- Health: value right-110 + heart icon right-164, y=65.
- Armor: value right-182 + shield icon right-234, y=65.
- Wanted: 6 stars at y=87, right-110 with 23 spacing (active cyan, inactive
  dark blue).
- Health/armor bars (our visual supplement): health bar `W-210s..W-110s`,
  armor bar `W-282s..W-182s`, y=112s, height 6s (placed below the text/ammo
  cluster because placing under the numbers overlapped Pricedown ink).
- Weapon icon: reVC box `(W-99s, 27s)-(W-35s, 91s)` (64x64); ammo centered
  under icon at y=92s (`scaleX=0.5s`, `scaleY=0.8s`).
- Crosshair: screen centre, arm `11s` (min 1px thickness), white arms with
  black outline + centre dot; drawn only when `aiming and weapon_type in 17..38`.

Verified visually at 640x360, 480x270 (2x preview) and 1280x720: text/icons
stay readable and proportional, radar stays bottom-left, weapon/ammo stays
top-right without overlaps.

## Alternatives considered (all options)

1. **Text: real `fonts.txd` glyph atlas (selected)**
   - Pros: authentic VC Pricedown HUD (money/health/armor/clock) + real heart,
     shield, dollar, wanted-star glyphs; uses real provided font TXD; tinted
     via vertex colour; works at all scales.
   - Costs: must port `FindNewCharacter` and width/anchor mapping; nearest
     filtering needed for crisp glyphs; glyph cell/anchor math documented
     above.
2. **Text: immediate `Charset` VGA bitmap font**
   - Pros: built into `#librw::immediate`, simple `Charset::create/print`,
     whole ASCII range.
   - Why rejected: not Vice City appearance (different font and baked colours
     require one texture per colour); ignores provided real `fonts.txd`.
     Still a possible future fallback if fonts TXD is unavailable.
3. **Text: custom procedural 5x7/bitmap font**
   - Rejected: extra data and non-authentic; lower visual grade than real
     assets.
4. **Health/armor: real icons + numbers (selected) + bars**
   - VC actually renders heart/shield as Pricedown glyphs from font1; we keep
     those real glyphs/numbers and add colored bars below the cluster.
   - Alternatives rejected/not needed: bars only (loses authentic HUD look),
     sprites from `hud.txd` (they do not exist), drawing raw numbers only.
   - Note: bars were first placed at y=78s under the numbers but inspection of
     font1 ink bboxes (rows 7..31 of 40px cell) showed overlap; moved to
     y=112s below wanted/ammo.
5. **Radar: disc + blips fallback (selected)**
   - Pros: uses real `radardisc`/`radar_centre`/`radar_north`/`arrow`,
     deterministic and works with the loose-asset contract; gives player
     heading pointer, north marker, target blip and dark disc backing.
   - Limitation: no real city map geometry because `radar00..63` are inside
     `gta3.img`. Alternative considered: full `CRadar::DrawMap()` with 8x8
     tile streaming/clipping/masking `Radar.cpp` port — deferred until map
     tiles are exposed as assets/capability; would need polygon clipping,
     streaming requests and tile masking. Other rejected alternatives:
     procedural fake road grid (misleading), omitting map backdrop (ring-only
     looks empty/transparent).
6. **Weapon icon: real `fist` + fallback silhouette/label (selected)**
   - Alternatives considered: extract per-weapon model TXDs/icons from
     `gta3.img` (future capability extension; not in loose assets), always use
     `fist` texture (misleading), icon-only colored square (less informative).
     Selected fallback draws a gun silhouette + fitted short name + real
     `fist` when unarmed.
7. **Scaling/layout: reVC proper uniform `height/480` (selected)**
   - Alternatives: anisotropic `W/640, H/480` (stretches radar/text on 16:9),
     normalized percentage layout (hand positions drift from VC anchors),
     fixed 640x480 only (not usable at 480x270/1280x720). Uniform scaling with
     right/bottom anchors preserves anchors and readable text at all tested
     resolutions.
8. **Crosshair: procedural small cross (selected)**
   - Alternatives: real `siteM16`/`sitesniper` 128x128 sight sprite (used only
     for specific camera modes in reVC; too large/complex for free-roam
     third-person crosshair), `laserdot` only (dot without cross), unarmed
     procedural. Selected small white/black cross center with firearm/aiming
     gate.
9. **Wanted stars: `font1` star glyph cell 30 (selected)**
   - Alternative: procedural 5-point stars; rejected because real atlas
     already contains star glyph used by reVC; six slots always laid out
     active cyan / inactive dark blue.
10. **State contract: plain `HudState` (selected)**
    - Alternative: take `&CPlayerPed`/`&CWeapon` directly (couples HUD to
      concurrently-edited modules, makes tests brittle); adapter should map
      player/weapon/clock/radar fields into `HudState`.
11. **API asset source: buffers + TextureSet hooks (selected)**
    - `hud_assets_load_from_buffers` for headless tests (`Buffer::from_file`)
      and `hud_assets_from_sets` for future Asset-capability TXD loading.
    - Alternative: HUD loads files itself (violates library boundary).

## Verification

Command (exact required command, run from worktree root):

```sh
./target/release/hivm vine-city/experiments/revc-slice/tests_hud.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
```

Result: exit 0, `ALL_REVC_HUD_TESTS ok=true`.

Checks emitted (all `ok=true`):
- Assets: `hud_count=48`, `fonts_count=2`, all 7 required textures/fonts
  present, real dimensions 128x128/64x64/512x512, money/clock format oracles.
- Per resolution 640x360, 480x270, 1280x720: radar disc region non-bg + pink
  ring + bright center marker; clock blue text; money green text; health
  icon/number/bar; armor icon/number/bar; bar fill pixels; wanted stars;
  weapon fallback icon; ammo pink text; crosshair white center; clean top-left
  corner.
- `draw.restores_device_state`: device state restored after `hud_draw`.
- `hidden.no_pixels`: `show_hud=false` leaves every pixel untouched.
- `show_radar_false`, `radar_blip_toggle` (blip removal changes radar hash
  while ring remains).
- `unarmed.fist_icon_real` (real `fist` pixels), `unarmed.no_crosshair`,
  `unarmed.no_ammo`.
- `clock_differs_between_states`: 12:34 vs 03:07 changes clock region hash
  while radar region hash stays identical.
- `deterministic_repeated_render`: repeated 640x360 render hashes equal
  (`hash=15138585940584535651`).

Frame hashes (sampled stride): 640x360 `15138585940584535651`, 480x270
`6881575582123599671`, 1280x720 `8531629189455436260` (stride 6).

PPM evidence (written by test):
- `vine-city/experiments/revc-slice/out/hud_test_640x360.ppm`
- `vine-city/experiments/revc-slice/out/hud_test_480x270.ppm`
- `vine-city/experiments/revc-slice/out/hud_test_1280x720.ppm`
- `vine-city/experiments/revc-slice/out/hud_test_unarmed_640x360.ppm`
- `vine-city/experiments/revc-slice/out/hud_test_clock2_640x360.ppm`
- `vine-city/experiments/revc-slice/out/hud_test_hidden_640x360.ppm`

## Limitations / next work
- Real radar map tiles (`radar00..63` in `gta3.img`) and full `Radar.cpp`
  tile streaming/clipping/masking are not integrated; current V0 is disc +
  north + player pointer + single target blip.
- Only `fist` real weapon icon is available in loose `hud.txd`; other weapon
  icons are fallback silhouettes/labels unless per-model TXDs/icons are loaded
  (possible extension: optional weapon icon `TextureSet` or reuse of real
  `models/...` TXD via Asset capability).
- No HUD fades, help messages, big messages, zone/vehicle names, on-screen
  timers, radio name, pager, or flash animations; wanted stars are static
  active/inactive per state.
- Radar blip is one target; no entity blip pool, no blip icons (gun/spray/
  save), no radar range speed scaling.
- Crosshair is a small procedural cross, not reVC's camera-mode sniper/M16
  sight sprites; gated to aiming + firearm type range.
- Text uses the ASCII subset needed by HUD labels/ammo and heading mapping;
  no extended accented glyphs or string tokens (`~...~`) support.
- If `fonts.txd` or required sprites are absent, `loaded_ok=false` and HUD
  skips text/missing components (placeholder textures); no `Charset` fallback
  implemented.
- PPMs are evidence artifacts; PNG/video conversion/integration into slice
  frames belongs to the main integration workstream.
