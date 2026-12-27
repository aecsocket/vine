# REVC_PARITY_FIX_R3_RESOLUTION — round-3 partial-gap disposition

Input: remaining documented partials in `REVC_PARITY_AUDIT_ROUND2_RESOLUTION.md`
(C-1 PlayerPed/weapon runtime, C-4 live script blip wiring, 344 deferred active
script commands, remaining H-9 camera modes, H-10 multibody/contact/special
vehicle physics). Base: `exp/revc-parity` @ `b7cc86c5`.

## Branch / merge map

| Round-3 branch | Tip commit | Merge commit | Note |
|---|---|---|---|
| `exp/revc-fix-r3-script-blips` | `310dc011` | `32b780e9` | `slop/REVC_PARITY_FIX_R3_SCRIPT_BLIPS.md` |
| `exp/revc-fix-r3-camera-modes` | `30ab3b4b` | `730a1296` | `slop/REVC_PARITY_FIX_R3_CAMERA_MODES.md` |
| `exp/revc-fix-r3-vehicle-multibody` | `5d58b76f` | `7eb02177` | `slop/REVC_PARITY_FIX_R3_VEHICLE_MULTIBODY.md` |
| `exp/revc-fix-r3-player-weapon` | `ad2b30d0` | `99ce8837` | `slop/REVC_PARITY_FIX_R3_PLAYER_WEAPON.md` |
| `exp/revc-fix-r3-script-coverage` | `4525a461` | `ee5b1c5a` | `slop/REVC_PARITY_FIX_R3_SCRIPT_COVERAGE.md` |

## Disposition of round-2 remaining partials

| Area | Round-3 result | Remaining documented debt |
|---|---|---|
| C-1 PlayerPed/weapon runtime | **Major expansion** | `PlayerPed` gained `PlayerControlContext`/`PlayerHooks`/`PlayerAnimSelection`, `player_process_control`, explicit action/anim state, armed fire/reload/melee/crouch/jump/fall/land selection, duck timer, stamina progression, weapon switch/spent-ammo rules, target/lock/crosshair/syphon/sniper/rocket camera modes, minigun/chainsaw cues, vehicle timed enter-exit/drive-by weapon store-restore, damage/dying/respawn/objectives. `weapon.vi`/`weapon_info.vi` gained READY/FIRING Fire gate, Reload semantics, per-slot state/switch timers, MELEE_MADECONTACT, 2-handed/ammo predicates, fast reload, detonator logic, seek <=8m gate, sniper hooks. Legacy `player_update_on_foot` preserved. Remaining: play/freeroam not yet migrated to `player_process_control` (runtime_bridge can consume hooks later); body-matrix approximation for hand-bone fire offsets; no live audio/particle wiring; full collision/ragdoll/target-pool/Effects engine parity deferred. |
| C-4 live script blips/map | **Wired** | `HudRuntime` owns live `ScriptRuntime` blip source and syncs per frame in play/freeroam; fixed full `ScriptBlip -> RadarBlip` field resolution/palette/height/display/stadium/entity omission; default play/freeroam `script_blips=0` reference-consistent; waypoint sprite, menu target marker, pan/zoom/drag/wheel/crosshair hooks, legend pulse, GXT/font legend + `MAP_YAH` rendering; printmap 3x3 background sprites, Draw3dMarkers, full frontend map input binding remain deferred hooks; `player_on_mission` is explicit caller input. |
| Deferred active script commands | **1016/1024 handled** | Before: 680 handled / 344 deferred. After: 1016 handled / 8 deferred (-336). Only `COMMAND_SPECIAL_0..7` remain explicitly deferred (reference `script_assert(0); return 0;` no-param stubs). 59 inactive compatibility entries remain documented (18 VM/pseudo + 41 legacy compat). Added 49 reference-derived checks (319 total); real `main.scm` startup now runs 353 commands to `ip=44441` with no unsupported command. |
| H-9 remaining camera modes | **Implemented all reference dispatch modes** | Added `MODE_BEHINDBOAT`, syphon special modes (`SYPHON_CRIM_IN_FRONT`, `SPECIAL_FIXED_FOR_SYPHON`), `PED_DEAD_BABY`, `ARRESTCAM_ONE/TWO`, `LIGHTHOUSE`, runabout modes, `EDITOR`; freecam FollowPed_Rotation/CamOnAString/BehindBoat dispatch; multi-near-ped scan, sphere iteration, world-backed wrappers, wheel/sniper/editor controls, model lookup, LookBehind/Left/Right geometry. Remaining engine skeleton/collision-water-arrest/vehicle-model/car-gun-teleport mutations are explicit caller hooks; FollowCar_SA traffic-light predicate/turret audio omitted. |
| H-10 vehicle multibody/contact/special controls | **Major expansion** | Filtered collision categories/queries + col-model line/sphere contacts; `automobile_build_col_model`/`process_entity_collision`/`process_world_col_collision` with suspension ratios/wheel-point persistence; wet-road adhesion/slowdown, burst/sand wheel ratios + lateral jitter, exact per-wheel state mapping, anti-dive, strong-grip/cheat3/center-of-mass contexts, special jump; flying components/damage `_ex`; firetruck water cannon, tank turret/recoil/particles/LOS clamp/path blow-up, hydraulic state machine, buoyancy/hover ratios/PlaceOnRoadProperly/RC wheel-hit; AddPedInCar occupation hooks. Remaining: default Automobile tick still uses single-body sampled wheels/swept walls rather than full per-entity col-model impulse solving; model-info clump COL geometry absent; special controls are explicit APIs not auto-dispatched (except jump); hydraulic geometry does not override default wheel probes; buoyancy/particle/audio hooks returned as data; some damage/property collision caller-side. |

## Intentional golden update

- V0 slice golden remains `1848565296` unchanged.
- Freeroam golden changed `1392906524 -> 850149922` due round-3
  reference-ordered wheel-state/anti-dive/physics contact behavior; updated in
  `verify_freeroam.py` with explanatory comment and verified baseline/fix.
- HUD/slice rendered pixels change only for intended authentic HUD/radar/menu
  additions; gameplay state hashes except the documented freeroam physics hash
  unchanged.

## Verification

- All 16 `tests_parity_*.vi` suites, `tests_hud_assets.vi`,
  `tests_runtime_integration.vi`, and `tests_play_input.vi` pass on merged tip
  `ee5b1c5a` (log evidence recorded in `slop/REVC_PARITY.md` §0).
- Full `run.py` on final merged tip `ee5b1c5a` (note commit `f9a9dc42`):
  **45/45 PASS**, `slice.golden_hash obs=1848565296 exp=1848565296`;
  `slice.script_started cmds=12 unsupported=16712` (expanded script runtime
  executes real startup commands).
- Full `run_freeroam.py` on final merged tip: **78/78 PASS**, all suites green,
  `gameplay.golden_hash obs=850149922 exp=850149922` (intentional round-3
  vehicle physics update).
- Headless Ocean Beach quick-launch on final merged tip
  (`--headless --max-presents 4 --quick-launch ocean-beach`): rc=0,
  `play_hud radar_tiles=64 count=64 weapon_icons=20 colt45_icon=true text=true`,
  `play_first_frame pixels=58026 tris=43154 vis=84 status=0`,
  `play_end ticks=4 frames=4 ... script_blips=0`, `ALL_REVC_PLAY ok=true`.
