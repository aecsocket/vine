# REVC_PLAY_HUD_ANIM — authentic HUD cleanup & player skeletal animation in playable slice

Branch/worktree: `exp/revc-parity` @ `/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity`
Related: `slop/REVC_PARITY.md`, `slop/REVC_PARITY_CORE_GAME_FRONTEND.md`,
`slop/REVC_PARITY_ANIMATION.md`, `slop/REVC_FREEROAM_PLAYER.md`.

## Reported issues

1. Player had no visible animations in the playable quick-launch slice —
   `play.vi` sampled only a static `IDLE_stance` / `IDLE_armed` pose at time 0.
2. Two non-authentic health/armor bars appeared below the top-right HUD.

## Root causes

- `vine-city/revc/renderer/hud.vi::draw_top_right` called a local
  `draw_energy_bars()` helper that drew two colored bars at `y=112*s`. Real
  reVC `CHud` shows health/armor as icon + number only; there are no energy
  bars. The helper was an early readability supplement, not game behavior.
- `play.vi` loaded only `IDLE_stance` and `IDLE_armed` from `anim/ped.ifp` and
  re-applied time-0 poses every frame regardless of locomotion/action state.

## Changes

### HUD (`revc/renderer/hud.vi`)
- Removed `draw_energy_bars` and its call in `draw_top_right`.
- Updated `HudState` docs (health/armor clamped for text, not bars).
- Kept numeric health/armor + heart/shield glyphs, wanted stars, weapon icon,
  ammo, radar, and all existing layout anchors unchanged.
- Updated `revc-slice/tests_hud.vi`: health/armor icon+number checks kept;
  replaced bar-fill assertion with `no_energy_bars` background-clean region
  check.

### Player animation (`experiments/revc-play/play.vi`)
- Added `PlayAnimClip` (IFP clip + duration), `PlayAnimClips` (loaded clips),
  and `PlayAnimState` (selected clip + looping phase).
- Loads real clips from `anim/ped.ifp`:
  `IDLE_stance`, `IDLE_armed`, `WALK_civi`, `WALK_armed`, `run_civi`,
  `run_armed`, `sprint_civi`, `JUMP_launch`, `FALL_fall`, `DUCK_low`.
- `play_anim_select` chooses clip from `PlayerPed.action`, `move_speed`, and
  armed state (`weapon_type != WEAPONTYPE_UNARMED`), covering idle, walk, run,
  sprint, aim/fire/reload/melee, jump, fall, crouch, and armed vs unarmed.
- `play_anim_update` advances phase by game `dt_s = time_step / 50.0` and loops
  at clip duration; resets phase on clip transition.
- `play_anim_apply` samples the selected clip at the current phase through
  `librw::scene::rig_pose_from_ifp` and updates the skinned rig with
  `scene_set_rig_animation` before rendering.
- Startup first frame applies the initially selected clip at phase 0; in-vehicle
  frames skip player rendering/animation updates as before.
- Extended `revc-slice/tests_assets.vi`: checks all locomotion clips parse and
  that sampling `WALK_civi` at t=0.0 vs t=0.35 changes the skinned bounds
  (observed delta `(0.0673, 0.4412, 0.0363)`), proving real deformation.

## Alternatives considered

| Option | Idea | Verdict |
|---|---|---|
| A. Remove non-authentic bars from shared `hud.vi` and update HUD tests (selected) | Match real reVC HUD; all consumers (play, freeroam, future frontend) draw authentic HUD. | **Selected.** |
| B. Keep bars behind an optional `HudState` flag default off | Preserves old debug view if wanted. | **Rejected** for now: no caller wants non-game bars; extra API noise. Can add a separate debug overlay later if needed. |
| C. Hide bars only in `play.vi` render path | No shared HUD change. | **Rejected:** leaves wrong bars in other consumers and keeps non-authentic code in HUD. |
| D. Direct IFP pose selection per frame in play slice (selected) | Load ped.ifp clips in play, select by PlayerPed action/armed state, loop time, apply via existing `rig_pose_from_ifp` + `scene_set_rig_animation`. | **Selected** for the immediate playable fix; minimal scope, uses existing verifiable IFP/scene rig pipeline, keeps freeroam/slice determinism untouched. |
| E. Wire full `revc::animation` AnimManager/blend hierarchies into play/PlayerPed | Use ported `revc/animation/*` manager and blend associations, plus entity animation callbacks. | **Deferred** to full engine integration: requires binding `PlayerPed`/entity records to the animation manager and render rigs; larger architectural step than this UX fix. Direct clips are compatible with later migration. |
| F. Use only `WALK_civi`/`run_civi` (ignore armed variants) | Simpler clip set. | **Rejected:** play slice starts with Colt45 equipped; armed idle/walk/run clips (`WALK_armed`, `run_armed`, `IDLE_armed`) match reVC `aStdAnimations` armed set. Unarmed selection still falls back to civi clips. |

## Verification

- `tests_hud.vi` (with standard libs): `ALL_REVC_HUD_TESTS ok=true`; all
  resolutions (`640x360`, `480x270`, `1280x720`) pass `no_energy_bars` plus
  existing icon/number/wanted/weapon/ammo/radar checks.
- `tests_assets.vi`: `ALL_REVC_ASSET_TESTS ok=true`; new
  `ifp.parse_player_locomotion_clips` and `player.walk_pose_animates` pass.
- Merged-branch deterministic hashes are gameplay-state hashes (FNV over
  ticks/pos/heading/speed/gear etc., not HUD pixels or animation phase), so
  `1848565296` / `249653925` remain unchanged. Rendered frame pixel contents
  intentionally change due to removal of the non-authentic bars; verify suites
  check nonblank/distinct/distinct-color properties rather than pixel hashes.
- Merged-tree headless Ocean Beach play smoke with fix (`--headless
  --max-presents 4 --quick-launch ocean-beach`, native backend, rc=0):
  `play_city directives=71 ides=31 ipls=36 ... placements=9114`,
  `play_spawn preset=ocean-beach ... sectors=6 col_active=122`,
  `play_first_frame pixels=69797 tris=43132 vis=83 status=0` (was 70454
  before bar removal), `play_end ticks=4 frames=4 ...`, `ALL_REVC_PLAY
  ok=true`.
- Full merged `run.py` / `run_freeroam.py` execution with the fix reached
  verification except two boundary-regex false positives (detailed below);
  after fixes, `verify.py` = **45/45 PASS** and `verify_freeroam.py` =
  **66/66 PASS**, golden hashes unchanged (`1848565296`, `249653925`).

## Verification-gate false-positive fixes

- `revc/control/replay.vi` faithfully names its reVC field/method
  `playing_back_from_file` / `replay_is_playing_back_from_file`; the purity
  checker's raw substring match (`"from_file" in src`) falsely flagged it as
  a host file read. `verify.py`/`verify_freeroam.py` now use
  `(?<![A-Za-z0-9_])from_(?:file|path)`, which catches real host file APIs
  (`from_file`/`from_path`) without matching the longer domain identifier.
- `revc/control/set_pieces.vi` used a local function parameter named `spawn`
  (spawn position), which tripped the shared-mutable/thread keyword checker
  (`spawn`). Renamed parameters to `spawn_pos` (no behavior change).
