# REVC_PARITY_WEAPONS_OBJECTS — weapons breadth + objects area port

Branch/worktree: `exp/revc-parity-weapons-objects` @
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-weapons-objects`
Base: `exp/revc-parity` @ `b2b1c6a0`.  References are read-only under
`vine-city/references/reVC/src/{weapons,objects}`.

This pass ports the remaining reVC `weapons/` files and the whole `objects/`
area as pure Vine library modules, using explicit owned state/handles and
data-record hooks for world/particle/audio/damage/renderer side effects.

## 1. Files added / expanded

### weapons/ (reVC basenames)
- `vine-city/revc/weapons/projectile_info.vi` (ProjectileInfo.h/.cpp):
  `ProjectileInfoStore` with 32 `ProjectileInfo` + embedded `ProjectileObject`
  slots (`has_projectile` replaces `ms_apProjectile[]`), `Initialise`/
  `Shutdown`, `AddProjectile` (rocket/molotov/tear-gas/grenade/detonator
  trajectories, models `MI_MISSILE`/`MI_TEARGAS`/`MI_MOLOTOV`/`MI_GRENADE`,
  gravity/elasticity/special response, camera/seek/matrix inputs),
  `RemoveProjectile` (triggers grenade/molotov/rocket explosions),
  `RemoveNotAdd`, `Update` (boundary removal, tear-gas particles/choking event,
  rocket smoke trail + +7% speed, LOS/rocket collision impact, molotov
  source-distance LOS, detonator timer/availability), `IsProjectileInRange`,
  `RemoveDetonatorProjectiles`, `RemoveAllProjectiles`,
  `RemoveIfThisIsAProjectile` (explicit slot identity).
- `vine-city/revc/weapons/bullet_info.vi` (BulletInfo.h/.cpp):
  100-slot `BulletInfoStore`, `Initialise`/`Shutdown`, `AddBullet` (weapon.dat
  damage lookup, 1000 ms timer), `Update` (boundary, half-step motion, expiry
  same-frame processing quirk preserved, ped/vehicle wheel/body/object/building
  impact gameplay + hooks, sniper/laser audio/stats/glass/explosive hooks,
  global sniper line capture), `TestForSniperBullet` FIX_BUGS line-box test.
- `vine-city/revc/weapons/shot_info.vi` (ShotInfo.h/.cpp):
  `ShotInfoStore` with 100 slots + exact `ms_afRandTable` 20 values,
  `Initialise`/`Shutdown`, `AddShot` (normalization, `m_fSpread` x/y/z quirk,
  RAND_SPEED scaling), `Update` (timeout, SLOWS_DOWN/EXPANDS, movement,
  `Max(1, radius)` squared-distance comparison quirk, near-ped fire/flee/sprint
  events, every-4th-frame cars-on-fire event).
- `vine-city/revc/weapons/explosion.vi` (Explosion.h/.cpp):
  `ExplosionManager` with 48 slots + audio handle + explicit RNG; all
  `eExplosionType` values/configs (radii/power/stop/start/propagation/lifetime
  particle expiry), molotov water-discard/ground fire, car/boat/vehicle jet
  event, heli/barrel particle loops, update (radius propagation, expiry
  triggering, molotov/vehicle/tank/heli/barrel update branches, iteration
  increment/reset), accessors/test-in-area/remove-in-area/clear/shutdown.
- `vine-city/revc/weapons/weapon_effects.vi` (WeaponEffects.h/.cpp):
  `WeaponEffects` crosshair state (`Init`/`Shutdown`/`MarkTarget` preserving
  ignored colors/`ClearCrossHair`/`Render` two-sprite draws + rotation wrap +
  crosshair size table) and shared explicit `WeaponHooks` event logs
  (audio/particles/damage/world/visual) replacing globals/IO.
- `vine-city/revc/weapons/weapon.vi`: existing `WeaponState`/`weapon_fire`/
  `weapon_melee` V0 APIs kept behavior-identical (old `tests_weapon.vi` still
  passes, including its deferred projectile/area no-fire assertions). Added
  full `WeaponRuntime` (`projectiles`/`explosions`/`shots`/`bullets`/`effects`),
  `WeaponFireCtx` (explicit shooter/camera/pose/mode/power inputs),
  `weapon_runtime_fire` dispatching instant/melee legacy path + sniper bullets
  + projectiles + flamethrower area effects + camera photo + detonator,
  `weapon_runtime_update` ordering ShotInfo -> Explosion -> ProjectileInfo ->
  BulletInfo, `fire_one_instant_hit_round`, `weapon_blow_up_explosive_things`,
  runtime crosshair helpers.  `weapons/weapons.vi` declares all seven modules.
- `vine-city/revc/weapons/weapon_info.vi`: unchanged parser/enums plus
  integration use from runtime/new modules.

### objects/ (new area umbrella + reVC basenames)
- `vine-city/revc/objects/objects.vi` umbrella; root `revc.vi` declares
  `pub mod objects;`.
- `objects/object_data.vi` (ObjectData.h/.cpp): `ObjectInfo`,
  `ObjectDataStore[NUMOBJECTINFO=210]`, built-in records 0..3, deterministic
  object.dat parser (`;` comments, `*` end, comma/space fields, buoyancy
  formula, model-name -> object-id assignment rules incl. record-2 quirk).
- `objects/object.vi` (Object.h/.cpp): `Object` composing `Physical`,
  `eObjectCreatedBy`/collision-response/damage-effect enums and model ids,
  constructors/defaults, `object_init_basic`, `object_set_data`
  (CObjectData::SetObjectData; placed here to avoid module cycle), dummy-field
  constructor, process control (beachball friction/kick/score quirk, RCBomb
  torque/decay, buoyancy, explosive barrel random trigger, big-building safe
  flag), teleport, render hook (cull/no-render + yacht boat splash), lighting
  predicates, full damage state machine/particle/audio hooks for all damage
  effect ids, ref-model info, CanBeDeleted, explicit CPool-backed `ObjectStore`
  + DeleteAll mission/temp/area helpers, ObjectHooks event log.
- `objects/particle_object.vi` (ParticleObject.h/.cpp): 70-object manager with
  exact unused/close/far linked-list indices + move-to-list, 8 audio hydrants,
  all POBJECT_* configs, typed AddObject, RemoveObject, close/far update
  (proximity 100 m transition, skip frames, creation chance sign quirk,
  representative spawn layouts, hydrant lifecycle, remove timer),
  UpdateAll far-list 32-frame scheduling, expireable/remove-all helpers,
  particle spawn/audio event logs.
- `objects/stinger.vi` (Stinger.h/.cpp): `StingerSegment` CObject defaults,
  `Stinger` init/remove/deploy (24-segment world cap, owner movement/anim
  conditions), process state machine (NONE/DEPLOYING/DEPLOYED/UNDEPLOYING/
  REMOVE), deploy geometry interpolation/orientation, explicit vehicle-probe
  burst-tyre check with car/bike wheel mapping and smoke particle events.
- `objects/cutscene_object.vi` (CutsceneObject.h/.cpp): `CutsceneObject`
  composing Object, defaults, model set, ped shadow predicate, process control
  (attached matrix or time-step scale + ApplyMoveSpeed), pre-render/render/
  lighting hooks.
- `objects/projectile.vi` (Projectile.h/.cpp): `ProjectileObject` constructor
  fields (mass/turn/air/elasticity/buoyancy/explosion-proof/model/mission
  creator) used by ProjectileInfoStore.
- `objects/dummy_object.vi` (DummyObject.h/.cpp): `DummyObject` composing
  Entity, default ctor, Object<->Dummy conversions with RW handle transfer,
  model/matrix/level/area preservation.
- Deferred in objects: full CPhysical collision/contact ProcessControl,
  real RwFrame/lighting/timecycle/radar/Blip/CWaterLevel calls, full
  ParticleObject update switch exact random offsets for every type, particle
  binary Save/Load (`COMPATIBLE_SAVES` blob), CPed/CCopPed stinger owner
  mutation/animation adds (event only), real CutsceneShadow/anim/hierarchy
  rendering, CDummy world sector entry lists.

## 2. Faithful coverage vs deferred

Implemented faithful gameplay/data/state logic:
- weapon.dat-driven configs for projectile/bullet/area/camera rows;
  projectile initial velocities/gravity/elasticity/special response/explosion
  times; boundary/range removal; explosion radii/power/stop times etc and
  radius propagation/iteration; bullet damage/timer/half-step motion and
  ped/vehicle/object/wheel impact branching; shot spread normalization/rand
  speed/slow/expand/timeout/near-ped tests; crosshair quirk/table/rotation;
  object.dat parsing/object-id assignment and object data binding/infinite
  mass; damage effect state machine; particle pool/list/configs/update timing;
  stinger deploy/process geometry/burst logic; cutscene process/lighting
  predicates; dummy/projectile constructors.

Deferred / adapted boundaries (documented in module headers):
- Audio/particles/world/renderer are **explicit data-record hook events**
  (`WeaponHooks`, `ObjectHooks`, `ParticleEvents`, `StingerEvents`,
  `CutsceneRenderHooks`), not real IO/engine calls.  Audio ids/entities are
  state events as requested by the task.
- World queries/line-of-sight/entity probes are caller-supplied context
  records (`ProjectileUpdateCtx`, `BulletUpdateCtx`, `ShotUpdateCtx`,
  `ExplosionContext`, `ObjectProcessCtx`, `StingerProcessContext`).  Bullet
  update uses one probe result per update (reVC queries world per bullet).
- Projectile update advances its embedded projectile matrix itself (explicit
  stand-in for unported `CPhysical::ProcessControl`); rocket seek-target
  pitch branch is simplified (vertical rotation approximated with Z rotation
  and original vy scaling).
- Explosion damage (`CWorld::TriggerExplosion`), fires, shadows, coronas and
  shake are emitted as events for caller/world/damage layers; no entity
  damage is applied inside the library.
- Bullet impact damage/tyre/object hooks are events; `CheckForShootingVehicle
  Occupant`, glass/fire/pickup/audio managers and ped animation/blood details
  are hook-level or omitted.
- ShotInfo near-peds are explicit probe records; flee/sprint/fire are events,
  not CPed state mutations.
- Runtime detonator grenade does not mutate CPed weapon inventory to give/select
  Detonator; camera photo does not iterate ped pools; `WEAPONFLAG_HEAVY`/other
  ad-hoc mode restrictions beyond camera mode checks are not wired into the
  runtime path.
- Object render does not sample timecycle colors; `Object::SetupLighting`
  state is returned as bool; `ObjectDamage` uses deterministic explicit
  per-object RNG seed instead of `CGeneral::GetRandomNumber` global; particle
  spawn offsets for complex water/fire/hydrant effects use representative
  layouts of the original counts/types/scale.
- ObjectData::SetObjectData lives in `objects/object.vi` (function name
  `object_set_data`) to avoid an Object<->ObjectData module import cycle.

## 3. Alternatives considered

| Option | Idea | Attractive | Costs / failure modes | Verdict |
|---|---|---|---|---|
| A. Extend old `weapon_fire` directly | Route projectiles/area through the existing V0 `weapon_fire` API | One entry point | Breaks `tests_weapon.vi` which asserts deferred projectile/area/camera types do not fire and preserve legacy ammo/cooldown behavior | Rejected; kept old APIs unchanged and added `weapon_runtime_fire` extended integration |
| B. Raw function-pointer callback structs | Store host function pointers for world/audio/particles/renderer | Direct callbacks | Vine has no raw function pointers/IO; violates pure library rules and inet/HIVM portability | Rejected; explicit event/state hook records (same convention as librw `RasterHooks`) |
| C. Fully transliterate all 3,382 Weapon.cpp lines + 1,345 ParticleObject.cpp lines | Port every weapon mode/assert/particle branch verbatim | Maximum breadth | Large surface, requires unported CPed/CAnim/Fire/Glass/Water/Camera subsystems; would introduce stubs/fakes | Deferred; ported bounded faithful gameplay/data paths and documented hook boundaries |
| D. Keep static global arrays (`ga*`) | Mirror C++ globals directly | Minimal code churn | Violates no-globals/linear ownership rules; non-deterministic shared state | Rejected; owned stores/managers/RNG seeds |
| E. One shared hooks module for weapons + objects | Single event type reused everywhere | Less duplication | Objects is imported by weapons (`objects::projectile`), so objects importing weapons would create a cycle | Rejected; independent `WeaponHooks` and `ObjectHooks` |
| F. Call real audio/renderer directly | Wire DMAudio/CSprite/CParticle calls | Immediate in-game sound/visuals | Breaks pure `revc/` library boundary and HIVM portability; audio IO excluded by task | Rejected; event hooks |
| G. Put `SetObjectData` in `object_data.vi` | Match C++ file split literally | Purity of file mapping | ObjectData needs Object mutation while Object needs ObjectDataStore; causes import cycle | Rejected; function lives in object.vi, documented |
| H. Port world/entity registry now for full collision | Full CWorld entity lists + per-bullet world queries | More end-to-end shooting | Depends on unfinished Entity/Physical/world sectors/streaming and risks changing existing golden hashes | Deferred to world/entity Phase 1/2; explicit probes now |

## 4. Tests

Added `vine-city/experiments/revc-slice/tests_parity_weapons_objects.vi`.
Covers:
- `weapon_info` real weapon.dat rows (rocket/flame/camera configs) and
  `weapon_effects` defaults/init/mark_target color-ignore quirk/render
  screen-fail/two-sprite colors+size/rotation wrap/size table/shutdown.
- `projectile_info`: store defaults, rocket player-camera trajectory/model/
  gravity/elasticity, update advance + 1.07 rocket speed + trail particles,
  LOS impact explosion fields/trigger payload/quick flags, molotov 0.2s min
  scale arc, grenade elasticity/response/model, tear-gas 20s lifetime/
  particles/choking event/elasticity damping, detonator expiry + detonate
  removal, boundary no-explosion, range detect/remove, RemoveNotAdd,
  RemoveIf, RemoveAll.
- `bullet_info`: refill/add/damage/timer, expiry same-frame movement,
  ped hit damage/register/blood, sniper building audio/glass/explosive + line
  box test, sniper ped audio/stats, vehicle wheel burst vs body sparks,
  flamethrower ignition, object static force/nonstatic moving list/infinite
  smash, pool full.
- `shot_info`: rand table, real flamethrower slot, synthetic speed scaling/
  timeout, movement/ignition/flee/sprint/cars-fire, expiry last-frame quirk,
  slow+expand flags, fireproof/player/near-ped checks.
- `explosion`: init/shutdown/clear quirks, grenade fields/shadow/register/
  trigger/shake/corona/particles, accessors/area test/remove area/active
  counter reset, rocket delayed expiry + quick flag + propagation, molotov
  ground fire/update/water discard, car/boat/heli/heli2/mine/barrel/tank/
  heli-bomb configs.
- `weapon_runtime_fire/update`: runtime init, rocket camera-mode gate +
  spawn offset/reload start/ammo/reload complete/update-explosion trigger,
  grenade projectile power/spawn fields, flamethrower area shot + 5 fireballs
  + near-ped ignition/cars fire, sniper mode gate + bullet add/move, camera
  mode/photo ammo, detonator fire, blow-up explosive object, standalone
  instant-hit helper, crosshair runtime helpers/shutdown.
- `object_data`/`object`: object.dat parse built-ins/trafficcone mapping and
  object ID assignment, object defaults/init flags/buoy/weapon/light,
  trafficcone/adrenaline/weapon data binding, beachball friction/kick,
  RCBomb decay, buoyancy force, explosive barrel RNG trigger, big building,
  full damage effects (threshold/change/change-then-smash/smash moving-list
  remove/cardboard/trafficcone/beachball/newstand/vegpalm + audio/particle
  events), CanBeDeleted cases, teleport/render culling/yacht splash/lighting/
  ref model, ObjectStore alloc/get/free/delete mission/temp/area.
- `particle_object`: init 70/0/0, add type configs (steam/dark smoke/color/
  fountain target/hydrant timer+audio/splashes/fire trail/explosion once),
  full capacity/removal/reuse, typed cycles+expiry, small fire skip/chance
  RNG gating + flame/smoke spawn, hydrant spray + expiry audio remove,
  close/far proximity + remove flag, UpdateAll 32-frame scheduling,
  expireable-only removal.
- `stinger`: segment defaults, new/init positions/segments, deploy/rejections/
  24 cap/remove, process NONE->DEPLOYING->DEPLOYED->cop clear->UNDEPLOYING->
  REMOVE, car/bike burst tyres + far vehicle ignored.
- `cutscene_object`, `projectile`, `dummy_object`: defaults/model/shadow
  predicate/process scaling & attached matrix/pre-render/shadow/alpha/render
  cull/lighting, ProjectileObject defaults, Dummy from/to object model/RW
  transfer/level/area/matrix/data binding.

Verification commands/results (worktree):
- `cargo build --release --bin hivm` — ok (warnings only).
- `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_weapons_objects.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` —
  `ALL_REVC_PARITY_WEAPONS_OBJECTS ok=true` (209 named checks all pass).
- `tests_weapon.vi` — `ALL_REVC_WEAPON_TESTS ok=true` (legacy APIs unchanged).
- `tests_parity_modules.vi` — `ALL_REVC_PARITY_MODULE_TESTS ok=true`.
- Existing suites: `tests_core`, `tests_script`, `tests_vehicle`,
  `tests_collision`, `tests_ped`, `tests_camera`, `tests_hud`, `tests_buffer`
  all `ok=true`.
- `cargo test --release -p hivm --lib` — 30 passed, 0 failed.
- `python3 vine-city/experiments/revc-slice/run.py` — 45/45 checks PASS
  (`verify.py` `ok=True`; `tests_core`/`tests_script`/`tests_vehicle`/`slice`
  PASS, `slice.state_hash=1848565296` unchanged; initial run flagged the
  internal helper name `spawn` in `particle_object.vi` via the concurrency
  boundary regex, renamed to `emit_particle`, then `verify.py` passed
  `ok=True (45/45)`).
- `tests_streaming.vi` standalone needs kernel/provider extra libs (not part
  of default command); unaffected by this pass.

Committed locally on `exp/revc-parity-weapons-objects` (not pushed).
