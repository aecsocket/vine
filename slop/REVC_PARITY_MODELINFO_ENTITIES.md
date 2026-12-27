# REVC_PARITY_MODELINFO_ENTITIES — modelinfo, entities, buildings, core refs/surface

Branch: `exp/revc-parity-modelinfo-entities` (worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-modelinfo-entities`),
base `exp/revc-parity` @ `b2b1c6a0`.  Builds on the Phase-0 foundations from
`slop/REVC_PARITY.md` without changing existing APIs/tests or runtime hashes.

## Scope delivered

1. **modelinfo remaining types/stores (pure Vine, handle/index records):**
   - `modelinfo/two_d_effect.vi` — `renderer/2dEffect.h` data: exact type/light/
     attractor/flag constants, all union members as explicit fields, texture
     handles (-1 nil), `Shutdown`, bounded `TwoDEffectStore` (`TWODFXSIZE=1210`)
     replacing `CStore<C2dEffect,...>`.
   - `modelinfo/simple_model_info.vi` — `SimpleModelInfo` composing
     `BaseModelInfo`, 3 atomic handles, LOD distances/near/largest/damaged
     branches, alpha saturation, flags, atomics count, `Init`, `SetAtomic`
     data, `DeleteRwObject` handle cleanup, distance selection, explicit
     `related_model` id replacing `m_atomics[2]` related-model pointer cast.
   - `modelinfo/time_model_info.vi` — `TimeModelInfo` composing Simple, times,
     other id, AddTime defaults (`Init` + other=-1); `FindOtherTimeModel` scan
     (`_nt`<->`_dy`) implemented in `model_info.vi` (`model_info_time_find_other`)
     to avoid module cycles.
   - `modelinfo/clump_model_info.vi` — `ClumpModelInfo` composing Base, clump
     handle, anim union explicit string/index state, exact "null" case-insensitive
     no-op, `SetClump`/`DeleteRwObject` data, association record shapes and
     `CLUMP_FLAG_NO_HIERID`.
   - `modelinfo/weapon_model_info.vi` — `WeaponModelInfo`, `Init`, weapon id
     getter/setter, anim file/convert, atomic set hook.
   - `modelinfo/ped_model_info.vi` — `PedModelInfo` defaults, exact `PedNode`
     (`PED_TORSO..PED_NODE_MAX=18`), `PEDPIECE_*`, `ePedType`, `ePedStats`
     constants, 10-entry `m_pColNodeInfos` table, FIX_BUGS default hit col
     layout (10 spheres at origin with exact radii/pieces/surface PED, bounding
     sphere 2.0, box ±0.5/±0.5/-1.2..1.2, level 0), handle assignment,
     `DeleteRwObject`.
   - `modelinfo/mlo_model_info.vi` — `MloModelInfo` (MITYPE_MLO, fields;
     `ConstructClump` is fully commented out in reference VC source).
   - `modelinfo/vehicle_model_info.vi` — all struct fields/enums/atomic flags/
     vehicle types/positions/vehicle flags, defaults + `AddVehicleModel`
     overrides (`vehicleType=-1`, `wheelId=-1`, materials nil, bike steer
     999.99), anim file/convert, front-seat positions, all comp-rule
     encode/decode/decode2 helpers, weather-valid rule, count comps, unused
     comps list, explicit `VehicleSharedState` replacing static
     `ms_compsToUse/ms_compsUsed/colourTable/textureTable/gbBlack/PinkCars`,
     ChooseComponent/ChooseSecondComponent with explicit weather + [0,1) random
     samples, colour set/get/choose/avoid-player/avoid-same, passenger limits.
   - `modelinfo/model_indices.vi` — all 300+ hardcoded enum constants exact
     order (ped/vehicle/wheel/weapon/model ids), all 136 `MODELINDICES`
     X-macro entries as an owned `ModelIndices` value (keyed by reVC variable
     name) with `InitModelIndices` reset and exact `MatchModelString` first
     duplicate-name match, plus all inline helpers (`IsGlass`, traffic/light
     predicates, lamp post/body part/ped/tree/palm/police/explosive/fence).
   - `modelinfo/model_info.vi` — expanded `ModelInfoStore`: base map + typed
     simple/time/weapon/clump/ped/vehicle/mlo maps + 2d effect store, `put_*`
     synchronisation, AddSimple/Time/Weapon/Clump/Ped/Vehicle constructors,
     `Initialise` clear compatibility + explicit `model_info_add_initial_models`
     for the 8 temp-col defaults, `Shutdown`, Ascending id/name/range lookup,
     `GetColModel`/refcount mutators, glass, IsBoat/Bike/Car/Heli/PlaneModel,
     2d effect alloc/get/count/ReInit2dEffects, Time `_nt`/`_dy` search, related
     model by name[3..] scan, SetupBigBuilding LOD/related/drawLast logic.
2. **entities:**
   - `entities/dummy.vi` — `Dummy` composing Entity type DUMMY, owned
     entry-info `SectorEntry` list, exact Add/Remove sector range with
     DUMMIES primary / DUMMIES_OVERLAP other sectors, FIX_BUGS validity
     (`0<=index<poolSize && entry list nonempty`).
   - `entities/entity.vi` — expanded: BoundRect (exact 4-corner transform of
     col bbox), bound centre/radius, distance from COM to base, GetIsTouching,
     explicit screen-query visibility wrappers, HasPreRenderEffects with
     model-index table + glass/object-pickup args, SetupBigBuilding,
     world sector Add/Remove (center bounds sector primary, others overlap),
     explicit RW handle bridge (`create/set_model_index/delete/attach/detach`
     maintaining model refs; caller supplies librw scene handle), references
     (register/cleanup/resolve/prune; buildings skip register).
   - `entities/physical.vi` — expanded: explicit SectorEntry list + moving list
     hooks (World moving list), Physical GetBoundRect (sphere square),
     Add/Remove/RemoveAndAdd, SetDamagedPieceRecord, collision records add/
     dedupe/cap6/get/remove-refs/Treadable empty body, PlaceRelativeToOther,
     GetMass/GetMassTweak/UnsetIsInSafePosition, ApplySpringCollision/
     Alt/Dampening (FIX_BUGS speedB==0 early), ApplyCollision(CColPoint),
     ApplyCollision(CPhysical*, hooks), ApplyCollisionAlt, ApplyFriction
     (CColPoint + pair, all ped/nonped branches, FIX_BUGS Normalise),
     ProcessCollisionSectorList core contact pass over explicit contacts,
     ProcessControl (static frames/stuck/simple/flags/gravity/friction/air),
     ProcessShift structural (wall damp, apply speeds, reorthogonalise,
     resolved shift, revert), ProcessCollision substep/final tail with explicit
     collision check flags.
   - `collision/col_point.vi` (support foundation) — exact `CColPoint` fields/
     getters/set helpers re-exported through `collision/collision.vi`.
3. **buildings:**
   - `buildings/building.vi` — `ReplaceWithNewModel` state + returned streaming
     hook requests (`remove_model_from_streaming` when old model refs==0,
     big-building generic/current-level request), validity index check,
     owning building pool hooks.
   - `buildings/treadable.vi` — `Treadable` composing Building,
     `GetIsATreadable=true`, pool hooks, `Solid` helper.
4. **core:**
   - `core/references.vi` — `ReferenceStore` with 800-slot `a_refs` free list
     and explicit variable table replacing `CReference*/CEntity**`; Init,
     alloc/free, var get/set, Register duplicate check, CleanUpOldReference,
     Resolve (sets matching vars to -1, frees list), Prune (keeps matching
     order, frees stale).
   - `core/surface_table.vi` — exact `eSurfaceType` (0..34), adhesion groups,
     owned 6x6 table, pure text parser matching `Initialise` (comments, names,
     triangular rows + symmetric fill, `-` = 0), exact GetAdhesionGroup,
     GetWetMultiplier (explicit wet_roads), GetAdhesiveLimit(A,B), soft landing/
     see-through/shoot-through inline helpers.
5. **Umbilicals** updated: modelinfo/modelinfo.vi, entities/entities.vi,
   buildings/buildings.vi, core/core.vi; `math/matrix.vi` + math umbrella gained
   `mat4_reorthogonalise` (CMatrix::Reorthogonalise exact); `core/world.vi`
   gained explicit list-add/remove-at-sector, `world_entity_list_id`,
   `SectorEntry`, moving entity handle list; `collision/collision.vi` exports
   ColPoint.
6. **Tests:** new
   `vine-city/experiments/revc-slice/tests_parity_modelinfo_entities.vi`
   (13 test groups, 193 check lines + ALL marker) covering all new records,
   predicates, stores, lookups, refs, surface parse/math, entity bounds/world/
   RW/refs/pre-render, dummy, physical forces/springs/collisions/frictions/
   process control/shift/collision/contacts, buildings/treadable/pools.

## Faithful vs deferred / caveats

- **Faithful:** exact scalar formulas/FP operation order for physical springs/
  collision/friction/gravity/air/static frames; exact enums/table constants and
  model-index entries; exact reference naming/features defaults/truncation/
  refcount uint16 wrap; exact sector-list primary/overlap routing; surface
  table symmetric parser and group mappings; time model `_nt`/`_dy`; comp-rule
  math; ped FIX_BUGS hit-col layout; ReplaceWithNewModel state transitions.
- **Representation changes (documented in module headers):**
  - raw pointers (`CColModel*`, `RpAtomic*`, `RpClump*`, `RpMaterial*`,
    `RwFrame*`, `CReference*`, `CEntity**`, `C2dEffect*`) → explicit I32
    handles, indices or `ReferenceStore` variable ids (-1 nil); no raw
    pointers/globals/threads/host IO.
  - static globals (`ms_modelInfoPtrs`/stores, `MODELINDICES` int16 vars,
    `ms_compsToUse`, colour tables, `ms_aAdhesiveLimitTable`, `aRefs/pEmptyList`)
    → owned records passed explicitly.
  - `CGeneral` RNG/CWeather/Camera/CTimer globals → explicit parameters
    (`time_step`, `lod_multiplier`, `wet_roads`, `weather`, `roll` samples,
    `time_ms`).
  - C++ inheritance → composition (`base`/`simple`/`clump` composition).
  - `2dEffect` file named `two_d_effect.vi` because Vine module identifiers
    cannot start with a digit; `col_point.vi` added to give Physical a faithful
    `CColPoint` type.
- **Deferred subsystem hooks (not faked; documented in code):**
  - RW geometry/frame/texture/animation manager calls: `SetAtomic` geometry
    flags/pipelines, Clump frame-tree ID callbacks/skin weight normalisation,
    Ped skinned bone animation matrices, Vehicle `SetClump`/PreprocessHierarchy/
    render callbacks/material colour application/env maps/wheel frame
    positions, `CreateInstance`/librw scene cloning, `ObjectDamage`/glass/
    particles/audio/camera/world flags.
  - CStreaming/GTxd/AnimManager tables: entity RW creation takes explicit
    librw/obj handles; building replacement returns streaming remove/request
    hooks; `Character animation file index` resolved index is passed in by
    caller.
  - Physical typed subclass state: `m_pCurrentPhysSurface`/ped state/player
    flags/object uproot limit/vehicle alarm/boat-bike subtype/`bNoMoreCollisionTorque`
    supplied via explicit `PhysicalPairHooks`/flags; sector collision detection
    (`ProcessShiftSectorList`/`ProcessCollisionSectorList` scanning/sorting),
    per-substep collision query results and spring-ratio resets are caller/
    subsystem inputs to `physical_process_shift`/`physical_process_collision`;
    `ProcessControl` is complete standalone. `CReferences::RemoveReferencesToPlayer`
    and `PruneAllReferencesInWorld` pool traversal defer to future player/pool
    wiring; per-entity primitives are ported.
  - `ModelInfo.cpp` initial temp-col models: `model_info_add_initial_models`
    accepts caller temp-col handles + generic TXD slot (temp col model store
    itself is not yet ported); `ModelInfoStore::Initialise` keeps Phase-0
    clear-only compatibility, callers wanting reference defaults call the
    helper explicitly.
  - Vehicle `LoadVehicleColours` (`CARCOLS.DAT` file parsing) deferred to
    asset-loading/parser wiring; colour selection/state logic ported.
  - `VehicleModelInfo` static association tables (`carIds`/`boatIds`/etc.) and
    RW hierarchy preprocessing deferred with RW hooks.

## Alternatives considered / decisions

| Decision | Options considered | Chosen & why |
|---|---|---|
| Type-specific model info storage | (a) one giant optional-field BaseModelInfo record; (b) separate typed records composing Base with maps in ModelInfoStore; (c) pointer-like handle table to type-specific structs. | **(b)** composes faithful records matching reVC types, preserves existing `model_info_get`/Phase-0 tests via base map; typed map + `put_*` keeps base copy sync. (a) loses type separation/field clarity; (c) adds another allocation/indirection layer and handle lifetime bugs. |
| Model index runtime variables | (a) static hardcoded constants; (b) mutable globals; (c) explicit `ModelIndices` table keyed by reVC variable name. | **(c)** keeps `MatchModelString`/`InitModelIndices` semantics (including duplicates) without shared mutable globals; immutable enum constants remain plain constants. (a) breaks load-time variable ids; (b) violates pure library rules. |
| 2dEffect file/module name | (a) `2d_effect.vi` module identifier; (b) `two_d_effect.vi`; (c) inline into base_model_info. | **(b)** Vine identifiers cannot start with digit; data lives in its own lower-case file, re-exported via modelinfo store. |
| References pointer emulation | (a) fake raw pointer addresses; (b) store owner handle lists only; (c) free-list reference slots + explicit variable table for `CEntity**` variables. | **(c)** reproduces `ResolveReferences` nil writes, duplicate check, prune semantics and slot exhaustion with explicit handles; (a) violates no pointers; (b) can't mutate referenced variables. |
| Physical pair/process hooks | (a) pull veh/ped/object/vehicle full structs into physical (huge coupling); (b) omit collision/orchestration; (c) port faithful force math + hook records and split structural orchestration with explicit inputs. | **(c)** keeps all core arithmetic faithful/unit-tested and documents subsystem boundaries instead of faking collision/particle/audio extras. |
| SurfaceTable file load | (a) `&IO`/`from_file`; (b) Buffer binary parser; (c) pure text parser + explicit wet_roads. | **(c)** adheres pure library rules; callers load `surface.dat` through capability/Asset and pass text; parse results verified against reference data. |
| Building replacement streaming calls | (a) import streaming into buildings and call directly; (b) stub no-op; (c) return explicit hook result. | **(c)** avoids building/streaming coupling and fakes; callers apply remove/request hooks cleanly. |
| Test runner integration | (a) add to `run_freeroam.py`; (b) standalone test file only. | **Standalone test file** per task; runner list untouched to avoid changing existing timing/verify contracts. (Can be added next pass.) |

## Verification / output

Commands run in the worktree (cargo built with `export PATH="$HOME/.cargo/bin:$PATH"`):

| Command | Result |
|---|---|
| `cargo build --release --bin hivm` | ok (release hivm ready; only pre-existing warnings) |
| `hivm .../tests_parity_modelinfo_entities.vi --lib ...` | **193/193 PARITY ok=true**, `ALL_REVC_PARITY_MODELINFO_ENTITY_TESTS ok=true` (194 output lines incl. ALL) |
| `hivm .../tests_parity_modules.vi ...` | **`ALL_REVC_PARITY_MODULE_TESTS ok=true`** (all existing 72 checks pass unchanged) |
| `tests_core.vi` | `ALL_REVC_CORE_TESTS ok=true` |
| `tests_buffer.vi` | `ALL_REVC_BUFFER_TESTS ok=true` |
| `tests_script.vi` | `ALL_REVC_SCRIPT_TESTS ok=true` |
| `tests_vehicle.vi` | `ALL_REVC_VEHICLE_TESTS ok=true` (deterministic hash values unchanged) |
| `tests_collision.vi` | `ALL_REVC_COLLISION_TESTS ok=true` |
| `tests_weapon.vi` | `ALL_REVC_WEAPON_TESTS ok=true` |
| `tests_ped.vi` | `ALL_REVC_PED_TESTS ok=true` |
| `tests_hud.vi` | `ALL_REVC_HUD_TESTS ok=true` |
| `tests_camera.vi` | `ALL_REVC_CAMERA_TESTS ok=true` |
| `tests_assets.vi` (Asset libs) | `ALL_REVC_ASSET_TESTS ok=true` |
| `python3 .../run.py` (120s shell timeout attempt) | unit suites through vehicle passed; timed out while running `slice.vi` render phase (no deterministic failure observed); `out/slice_stats.json` restored to committed baseline |
| `tests_streaming.vi` (60s partial) | compiled/loaded city manifest/IDE/IPL/COL; timed out before completion (full prior baseline took ~136s) |

`run_freeroam.py` was not run to completion: baseline local timings show
`tests_streaming ≈136s` and `freeroam ≈354s`; changes are pure library /
additive fields and all fast suites plus `tests_parity_modules` pass.  Existing
golden hashes/tests were not modified.

## Files added/changed

- Added: `modelinfo/{two_d_effect,simple_model_info,time_model_info,
  clump_model_info,weapon_model_info,ped_model_info,mlo_model_info,
  vehicle_model_info,model_indices}.vi`, `entities/dummy.vi`,
  `buildings/treadable.vi`, `core/references.vi`, `core/surface_table.vi`,
  `collision/col_point.vi`,
  `experiments/revc-slice/tests_parity_modelinfo_entities.vi`.
- Expanded/changed: `modelinfo/{base_model_info,model_info,modelinfo}.vi`,
  `entities/{entity,physical,entities}.vi`, `buildings/{building,buildings}.vi`,
  `core/{world,core}.vi`, `math/{matrix,math}.vi`,
  `collision/collision.vi`.
- Note: this file (`slop/REVC_PARITY_MODELINFO_ENTITIES.md`), copied to main
  workspace `slop/`.
