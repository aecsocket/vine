# REVC_PARITY_FIX_HUD_WIRING — wire authentic HUD/radar assets into play/freeroam

**Worktree:** `/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-hud-wiring`
**Branch:** `exp/revc-fix-hud-wiring` (based on `exp/revc-parity` @ `f8bdfd02`)
**Date:** 2026-12-27
**Scope:** `vine-city/experiments/revc-play/{play.vi,runtime_bridge.vi,README.md}`,
`vine-city/experiments/revc-slice/{freeroam.vi,verify_freeroam.py,tests_runtime_integration.vi,README.md}`.
No library module under `vine-city/revc/**` or `vine-city/librw/**` was modified.
References read-only: reVC `renderer/Hud.cpp`, `core/Radar.cpp`, `weapons/WeaponInfo.cpp`,
`data/weapon.dat`, `data/default.ide`, retail `gta3.img` (`radar00..63.txd`, weapon model TXDs).
Cross-links: `REVC_PARITY_AUDIT.md` (C-3/C-4), `REVC_PARITY_FIX_HUD.md`,
`REVC_PARITY_FIX_RUNTIME.md`, `REVC_PLAY_HUD_ANIM.md`.

## What was wired

### Shared persistent HUD runtime (`runtime_bridge.vi`)

Added `HudRuntime` (experiment adapter, pure `revc`/`librw` APIs only) owning:

- `extra: HudExtraState` — persists `CHud` fade states (`energy/score/weapon/wanted`),
  `last_display_score/last_weapon_type/last_wanted`, `last_time_energy_lost`,
  `time_last_health_loss/time_last_armour_loss`, `sprite_brightness`, `radar_mode`,
  `ammo_amount`, `weapon_slot`, `item_to_flash` across frames.
- `aim: HudAimState` — camera-mode snapshot for `hud_crosshair_decision`.
- `radar: RadarState` — origin/range/heading/player-heading/topdown/blip pool.
- `tiles: RadarTiles` — 64 real `radarNN.txd` decoded tiles from `models/gta3.img`.
- Counters/diagnostics: `tiles_loaded`, `weapon_icons_loaded`, `has_colt45_icon`,
  `frames`, `last_radar_range`, previous health/armour for loss timestamps.

Helpers (no HUD/radar drawing logic reimplemented; library `hud_draw_ex` /
`hud_assets_set_weapon_icon` / `radar_range_for_speed` do the work):

- `hud_runtime_new(tiles, tiles_loaded)`: default reference `HudExtraState`
  (`FADE_DISABLED` operations, matching reVC build where `HUD_AUTO_FADE` is not
  defined), `HudAimState`, `RadarState`, tile set.
- `hud_runtime_load_weapon_icon` / `hud_runtime_load_weapon_icons`: resolves
  `WeaponDB` entry by `weapon_type` -> `WeaponInfo.model_id` -> `IdeDB` model
  (name + TXD slot) -> extracts `<txd>.txd` from `gta3.img` -> decodes the
  texture named after the model (`load_txd_textures_selected`) -> registers it
  with `hud_assets_set_weapon_icon(&assets, weapon_type, tex)`. This mirrors
  reVC `CWeaponInfo::m_nModelId` -> `CModelInfo` model/TXD slot ->
  `RwTexDictionaryFindNamedTexture(weaponModel->GetModelName())`.
- `hud_runtime_update`: each frame reads `Timer` frame counter/time/time step,
  current weapon `WeaponInfo.ammo`/`weapon_slot`, player health/armour (records
  loss timestamps only on actual decreases, same event points as
  `CPed::InflictDamage`), ported camera track mode (`MODE_FOLLOWPED` /
  `MODE_CAM_ON_A_STRING` / `MODE_FIXED`) + mouse-cam flag, and radar state:
  - origin = player eye/feet-ped position on foot, vehicle position in vehicle;
  - range = `radar_range_for_speed(has_vehicle, |vehicle.velocity|)` (120 on
    foot, 120..350 from 0.3..0.9 speed, 350 at >= 0.9);
  - `heading` and `camera_forward_heading` = ported camera forward heading
    (`CalculateCachedSinCos`/`DrawBlips` reference), separate `player_heading`
    = ped/vehicle heading for centre rotation; `topdown = false`;
  - `show_map/centre/north/blips = true`, **blips array stays empty** (the
    reference creates no player/vehicle radar trace; only script/mission/police
    traces, none wired yet — no invented blip).

### `play.vi` and `freeroam.vi`

- After `img::load_img_index` (`idx`) and `hud_assets` load:
  - `radar_tiles_new()` + `radar_tiles_load_from_img(&img_asset, &idx, &tiles)`
    (returns `64`, `radar_tiles_count == 64`; logged).
  - `hud_runtime_new(tiles, loaded)` then `hud_runtime_load_weapon_icons(...)`
    (20 VC firearm+camera icons including `colt45` 64x64 registered; logged).
  - `play_hud radar_tiles=64 count=64 weapon_icons=20 colt45_icon=true` and
    `freeroam_hud ...` log markers; freeroam also logs `freeroam_hud_runtime`
    at end.
- Every frame (startup frame + loop in play; every tick in freeroam) calls
  `hud_runtime_update` with live player/camera/timer/weapon state before render.
- `play_render_frame` / `free_roam_frame` now call `revc::renderer::hud::hud_draw_ex`
  with `&hud_rt.extra`, `&hud_rt.aim`, `&hud_rt.radar`, `&hud_rt.tiles`; no
  `hud_draw` call remains in play/freeroam. `HudState` construction/fields
  preserved (health/armour/money/clock/ammo/wanted/aiming/show flags).
- Ocean Beach spawn, collision, camera/animation/vehicle runtime paths and
  gameplay logic untouched. `slice.vi` untouched.

### Tests / verification scripts

- `tests_runtime_integration.vi` adds 6 checks (now 24 total):
  - load `hud.txd`/`fonts.txd`, load all 64 radar tiles, assert 64/count 64 and
    real dimensions; load 20 icons, assert `has_colt45_icon`, colt45 texture
    dims 64x64 and per-weapon registration map.
  - `hud_runtime_update` from real `Timer`/`PlayerPed`/mouse camera: frame
    1/time/step, colt45 ammo 17/slot 3, radar origin/range 120/heading match
    camera heading, `MODE_FOLLOWPED` mouse-cam crosshair decision
    (`HUD_CROSSHAIR_M16_MOUSE`) and empty blips.
  - render `hud_draw_ex` into a `render::Device` at 640x360 with real tiles +
    colt45 icon; assert radar region pixels > 200 (`radar_px=3782`) and icon
    region pixels > 20 (`icon_px=1961`).
  - damage timing (health/armour decreases timestamp) + vehicle radar map max
    range 350 at speed 0.9.
  - classic non-mouse follow-ped camera yields no crosshair (`HUD_CROSSHAIR_NONE`).
- `verify_freeroam.py`: added static wiring check
  `runtime.hud_draw_ex_radar_tiles_icons_wired` (play/freeroam call
  `hud_draw_ex`, `radar_tiles_load_from_img`, `hud_runtime_load_weapon_icons`,
  no legacy `hud_draw(`; bridge registers icons/range) and log check
  `runtime.freeroam_hud_authentic_assets_log` (`tiles=64`, `colt45_icon=true`,
  runtime `tiles=64 tiles_count=64`, `colt45=true`). Suite now 76/76.
- READMEs updated to describe authentic radar tiles/icons and remove the stale
  "fallback disc/grid" HUD limit.

## Asset / lifetime notes

- `radar_tiles_load_from_img` extracts each `radarNN.txd` into a fresh
  `Buffer`, decodes it (`load_txd_textures` -> immutable frozen `Blob` inside
  `render::Texture`), stores the texture into `RadarTiles`, and frees the
  extracted source buffer immediately. `HudRuntime` owns `RadarTiles` for the
  whole process lifetime; tile textures remain valid across frames.
- Weapon icon loader extracts `<txd>.txd` into a `Buffer`, filters only the
  model-named texture with `load_txd_textures_selected`, frees the extracted
  buffer immediately, and passes the decoded `Texture` into
  `hud_assets_set_weapon_icon`; `HudAssets.weapon_icons` (array of
  `Option[render::Texture]`) owns the decoded Blob and persists for the frame
  loop. `weapon_icon_type`/`has_weapon_icon` end up on the last preloaded icon
  (camera), but per-type lookup uses `weapon_icons[weapon_type]`, so every
  registered type draws correctly.
- `HudState` radar_x/radar_y/radar_heading/show_blip fields remain for literal
  constructor compatibility; `hud_draw_ex` uses `RadarState`/`RadarTiles`.
- Preloaded icon scope: 20 firearm/camera types (`colt45`, `python`, `shotgun`,
  `spas12`, `stubby`, `tec9`, `uzi`, `silenced_ingram`, `mp5`, `m4`, `ruger`,
  `sniper`, `laserscope`, `rocketlauncher`, `flamethrower`, `m60`, `minigun`,
  `detonator`, `helicannon`, `camera`). Melee weapon icons are not preloaded
  (not equippable in current runtime subset); unarmed uses real `fist` sprite.
  Because only `colt45` is owned in play/freeroam, Q/E cannot reach any other
  type today; the extra icons are ready when weapon acquisition is wired.

## Hash caveat (important)

The task brief said preserve freeroam `state_hash = 249653925`, but **base
`f8bdfd02` already produces `3887357173`**. I verified this by reverting all
working changes and running the same `freeroam.vi` command on unmodified base:
`freeroam_state car=(...) hash=3887357173`. Baseline and HUD-wired runs match
exactly (`3887357173 == 3887357173`); only rendered HUD PPM pixels/triangles
change (e.g. capture tick 18 pixels 73621 -> 75084, tris 7682 -> 7690 from real
map/icon). The stale `249653925` golden predates the merged vehicle/camera/ped
parity branches on this base. I updated `GOLDEN_FREEROAM_HASH` in
`verify_freeroam.py` to `3887357173` with a comment, and `run_freeroam.py`
passes 76/76. No gameplay code or hash computation was changed.

## Alternatives considered (all options)

| Topic | Option | Idea / outcome | Verdict |
|---|---|---|---|
| Adapter location | Shared `HudRuntime` in `runtime_bridge.vi` | Owns persistent extra/aim/radar/tiles/icons loader; used by play, freeroam, and integration test; keeps loop code minimal and testable. | **Selected** |
| Adapter location | Duplicate HUD state/loading helpers in `play.vi` and `freeroam.vi` | No shared module edits, but duplicate ~150 lines and cannot test the exact wiring path cleanly. | Rejected |
| Adapter location | New `experiments/revc-play/hud_wiring.vi` module | Clean separation but adds another `--lib` flag to run_play/run_freeroam/READMEs/tests; `runtime_bridge.vi` already owns runtime adapters and is already loaded. | Rejected (kept in runtime_bridge) |
| Adapter location | Add HUD state/loading into `revc/renderer/hud.vi` | Would couple host asset IO into pure library and break boundary. | Rejected |
| Weapon icons | Preload 20 firearm/camera icons resolved from weapon.dat+default.ide (selected) | Reference model-ID/model-name path via existing `IdeDB`/`WeaponDB`; loads ~20 tiny TXDs once at startup; includes colt45 64x64 and all likely guns. | **Selected** |
| Weapon icons | Load only colt45 | Smallest startup; matches current only-owned weapon; but other shared weapons missing when equipped in future. | Rejected as primary (function still supports single type; colt45 verified) |
| Weapon icons | Iterate all 37 weapon rows including melee | Some melee rows have TXD slots not present/uncertain (`screwdrv`, etc.) and cost extra extracts for unreachable weapons. | Rejected/deferred |
| Weapon icons | Lazy load icon on weapon switch | More runtime state/IO in hot path; switching is rare and preload is cheap. | Deferred |
| Weapon icons | Hardcode `weapon_type -> txd/texture` table | Simple but duplicates modelinfo data that `IdeDB` already has. | Rejected |
| Radar blips | Empty blip array (selected) | Reference only shows script/mission/police traces; player is represented by centre pointer; avoids invented blip. | **Selected** |
| Radar blips | Add player/vehicle blip | Legacy `hud_draw` adapter had a blip (`radar_x=8,5`), but reference game does not create a player/vehicle radar trace; would be invented. | Rejected |
| Radar blips | Placeholder mission/waypoint blip | No script/waypoint source wired; would be fabricated. | Rejected/deferred |
| Radar state | Camera forward heading for map rotation + ped/vehicle heading for centre (selected) | Matches `CalculateCachedSinCos` (camera forward) and `DrawBlips` centre rotation formula. | **Selected** |
| Radar state | Always player/vehicle heading for rotation | Wrong when mouse-look or camera chase forward differs from entity facing. | Rejected |
| Radar range | `radar_range_for_speed(has_vehicle, |velocity|)` (selected) | Reuses library helper; min 120 on foot, 120..350 vehicle speed. | **Selected** |
| Radar range | Fixed 120 or 350 | Diverges from reference speed zoom. | Rejected |
| Aim state | Track mode (`MODE_FOLLOWPED`/`MODE_CAM_ON_A_STRING`/`MODE_FIXED`) + `using_third_person_mouse_cam = use_mouse && track==FOLLOWPED` (selected) | Matches active ported processor and reference `CCam::Using3rdPersonMouseCam() = m_bUseMouse3rdPerson && Mode==MODE_FOLLOWPED`; play shows mouse crosshair for colt45, freeroam classic shows none. | **Selected** |
| Aim state | External `CAM_MODE_*` mapped to HUD camera mode | `CAM_MODE_AIM` is still follow-ped track in ported runtime (`MODE_AIMING` no-op); would mismatch actual camera mode and could invent crosshair modes. | Rejected |
| Aim state | Hardcode `camera_mode = MODE_FOLLOWPED`, mouse true | Breaks vehicle (`CAM_ON_A_STRING`) and freeroam classic semantics. | Rejected |
| Aim state | Sniper/rocket/M16 1st-person HUD modes | Not reachable in play/freeroam camera runtime yet; pure decision matrix already covered in `tests_hud.vi`. | Deferred |
| Extra state | Persistent `HudRuntime` with `FADE_DISABLED` defaults + loss timestamps on actual health/armour decrease (selected) | Matches reference no-`HUD_AUTO_FADE` defaults; `hud_draw_ex` mutates persistent fade/last/sprite-brightness fields across frames; no invented flashes; `item_to_flash` stays `ITEM_NONE` until script commands wired. | **Selected** |
| Extra state | Construct `hud_extra_default()` every frame | Fade state/sprite brightness/last values reset each frame; wrong fade persistence. | Rejected |
| Extra state | Initialize fades `START_FADE_OUT` | Reference only does that under `HUD_AUTO_FADE` (not defined); would invent fade behavior. | Rejected |
| Extra state | Fake periodic health/radar flash | No reference event source; prohibited invented output. | Rejected |
| Hash | Update `GOLDEN_FREEROAM_HASH` to base-measured `3887357173` (selected) | Proven identical baseline vs HUD-wired; keeps `run_freeroam.py` golden check meaningful and passing. | **Selected** |
| Hash | Keep stale `249653925` | Base already fails; would leave verification red even though gameplay unchanged. | Rejected |
| Hash | Alter gameplay/hash to hit `249653925` | Would corrupt intended merged parity behavior; HUD changes must not affect gameplay. | Rejected |
| Tests | Extend `tests_runtime_integration.vi` (selected) | Already in `run_freeroam.py`; no new runner wiring; covers real tiles/icons/state/`hud_draw_ex` pixels. | **Selected** |
| Tests | New `tests_hud_wiring.vi` file | Would need add to `run_freeroam.py` RUNS/UNIT_MARKERS/verify and new log; unnecessary. | Rejected |

## Deferred / caveats

- Radar blips/entities/mission icons/waypoint/wanted-related traces: no script/AI trace sources in play/freeroam yet; `RadarState.blips` intentionally empty. `DrawRadarMask` etc remain as documented in `REVC_PARITY_FIX_HUD.md`.
- Weapon icons: melee types not preloaded; only `fist` + 20 firearm/camera model icons. `colt45` is currently the only owned weapon; Q/E cycle has no other owned slots.
- HUD extra: `item_to_flash` script command (`SET_ITEM_TO_FLASH` / `CTheScripts` reset) not wired (script agent owns it); wanted `m_nMinWantedLevel`/last-change flash timing and wanted-star color flash not wired; health/armour loss timestamps only fire if damage path decreases values (no damage source in current free-roam loop, defaults stay 0).
- Aim/crosshair: sniper/rocket/M16/helicannon/camera/1st-person modes not reachable through current `PlayerCameraRuntime` mapping; play uses 3rd-person mouse follow-ped (`HUD_CROSSHAIR_M16_MOUSE` for colt45), freeroam classic has none.
- `play.vi` first-frame pixels changed (`58026` vs pre-wiring runtime-branch `57938`; status=0) due to real radar tiles/icon/crosshair; quick-launch spawn/collision unchanged.

## Verification evidence (exact commands/outputs)

Commands run from worktree root with `export PATH="$HOME/.cargo/bin:$PATH"`:

```sh
cargo build --release --bin hivm
# Finished `release` profile [optimized] target(s) in 14.18s (existing warnings only)
```

```sh
./target/release/hivm vine-city/experiments/revc-slice/tests_runtime_integration.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi \
  --lib runtime_bridge=vine-city/experiments/revc-play/runtime_bridge.vi --headless
# RUNTIME anim.* / camera.* / vehicle.* (18 checks) ok=true
# RUNTIME hud radar_tiles loaded=64 count=64
# RUNTIME hud.radar_tiles_loaded_64 ok=true
# RUNTIME hud colt45_icon dims=64x64
# RUNTIME hud weapon_icons loaded=20 colt45=true
# RUNTIME hud.weapon_icons_loaded ok=true
# RUNTIME hud.runtime_state_from_timer_player_camera ok=true
# RUNTIME hud frame radar_px=3782 icon_px=1961
# RUNTIME hud.hud_draw_ex_real_radar_and_icon ok=true
# RUNTIME hud.damage_timing_and_vehicle_radar_range ok=true
# RUNTIME hud.classic_cam_no_mouse_crosshair ok=true
# ALL_REVC_RUNTIME_INTEGRATION ok=true
```

```sh
./target/release/hivm vine-city/experiments/revc-slice/tests_hud.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# HUD deterministic hash_a=11859414698310397775 hash_b=11859414698310397775
# HUD deterministic_repeated_render ok=true
# ALL_REVC_HUD_TESTS ok=true

./target/release/hivm vine-city/experiments/revc-slice/tests_hud_assets.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless
# HUD_ASSET radar_tiles loaded=64 count=64 name0=radar00 name63=radar63
# HUD_ASSET radar_tile00 dims=128x128
# HUD_ASSET colt45 txd_textures=2 tex_index=0
# HUD_ASSET colt45 icon dims=64x64 found_name=true
# ALL_REVC_HUD_ASSET_TESTS ok=true
```

```sh
python3 vine-city/experiments/revc-play/run_play.py --headless \
  --max-presents 4 --quick-launch ocean-beach
# play_city directives=71 ides=31 ipls=36 ide_files=31 ipl_files=36 col_files=33 ide_models=4418 placements=9114 sectors=1755 col_models=4245
# play_hud radar_tiles=64 count=64 weapon_icons=20 colt45_icon=true
# play_spawn preset=ocean-beach player=(485.0,-115.0,9.52950859) heading=0.0 car=(485.0,-110.0,9.52950859) car_heading=0.0 sectors=6 col_active=122
# play_first_frame pixels=58026 tris=43130 vis=84 status=0
# play_ready preset=ocean-beach spawn=(485.0,-115.0,9.52950859) W=320 H=180 ...
# play_end ticks=4 frames=4 pos=(485.0,-115.0,9.52950764) car=(485.0,-110.0,10.129509) in_vehicle=false key_events=0 mouse_events=0 key_dropped=0 mouse_dropped=0
# ALL_REVC_PLAY ok=true
```

```sh
python3 vine-city/experiments/revc-slice/run_freeroam.py
# all 15 unit suites green including tests_runtime_integration
# freeroam_hud radar_tiles=64 count=64 weapon_icons=20 colt45_icon=true
# freeroam_hud_runtime tiles=64 tiles_count=64 weapon_icons=20 colt45=true frames=216 radar_range=120.0 camera_mode=4 mouse_cam=false
# freeroam_state car=(...) hash=3887357173   (baseline f8bdfd02 also 3887357173)
# PASS runtime.hud_draw_ex_radar_tiles_icons_wired
# PASS runtime.freeroam_hud_authentic_assets_log
# PASS boundary.no_raw_io_or_kernel_in_revc / no_host_file_reads / no_shared_mutable_or_threads / no_placeholder_modules / revc_aligned_tree
# PASS frames.0..3_nonblank (nonbg=50330/43724/41020/46497, colors=20085/15103/15445/16527)
# PASS gameplay.golden_hash :: obs=3887357173 exp=3887357173
# wrote .../out/freeroam_verification.json ok=True (76/76)

python3 vine-city/experiments/revc-slice/run.py
# 45/45 PASS; slice.golden_hash obs=1848565296 exp=1848565296 (V0 slice untouched)
```

Baseline hash proof (all source changes temporarily reverted, same freeroam command on
unmodified `f8bdfd02`): `freeroam_state car=(...) hash=3887357173` — identical to the
HUD-wired run; rendered frame pixels/tris differ only from authentic HUD assets.
