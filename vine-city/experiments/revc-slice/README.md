# revc-slice — reVC V0 slice + free-roam vertical slice

Goal: deterministic headless Vine reVC experiments using real Vice City assets
and reusing `#librw` for rendering. Audio is out of scope.

- V0 vertical slice: static/kinematic Littleha Infernus drive + low-res
  driving video. Notes: `slop/REVC_VERTICAL_SLICE.md`.
- Free-roam vertical slice: real collision, 3D vehicle physics/contact, on-foot
  walk/run/aim/jump/shoot, HUD, free-roam camera, full-city world streaming,
  plus reVC-aligned library layout. Notes: `slop/REVC_FREEROAM*.md`,
  `slop/REVC_STRUCTURE.md`.

## Library layout (`vine-city/revc/`, mirrors reVC `src/`)

Pure library code: no `&IO`, no host file paths, no kernel/capability coupling,
no shared mutable globals/threads. Experiments load assets through the kernel
`Asset` capability or `Buffer::from_file` and pass values.

- `revc.vi` — root module declaring reVC areas.
- `math/` — `vector.vi` (`CVector` + trig), `matrix.vi` (`CMatrix`),
  `placeable.vi` (`CPlaceable`), umbrella `math.vi` re-exporting the public API.
- `core/` — `timer.vi` (`CTimer`), `clock.vi` (`CClock`), `pad.vi`
  (`CPad`/`CControllerState`), `pools.vi` (`CPool`), `world.vi` (sector grid),
  `camera.vi` (free-roam chase/aim/vehicle camera with collision pull-in),
  `streaming.vi` (full-city sector residency/cache/collision streaming).
- `control/` — `script.vi` (real `main.scm` parser + SCM VM subset).
- `vehicles/` — `vehicle.vi` (`handling.cfg` parser, transmission, rigid-body
  3D physics, wheel contact/suspension, traction/brakes/handbrake, wall
  collision, plus the legacy kinematic V0 slice API).
- `collision/` — `collision.vi` (COL parser incl. tolerant damaged streams,
  model/world queries: ground height, raycast, sphere/capsule push, synthetic
  boxes, streamed placed COL instances by stable id).
- `peds/` — `ped.vi` (on-foot locomotion, jump/gravity/ground/wall collision,
  crouch/aim/actions, vehicle enter/exit, melee/shoot events).
- `weapons/` — `weapon.vi` (`weapon.dat` parser, 37 weapon types/slots/flags,
  inventory/ammo/reload/switch, deterministic hitscan/spread/melee fire).
- `renderer/` — `hud.vi` (real `hud.txd`/`fonts.txd` glyphs: health/armor/
  money/clock/ammo/wanted/crosshair/radar disc+arrow+north/blip).

## What runs

- `tests_core.vi`, `tests_script.vi`, `tests_vehicle.vi`: V0 unit/oracle
  suites (plus extended vehicle physics checks).
- `tests_collision.vi`: synthetic boxes + real COL parsing/hits/capsule +
  Littleha world + streaming instance add/remove tests.
- `tests_weapon.vi`, `tests_ped.vi`: weapon DB/fire/inventory and on-foot
  movement/action tests.
- `tests_hud.vi`, `tests_camera.vi`: HUD render tests across resolutions and
  camera mode/collision/determinism tests.
- `tests_assets.vi`: IFP animation parsing (`ped.ifp` `IDLE_stance` /
  `IDLE_armed`), upright skinned player pose height/ground checks, and loose
  `models/generic.txd` override resolving `miamiland176` pavement materials.
- `tests_buffer.vi`: growable flat `Buffer` / immutable `Blob` primitives:
  `with_capacity/reserve/resize/truncate/shrink_to_fit`, `append_u32/words/bytes`,
  `extend_from_buffer/blob`, `read_bytes/write_bytes`, freeze and Blob byte/bulk
  reads (VM path only; hardware paging is deferred).
- `tests_streaming.vi`: full-city manifest/IDE/IPL/COL load, sector load/unload
  hysteresis, bounded refcount/LRU cache eviction/compaction, collision
  instance streaming, deterministic repeated focus trajectories.
- `tests_runtime_integration.vi`: Playable runtime C-1/C-3/C-4 integration
  checks for `experiments/revc-play/runtime_bridge.vi`: ported
  AnimManager/clump pose updates on real `ped.ifp`, CameraRig/CamTrack
  follow-ped/mouse/aim/vehicle mode processors with world avoidance, ported
  `CAutomobile::ProcessControl` state/determinism, plus 64 real radar tiles,
  real `colt45` weapon-icon registration, persistent HUD state from
  timer/player/camera, `hud_draw_ex` rendering of radar + icon pixels, live
  owned `ScriptRuntime` blip add/update/remove sync and real GXT map-legend
  loading (`--lib runtime_bridge=vine-city/experiments/revc-play/runtime_bridge.vi`).
- `slice.vi` + `run.py`/`verify.py`: V0 static/kinematic Littleha drive slice.
- `video.vi` + `run_video.py`: V0 Infernus driving video capture
  (`out/infernus_drive.{mp4,gif}`, contact sheet; low-res 240×135 source).
- `freeroam.vi` + `run_freeroam.py`/`verify_freeroam.py`: integrated free-roam
  scenario on the full VC city:
  - loads `data/gta_vc.dat` (31 IDE/36 IPL), all 33 generic/area/vehicle/
    weapon COL files, real HUD/fonts, handling/weapon data, player/Infernus DFF
    + TXD from `gta3.img`;
  - builds full-city placement/sector index (9,114 placements, 1,755 nonempty
    sectors) and streams sectors around active entity with `load_radius=55 m`,
    `unload_radius=70 m`, `max_cached_models=64`, `max_cached_txds=40`;
  - selective HUD/font TXD decode (only the 7 used textures), direct-to-Buffer
    TXD/IPL/player/streaming decode and flat growable `Buffer`/`Blob`
    primitives (see `slop/REVC_MEM_BULK.md` / `slop/REVC_MEMORY_ARCH.md`) cut
    startup heap high-water from 1.915 GB to ~193 MB and full-scenario peak
    to ~472 MB before the remaining frame transient;
  - scripted deterministic ticks: aim/shoot wall (tick 18 capture), walk/run
    (tick 48), enter Infernus and drive north across sectors while streaming
    old sectors out/new ones in and collision follows (tick 120), brake and
    exit (tick 215) with HUD + free-roam camera on every rendered frame;
  - writes `out/freeroam_shoot/run/drive/exit.ppm` (+ `.png`/contact sheet if
    ImageMagick exists), `out/freeroam_stats.json` with full city/streaming/
    gameplay/frame evidence and deterministic `state_hash`.

## Run

```sh
export PATH="$HOME/.cargo/bin:$PATH"
# V0 slice + unit suites + verification
python3 vine-city/experiments/revc-slice/run.py
# Free-roam all suites + integrated full-city streaming scenario + verify
python3 vine-city/experiments/revc-slice/run_freeroam.py
# Optional V0 driving clip re-encode/render
python3 vine-city/experiments/revc-slice/run_video.py [--reuse-frames]
```

Unit tests can also be run directly with:

```sh
./target/release/hivm vine-city/experiments/revc-slice/tests_core.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
# asset/world scenarios additionally pass:
#   --lib vine-city/kernel \
#   --lib provider=vine-city/experiments/librw-world/asset_source.vi
```

## Evidence

See `out/`: logs, `slice_stats.json`, `freeroam_stats.json`,
`freeroam_verification.json`, PPM/PNG frames, contact sheets and media hashes.
Notes in the main workspace `slop/REVC_VERTICAL_SLICE.md`,
`slop/REVC_FREEROAM*.md`, `slop/REVC_STRUCTURE.md`.

## Limits

- Script VM supports the core command subset; real `main.scm` startup smoke
  stops at the first unsupported command (362 `DO_FADE`).
- Audio, save/load, full mission script, AI/traffic/ped population, weather/
  timecycle, water/boats/aircraft, full RenderWare rendering features remain
  out of scope for this pass.
- Collision: broadphase is a linear instance scan (~17.5 ms/query with 666
  instances in the headless interpreter); `peds.col` has 4 corrupted entries
  (26 of 30 salvaged); no dynamic entity-vs-entity collision; capsule
  approximation for non-uniform scale.
- Vehicle physics: simplified per-wheel ray ground sampling (no surface type
  from collision yet), estimated wheel positions/radius from handling dims,
  no wheel spin visuals/buoyancy/detailed damage; legacy kinematic slice API
  retained for V0 compatibility.
- Player/weapons: `freeroam.vi` and `play.vi` now drive the R3 faithful
  `player_process_control` (`PlayerControlContext` / `PlayerHooks` /
  `PlayerAnimSelection`) and `weapon.vi` runtime (`WeaponRuntime` /
  `WeaponFireCtx`/`WeaponHooks`: READY/FIRING fire gate, reload, melee,
  weapon switch, fast-reload/switch rules) through `runtime_bridge.vi`'s
  `GameplayRuntime`. The animation runtime consumes the faithful selection
  feed and applies PedIK look/gun poses into the skinned clump (`ped.ifp`
  real clips; unarmed melee + vehicle `CAR_sit`/`CAR_getin`/`CAR_getout` and
  standard fire/crouch/jump/fall/land clips; absent weapon-block clips such as
  colt45_fire fall back deterministically as documented in
  `slop/REVC_GAMEPLAY_PLAYER.md`). `play.vi` adds timed vehicle seat
  transitions, drive-by Uzi store/restore, vehicle/object/world weapon target
  raycast + `Vehicle::InflictDamage` hit events, fall/death/respawn and HUD
  wiring. `freeroam.vi` preserves the golden gameplay trajectory/hash while
  using the same ProcessControl/weapon/animation/IK path. No ragdoll/swimming/
  special fire modes. The loose `models/generic.txd` is registered as a pinned
  cache override so generic world pavement textures resolve (the legacy
  `Generic.txd` copies inside `gta3.img` lack `pavebsand256`).
- Camera: `play.vi`/`freeroam.vi` use `PlayerCameraRuntime` (ported reVC
  CameraRig/CamTrack mode processors for follow-ped/mouse, aim zoom state and
  vehicle cam-on-a-string, with explicit input and collision-world avoid
  contexts). The legacy `free_camera_*` API remains in `revc::core::cam` for
  compatibility/tests; `slice.vi` keeps its fixed `chase_camera` as the frozen
  V0 render oracle (no player/animation layer).
- Vehicles: `play.vi`/`freeroam.vi` own `Automobile` and step
  `automobile_process_control` (which still uses the free-roam deterministic
  collision/rigid-body core inside `automobile.vi`); `slice.vi` keeps
  `vehicle_update_slice_pad` as its frozen V0 compatibility path.
- HUD: renders through `hud_draw_ex` with real `hud.txd`/`fonts.txd` glyphs
  and sights, the 64 real `gta3.img` radar map tiles (`radar00..63.txd`) and
  real per-weapon model-TXD icons (`colt45` 64x64 plus 19 other firearm/camera
  icons preloaded from `weapon.dat` model IDs via default.ide) plus real
  `TEXT/american.gxt` strings for the frontend map legend / `MAP_YAH` labels.
  Flash/fade state, radar origin/range/heading and camera-mode aim state
  persist across frames. `HudRuntime` owns a `ScriptRuntime` source; the
  per-frame `hud_runtime_sync_owned_script_blips` bridge maps live
  `ScriptBlip`s to `RadarState.blips` (entity/coord/contact/waypoint,
  colour/dim/scale/radius/display/short-range, height mode and mission/stadium
  gating). Default play/freeroam run no script engine, so the pool is empty
  and no player/vehicle blips are invented (reference-consistent). Melee
  weapon icons are not preloaded (unarmed uses the real `fist` sprite).
- Streaming: full-city parse and synchronous sector loads are slow in the
  headless Vine interpreter (large building DFF/TXD decodes); no async
  prefetch/per-frame load budget; budgets are soft when active sectors alone
  exceed them; only static map placements are streamed, not dynamic entities.
- Rendering is the software prototype `#librw` rasterizer in a headless
  script (PPM export), not 30 fps gameplay.
