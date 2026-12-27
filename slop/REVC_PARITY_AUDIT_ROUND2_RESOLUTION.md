# REVC_PARITY_AUDIT_ROUND2_RESOLUTION — round-2 findings disposition

Input: `slop/REVC_PARITY_AUDIT_ROUND2.md` (verification of round-1 fixes:
17 Fixed / 12 Partial / 0 Still wrong; new confirmed findings N-1..N-10).
Round-2 fix wave base: `exp/revc-parity` @ `0db1578e`.
Final merged tip: `exp/revc-parity` @ `75d771f3`.

## Correction to round-1 resolution note

`REVC_PARITY_AUDIT_RESOLUTION.md` labelled all 29 round-1 findings "Fixed";
the round-2 audit correctly flagged 12 as partial. The round-2 notes below
and the dispositions in this file supersede those labels; remaining debt is
explicitly listed instead of claimed closed.

## Branch / merge map

| Round-2 branch | Tip commit | Merge commit | Note |
|---|---|---|---|
| `exp/revc-fix-r2-script` | `dbf8b8d0` | `32ed094e` | `slop/REVC_PARITY_FIX_R2_SCRIPT.md` |
| `exp/revc-fix-r2-render-objects` | `78574bac` | `75d771f3` | `slop/REVC_PARITY_FIX_R2_RENDER_OBJECTS.md` |
| `exp/revc-fix-r2-peds-audio` | `7533c938` | `b9d3656d` | `slop/REVC_PARITY_FIX_R2_PEDS_AUDIO.md` |
| `exp/revc-fix-r2-camera` | `9d3e970e` | `9d8221e5` | `slop/REVC_PARITY_FIX_R2_CAMERA.md` |
| `exp/revc-fix-r2-vehicles` | `626d0d11` | `51b27c2b` | `slop/REVC_PARITY_FIX_R2_VEHICLES.md` |

## Round-1 partial items after round 2

| Finding | Round-2 status | Evidence / remaining debt |
|---|---|---|
| C-1 runtime | **Partial (improved)** | Play/freeroam use AnimManager, CameraRig and Automobile ProcessControl; round-2 adds real Ped pool handles, more reference vehicle physics, more camera/IK runtime. Still simplified PlayerPed/weapon runtime subset; slice V0 frozen; full CPed::ProcessControl/weapon runtime + world hooks deferred (documented). |
| C-3 HUD | **Fixed (audit scope)** | Bars/fallback/ammo/gates/crosshair authentic; round-2 adds wanted-star min-level flash/second colour/frame gating; tests pass. Deferred help/zone/big-message/counters remain documented non-audit HUD scope. |
| C-4 radar | **Partial (core fixed, live blip source unwired)** | Real 64 tiles, official 39-icon atlas, legend state, DrawRadarMask, stadium/menu-map/contact gates, `ScriptBlip -> RadarBlip` + sync bridge; play/freeroam have no ScriptRuntime pool so `RadarState.blips` stays empty there; menu pan/zoom/YAH text remain deferred. |
| H-1 Script8 | **Fixed** | `GET_PROGRESS_PERCENTAGE` guard corrected; round-1 fixes retained; tests pass. |
| H-2 Script2..7 | **Partial (documented coverage debt)** | All round-1 cited handlers fixed; N-1/N-2/N-3/N-4/N-5 fixed; active command metadata table records 1024 active commands: 680 handled, 344 documented deferred; 59 inactive-compatibility entries documented (18 VM/pseudo + 41 legacy compat). |
| H-9 camera | **Partial (major expansion)** | Dedicated `ROCKETLAUNCHER`, `WHEELCAM`, `FIGHT_CAM`, `SYPHON`, `PLAYER_FALLEN_WATER`, `MODELVIEW`, `DEBUG`, `FLYBY`, `AIMING` + M16/HC first-person dispatch + push-out avoidance implemented; remaining deferred modes (`BEHINDBOAT`, SyphonCrimInFront/special-fixed, dead-baby/arrest/lighthouse/runabout, FollowPed_Rotation) and world/entity mutation hooks documented. |
| H-10 Automobile | **Partial (major fidelity improvement)** | Reference order/formulas for gravity/air resistance, strict vertical wheel probes, spring/damper, transmission after suspension, traction/brake/handbrake/burnout/surface/wheel damage, burst handling, `VehiclePhysicsContext` tests; full articulated/multibody `ProcessEntityCollision`/col-model contact, special vehicle controls, wet-road adhesion, tire jitter and per-wheel persistence deferred. |
| H-11 CarCtrl handles | **Fixed** | `ControlPedPool` owns real `Pool[Ped]` + synchronized metadata, globally unique CPool handles across vehicles, exhaustion cleanup; tests added. |
| M-4 splash particles | **Fixed** | Separate exact ped/car/fountain/hydrant loops, counts/RNG, CParticle table-index trig, reference inner order; tests. |
| M-5 wanted reset | **Fixed with explicit context** | Default reset/suspend use attached pool/path context (`wanted_attach_cop_reset_context`); no-context calls preserve old compatibility; callers must attach/keep context alive (documented). |
| M-6 wander path | **Fixed with explicit context** | Optional `PedWanderContext` threaded through AI/civilian/cop/emergency/attractor callers; pathless wrappers only fallback when no context supplied (documented). |
| L-4 PedIK | **Fixed** | IK rotations applied via `ped_ik_apply_pose`; runtime `ped_update_look_ik`/`ped_update_gun_ik` wired through `ped_process_objective_with_runtime`; tests. Full renderer clump consumption remains caller/render integration. |

## New round-2 findings disposition

| Finding | Status | Evidence |
|---|---|---|
| N-1 active/inactive script command surface | **Partial (systematic reconciliation)** | 1457-entry coverage metadata in `script_debug.vi`; cited inactive handlers removed/moved to reference groups; concrete missing handlers added; test asserts active coverage status. Remaining 344 active commands honestly marked deferred; 59 compatibility entries documented. |
| N-2 script blips/restarts | **Fixed** | Ground queries for low-z restarts/coords/blips; SetEntityBlip/SetCoordBlip default colour/dim/scale semantics; tests z=-200/colour/dim/scale. |
| N-3 model streaming handlers | **Fixed** | Negative script-object index resolution + explicit request/loading/loaded/release state; tests unloaded/loading/loaded/negative index. |
| N-4 script query/ground/pad/engine-fire | **Fixed** | Pad snapshots for analogue sticks; car engine-fire status; per-coordinate ground provider for ground z/run-to-coord/area/start-fire (area radius included); tests. |
| N-5 GrantAmmo | **Fixed** | Slot lookup/insertion, 99999 cap, OUT_OF_AMMO->READY; inactive ADD_AMMO_TO_PLAYER removed; tests. |
| N-6 PedFight | **Fixed with explicit contexts** | Objective-player filter, reload/partial-attack gates, player damage gates/havoc/timestamps/annoy via `PedFightContext`/`PedDamageContext`; tests. |
| N-7 SpecialFX arrow | **Fixed** | First eligible arrow marker selected/breaks; multi-arrow tests. |
| N-8 AudioManager static | **Fixed** | Clears both requested/active `is_being_played` flags and continues; processing tests. |
| N-9 particle fountain/order | **Fixed** | CParticle table-index trig for fountain/hydrant; reference unrolled position order; RNG/order tests. |
| N-10 skidmarks replay | **Fixed** | Explicit `replay_playing`/`_with_replay` input; no-op state during playback; tests. |

## Verification

- All 16 `tests_parity_*.vi` suites, `tests_hud_assets.vi`,
  `tests_runtime_integration.vi`, and `tests_play_input.vi` pass on final
  merged tip `75d771f3`.
- **Intentional golden hash evolution:** slice V0 remains `1848565296`;
  freeroam golden updated `249653925 -> 3887357173` (runtime/vehicle/camera
  merge) then `3887357173 -> 1392906524` (round-2 reference-ordered vehicle
  physics/strict wheel ground). `verify_freeroam.py` updated with comment.
- Full `run.py` on final merged tip `75d771f3` (note commit `788528ae`):
  **45/45 PASS**, `slice.golden_hash obs=1848565296 exp=1848565296`.
- Full `run_freeroam.py` on final merged tip: **76/76 PASS**, all 15 suites
  green, `gameplay.golden_hash obs=1392906524 exp=1392906524`, runtime
  animation/camera/HUD wiring markers present.
- Headless Ocean Beach quick-launch on final merged tip
  (`--headless --max-presents 4 --quick-launch ocean-beach`): rc=0,
  `play_hud radar_tiles=64 count=64 weapon_icons=20 colt45_icon=true`,
  `play_first_frame pixels=58026 tris=43154 vis=84 status=0`,
  `play_end ticks=4 frames=4 ... key_dropped=0 mouse_dropped=0`,
  `ALL_REVC_PLAY ok=true`.
