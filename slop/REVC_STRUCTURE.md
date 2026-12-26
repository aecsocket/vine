# REVC_STRUCTURE — match reVC source layout in the Vine port

User decision (free-roam pass): structure the Vine port as close as possible
to reVC — same conceptual directories and source-file basenames whenever
feasible, instead of a flat `vine-city/revc/*.vi` namespace.

Scope of restructure (applied after active workstream modules land so running
agents are not broken mid-flight):
- `vine-city/revc/revc.vi` is the only root module file; it declares top-level
  reVC areas (`core`, `control`, `vehicles`, `peds`, `weapons`, `collision`,
  `renderer`, `math`, ...).
- Each area has an umbrella `<area>/<area>.vi` (Vine directory-module pattern
  used by `librw/plugins/plugins.vi`) and source files named after reVC
  `src/<area>/<Basename>.cpp` lower-cased (Vine module identifiers are
  lower-case) e.g. `core/timer.vi` for `core/Timer.cpp`.
- Where one Vine file currently aggregates a small related cluster, it lands
  under the dominant reVC basename and documents the exact reVC source files;
  split into individual source-named files when the separation is meaningful
  and low-risk.
- All `use`/`#revc::...` imports in library, experiments, tests, and notes are
  updated; no compatibility flat shims remain unless needed temporarily for
  unmerged branches.

## Restructure map (current flat -> reVC-aligned)

| Current file | reVC source(s) | Target path |
|---|---|---|
| `revc/math/{vector,matrix,placeable}.vi` | `math/Vector.cpp`, `Matrix.cpp`, `core/Placeable.cpp` | `revc/math/vector.vi`, `matrix.vi`, `placeable.vi` (or documented `math/math.vi` aggregation if split too invasive) |
| `revc/core/timer.vi` | `core/Timer.cpp` | `revc/core/timer.vi` |
| `revc/core/clock.vi` | `core/Clock.cpp` | `revc/core/clock.vi` |
| `revc/core/pad.vi` | `core/Pad.cpp` | `revc/core/pad.vi` |
| `revc/core/pools.vi` | `core/Pools.cpp` + `core/templates.h CPool` | `revc/core/pools.vi` |
| `revc/core/world.vi` | `core/World.cpp/.h` | `revc/core/world.vi` |
| `revc/core/camera.vi` | `core/Cam.cpp`, `core/Camera.cpp` (free-roam camera subset) | `revc/core/camera.vi` |
| `revc/core/streaming.vi` | `core/Streaming.cpp` (plus full-city data/streaming state) | `revc/core/streaming.vi` |
| `revc/control/script.vi` | `control/Script.cpp`, `Script2..8.cpp`, `Script5.cpp` tables | `revc/control/script.vi` |
| `revc/vehicles/vehicle.vi` | `vehicles/HandlingMgr.cpp`, `Transmission.cpp`, `Vehicle.cpp`/`Automobile.cpp` subset | `revc/vehicles/vehicle.vi` (optionally split `handling_mgr.vi`, `transmission.vi`, `vehicle.vi`) |
| `revc/collision/collision.vi` | `collision/Collision.cpp`, `ColModel.cpp`, `ColStore.cpp`, `FileLoader.cpp` COL load | `revc/collision/collision.vi` (optionally split `col_model.vi`, `col_store.vi`) |
| `revc/peds/ped.vi` | `peds/Ped.cpp`, `PlayerPed.cpp` | `revc/peds/ped.vi` (optionally split `player_ped.vi`) |
| `revc/weapons/weapon.vi` | `weapons/Weapon.cpp`, `WeaponInfo.cpp` | `revc/weapons/weapon.vi` (optionally split `weapon_info.vi`) |
| `revc/renderer/hud.vi` | `renderer/Hud.cpp`, `Radar.cpp`, `Font.cpp` | `revc/renderer/hud.vi` (optionally split `radar.vi`, `font.vi`) |
| (future) | `entities/`, `animation/`, `objects/`, `modelinfo/`, `buildings/`, `audio/`, `save/`, `core/Game.cpp`, etc. | same-named reVC area dirs/files |

## Applied restructure (this pass)

Applied after all free-roam workstreams landed, in one scripted pass with
import rewrites across `vine-city/revc/` and `vine-city/experiments/revc-slice/`.
Current tree:

```
vine-city/revc/
  revc.vi
  math/{math,vector,matrix,placeable}.vi
  core/{core,timer,clock,pad,pools,world,camera,streaming}.vi
  control/{control,script}.vi
  vehicles/{vehicles,vehicle}.vi
  collision/collision.vi
  peds/{peds,ped}.vi
  weapons/{weapons,weapon}.vi
  renderer/{renderer,hud}.vi
```

- `math/math.vi` re-exports `vector`, `matrix`, `placeable` so existing
  `#revc::math::{...}` imports stay stable while files mirror reVC
  `math/Vector.cpp`, `math/Matrix.cpp`, `core/Placeable.cpp`.
- Area umbrellas (`core`, `control`, `vehicles`, `peds`, `weapons`,
  `renderer`) declare their reVC-named source modules; imports now use the
  reVC-aligned paths (`#revc::core::timer`, `#revc::vehicles::vehicle`,
  `#revc::peds::ped`, `#revc::weapons::weapon`, `#revc::renderer::hud`,
  `#revc::collision::...`, `#revc::math::...`).
- `vehicles/vehicle.vi` aggregates `HandlingMgr.cpp`, `Transmission.cpp`,
  `Vehicle.cpp`/`Automobile.cpp` subset; `collision/collision.vi` aggregates
  `Collision.cpp`, `ColModel.cpp`, `ColStore.cpp`, COL loading; `renderer/hud.vi`
  aggregates `Hud.cpp`/`Radar.cpp`/`Font.cpp`; `core/streaming.vi` owns
  `core/Streaming.cpp` logic. Split further only when separation is meaningful.
- Boundary checks (`verify.py`, `verify_freeroam.py`) now scan recursively and
  `verify_freeroam.py` asserts the expected reVC-aligned layout with no stale
  flat modules.
- Verified on a temporary copy first (core/script/vehicle/collision/weapon/ped/
  camera/HUD suites passed and streaming/freeroam compiled), then applied to
  the worktree; final full `run_freeroam.py` rerun is recorded in
  `slop/REVC_FREEROAM.md`.

Cross-links: `slop/REVC_FREEROAM.md` (active tracker),
`slop/REVC_PORT_INDEX.md` (full module map), `slop/REVC_VERTICAL_SLICE.md`.
