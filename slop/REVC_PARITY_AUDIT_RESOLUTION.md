# REVC_PARITY_AUDIT_RESOLUTION — disposition of confirmed audit findings

> **Correction (round 2):** the table below initially marked all 29 findings
> "Fixed". `REVC_PARITY_AUDIT_ROUND2.md` verified 17 Fixed / 12 Partial. See
> `REVC_PARITY_AUDIT_ROUND2_RESOLUTION.md` for corrected status and remaining
> documented debt; round-2 fixes are merged at `75d771f3`.

Audit input: `slop/REVC_PARITY_AUDIT.md` (base `exp/revc-parity` @ `77996382`,
29 confirmed findings: 4 Critical, 13 High, 8 Medium, 4 Low).
Fix wave base: `exp/revc-parity` @ `6e75a34e` (already included the HUD
energy-bar removal and playable IFP animation fix).
All fix branches are merged into `exp/revc-parity` @ `54597f98`.

## Branch / merge map

| Fix worktree branch | Tip commit | Merge commit | Topic note |
|---|---|---|---|
| `exp/revc-fix-script` | `68f6b438` | `9a40c20b` | `slop/REVC_PARITY_FIX_SCRIPT.md` |
| `exp/revc-fix-hud` | `6b6e075d` | `f8bdfd02` | `slop/REVC_PARITY_FIX_HUD.md` |
| `exp/revc-fix-vehicles` | `1f3cab8e` | `347d470e` | `slop/REVC_PARITY_FIX_VEHICLES.md` |
| `exp/revc-fix-audio-objects` | `45646db1` | `accc635e` | `slop/REVC_PARITY_FIX_AUDIO_OBJECTS.md` |
| `exp/revc-fix-peds-wanted` | `5fda59fd` | `990639ae` | `slop/REVC_PARITY_FIX_PEDS_WANTED.md` |
| `exp/revc-fix-camera-frontend` | `955eab2e` | `8737b20e` | `slop/REVC_PARITY_FIX_CAMERA_FRONTEND.md` |
| `exp/revc-fix-runtime` | `d4800f37` (+ `b7526014` merge fix) | `006bafd7` | `slop/REVC_PARITY_FIX_RUNTIME.md` |
| `exp/revc-fix-hud-wiring` | `8f5a78c5` | `54597f98` | `slop/REVC_PARITY_FIX_HUD_WIRING.md` |

## Finding disposition

| Finding | Status | Fix / evidence |
|---|---|---|
| C-1 unwired runtime | **Fixed in play/freeroam with documented remaining library-subset scope** | Runtime integration switched play/freeroam to ported `AnimManager`/`AnimBlendClumpData`, `CameraRig`/`CamTrack` mode processors, and `Automobile::ProcessControl`; static frame-0 pose removed from play/freeroam; `tests_runtime_integration.vi` 24 checks; quick-launch and `run_freeroam`/`run.py` verified. `slice.vi` retains frozen V0 compatibility path (no player pose). Remaining library subsets documented in `REVC_PARITY_FIX_RUNTIME.md`: PlayerPed/weapon simplified subset, camera world hooks partial, Automobile deterministic rigid-body core. |
| C-2 script arity/IP/label desyncs | **Fixed** | All six cited Script3/Script8 handlers corrected to reference `CollectParameters`/label/Ip consumption; invented `GET_RANDOM_CHAR_IN_AREA` removed; multi-command IP-delta tests added. |
| C-3 invented HUD behavior | **Fixed + wired** | `hud.vi` authentic weapon-icon TXD path (no invented fallback), ammo format/limits, health/armour flash/gates, reference crosshair decision matrix/sight sprites; `hud_draw_ex` wired into play/freeroam with real weapon icons (20 loaded incl. colt45). Tests rewritten reference-derived (`tests_hud.vi`, new `tests_hud_assets.vi`). |
| C-4 invented radar | **Fixed + wired** | `radar.vi` tile-based `CRadar::DrawMap`/blip pipeline using 64 real `radar00..63.txd` tiles from `gta3.img`; procedure dark disc/grid removed; play/freeroam load tiles and use `hud_draw_ex`. Tests with real tiles + transforms. |
| H-1 Script8 semantic errors | **Fixed** | Wanted flashing, progress %, hurricanes, ducking, deg angle, center/size rect collision, object velocity/rotation scaling/moving-list, shortcut point, radio announcement, tick processing per Script8.cpp; tests added. |
| H-2 Script2/3/4/6/7 stubs & errors | **Fixed cited ranges + broader pass** | Replaced cited constant/no-op handlers with reference behavior/explicit state; removed invented handlers; `tests_parity_control_script_game` expanded to 221+ checks. Deeper remaining command ranges may still need future audit (see coverage note in audit). |
| H-3 garage door predicate | **Fixed** | Exact model ranges/list; table-driven tests. |
| H-4 garage audio constants/flow | **Fixed** | Named `GS_*`/`GARAGE_*` constants and reference even-frame after-dropoff early skip; 15 new tests. |
| H-5 CarGen timer/status | **Fixed** | `SwitchOn` sets `timer=now_ms+4`; spawned status `STATUS_ABANDONED`; extended-range boat policy tested. |
| H-6 Floater 3×3 tables | **Fixed** | Exact 9-entry tables for all 5 models, `ix+3*iy` indexing; tests updated for all 9 entries. |
| M-7 Floater turn force | **Fixed** | Rotational-local speed + ApplyTurnForce equivalent via `BuoyancyBoatResult`/turning API; spinning/off-center tests. |
| H-7 Ped threat scan | **Fixed** | Correct target-type flag, visible/attack objective semantics, nearby vehicle/driver scan, LOS hook, RNG masking; tests. |
| H-8 Camera constants/input/sign | **Fixed** | Mouse return rate `0.92` in mouse follow easing (classic FollowPed stays `0.97` per reference), mouse-only vs pad selection, vertical sign; tests. |
| H-9 camera processors | **Fixed substantially in library; explicit hooks documented** | FollowPed height/collision/zoom/recenter, BehindCar rotation/fixes/collision hook, CamOnAString unobscured/height/heli/car/roll, 1st-person/sniper offsets/LOS/probes, FOV/rotation outputs; explicit world ray/height/skeleton contexts with compatibility defaults. Remaining hooks in `REVC_PARITY_FIX_CAMERA_FRONTEND.md`. |
| H-10 Automobile control/physics | **Fixed input/control/status; physics core still documented deterministic rigid-body** | Removed fabricated steering lock; ported `ProcessControlInputs`, processed pedal path, full status switch; legacy deterministic slice wrapper preserved. Full reVC suspension/wheel multibody remains deferred per vehicle parity note. |
| H-11 CarCtrl driver/passenger handles | **Fixed** | Real `CPool`-backed `ControlPedPool` allocation/attachment with compatibility wrappers; occupant/seat/limits/cleanup tests. |
| H-12 tests lock in HUD inventions | **Fixed** | Rewritten tests assert reference-derived ammo/health/armour/fade/crosshair/radar/MBlur behavior; no energy bars/fallback/custom crosshair assertions. |
| H-13 vehicle test expectations | **Fixed** | Updated Floater 9-entry tables, CarGen timer/status abandoned, boat policy tests. |
| M-1 frontend radio hitboxes | **Fixed** | Uses `frontend_stretch_x/y` and named menu constants; 1280x720 hitbox tests. |
| M-2 MBlur masks | **Fixed** | Per-axis reference scaling quirks; 640x480/1280x720/800x600 tests. |
| M-3 rocket seek pitch | **Fixed** | Full 3D target direction yaw/pitch matrix and reference speed rules; elevated/moving target tests. |
| M-4 water splash particles | **Fixed** | Separate exact ped/car splash loops, counts/RNG/parameters/post-pass; deterministic RNG draw count tests. |
| M-5 wanted cop reset | **Fixed** | Explicit `WantedCopPool` reset with cop state/objectives/wander updates; pool-less compatibility wrappers; tests. |
| M-6 ped wander path | **Fixed** | Reference `SetWanderPath`/`WanderPath` with path-find context, retries/wait states/skater validation; no-op wait timer removed; tests. |
| M-8 script tests wrong | **Fixed** | Rotation velocity scaling and center/size rectangle true/false/boundary tests added. |
| L-1 plane bothOnGround | **Fixed** | Exact current/next node check + advanced path node/landing audio hook; transition tests. |
| L-2 bike room-to-leave | **Fixed** | Exact door/seat geometry, LOS/sphere/vertical/ground checks; tests. |
| L-3 NameGrid inferred behavior | **Fixed** | Reference cursor/process behavior retained; inferred string/input methods isolated under `*_ext_*` with compatibility aliases. |
| L-4 PedIK wiring | **Fixed** | Stale docs updated; `ped_ik_apply_pose` writes reference RtQuatRotate sequences into `AnimBlendClumpData` rotations; derived pose state; tests. |

## Verification notes

- All merged parity unit suites pass on the final merge tree: 16
  `tests_parity_*.vi` suites plus `tests_hud_assets.vi`,
  `tests_runtime_integration.vi`, `tests_play_input.vi`, and
  `tests_parity_modules.vi` (see `slop/REVC_PARITY.md` §0).
- `tests_runtime_integration.vi` now includes HUD/radar asset wiring checks
  (64 tiles, 20 weapon icons, colt45 64x64, radar/icon pixels).
- **Intentional deterministic hash update:** `run_freeroam.py` golden state
  hash changed from `249653925` to `3887357173` after integrating ported
  runtime/vehicle/camera/ped parity fixes; HUD wiring agent verified baseline
  `f8bdfd02` and HUD-wired runs both produce `3887357173` with identical
  gameplay. `verify_freeroam.py` `GOLDEN_FREEROAM_HASH` updated with comment.
  V0 slice golden hash remains `1848565296` unchanged (slice frozen fallback).
- Quick-launch Ocean Beach headless smoke passes with HUD wiring:
  `play_hud radar_tiles=64 count=64 weapon_icons=20 colt45_icon=true`,
  `ALL_REVC_PLAY ok=true`, `status=0`.
- Audit suspected/coverage-gap items (deep save byte layout, unread script
  ranges, audio manager/radio, modelinfo/renderer modules, etc.) are not
  confirmed mismatches; those remain follow-up audit candidates, not silently
  marked fixed.
