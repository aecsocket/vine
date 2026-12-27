# REVC_PARITY_FIX_AUDIO_OBJECTS — H-4 / M-3 / M-4 follow-up

Worktree: `/var/home/boris/Projects/worktrees/vine-city/exp-revc-fix-audio-objects`
Branch: `exp/revc-fix-audio-objects` (based on `exp/revc-parity` @ `6e75a34e`)
Date: 2026-12-27
Audit source: `slop/REVC_PARITY_AUDIT.md` sections H-4, M-3, M-4.
Cross-links: `slop/REVC_PARITY_AUDIO.md`, `slop/REVC_PARITY_WEAPONS_OBJECTS.md`,
`slop/REVC_PARITY.md`.

## 1. Fixes landed

### H-4 — Garage audio state/type/frame control flow (`audio/audio_logic.vi`)

- Replaced raw state/type numbers with the Garages.h constants imported from
  `control/garages.vi`: `GS_CLOSING = 2`, `GS_OPENING = 3`,
  `GS_AFTERDROPOFF = 6`, `GARAGE_NONE = 0`, `GARAGE_CRUSHER = 13`.
- Ported `cAudioManager::ProcessGarages` (`AudioLogic.cpp:9296-9417`) control
  flow literally:
  - skip garages with `garage_type == GARAGE_NONE` or no door (`present`);
  - distance check and door-loop volume gate use `GARAGES_MAX_DIST = 80`;
  - non-crusher open/closing/after-dropoff adds `SFX_GARAGE_DOOR_LOOP`
    (`frequency = 13961`, counter `i`, non-static, `frames_to_play = 3`);
  - crusher opening/closing adds `SFX_FISHING_BOAT_IDLE`
    (`frequency = 6543`, counter `i`, non-static);
  - crusher `GS_AFTERDROPOFF` on odd `frame_counter` adds random
    `SFX_COL_CAR_1` / `SFX_COL_CAR_PANEL_1` with base-frequency half plus
    `RandomDisplacement`, static looping, counter `garage_i_sound++` clamped
    to `>= 32`;
  - crusher `GS_AFTERDROPOFF` on even `frame_counter` models the reference
    `goto CheckGarageEvents` with a `mut_skip_common` flag: it skips the
    common queue-add tail but still runs the per-garage event loop;
  - door events (`SOUND_GARAGE_DOOR_CLOSED` / `_OPENED`) use
    `SFX_COL_CAR_PANEL_2`/`6735` for crushers, `SFX_COL_CAR_PANEL_2`/`22000`
    for opened normal garages, `SFX_COL_GARAGE_DOOR_1`/`18000` for closed
    normal garages, with priority 4/static/loop/counter `garage_i_sound++`
    and loop-offset reset.
- Copied `g.pos` into `queue_sample.pos` as a fresh `Vec3` value so mutating
  the source garage position cannot alias the persistent queue sample.

### M-3 — Rocket seek projectile orientation/velocity (`weapons/projectile_info.vi`)

- Added `CGeneral::GetRadianAngleBetweenPoints` helper matching
  `core/General.h:74` and ported the `has_seek_target` branch of
  `CProjectileInfo::AddProjectile` (`ProjectileInfo.cpp:89-95`) exactly:
  - `ry = GetRadianAngleBetweenPoints(1.0, target.z, 1.0, pos.z)`;
  - `rz = Atan2(-forward.x, forward.y)`;
  - `vy = 0.35 * speed + 0.15`;
  - `matrix = SetTranslate(0, 1, 1)` then `Rotate(0, ry, rz)` then
    `matrix.pos += pos`;
  - `velocity = Multiply3x3(matrix, (0, vy, 0))`.
- Removed the discarded `ry` and Z-only `mat4_from_pos_rot_z` construction.
  Note that the reference `ry` call is intentionally preserved verbatim
  (including its quirky `GetRadianAngleBetweenPoints` result of `0` when the
  target is strictly above `pos.z` and `-PI` otherwise); this is what the
  reference actually executes, not a true look-at pitch.
- Non-seek/non-player and player camera paths are unchanged.

### M-4 — ParticleObject water splashes (`objects/particle_object.vi`)

- Split the shared simplified branch into separate literal ports of
  `POBJECT_PED_WATER_SPLASH` (`ParticleObject.cpp:656-761`) and
  `POBJECT_CAR_WATER_SPLASH` (`ParticleObject.cpp:763-866`):
  - ped: 3 angles × 4 positions of rubber-smoke + car-splash pairs
    (`0.75` radius, `0.05` tangential velocity, z RNG `0.04..0.08`, smoke size
    `0.1..0.8` color `(255,255,255,196)`, car splash size `0.1..0.5`) plus
    1-iteration four-position car-splash post pass (`0.5` radius, x/y RNG
    `-0.25..0.25`, z RNG `0.05..0.25`, size `0.4..1.0`);
  - car: one RNG smoke size `1.0..2.5`, 3 angles × 4 positions at `2.0`
    radius with x/y RNG `-0.5..0.5`, z RNG `0.01..0.03`, smoke size fixed,
    car-splash size `0.0`; post pass at `1.25` radius, x/y RNG `-0.1..0.1`,
    z RNG `0.26..0.53`, size `0.0`.
- Added `CParticle::Cos`/`Sin` table-index semantics
  (`Particle.cpp:321-327`: index `i` maps to angle
  `DEGTORAD(i * 360 / 1024)`); using radian `cos_f32(90*i)` / `sin_f32(90*i)`
  was wrong as well as the old shared layout.
- Preserved the existing deterministic `ParticleObjectManager` RNG engine and
  left-to-right draw order. Ped splash consumes 52 RNG draws; car splash
  consumes 49 (1 smoke size + 36 main + 12 post). Both emit 28 particles:
  12 rubber smoke and 16 car splash.

## 2. Tests added

- `tests_parity_audio.vi`: `test_garage_audio` (15 checks):
  `garage.constants`, `garage.door_loop_opening`, `garage.door_loop_closing`,
  `garage.non_crusher_afterdropoff_loop`, `garage.crusher_opening_boat_idle`,
  `garage.crusher_closing_boat_idle`,
  `garage.raw_state_no_longer_afterdropoff`,
  `garage.crusher_afterdropoff_odd`, `garage.crusher_afterdropoff_even_skips_common`,
  `garage.crusher_even_frame_event_only`, `garage.event_opened`,
  `garage.event_closed`, `garage.counter_clamp`, `garage.none_type_skipped`,
  `garage.out_of_range`.
- `tests_parity_weapons_objects.vi`:
  - projectile seek checks: `proj.seek_elevated_target_above`,
    `proj.seek_target_below_pitch`, `proj.seek_elevated_moving_target`,
    `proj.rocket_non_seek_unchanged` (plus existing `proj.*` coverage);
  - `test_water_splashes` (9 checks): `po.ped_splash_count_types`,
    `po.ped_splash_main_params`, `po.ped_splash_table_trig_post`,
    `po.ped_splash_rng_sequence`, `po.car_splash_count_types`,
    `po.car_splash_main_params`, `po.car_splash_post_and_trig`,
    `po.car_splash_rng_sequence`, `po.splash_rng_deterministic`.

Note on test mutation: the suite mutates garage fields through
`scene.garages.at(0).assume().*` rather than keeping a long-lived `let &g`
alias across repeated `audio_logic_process_garages` calls; the latter showed
aliasing/reordering surprises in Vine and obscured the first test call. This
does not affect the library API (which reads `scene.garages.get(i)` fresh each
call).

## 3. Alternatives considered / rejected / deferred

| Option | Idea | Why rejected / deferred |
|---|---|---|
| M-3 true look-at pitch | Compute real 3D yaw/pitch toward `seek_target_pos` and tilt velocity upward. | Would diverge from `ProjectileInfo.cpp:89-95`, which uses `GetRadianAngleBetweenPoints(1,targetZ,1,posZ)` and `Rotate(0,ry,rz)` (the Y rotation leaves local +Y velocity unchanged and flips up/z offset for targets at/below launch height). Selected literal reference behavior with tests locking the exact matrix/velocity. |
| H-4 refactor loop into early-return / event helper | Extract common sample-add and event handling into helpers. | Literal `goto CheckGarageEvents` only skips the common tail, not the event loop; a `mut_skip_common` flag keeps the shape obvious and avoids changing event ordering or single persistent `queue_sample`. |
| H-4 add reflection flag to `SoundSample` | Model `SET_SOUND_REFLECTION` for garage events. | Existing audio port has no reflection field on `SoundSample`; not part of H-4 constants/control-flow mismatch and would touch audio_enums/manager outside the owned file scope. Deferred. |
| M-4 reuse `renderer/particle.vi` tables | Import `ParticleState` sin/cos tables into ParticleObject. | ParticleObject is a pure object-layer library with its own manager and no ParticleState; a small local `CParticle` table-index helper avoids a dependency cycle and matches table semantics. |
| M-4 also correct fire-hydrant/fountain trig | Use same CParticle table-index helper in other ParticleObject branches. | Current `POBJECT_FIRE_HYDRANT` / `POBJECT_WATER_FOUNTAIN_VERT` still use radian `cos_f32(180*i)`/`sin_f32(180*i)`. Out of the M-4 water-splash scope; noted as a potential follow-up rather than changed silently. |
| M-4 change RNG engine | Use a C `rand()` clone to match `CGeneral::GetRandomNumber`. | Project convention already uses the owned deterministic `ParticleObjectManager` LCG; task requires preserving deterministic RNG sequence. Tests lock draw counts/seeds for both splash types. |

## 4. Verification

Build:
```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release --bin hivm
```
Result: `Finished release profile` (existing hivm warnings only).

Tests (all with `--lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless`):
- `tests_parity_audio.vi`: **157 checks ok=true, 0 ok=false**,
  `ALL_REVC_PARITY_AUDIO_TESTS ok=true`.
- `tests_parity_weapons_objects.vi`: **224 checks ok=true, 0 ok=false**,
  `ALL_REVC_PARITY_WEAPONS_OBJECTS ok=true`.
- `tests_parity_modules.vi`: **73 checks ok=true, 0 ok=false**,
  `ALL_REVC_PARITY_MODULE_TESTS ok=true`.

Boundary/purity (`verify.py::check_boundary`):
- `boundary.revc_files_present` PASS (262 files)
- `boundary.no_raw_io_or_kernel_in_revc` PASS
- `boundary.no_host_file_reads_in_revc` PASS
- `boundary.no_shared_mutable_or_threads` PASS
- `boundary.no_placeholder_modules` PASS

`git diff --check`: clean.

## 5. Caveats / follow-ups

- Sound IO remains intentionally deferred; only game logic/state/queue records
  changed.
- `ProcessGarages` still consumes the explicit `AudioLogicScene.garages`
  adapter (`present` stands in for non-nil door1, `audio_entity_id` remains
  available for external wiring); no new integration globals.
- Existing adjacent water-fountain/fire-hydrant `CParticle::Cos/Sin` usage
  remains radian-based and is a candidate for a separate parity fix.
