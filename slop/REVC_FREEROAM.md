# REVC_FREEROAM — V0 free-roam vertical slice workstreams

Goal: extend `exp/revc-port` V0 from the static/kinematic Infernus slice to
free-roam basics using real Vice City assets and ported reVC logic:
- vehicle physics, contact and movement
- on-foot walk, run, actions incl. shooting
- HUD (and free-roam camera/free-roam loop support)
Audio remains out of scope. Branch/worktree:
`exp/revc-port` at `/var/home/boris/Projects/worktrees/vine-city/exp-revc-port`.

This file is the main progress tracker. Each workstream also owns a detailed
topic note in `slop/REVC_FREEROAM_<AREA>.md` recording progress, decisions,
alternatives and verification.

## Shared contracts / architecture

- All modules under `vine-city/revc/` remain pure library code: no `&IO`, no
  host file paths/`from_file`, no kernel/capability coupling, no shared
  mutable state/threads/globals. Experiments/tests load assets through kernel
  `Asset` capability or `Buffer::from_file`; library APIs take Buffers/values.
- Deterministic fixed-step state passed explicitly (`Pad`, `Timer`, etc.).
- Collision contract in `vine-city/revc/collision/collision.vi` (currently a working
  synthetic-box stub; collision workstream replaces implementation while
  preserving exported API):
  - `CollisionHit { hit, distance, point, normal, surface, model }`,
    `collision_hit_miss()`
  - `CollisionDB`: `collision_db_new()`,
    `collision_db_add_col_file(&db,&buf,len)->N32`,
    `collision_db_find(&db,name)->I32`, `collision_db_count(&db)`
  - `CollisionWorld`: `collision_world_new()`,
    `collision_world_add_box(&w,min,max,surface)`,
    `collision_world_add(&w,model,transform)`,
    `collision_world_ground_z(&db,&w,x,y,from_z,max_drop)->Option[F32]`,
    `collision_world_line(&db,&w,start,end)->CollisionHit`
    (`distance` = segment distance from start),
    `collision_world_sphere(&db,&w,center,radius,height)->CollisionHit`
    (`distance` = penetration depth, `normal` = push-out direction)
- Existing V0 APIs used by slice/video must remain compiling:
  `#revc::vehicles::vehicle::{handling_db_parse, handling_db_count,
  handling_db_find_name, handling_db_get, vehicle_new, vehicle_matrix,
  vehicle_update_slice_pad}` and `Vehicle` fields `pos, heading, speed, gear`.
- Main integration agent owns `experiments/revc-slice/slice.vi`,
  `video.vi`, `run.py`, `run_video.py`, `verify.py`, `revc.vi`, `pad.vi`,
  `world.vi`, `math.vi`, `timer.vi`, `clock.vi`, `pool.vi`, `script.vi`.
- Subagents own only their listed files + their `slop/REVC_FREEROAM_*.md`
  note; do not edit `revc.vi` or other agents' files; do not git commit.

## Workstreams (progress table)

| Area | Owner/subagent | Files (owned) | Status | Subagent session |
|---|---|---|---|---|
| Collision/contact core | collision agent | `revc/collision/collision.vi`, `experiments/revc-slice/tests_collision.vi`, `slop/REVC_FREEROAM_COLLISION.md` | **done** — real COL parsing + streaming instance API; all tests pass (~4.9s); Littleha ground 10.2698441, wall sphere/line verified | `ses_d4dd7d591ffe778jjrSvN2mycC` |
| Vehicle physics/contact/movement | vehicle agent | `revc/vehicles/vehicle.vi`, `experiments/revc-slice/tests_vehicle.vi`, `slop/REVC_FREEROAM_VEHICLE.md` | **done** — all legacy + new physics/contact checks pass (`ALL_REVC_VEHICLE_TESTS ok=true`) | `ses_d4dd7d55fffdD5g7sQxdADHpZR` |
| On-foot/ped actions + shooting | player agent | `revc/peds/ped.vi`, `revc/weapons/weapon.vi`, `experiments/revc-slice/tests_ped.vi`, `tests_weapon.vi`, `slop/REVC_FREEROAM_PLAYER.md` | **done** — weapon 60 checks pass, ped 55 checks pass (direct worktree run) | `ses_d4dd7d55fffcGiFctHdQSkkw1x` |
| HUD | HUD agent | `revc/renderer/hud.vi`, `experiments/revc-slice/tests_hud.vi`, `slop/REVC_FREEROAM_HUD.md` | **done** — all checks pass at 640x360/480x270/1280x720; real hud.txd/fonts.txd assets; PPM evidence | `ses_d4dd7d55cffeuHFj7tFeSoThEE` |
| Free-roam camera/input view | camera agent | `revc/core/camera.vi`, `experiments/revc-slice/tests_camera.vi`, `slop/REVC_FREEROAM_CAMERA.md` | **done** — 33/33 checks pass in isolated temp lib; exact worktree rerun pending other agents compile | `ses_d4dd7d55bffepCjBNFc2zaIzNN` |
| World streaming / full-city residency | streaming agent | `revc/core/streaming.vi`, `experiments/revc-slice/tests_streaming.vi`, `slop/REVC_FREEROAM_STREAMING.md` | **done** — full-city 31 IDE/36 IPL, 9114 placements/1755 sectors, all 33 map/shared COLs, hysteresis + refcount/LRU cache compaction + collision streaming; `ALL_REVC_STREAMING_TESTS ok=true` (~2m33s) | `ses_d4dc1d245ffe1FyeAw5Z5EjQpu` |
| Free-roam integration/loop | main | `freeroam.vi`, `run_freeroam.py`, `verify_freeroam.py`, `revc.vi` | **done (final rerun pending)** — full-city streaming integrated; measured run 387.77s all pass, shots 4/4, streaming loaded 10/unloaded 3 sectors, 103 collision adds/41 removes, state hash 249653925; post-restructure final `run_freeroam.py` running | main |
| Notes/commit | main | this note, `REVC_VERTICAL_SLICE.md`, README | in progress |

## Acceptance targets for this pass

1. Collision loads real `models/coll/*.col` (generic map / vehicles / peds /
   weapons) and offers ground height, line raycast, sphere/capsule push and
   box support; tests against real Littleha/generic geometry + synthetic
   fixtures, deterministic.
2. Vehicle: real reVC-derived handling/transmission physics extended to 3D
   movement, gravity, ground/wheel contact, steering/drag/traction/brake/
   handbrake, wall contact via collision, reset/upright; deterministic tests
   plus legacy slice compatibility.
3. Player: on-foot locomotion walk/run/sprint, camera-relative turn,
   jump/gravity/ground, crouch, enter/exit state hooks, melee/punch, weapon
   inventory + real `weapon.dat` parse, aim/fire/reload/switch, hit-scan
   raycast with ammo/cooldown/impact output; deterministic tests.
4. HUD: real `hud.txd`/`fonts.txd` assets; draw health, armor, money, clock,
   weapon icon/ammo, crosshair, radar disc/player arrow; test renders to
   color buffer/PPM with expected nonblank regions.
5. Camera: on-foot orbit/aim/chase and vehicle chase modes with smooth
   look/zoom/collision fallback, deterministic tests.
6. Integration: free-roam headless scenario switching on-foot <-> Infernus,
   driving with contact, shooting a wall/target, HUD drawn over frames;
   screenshots/video or PPM evidence; `verify.py` extended and passing.

## Main integration log

- [launch] Created `collision.vi` working synthetic-box stub (ground/line/
  sphere + boxes) and placeholder `ped.vi`, `weapon.vi`, `hud.vi`,
  `camera.vi`; added mod declarations to `revc.vi`. Synthetic stub test passes.
- [launch] Spawned 5 subagents (collision, vehicle, player, HUD, camera) with
  non-overlapping file ownership and dedicated slop notes.


## Added requirement (user): reVC-aligned structure

User requested Vine files/directories be structured as close as possible to
reVC (similar filenames/structure whenever possible). Plan/map recorded in
`slop/REVC_STRUCTURE.md`; apply the restructure after active subagents finish
so they do not break mid-edit: files move into `revc/core`, `revc/control`,
`revc/vehicles`, `revc/peds`, `revc/weapons`, `revc/collision`,
`revc/renderer`, `revc/math`, etc with reVC-named source files and umbrella
area modules; all imports/tests/notes updated and regression suites rerun.
New streaming workstream will land in `revc/core/streaming.vi` now and move to
`revc/core/streaming.vi` (`core/Streaming.cpp`) in the same restructure pass.

## Added requirement (user): world streaming

New parts of the map must stream in/out as the player moves. Added a sixth
workstream (streaming agent) owning `revc/core/streaming.vi`:
- full VC city IDE/IPL placement index from `data/gta_vc.dat` (all map
  areas, not just Littleha)
- sector-based visual residency with hysteresis: load sectors/models/TXDs
  around focus, unload/evict far ones; maintain shared geometry instances
- collision streaming via collision instance add/remove APIs
  (`collision_world_add_instance/remove_instance`, requested as additive
  collision follow-up)
- deterministic focus movement tests showing new sectors/assets loading and
  old ones unloading, plus bounded cache/residency bookkeeping
- integration into `freeroam.vi` so running/driving across sector boundaries
  streams the city in and out, and collision follows active sectors.


## Integration log (main)

- Full-city streaming wired into `freeroam.vi`: loads `data/gta_vc.dat`
  manifest (31 IDE/36 IPL + default.ide + all 33 map/shared COL files),
  builds full `PlacementDB` (9114 placements) and `SectorGrid` (1755 nonempty
  sectors), creates `CityStreamer` at spawn and calls `streaming_update`
  around active player/vehicle each tick.
- Scenario now runs entirely on streamed collision instances (no static
  pre-add of all Littleha placements); initial spawn ground queries and
  on-foot/vehicle/camera collision use the active streamed set, so moving
  sectors out removes old map collision and new sectors add it.
- `run_freeroam.py` + `verify_freeroam.py` created: run all free-roam unit
  suites + scenario, check full-city counts, streaming residency/eviction/
  collision streaming, gameplay timeline, HUD/frame PPM evidence and
  reVC-aligned tree boundary.


## End-to-end integration results

### Scenario tuning / findings

- First full-city streaming attempt (`load_radius=28`, `unload_radius=45`)
  loaded 2 sectors/29 placements at spawn but missed the large
  `lh_buildingg1` near the player: its placement origin is at
  `(-1038.19, -534.06)` (~45 m from focus), so a 28 m sector window did not
  load the wall even though its geometry extends to x~-1074 near spawn. This
  both skipped nearby buildings visually and made the scripted spawn shots
  miss (`shots_hit=0`).
- Tuned to `load_radius=55`, `unload_radius=70`, `max_cached_models=64`,
  `max_cached_txds=40`: spawn loads 6 sectors/75 placements/75 collision
  instances/21 models/14 TXDs; nearby buildings render and all 4 scripted
  shots hit the wall (`last_hit_distance=5.17984915`, `last_hit_model=4`).
- Fixed an output-path bug in the scenario (`OUT` already ends in `out/`;
  frame basenames are now appended directly while JSON keeps `out/<file>`).

### Measured full scenario (pre-restructure source, same logic after restructure)

- Wall time 387.77 s, max RSS 2,667,440 KB (full-city IDE/IPL/COL parse +
  real HUD/font/player/Infernus loading + 216 deterministic ticks + 4
  rendered 320x180 PPM frames).
- City counts: 71 directives, 31/36 IDE/IPL files, 31/36 loaded, 33 COL files,
  4,418 IDE models, 9,114 placements, 1,755 nonempty sectors, 4,245 collision
  models (no duplicates).
- Streaming initial: 6 sectors (`[2347,2267,2346,2266,2265,2345]`), 75
  placements, 93 visual instances, 75 collision instances, 21 models, 14 TXDs,
  4 LODs skipped.
- Streaming final: 7 active sectors (`[2347,2346,2345,2425,2426,2506,2505]`),
  10 total sectors loaded, 3 unloaded, 68 visual instances, 103 collision
  instances added, 41 removed, 62 active (matches collision world count), 34
  models loaded / 69 reused / 0 evicted, 18 TXDs loaded / 16 reused / 0
  evicted, 52 IMG reads / 3,471,360 bytes, 0 missing assets, 0 missing
  collision, 0 warnings, 0 budget overflows, cache 34/64 models and 18/40 TXDs.
- Gameplay: 4/4 shots hit; walk/run moved player ~4.5 m; Infernus drove from
  `y=-540` to ~`-476` and exited at tick 211 near `(-1076.9,-487.2,10.18)`;
  vehicle ended on ground with 4 contacts, health 1000, player health 100 /
  armor 50, Colt45 clip 13 / reserve 51, clock 11 s, deterministic state hash
  `249653925`.
- 4 source PPMs (320x180) distinct, 66k–87k non-clear pixels/equally colored
  frames, 8k–10.8k triangles, 26–45 visible instances; HUD/radar/glyphs drawn
  over city/character/vehicle.

### Restructure

Applied the reVC-aligned tree described in `slop/REVC_STRUCTURE.md` and
rewrote imports in all library/experiment files + notes. Verified first on a
temporary copy (core/script/vehicle/collision/weapon/ped/camera/HUD suites
passed; streaming/freeroam compiled), then applied to the worktree.

Final post-restructure `run_freeroam.py`: **exit 0**; timings core 4.61s,
script 2.25s, vehicle 5.37s, collision 4.76s, weapon 2.25s, ped 2.48s,
HUD 41.22s, camera 2.18s, streaming 148.77s, freeroam 386.35s (~10.0 min
total). All unit markers passed and the full-city scenario reproduced the
exact same state hash `249653925`, streaming counts, PPMs and frame
statistics. `verify_freeroam.py`: **58/58 PASS** (`ok=true`), after fixing
two verifier-only bugs (the capability boundary check matched the
`HudAssets` substring as a raw `Asset` capability; the exit-on-foot check
compared with the tick-120 car position instead of the final car position).
Legacy V0 `run.py` was rerun after restructure: **exit 0**, `verify.py`
**45/45 PASS** (`state_hash=1848565296`, golden match; slice 72 drawn/78
instances/80 models/31 TXDs, PPM hashes unchanged).

## Follow-up fixes after screenshot review

User feedback on the first free-roam screenshots: (1) player model looked tiny
and (2) large white gaps in the pavement.

### Player model tiny / flat

- Root cause: `player.dff` has no default standing idle pose in its bind pose.
  Raw geometry is a Y-up T-pose lying flat in Z-up world space (bbox
  `1.746 x 1.836 x 0.355`, radius 1.279): `scene_update_rig_time` skinning with
  the bind rig cancels the bind matrices (palette identity), so rendered
  pixels were a foreshortened lying figure and appeared small/squat. This is
  also what the original librw oracle fixture shows (`player_skinned_front34`
  has the same flat T-pose).
- Fix: added pure-library IFP package parser `librw/animation/ifp.vi`
  (`ifp_find_animation`, `ifp_sample`; supports KR00/KRT0/KRTS, applies reVC
  `CQuaternion::Invert`, bone tags, sequence names, roundsize/skip of
  unrelated clips) and `scene::rig_pose_from_ifp` (maps sequences to HAnim
  nodes by bone tag, fills rotation-only nodes with bind-local translations
  reconstructed from bind matrices/parent stack, builds a one-pose HAnim
  animation). `freeroam.vi` loads `anim/ped.ifp` through the Asset cap and
  applies real `IDLE_stance` / `IDLE_armed` poses (armed while aiming/shooting,
  stance otherwise). Posed skinned bbox is `0.643 x 0.388 x 1.835` with feet
  at z=-1.014735, so `pl_matrix` lifts the mesh by `+1.014735` to stand on
  `pl.pos`.
- Alternatives considered:
  - Static axis rotation/scale of bind pose (e.g. X+90°): rejected because
    it would leave a T-pose with arms spread, not a natural standing pose.
  - Hard-coded bone matrix edits: rejected, brittle; real IFP gives authentic
    pose and is reusable for future walk/run animations.
  - Full animation blend graph / locomotion transitions: deferred; current
    captures apply a static pose at capture ticks (walk/run movement still
    uses simplified ped physics; no animated blend cycles yet).
- Verification: new `tests_assets.vi` checks IFP parse (22 sequences
  `IDLE_stance`, root 76 frames, 21 `IDLE_armed`) and posed height/feet;
  scenario `player_ifp idle_seqs=22 armed_seqs=21`; new screenshots show a
  normal-height player (`freeroam_shoot/run/exit.png`).

### White pavement gaps

- Root cause: `miamiland176`/`177`/`178`/`039` etc. use IDE TXD `generic` and
  reference `pavebsand256` + `road2_256`. `world::cache_get_txd` only read
  `Generic.txd` entries inside `gta3.img`; both embedded copies lack
  `pavebsand256` (they are not the loose VC `models/generic.txd`), so one
  material per land mesh resolved to `None` and rendered flat white. Debug
  script showed `miamiland176 unresolved=1` and mat0 textured=0 before the
  fix.
- Fix: added `world::cache_register_txd(&cache, name, &buf, len, source)` to
  load an externally supplied TXD into `WorldCache.txds` as a `pinned` entry.
  `TxCacheEntry` gained `pinned`; `streaming.vi` evict_txds skips pinned
  entries and `streaming_reset` preserves them. `freeroam.vi`, `slice.vi`,
  `video.vi` load loose `models/generic.txd` via the kernel `Asset` cap and
  pin it before world assembly/streaming. Architecture stays pure: library
  parses/owns decoded immutable textures; host glue supplies bytes.
- Alternatives considered:
  - Patch/rename IMG assets or references tree: rejected (references are
    read-only and assets must not be edited).
  - Load all external `models/*.txd`: broader than needed and ambiguous
    override policy; deferred for a manifest-driven TXD resolver.
  - Merge only missing textures from external generic.txd into embedded copy:
    possible, but full loose `generic.txd` override matches VC's loose-file
    precedence and avoids texture selection drift.
  - Disable white material rendering or tint fallback: rejected as hiding a
    content-resolution bug.
- Verification: `tests_assets.vi` registers generic.txd and loads
  `miamiland176` from IMG: `pinned=true reg=0 pave_idx=17 road_idx=16
  unresolved=0 mats_tex=2`, and `ALL_REVC_ASSET_TESTS ok=true`. New scenario
  PPMs contain **0 pure-white (255,255,255) pixels** (previously 11,784 in
  the run frame) and show textured pavement/road; scenario state hash remains
  `249653925`.


### Follow-up verification

- `run_freeroam.py`: **exit 0**, `verify_freeroam.py` **60/60 PASS** (new
  `tests_assets` marker + 2 checks; timings: tests_assets 11.73s, freeroam
  402.38s; state hash unchanged `249653925`).
- `tests_assets.vi`: `ALL_REVC_ASSET_TESTS ok=true` (IFP parse, posed player
  height 1.835m, generic.txd pinned override + `miamiland176 unresolved=0`);
  scenario log `player_ifp idle_seqs=22 armed_seqs=21`; new PPMs contain 0
  pure-white pixels.
- Legacy V0 `run.py`: **exit 0**, `verify.py` **45/45 PASS** after the fix;
  slice PPMs also have 0 pure-white pixels. `run_video.py`: **exit 0**,
  26 frames re-rendered/encoded (`infernus_drive.mp4` hash updated, report
  ok=true).
- New screenshots synced to main `slop/screenshots/revc-freeroam/` and V0
  slice/video refreshed in `slop/screenshots/revc-vslice/`.


### Memory-architecture integration (BULK + flat Buffer API, no VM paging)

Integrated on `exp/revc-port`:
- BULK code (`exp/revc-mem-bulk` @ `20d27980`): selective TXD loader +
  HUD/font decode only 7 used textures, direct linear Buffer DXT/TXD decode,
  streamed IPL parse + `path`/`2dfx` skip, player/streaming decode off heap.
- Flat growable Buffer API (from `exp/revc-mem-buffers` @ `55eca0f6`, flat
  path only): `new/with_capacity/capacity/reserve/resize/truncate/
  shrink_to_fit/append_u32/append_words/append_bytes/extend_from_buffer/
  extend_from_blob/read_bytes/write_bytes/freeze/freeze_flat`; Blob
  `byte_len/load_u8/load_u16_le/load_u32_le/read_u32s`; Double/Growth15/Exact
  growth policies; capacity accounting. Added `tests_buffer.vi`.
- Paging/PagePool/ARENA/paged Buffer APIs deliberately NOT integrated for the
  CPU/VM path (hardware paging belongs to the FPGA memory system). Only flat
  contiguous `Vec<u32>` + capacity in the VM.
- Verification: V0 `run.py` 45/45 PASS (slice hash 1848565296/PPMs unchanged);
  full `run_freeroam.py` **62/62 PASS** (added tests_buffer marker), freeroam
  scenario 353.56s (timings: core 4.78, buffer 2.10, script 2.31, vehicle
  5.46, collision 4.80, weapon 2.28, ped 2.49, hud 31.18, camera 2.25,
  assets 11.22, streaming 135.98; tests_buffer/tests_assets all pass); state
  hash `249653925`, 4 PPM SHA-256 identical. Memory measurement from BULK
  branch: heap peak 471.7 MB, startup 193.1 MB, RSS 1.299 GB (flat Buffer
  capacity accounting may shift tiny peak numbers; parity unchanged).
