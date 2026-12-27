# reVC Parity Audit

**Worktree:** `worktrees/vine-city/exp-revc-parity-audit` (branch `exp/revc-parity-audit`, based on `exp/revc-parity` @ `77996382`)
**Date:** 2026-12-27
**Scope:** Static, read-only parity audit of the Vine reVC port (`vine-city/revc/**`), `vine-city/experiments/revc-play/play.vi`, `vine-city/experiments/revc-slice/{slice,freeroam}.vi`, and their tests against `vine-city/references/reVC/src/**`.
**Method:** Static source comparison plus targeted searches for approximation markers. No source or reference files were modified. Tests were **not run**: this worktree has no `target/release/hivm` (`no-target`).

## Summary

| Severity | Confirmed findings |
| --- | ---: |
| Critical | 4 |
| High | 13 |
| Medium | 8 |
| Low | 4 |
| **Total** | **29** |

Severity legend used here:

- **Critical** — blocks the intended reVC runtime, corrupts script execution state, or replaces a primary user-visible frame with invented output.
- **High** — major gameplay, subsystem, or persistent visual divergence from the reference.
- **Medium** — conditional/edge-case divergence, or a subsystem whose outputs only affect some states.
- **Low** — minor approximation, stale documentation, or inferred behavior where the reference itself is incomplete.

The most important themes are: the playable free-roam loop is still a legacy parallel runtime rather than the ported reVC runtime; script handlers have parameter-count/IP desyncs and many constant/no-op stubs; HUD/radar contain invented rendering that tests explicitly lock in; and several gameplay constants/tables were manually approximated incorrectly.

Tests that assert invented/wrong behavior are counted above and catalogued separately in [Tests codifying wrong behavior](#tests-codifying-wrong-behavior).

---

## Confirmed mismatches

### Critical

#### C-1 Unwired free-roam runtime bypasses the ported reVC systems

- **Area / module:** integration; experiments `revc-play`, `revc-slice`; `core/cam`, `peds/player_ped`, `vehicles/automobile`, animation.
- **Vine locations:** `vine-city/experiments/revc-play/play.vi:533-534,605-627,688-728`; `vine-city/experiments/revc-slice/freeroam.vi:624-632,711-723,779-823,861-866`; `vine-city/experiments/revc-slice/slice.vi:90-120,410-461`.
- **Reference locations:** `core/Cam.cpp:160-240,1347-1791,2518+`; `peds/PlayerPed.cpp:1664-1915`; `vehicles/Automobile.cpp:264+`.
- **Observed:** `play.vi` renders the player by posing `IDLE_stance`/`IDLE_armed` at time `0.0` every frame (`play.vi:533-534,627`) and drives a free camera (`free_camera_new`, `free_camera_set_*`, `free_camera_set_*_input`) and custom `player_update_on_foot` / `vehicle_update_physics`. `freeroam.vi` has the same static IFP pose and free-camera loop; `slice.vi` uses its own `chase_camera` and `vehicle_update_slice_pad`.
- **Expected:** the game loop should drive the ported reVC `CPlayerPed::ProcessControl`/`CAnimManager`, `CCamera`/`CCam` mode processors, `CWeapon` runtime and `CAutomobile::ProcessControl` path, with the ported systems as the single source of truth.
- **Evidence / repro:** static trace of the frame loops shows no call to the ported CamTrack mode dispatch in `play.vi`/`freeroam.vi`; the only animation pose is an explicit frame-0 IFP pose. This is a known state noted in earlier free-roam notes, but it now blocks parity because the underlying systems exist.
- **Suggested fix / test:** make `play.vi` the real reVC loop harness: create/own `PlayerPed`, animation manager, `CamTrack`/`CameraRig`, weapon runtime and vehicle instances; add an integration test asserting that movement, aiming, weapon fire, vehicle entry and animation state advance in the loop and that no `frame == 0.0` diagnostic pose remains.

#### C-2 Script VM parameter-arity / instruction-pointer desyncs

- **Area / module:** `control/script8.vi`, `control/script3.vi`.
- **Vine locations:** `vine-city/revc/control/script8.vi:30-33,55-56,215-218`; `vine-city/revc/control/script3.vi:540-550,574-588`.
- **Reference locations:** `control/Script8.cpp:63-66,89-96,126-129,130-141`; `control/Script3.cpp:1485-1498,1853-1905` (and commented-out `Script3.cpp:1804-1852`).
- **Observed vs expected:**
  - `SET_MAXIMUM_NUMBER_OF_CARS_IN_GARAGE` and `REGISTER_BEST_POSITION` collect **1** parameter in Vine (`script8.vi:30-33`); reference collects **2** (`Script8.cpp:63-66,126-129`).
  - `GET_BUS_FARES_COLLECTED_BY_PLAYER` writes a hard-coded `0` output without collecting/writing the reference 1-parameter player-index/result cycle (`script8.vi:55-56` vs `Script8.cpp:89-96`).
  - `IS_PLAYER_IN_INFO_ZONE` collects 1 parameter but does not read the 8-byte text label from the script stream (`script8.vi:215-218` vs `Script8.cpp:130-141`), leaving the next command misaligned.
  - `SET_CAR_PROOFS` collects **5** parameters (`script3.vi:540-550`); reference collects **6** and sets five proof flags after the handle (`Script3.cpp:1485-1498`).
  - `GET_RANDOM_CHAR_IN_ZONE` collects 5 float/int parameters and never reads the 8-byte zone label (`script3.vi:574-588`); reference reads the label (when the zone resolves), then collects **3** parameters (`Script3.cpp:1853-1905`). `GET_RANDOM_CHAR_IN_AREA` is commented out in the reference (`Script3.cpp:1804-1852`) while Vine invents an active handler.
- **Evidence / repro:** compare the `collect_parameters` counts at each cited line with `CollectParameters(&m_nIp, N)` and label reads in the reference. Any script issuing these commands will execute subsequent commands from the wrong byte offset or interpret text bytes as parameters.
- **Suggested fix / test:** build a command argument/label specification table (or generate wrappers from the reference command list/metadata), fix each handler to consume labels and parameters exactly, and add VM tests asserting `m_nIp - start` after each command and multi-command programs with the affected commands.

#### C-3 Invented HUD elements, ammo/health rules, and crosshair

- **Area / module:** `renderer/hud.vi`.
- **Vine locations:** `vine-city/revc/renderer/hud.vi:341-368,371-426,455-484,512-541,544-575,614-628`.
- **Reference locations:** `renderer/Hud.cpp:219-405` (crosshair mode/weapon gating and textured sight sprites), `446-475` (ammo formatting), `515-620` (health/armour flashing and gates), `1060-1083` (radar).
- **Observed vs expected:**
  - **Energy bars are invented.** `draw_energy_bars` draws black backing, fill tracks and percentage health/armor bars under the numbers (`hud.vi:341-368`, called at `484`); reference HUD has no energy bars, only text/icon pairs with flash/fade behavior.
  - **Weapon icon fallback is invented.** Non-fist weapons without a loose texture draw a colored bordered box, geometric gun silhouette and weapon-name text (`hud.vi:371-426`, called at `523`); reference loads the weapon model texture from its TXD and draws it at the exact weapon-icon rectangle (`Hud.cpp:481-523`), or draws nothing if unavailable. Fist itself uses a real texture in Vine, so the fallback is asymmetric.
  - **Health/armor gates differ.** Vine always draws numeric health and armor (`hud.vi:455-481`); reference gates the icon/number with flash state and `FRAMECOUNTER & 8`, draws icons only during the visible windows, and only draws armour when `m_fArmour > 1.0` (`Hud.cpp:568-620`). Vine also uses `clamp(...,0,100)`/3-digit padding independently of the reference rounding/flash logic.
  - **Ammo format/order and limits differ.** Vine builds `"{clip}-{reserve}"` (`hud.vi:527-540`); reference builds `"{Ammo}-{Clip}"` with `Ammo = Min(TotalAmmo - AmmoInClip, 9999)` and `Clip = AmmoInClip`, except flamethrower divides both by 10, and suppresses/limits display for `AmmoAmount <= 1 || >= 1000`, frenzy, low slots and detonator (`Hud.cpp:446-475,534-541`). `9999` clipping and the special cases are absent.
  - **Crosshair is invented.** Vine draws a four-arm white/black rectangle crosshair with center dot whenever `aiming` and the weapon is a firearm (`hud.vi:544-575,626-628`); reference crosshair depends on camera mode (`SNIPER`, `ROCKETLAUNCHER`, `M16_1STPERSON`, etc.) and weapon type, uses textured sight sprites, and has separate PC 3rd-person mouse-mode conditions (`Hud.cpp:219-405`).
- **Evidence / repro:** static read of the HUD draw entry and helpers; pixel region tests in `tests_hud.vi` explicitly expect the invented bars/fallback/crosshair/radar (see tests section).
- **Suggested fix / test:** remove energy bars; implement reference ammo string/format helper and use it for HUD; implement flash/fade state and armour >1 gate; load HUD/weapon sprites from model TXDs; gate crosshair on reference camera mode/weapon state. Add unit tests for ammo formatting (normal, flamethrower, 9999 clamp, detonator, frenzy) and camera/weapon crosshair matrix; add pixel tests that expect no bars/fallback.

#### C-4 Radar rendering is an invented dark disc/grid rather than the VC radar map

- **Area / module:** `renderer/radar.vi`.
- **Vine location:** `vine-city/revc/renderer/radar.vi:59-125`.
- **Reference locations:** `renderer/Hud.cpp:1060-1083` (`CRadar::DrawMap`, `HUD_RADARDISC`, `CRadar::DrawBlips`) and `core/Radar.cpp`.
- **Observed:** Vine fills a dark circle, draws horizontal/vertical grid lines, draws the `radardisc` rim sprite, draws north marker and a single clamped rotated blip/centre marker (`radar.vi:59-125`). It does not render the streamed VC map tiles (`radar00..63`), official blip sprites/legend, or the reference `CRadar::DrawMap`/`DrawBlips` parity pipeline; the comment explicitly says map tiles are not part of the loose input.
- **Expected:** `CRadar::DrawMap` draws the radar texture/map around the player using the real game radar tiles, then `HUD_RADARDISC` and official blip drawing in reference transform/layer order.
- **Evidence / repro:** static read of `radar.vi`; the only assets consumed are `radar_disc`, `radar_centre`, `radar_north`, `arrow` and a procedural filled circle/grid.
- **Suggested fix / test:** extend asset loading to the VC radar atlas/tile set (or the actual `radar.txd`/`radar00..63` textures), port `CRadar::DrawMap`/`CalculateRadarBlip` transforms, and compare rendered radar region against reference for heading/player/blip positions. Until then do not count the dark disc/grid as parity.

---

### High

#### H-1 Script8 semantic logic errors

- **Area / module:** `control/script8.vi`.
- **Vine location:** `vine-city/revc/control/script8.vi:40-46,62-83,106-110,133-195,196-218`.
- **Reference location:** `control/Script8.cpp:67-81,224-232,344-350,444-560`.
- **Observed vs expected:**
  - `WANTED_STARS_ARE_FLASHING` unconditionally sets the compare flag false (`script8.vi:40-42`); reference compares `m_nMinWantedLevel - m_nWantedLevel > 0` (`Script8.cpp:67-70`).
  - `GET_PROGRESS_PERCENTAGE` maps a boolean to `0`/`100` (`script8.vi:62-69`); reference returns `CStats::GetPercentageProgress()` (`Script8.cpp:224-226`, `core/Stats.cpp:406-411`).
  - `SET_ALLOW_HURRICANES` consumes the parameter but discards it (`script8.vi:43-46`); reference writes `CStats::NoMoreHurricanes = ScriptParams[0]` (`Script8.cpp:73-75`).
  - `IS_CHAR_DUCKING` checks `ped.ped_state == PED_PAUSE` (`script8.vi:106-110`); reference checks whether the active clump has `ANIM_STD_DUCK_DOWN` (`Script8.cpp:344-350`).
  - `GET_ANGLE_BETWEEN_2D_VECTORS` returns `atan2(cross, dot)` in radians (`script8.vi:165-171`); with `FIX_BUGS` enabled (`core/config.h:286`), reference normalizes dot and returns `RADTODEG(Acos(c))` (`Script8.cpp:486-498`).
  - `DO_2D_RECTANGLES_COLLIDE` treats the eight parameters as two corner pairs (`x1,y1,x2,y2`; `script8.vi:172-180`); reference treats each quadruple as `(centerX, centerY, width, height)` and tests the expanded AABBs (`Script8.cpp:499-520`). `x`/`y` plus width/height semantics change every non-degenerate query.
  - Object velocity/rotation getters and setters omit the reference `GAME_SPEED_TO_METERS_PER_SECOND` (50x) conversion and static-to-moving-list transitions (`script8.vi:133-158,181-194` vs `Script8.cpp:444-477,522-560`). `GET_OBJECT_VELOCITY`, `ADD_TO_OBJECT_ROTATION_VELOCITY`, `SET_OBJECT_ROTATION_VELOCITY`, `GET_OBJECT_ROTATION_VELOCITY` and `GET_OBJECT_SPEED` store/return raw values; `ADD_VELOCITY_RELATIVE_TO_OBJECT_VELOCITY` is a parameter-discarding no-op (`script8.vi:186-189`) while the reference scales by timestep and updates speed/static state (`Script8.cpp:530-551`).
  - `SET_SHORTCUT_PICKUP_POINT` writes `rt.game_logic.shortcut_start` (`script8.vi:71-77`); reference appends to `CGameLogic::AddShortCutPointAfterDeath` (`Script8.cpp:228-232`), and a helper exists in `game_logic.vi` but is not called here.
  - `PLAY_ANNOUNCEMENT` calls the generic positional `script_runtime_audio` at origin (`script8.vi:47-49`) instead of `DMAudio.PlayRadioAnnouncement` (`Script8.cpp:77-81`). Several other cases are no-op/constant stubs (`SET_VEHICLE_TO_FADE_IN`, `IS_MISSION_SKIP`, `IS_RETRY`, etc.).
- **Evidence / repro:** direct source comparison; no runtime needed. `tests_parity_control_script_game.vi` exercises several commands only for stream completion, not reference values.
- **Suggested fix / test:** port each case literally from `Script8.cpp`, including `GAME_SPEED` scaling and moving-list membership, and add focused tests with unequal vectors, non-square center/size rectangles, moving/static objects and multi-command programs.

#### H-2 Script2/3/4/6/7 handlers are broadly stubbed or use wrong logic

- **Area / module:** `control/script2.vi`, `control/script3.vi`, `control/script4.vi`, `control/script6.vi`, `control/script7.vi`.
- **Vine locations:** `script2.vi:409-414,428-431`; `script3.vi:448-456,530-556,574-588,700-748,766-795`; `script4.vi:666-696`; `script6.vi:40-64,150-180,480-543`; plus the remaining `process_commands_*` groups.
- **Reference locations:** `control/Script2.cpp:754-785`; `control/Script3.cpp:1473-1484,1549-1555,1682+,1804-1930,2346-2353`; `control/Script4.cpp:2031-2070`; `control/Script6.cpp:87-134,358+`.
- **Observed vs expected:**
  - `IS_CAR_STUCK_ON_ROOF` always returns false (`script2.vi:409-414`); reference queries `CTheScripts::UpsideDownCars.HasCarBeenUpsideDownForAWhile` (`Script2.cpp:754-760`). `ADD/REMOVE_UPSIDEDOWN_CAR_CHECK` are no-ops (`script2.vi:428-431`) versus maintaining that checker (`Script2.cpp:771-785`).
  - `SET_CHAR_PROOFS` only sets `invincible` (`script3.vi:530-539`); reference sets separate bullet/fire/explosion/collision/melee proof flags (`Script3.cpp:1473-1484`).
  - `IS_SCRIPT_FIRE_EXTINGUISHED` always returns true (`script3.vi:552-556`); reference tests script-fire state (`Script3.cpp:1682+`). `IS_CAR_IN_WATER` always false (`script3.vi:766-770` vs `Script3.cpp:1549-1555`).
  - `GET_RANDOM_CHAR_IN_ZONE` returns the last active ped in an axis-aligned rectangle without random selection, zone lookup, ped-type validity, mission/random-created filters, control, fade/remove, leader or Z/roof checks (`script3.vi:574-588` vs `Script3.cpp:1853-1905`). `GET_RANDOM_CHAR_IN_AREA` is invented relative to the commented-out reference block.
  - `SET_CHAR_RUNNING` writes `move_state` to `4` or `1` (`script3.vi:714-722`); reference sets `pPed->bIsRunning = (ScriptParams[1] != 0)` (`Script3.cpp:2346-2353`).
  - `IS_PLAYER_SHOOTING` / `IS_CHAR_SHOOTING` always false (`script3.vi:793-796`); reference tests `bIsShooting` (`Script3.cpp:1915-1930`). `GET_GROUND_Z_FOR_3D_COORD` writes `0.0` (`script3.vi:781-785`).
  - Script4 stuck-car checks are no-ops, `IS_CAR_STUCK` is false, and mission-audio load/finish checks are constant false/true (`script4.vi:666-696` vs `Script4.cpp:2031-2070`).
  - Script6 invents `IS_CHAR_IN_CONTROL` (`script6.vi:40-45`) even though that reference case is commented out (`Script6.cpp:87-94`), and `CLEAR_SMALL_PRINTS` / `USE_TEXT_COMMANDS` are no-ops (`script6.vi:46-64`) versus reference calls (`Script6.cpp:99,134`). `IS_CAR_DOOR_CLOSED` always returns true (`script6.vi:176-180` vs `Script6.cpp:358+`). Script4/Script6/Script7 also contain many blocks that consume parameters and silently discard them or return constants.
- **Evidence / repro:** static comparison of each case. These are not harmless OR-list deduplications: they return opposite booleans or skip required state mutations.
- **Suggested fix / test:** replace constant stubs with ported reference behavior (using existing `ped.vi`, `vehicle.vi`, `object`, `game_logic`, `stats` APIs); track all `default -> return -1` and planted constant returns with a generated coverage checklist; add targeted unit tests for each fixed command (including filters for random char and proof flag combinations).

#### H-3 Garage door-model validation always returns false

- **Area / module:** `control/garages.vi`.
- **Vine location:** `vine-city/revc/control/garages.vi:981-986`.
- **Reference location:** `control/Garages.cpp:2431-2457`.
- **Observed:** `garages_is_model_index_a_door` ignores `id` and returns `false` for every model.
- **Expected:** return true exactly for `MI_GARAGEDOOR2..7`, `MI_GARAGEDOOR9..16`, and `MI_GARAGEDOOR18..26` (all `MI_GARAGEDOOR2` through `26` except 1, 8, 17), matching the explicit reference table.
- **Evidence / repro:** static line comparison. Any caller relying on this predicate rejects every garage door model.
- **Suggested fix / test:** compare against the named `MI_GARAGEDOOR*` constants (or the exact 22-entry list) and add a table-driven test over all door indices including 1/8/17 false and 2/26 true.

#### H-4 Garage audio uses wrong state constants, garage type, and frame-skip control flow

- **Area / module:** `audio/audio_logic.vi`.
- **Vine location:** `vine-city/revc/audio/audio_logic.vi:2109-2156` (and events at `2162-2169`).
- **Reference location:** `audio/AudioLogic.cpp:9296-9417`, with enums in `control/Garages.h:14-18,36`.
- **Observed:** the garage sample branch tests `state == 10 or 11 or 12` (`audio_logic.vi:2109`), treats `garage_type == 2` as `GARAGE_CRUSHER` (`2115,2169`), and uses `state == 12` for after-dropoff (`2116`). The reference constants are `GS_CLOSING = 2`, `GS_OPENING = 3`, `GS_AFTERDROPOFF = 6`, `GARAGE_CRUSHER = 13`; Vine already defines those named constants in `garages.vi:34-38,54` but does not use them here. On an even `frame_counter` inside `GS_AFTERDROPOFF`, Vine simply falls through and still executes the common queue-add tail; reference executes `goto CheckGarageEvents` to skip the common sample add (`AudioLogic.cpp:9329-9343`), so Vine can add stale/repeated samples. The event queue-add paths also use raw type `2` instead of `GARAGE_CRUSHER`.
- **Evidence / repro:** static comparison against `ProcessGarages`; the enum values are confirmed in `Garages.h` and the analyzer logic at `AudioLogic.cpp:9323-9372`.
- **Suggested fix / test:** replace numeric constants with named constants, model the `CheckGarageEvents` early skip as control flow that bypasses the queue-add tail for even crusher after-dropoff frames, and test each garage state/type/event combination including odd/even frame counters.

#### H-5 Car generator SwitchOn timer and spawned-vehicle status are wrong

- **Area / module:** `vehicles/car_gen.vi`.
- **Vine location:** `vine-city/revc/vehicles/car_gen.vi:212-223,398-412`.
- **Reference location:** `vehicles/CarGen.cpp:28-49,119-135`.
- **Observed:** `car_gen_switch_on` sets `uses_remaining = 0xFFFF` but leaves `g.timer` unchanged (`g.timer = g.timer;` at line 215); the generated vehicle record is `status: CAR_GEN_STATUS_SIMPLE` (`405`). A separate `car_gen_switch_on_at` sets `timer = now_ms + 4` but is an invented convenience.
- **Expected:** `CCarGenerator::SwitchOn` sets `m_nUsesRemaining = UINT16_MAX` and `m_nTimer = CalcNextGen()` (`now_ms + 4` relative to the current game timer) (`CarGen.cpp:39-49`). `DoInternalProcessing` sets the spawned vehicle status to `STATUS_ABANDONED` (`CarGen.cpp:129`), not `STATUS_SIMPLE`.
- **Evidence / repro:** static comparison; `tests_parity_vehicles.vi:2622-2624` documents/assumes the timer stays unchanged (and does not assert a new timer), while `2719` asserts `CAR_GEN_STATUS_SIMPLE` for a spawned vehicle.
- **Suggested fix / test:** pass a timer/now parameter to `car_gen_switch_on` (or a timer object), set `timer = now_ms + 4`; set spawned status to `STATUS_ABANDONED` and preserve `extended_range` policy for boats (`CarGen.cpp:93` vs spawn path). Update the two test expectations and add a test that spawning produces an abandoned, non-simple vehicle.

#### H-6 Floater volume-distribution tables collapse the 3x3 y dependence

- **Area / module:** `vehicles/floater.vi`.
- **Vine location:** `vine-city/revc/vehicles/floater.vi:36-52,466-484,512-521`.
- **Reference location:** `vehicles/Floater.cpp:12-41,76-119`.
- **Observed:** each volume table is stored as a 3-entry function of `ix` only (`volume_multiplier_default(i)` returns `0.75,0.95,0.4` for i 0..2; the Cat/Sail/Dinghy/Speed tables similarly have three values). Inside the 3x3 integration loop, `b.vol_multiplier` is selected with `mut_ix` (`floater.vi:467-484`), so all three y samples in a column get the same multiplier.
- **Expected:** reference tables are 9-entry arrays (`fBoatVolumeDistribution[9] = {0.75,0.9,0.75, 0.95,1.0,0.95, 0.4,0.7,0.4}` etc.). The reference loop starts `i = ix` and advances `i += 3` for each y step, i.e. index `ix + 3*iy`, so each x column supplies three distinct y-dependent multipliers. Vine's 3-entry table keyed by `ix` only supplies one value per x, which is applied to all y samples in that column.
- **Evidence / repro:** static comparison; `tests_parity_vehicles.vi:1045-1051` asserts Vine's 3-value column-only values (`0.75,0.95,0.4`, cat `0.9,1.0`, sail index 2 `0.3`).
- **Suggested fix / test:** restore each 9-element table and index `ix + 3*iy` in the integration loop; update tests to check all nine entries and buoyancy impulse with distinct y samples.

#### H-7 Ped threat scanning returns the wrong flags and omits vehicle drivers

- **Area / module:** `peds/ped_ai.vi` (with `peds/ped.vi` state).
- **Vine location:** `vine-city/revc/peds/ped_ai.vi:876-946` (nearby scan `914-945`), attack/objective checks `929-936`.
- **Reference location:** `peds/Ped.cpp:843-998`.
- **Observed:** when a nearby ped is chosen, Vine returns `ped_type_get_flag(&types, ctx.shooter_ped_type)` (`ped_ai.vi:943`) — the shooter type from the input context — instead of the flag of the feared/threat ped (`CPedType::GetFlag(((CPed*)m_threatEntity)->m_nPedType)` in `Ped.cpp:991-998`). The nearby-ped attack check compares `n.ped_in_objective == p.look_target` (`ped_ai.vi:933-934`) instead of the reference's `m_pedInObjective == this` relationship, and the scan never iterates nearby vehicles/drivers (`Ped.cpp:958-986`). The gunshot branch also mixes ped-type/gang logic and the dead-ped/water checks differently from the reference.
- **Expected:** return the selected entity's ped-type flag (or `PED_FLAG_GUN` for the special shooter branch), select nearest visible feared ped/vehicle driver according to reference ordering, and use the reference objective/attack conditions.
- **Evidence / repro:** static comparison of `ScanForThreats`; the return at `ped_ai.vi:943` directly contradicts the comment/contract.
- **Suggested fix / test:** port the scan with explicit entity type/flag helpers and a nearby-vehicle list; add unit tests with a nearby feared ped different from the gunshot shooter, an attacking ped targeting the subject, and a vehicle driver threat.

#### H-8 Camera mouse return-rate constant, input mixing, and vertical sign are wrong

- **Area / module:** `core/cam.vi`.
- **Vine location:** `vine-city/revc/core/cam.vi:535-577,609-618,649-657`.
- **Reference location:** `core/Cam.cpp:1338-1343,1383-1401,1510-1521`.
- **Observed:**
  - `pow_097` implements `0.97^dt` (comment claims `Pow(0.97, dt)` return); the reference `fMouseAvoidGeomReturnRate` is `0.92f` and used as `Pow(0.92, timeStep)` (`Cam.cpp:1343,1515`), used by the follow-ped mouse distance easing at `cam.vi:652` and also at line 540.
  - In `cam_process_follow_ped_with_mouse`, when mouse input is nonzero Vine still adds pad look values: `look_lr = -2.5*mouse_x + (-inp.look_left_right)` and `look_ud = 4.0*mouse_y + inp.look_up_down` (`cam.vi:610-611`); reference uses mouse-only values when `MouseX || MouseY` (`Cam.cpp:1387-1390`), ignoring pad look until mouse is zero.
  - The pad fallback `mut_alpha_offset = (-inp.look_up_down) * ...` (`cam.vi:617`) flips the sign relative to reference `LookUpDown = +LookAroundUpDown(); AlphaOffset = LookUpDown * ...` (`Cam.cpp:1392-1400`).
- **Evidence / repro:** static comparison; mouse + nonzero right stick simultaneously yields a different pitch/yaw delta. No tests exercise these input cases.
- **Suggested fix / test:** make the return base `0.92` (single `pow`/exp helper), select mouse or pad inputs exactly as reference (pad ignored when mouse active), fix the vertical sign, and add deterministic tests for mouse-only, pad-only and both-active cases plus distance easing decay.

#### H-9 Camera mode processors are documented partial approximations rather than full reference behavior

- **Area / module:** `core/cam.vi` / `core/camera.vi`.
- **Vine locations:** `cam.vi:389-554` (`Process_FollowPed`), `665-718` (`Process_BehindCar`), `724-820` (`Process_Cam_On_A_String`), `854-919` (`Process_1stPerson`), `923-1000` (`Process_Sniper`), `136-257` (`free_camera_update`).
- **Reference locations:** `core/Cam.cpp:990-1330,1544-1791,1792-1960,1913+,2518+,2870+`; `core/Camera.cpp` mode dispatch.
- **Observed vs expected:**
  - `Process_FollowPed` explicitly omits world height/collision ray probes and approximates recenter/zoom/height buffering (`cam.vi:389-455` comments and simplified branches). Reference performs full ground/height checks, camera collision/interpolation, target orbit/zoom cases and vehicle/boat transitions.
  - `Process_BehindCar` hardcodes `ca_max_distance = 9.95`, `ca_min_distance = 8.5`, `alpha = 25°`, uses a simplified `RotCamIfInFrontCar` and does not reproduce the reference car-dimension/height/collision logic (`cam.vi:665-718` vs `Cam.cpp:1544-1791`).
  - `Process_Cam_On_A_String` is a partial subset: no collision/fix-obscured probes, no full alpha/beta/tilt/roll behavior, and it forces `mut_car_alpha = 0.0` for helis (`cam.vi:804-805`), whereas reference has separate heli/car path behavior and `Cam_On_A_String_Unobscured` (`Cam.cpp:1792-1960`).
  - `Process_1stPerson` uses a fixed `target_pos.z + 0.75 + 0.1` head offset and fixed `back_offset = 0.3` (`cam.vi:858-872`, same 0.85 at `937` in sniper) instead of the reference ped head bone/frame and mode-specific offsets; sniper FOV/clip hooks are deferred.
  - The older `free_camera_update` implementation (`cam.vi:136-257`) is still the one used by `play.vi`/`freeroam.vi`; it is a custom damped orbit rather than the reference `CCam` mode processors.
- **Evidence / repro:** static comparison and explicit deferred comments in the Vine functions.
- **Suggested fix / test:** route the runtime through the CamTrack/CameraRig mode dispatch (`cam_process_*`) and fill missing collision/height/obscured checks; use ped skeleton/head frame for first-person; add geometry/golden-pose tests for follow-ped, behind-car, cam-on-string, heli and first-person modes.

#### H-10 Vehicle control/physics is a custom model with invented steering behavior and missing reference status branches

- **Area / module:** `vehicles/automobile.vi`, `vehicles/vehicle.vi` (documented in `slop/REVC_FREEROAM_VEHICLE.md`).
- **Vine location:** `vine-city/revc/vehicles/automobile.vi:864-880,2247-2293`; `vehicles/vehicle.vi` physics path used by `play.vi:702`.
- **Reference location:** `vehicles/Automobile.cpp:264-470,3102+` (`ProcessControl`, `ProcessControlInputs`).
- **Observed:** Vine uses its own `vehicle_update_physics` rigid-body core and adds an invented speed-sensitive steering lock `1 / (1 + 0.35 * speed_ratio)` (`automobile.vi:864-880`) with no reference counterpart; `automobile_process_control` only handles the `player_controlled` boolean plus `STATUS_ABANDONED`/`STATUS_WRECKED` branches (`2247-2293`), omitting the reference status switch branches for `STATUS_SIMPLE`, `STATUS_PLAYER_REMOTE`, `STATUS_PLAYER_PLAYBACKFROMBUFFER`, `STATUS_PHYSICS`, etc. (`Automobile.cpp:379+`). The raw gas/brake inputs are re-derived from the pad when player-controlled (`2285-2290`), bypassing the processed pedal values.
- **Expected:** port `CAutomobile::ProcessControlInputs` and the reference `ProcessControl` status switch and handling tables rather than adapting a custom rigid-body model. Reference steering angle comes from handling/steering inputs and `m_fSteerAngle` update, not a fabricated speed lock.
- **Evidence / repro:** static comparison; the doc explicitly labels this a free-roam rigid-body replacement, which means driving/traction/steering behavior is not reVC parity.
- **Suggested fix / test:** move custom physics behind an explicit fallback capability, then wire `CAutomobile::ProcessControl`/inputs and wheel/suspension loops; add trajectory tests comparing known speed/steer/wheel/status scenarios against reference formulas.

#### H-11 Vehicle driver/passenger setup creates synthetic handles instead of real peds

- **Area / module:** `control/car_ctrl.vi`.
- **Vine location:** `vine-city/revc/control/car_ctrl.vi:414-431`.
- **Reference location:** `vehicles/Vehicle.cpp:1788-1806`.
- **Observed:** `control_vehicle_setup_driver` sets `v.driver = car_occupant_new(v.handle * 100 + 1)` and `setup_passenger` uses `v.handle * 100 + 2 + seat`; these are arithmetic placeholder IDs, not allocated `CPed` handles/entities. They do not update the ped pool, occupant limit, ped objectives, or possession/control state.
- **Expected:** create/attach real ped entities in the proper seats and return their pool handles, matching `CVehicle::SetUpDriver`/`SetupPassenger` (`Vehicle.cpp:1788-1806`).
- **Evidence / repro:** static comparison; any script or AI looking up the returned handle in the ped pool fails or collides with unrelated handles.
- **Suggested fix / test:** accept a ped/pool creation context, allocate a real ped, register the occupant, and add tests that `control_vehicle_setup_driver` returns a live ped handle with matching vehicle/seat and that repeated setup reuses/cleans occupants per reference.

#### H-12 `tests_hud.vi` asserts invented HUD/radar/crosshair output as expected

- **Area / module:** tests; `experiments/revc-slice/tests_hud.vi`.
- **Locations:** `vine-city/experiments/revc-slice/tests_hud.vi:212-228,244-263,271-279,289-295,445-462,479-518`.
- **Observed:** the tests require:
  - dark-disc/rim/center pixel counts in the radar region (`212-228`) and a radar blip-toggle/disc test (`445-462`);
  - health/armor bar midpoint pixels at bar y positions (`244-263`, e.g. `bar_y = 114*s`), which only exist because of the invented bars;
  - weapon fallback bright/pink pixels in the icon box (`271-279`);
  - white crosshair pixels at screen center (`289-295`);
  - unarmed no-crosshair/no-ammo assumptions (`479-518`) alongside the invented crosshair policy.
- **Expected:** tests should assert reference behavior: no energy bars, real weapon texture source or absence, camera-mode-gated textured crosshairs, and radar map tiles rather than a dark-grid disc.
- **Evidence / repro:** static read; these tests will fail correct implementations and pass the invented HUD. They are part of the reason the mismatch persists.
- **Suggested fix / test:** replace the region-count assertions with reference-derived expectations: assert absence of pixels in bar rows, ammo formatting/position tests, camera/weapon crosshair matrix tests, and radar map-tile/blip transform tests; keep state-restore tests as-is.

#### H-13 `tests_parity_vehicles.vi` locks in wrong CarGen and Floater behavior

- **Area / module:** tests; `experiments/revc-slice/tests_parity_vehicles.vi`.
- **Locations:** `vine-city/experiments/revc-slice/tests_parity_vehicles.vi:1045-1051` (Floater tables), `2622-2624` (SwitchOn timer unchanged), `2719` (spawn status `CAR_GEN_STATUS_SIMPLE`).
- **Observed:** the Floater test expects `0.75, 0.95, 0.4` for `MI_PREDATOR`, `0.9, 1.0` for `MI_RIO` and `0.3` for `MI_MARQUIS` index 2 — the wrong collapsed 3-entry values. The CarGen test comment at `2622-2624` records SwitchOn without `now` as setting uses only/timer unchanged (no assertion catches it), and `2719` expects `STATUS_SIMPLE` for a generated vehicle.
- **Expected:** values must follow the 9-entry 3x3 tables (`Floater.cpp:12-41`), `SwitchOn` must set `timer = CalcNextGen()`, and spawned vehicles must be `STATUS_ABANDONED` (`CarGen.cpp:39-49,129`).
- **Evidence / repro:** static comparison of test expectations to reference formulas.
- **Suggested fix / test:** rewrite tests to assert all nine distribution entries, timer `now_ms + 4` (inject the timer explicitly), and `STATUS_ABANDONED`; add a separate test for boat `extended_range` creation.

---

### Medium

#### M-1 Frontend sound-settings radio hover hitboxes use unscaled 640x480 constants

- **Area / module:** `core/frontend.vi`.
- **Vine location:** `vine-city/revc/core/frontend.vi:1421-1428`.
- **Reference location:** `core/Frontend.cpp:3696-3704` with `core/Frontend.h:40-44` and `MENU_X_LEFT_ALIGNED`/`MENU_Y` macros.
- **Observed:** the radio previous/next hover checks use raw `inp.mouse_x > 177 ...` and `inp.mouse_y > 272 ...` constants, even though Vine has `frontend_stretch_x/y` helpers for other menu coordinates and `screen_width`/`screen_height` scaling. The comment says "scaled approx" but no scaling is applied.
- **Expected:** hitboxes use `MENU_X_LEFT_ALIGNED`/`StretchX` and `MENU_Y`/`StretchY` transforms of the reference bounds (`177..238`, `422..491`, `MENURADIO_SELECTOR_START_Y - 13 = 272` .. `+65-8 = 342` in the `EXTERNAL_3D_SOUND` configuration), so they track non-640x480 resolutions.
- **Evidence / repro:** static read; at resolutions/widescreen scaling other than 1.0 the hover region no longer matches the drawn radio selector.
- **Suggested fix / test:** use `frontend_stretch_x`/`frontend_stretch_y` (and verify whether input mouse coordinates are already normalized in each call path); add a 1280x720 hitbox test for both radio boxes.

#### M-2 MBlur radar/top-right exclusion rectangles scale raw x thresholds by screen height

- **Area / module:** `renderer/m_blur.vi`.
- **Vine location:** `vine-city/revc/renderer/m_blur.vi:197-211`.
- **Reference location:** `renderer/MBlur.cpp:569-581`.
- **Observed:** Vine computes `s = screen_h / 480.0` and multiplies both x and y thresholds by `s` (`40*s`, `400*s`, `90*s`, `350*s`). Reference uses raw `40.0f` and `400.0f` for x, `SCREEN_SCALE_X(94.0f)` only for the radar width, `SCREEN_SCALE_FROM_BOTTOM(116.0f)`/`SCREEN_SCALE_FROM_BOTTOM(40.0f)` for radar y, and raw `0..90` for the HUD top-right mask (`MBlur.cpp:570-580`); aspect-ratio scaling is noted as a reference quirk.
- **Expected:** match the reference per-axis scale macros/quirk so masks cover the same regions at non-480p/widescreen resolutions.
- **Evidence / repro:** static comparison; at 640x480 they coincide, at other heights/aspects the saved blur rectangles differ.
- **Suggested fix / test:** isolate x/y scale helpers matching `SCREEN_SCALE_X`/`SCREEN_SCALE_Y`/`SCREEN_SCALE_FROM_BOTTOM` and test mask acceptance at 640x480, 1280x720 and 800x600.

#### M-3 Rocket projectile seek ignores computed pitch and uses a Z-only matrix

- **Area / module:** `weapons/projectile_info.vi`.
- **Vine location:** `vine-city/revc/weapons/projectile_info.vi:180-186`.
- **Reference location:** `weapons/ProjectileInfo.cpp:89-95`.
- **Observed:** in the `has_seek_target` branch Vine computes `ry = atan2(seek_target.z - pos.z, 1.0)` but explicitly discards it (`let _ = ry`), sets `mut_vy = 0.35*speed + 0.15`, and builds `mat4_from_pos_rot_z(pos, rz)`, so vertical seeking is not represented. Reference computes aim matrix from target direction including vertical component and target distance/velocity.
- **Expected:** construct the projectile matrix from the full 3D target direction (`rz` and `ry`/pitch) and apply the reference seek velocity/speed rules.
- **Evidence / repro:** static read; a target above/below the launch plane gets the same Z-only orientation in Vine.
- **Suggested fix / test:** use the full yaw/pitch matrix or look-at target matrix and add tests with elevated and moving targets.

#### M-4 ParticleObject water-splash effects are simplified and do not match ring counts/parameters

- **Area / module:** `objects/particle_object.vi`.
- **Vine location:** `vine-city/revc/objects/particle_object.vi:759-798`.
- **Reference location:** `objects/ParticleObject.cpp:656-825`.
- **Observed:** both `POBJECT_PED_WATER_SPLASH` and `POBJECT_CAR_WATER_SPLASH` share one simplified 3-angle/4-j loop with conditional radii/scales and one extra particle. Reference has separate explicit layouts: ped splash performs 3 angles x 4 positions of smoke+splash pairs with ranges `0.1..0.8`/`0.1..0.5` plus a 1-iteration four-position car-splash pass; car splash uses `size = random(1.0,2.5)`, separate smoke/splash radii and Z velocity ranges (`0.01..0.03`, `0.05..0.25`), and a distinct post-loop pass with four car-splash particles.
- **Expected:** port the exact particle counts, positions, velocity jitter, sizes, colors and RNG ranges for each type.
- **Evidence / repro:** static comparison; visible splash density/scale differs and RNG stream consumption differs from reference.
- **Suggested fix / test:** split the two cases and port loops literally; add particle-manager tests counting emitted particles and asserting position/velocity/size ranges for both types.

#### M-5 Wanted `ResetPolicePursuit` only clears array handles; real cop state cleanup is stale-deferred

- **Area / module:** `core/wanted.vi`.
- **Vine location:** `vine-city/revc/core/wanted.vi:438-453` (and callers `449-451,490`).
- **Reference location:** `core/Wanted.cpp:457-481`.
- **Observed:** comment says cop entity state resets are external "because `CCopPed` is not ported here", but `peds/cop_ped.vi` now exists. Vine only writes `-1` into `w.cops` and sets `current_cops = 0`; it does not clear each cop's `m_bIsInPursuit`, objectives, `last_ped_state`, or call `SetWanderPath` for living cops, and it does not reset the actual cop ped objects.
- **Expected:** iterate live cops, clear pursuit/objective/state fields and assign a random wander path if not dying/dead, then clear handles/count.
- **Evidence / repro:** static read; the comment's premise is stale and the function contract is incomplete.
- **Suggested fix / test:** accept a cop-ped pool/callback in `Wanted` (or integration context), update each live cop via the cop-ped API, and add a test with live/dying cops asserting all reference fields and wander path.

#### M-6 `ped_set_wander_path` is simplified and contains a no-op wait-timer assignment

- **Area / module:** `peds/ped.vi`.
- **Vine location:** `vine-city/revc/peds/ped.vi:1642-1665`.
- **Reference location:** `peds/Ped.cpp:6028-6148`.
- **Observed:** Vine sets state/move state/direction but leaves path-node selection deferred, and line `1649` does `p.pg1.wait_timer = p.pg1.wait_timer;` (no-op while comment claims SetIdle handles it). It does not run reference path-node search, validity/retry loops, next/last node selection, or wait-state handling.
- **Expected:** implement the reference `SetWanderPath` selection with `CPathFind` data (the path-find port already exists in part—`path_find.vi`), including direction retry and path-node assignment.
- **Evidence / repro:** static comparison; callers in `ped_ai.vi:589,1577,...` rely on nodes actually being selected.
- **Suggested fix / test:** wire the path-find store into `Ped`/context, remove no-op assignment, and test valid node selection, fallback direction increments, and stay-in-same-place behavior.

#### M-7 Floater boat buoyancy omits rotational-local speed and turn-force application

- **Area / module:** `vehicles/floater.vi`.
- **Vine location:** `vine-city/revc/vehicles/floater.vi:485-499`.
- **Reference location:** `vehicles/Floater.cpp:108-117`.
- **Observed:** Vine computes the world local point (`local_r`) then discards it and sets `speed = move_speed` with comment "buoyancy only receives move_speed (turn contribution deferred)". The `if !no_turn_force` block is empty (only a comment); no `ApplyTurnForce` equivalent is returned/applied.
- **Expected:** `GetSpeed(Multiply3x3(matrix, localPoint))` includes `move_speed + cross(turnSpeed, localPoint)` (via vehicle `GetSpeed`), and when `!bNoTurnForce` applies `ApplyTurnForce(finalImpulse * waterNormal, worldPoint)` per reference lines 111-116.
- **Evidence / repro:** static comparison; a rotating boat or off-center buoyancy receives no rotational damping/turn torque in Vine.
- **Suggested fix / test:** add vehicle angular velocity/apply-force capability to the buoyancy API; return or apply both linear impulse and turn force; test a spinning/off-center boat against reference torque values.

#### M-8 `tests_parity_control_script_game.vi` codifies raw rotation velocity and corner-style rectangle inputs

- **Area / module:** tests; `experiments/revc-slice/tests_parity_control_script_game.vi`.
- **Locations:** `vine-city/experiments/revc-slice/tests_parity_control_script_game.vi:1960-1967,2006-2010,2037-2042`.
- **Observed:** `script.script6_8_effects` asserts `rt.objects[0].rot_velocity == (1,2,3)` after `SET_OBJECT_ROTATION_VELOCITY`, codifying the missing `GAME_SPEED_TO_METERS_PER_SECOND` divisor (`Script8.cpp:467-477`). The `DO_2D_RECTANGLES_COLLIDE` test feeds corner-style tuples `(0,0,10,10)` and `(5,5,15,15)` and only asserts the boolean outcome; under reference center/size semantics the inputs are different rectangles (though still overlap) and the test fails to detect the semantic mismatch.
- **Expected:** assert scaled stored velocity (`input / GAME_SPEED_TO_METERS_PER_SECOND`) and test center/size rectangles including near-miss/disjoint and boundary cases.
- **Evidence / repro:** static comparison.
- **Suggested fix / test:** update the object velocity expectation, use non-square center/size rectangle cases with both true and false outcomes, and assert `GET_OBJECT_VELOCITY`/`GET_OBJECT_ROTATION_VELOCITY` outputs after scaling.

---

### Low

#### L-1 Plane `bothOnGround` computation is approximate

- **Area / module:** `vehicles/plane.vi`.
- **Vine location:** `vine-city/revc/vehicles/plane.vi:580-587`.
- **Reference location:** `vehicles/Plane.cpp:324-325` (and surrounding landing/ground logic).
- **Observed:** Vine documents "bothOnGround ... approximate from sample nodes": it tests the current node and `(cur+1) % num_nodes` ground flags only to add a roll term; reference computes `bothOnGround = pPathNodes[m_nCurPathNode].bOnGround && pPathNodes[nextTrackNode].bOnGround` as part of full flight-path/landing update. Modulo wrapping and missing audio/landing-related handling make this an approximation.
- **Expected:** use the exact current/next track node computation and downstream conditions (landing event, path handling).
- **Evidence / repro:** static comparison; low impact until full plane path/audio path is connected.
- **Suggested fix / test:** compute `both_on_ground` once from exact path nodes and thread through landing/audio branches; add tests at path node transitions.

#### L-2 Bike room-to-leave-car check is simplified

- **Area / module:** `vehicles/bike.vi`.
- **Vine location:** `vine-city/revc/vehicles/bike.vi:1059-1091`.
- **Reference location:** `vehicles/Bike.cpp:2492-2538`.
- **Observed:** Vine approximates seat/door local positions, mirrors x for doors, adjusts up.z, and uses a simplified line + sphere + ground probe; reference uses the exact door/seat setup, door-specific offsets, collision line/sphere checks and ground/hover conditions. Comments/implementation bypass several wheel/vehicle orientation cases.
- **Expected:** port the exact `IsRoomForPedToLeaveCar` geometry and collision queries.
- **Evidence / repro:** static read; affected when a ped tries to dismount next to walls/obstacles.
- **Suggested fix / test:** port reference geometry and add dismount-clearance tests for left/right doors, tilted/grounded bike, wall obstruction and low ceiling.

#### L-3 NameGrid implements inferred behavior where reference methods are TODO/no-ops

- **Area / module:** `control/name_grid.vi`.
- **Vine location:** `vine-city/revc/control/name_grid.vi:3-11,35-45` and the inferred processing methods.
- **Reference location:** `control/NameGrid.cpp:4-87`.
- **Observed:** reference constructors, `DisplayName`, `SetLetter`, `AllDoneMakePlayerName`, `DisplayGrid`, `ProcessControllerInput`, `ProcessDPadCrossJustDown` are `// TODO` / empty; only cursor delta methods and `Process()` call order are implemented. Vine invents concrete string storage/display and gameplay cursor processing to make the module testable.
- **Expected:** parity is only the reference's implemented behavior (record layout/cursor deltas/Process order); inferred methods should be explicitly isolated as extensions or left no-op until reference has behavior.
- **Evidence / repro:** static comparison; low risk now because player-name entry is not on the critical path.
- **Suggested fix / test:** keep inferred helpers behind clearly named extension functions (or return void/no-op for TODO methods) and test only reference-implemented cursor deltas and call order.

#### L-4 PedIK stale "animation not ported" comment and unwired solver outputs

- **Area / module:** `peds/ped_ik.vi`, `peds/ped.vi`.
- **Vine location:** `vine-city/revc/peds/ped_ik.vi:5-10`, `ped.vi:1850-1887`; consumed `PedIK` fields are not read elsewhere (`grep` for `head_orient`, `torso_orient`, `upper_arm_orient`, `lower_arm_orient` finds no consumers).
- **Reference location:** `peds/PedIK.cpp` / `peds/Ped.cpp` look-at and gun-pointing pose application.
- **Observed:** `ped_ik.vi` still states the animation/clump layer is not ported yet, but animation modules now exist. `ped_move_head_to_look` calls the IK solver and stores `head_orient`/etc. in `PedIK`, yet nothing applies those orientations to the rig/pose, so the solver's results do not affect the rendered/animated player.
- **Expected:** update the documentation and wire IK outputs into the ported animation frame/rig conversion so head/torso/arms actually aim.
- **Evidence / repro:** static grep of field consumers; runtime verification not possible in this worktree (`no-target`).
- **Suggested fix / test:** connect `PedIK` limb orientations to the animation frame update path, update stale header, and add a test where look-at target changes a rig pose/rotation.

---

## Suspected / needs verification

These were observed but not classified as confirmed mismatches in the totals because they are either hardware/backend-deferred, outside the implemented subset, or need deeper runtime/reference verification:

1. **Streaming policy** (`core/streaming.vi:65-76` and sector loop): defaults use a ~100 m load / 140 m unload / 60 cached TXD heuristic and synchronous sector window; reVC `CStreaming` uses its own streaming slots, priorities, request flags and time-sliced loading. This looks intentionally V0 free-roam-specific; verify against the streaming ADR whether the heuristic is allowed or must be replaced for full game.
2. **Renderer backend deferrals**: `renderer/water_level.vi:193-194` (`land_removal_deferred`), `renderer/shadows.vi:8,681`, `renderer/coronas.vi:8`, `renderer/particle.vi:1070`, `extras/custompipes*.vi`, `extras/postfx.vi`, `extras/screendroplets.vi` document deferred GPU/raster/pipeline pieces. These may be acceptable hardware deferrals, but they mean render parity is incomplete; require hardware backend verification.
3. **Save file exactness**: `save/generic_game_storage.vi`, `save/pc_save.vi`, `save/memory_card.vi`, and block serialization were not audited byte-for-byte against reVC save layouts; potential field-order/size incompatibility should be verified against reference `SaveBuf`/save-file tests.
4. **Unread control scripts**: large portions of `control/car_ai.vi`, `control/car_ctrl.vi` (beyond setup driver), `control/script4/6/7.vi` command ranges, `control/script2/3.vi` low/high ranges, and `control/road_blocks.vi` were only spot-checked. Given the confirmed constant/no-op pattern in the sampled ranges, more stubs likely exist.
5. **Collision and vehicle dynamics internals**: `collision/*`, `core/world.vi`, `vehicles/bike.vi`/`boat.vi`/`heli.vi` physics beyond the sampled plane/bike functions were not exhaustively compared to `CColStore`/`CCollision`/`CPhysical`. Behavior may diverge in wheel/suspension/collision response details.
6. **Audio manager/radio/engine**: only garage processing was deeply compared. `audio/audio_manager.vi`, `audio/audio_enums.vi`, radio playback and 3D sample attenuation/Doppler/loop-offset details need a dedicated pass against `AudioManager.cpp`/`AudioLogic.cpp`.
7. **Modelinfo and many renderer modules**: `modelinfo/*`, `renderer/{coronas,shadows,special_fx,sprite,water_cannon,skidmarks,glass,clouds,...}` were inventoried/keyword-scanned but not fully line-audited. Deferred RW/clump hooks may hide semantic differences.
8. **PedIK runtime wiring**: static evidence shows no consumer of `PedIK` orientation fields; verify no dynamic/generated access or later integration writes those fields into animation frames before treating the stale comment as purely documentation.

---

## Tests codifying wrong behavior

Per the audit requirements, tests that assert invented/wrong/approximate behavior are treated as separate confirmed test defects. They are also included in the severity totals above (H-12, H-13, M-8).

| Test file | Lines | Behavior locked in | Reference correction |
| --- | --- | --- | --- |
| `vine-city/experiments/revc-slice/tests_hud.vi` | `212-228, 445-462` | Radar dark disc/rim/center pixel counts and disc/blip-toggle hash; expects procedural dark disc/grid output | `Hud.cpp:1060-1083`: radar map tiles + official radardisc/blips; test tile/map/blip transforms, not procedural disc |
| `tests_hud.vi` | `244-263` | Health/armor bar midpoint pixels at `bar_y = 114*s` and percentage fills | `Hud.cpp:568-620`: no energy bars; health/armor are glyph+number flash-gated, armor only when `>1.0` |
| `tests_hud.vi` | `271-279` | Weapon fallback bright/pink pixels inside icon box | `Hud.cpp:481-523`: model TXD weapon icon or nothing |
| `tests_hud.vi` | `289-295, 479-518` | White four-arm crosshair pixel presence; unarmed no-crosshair/no-ammo assumptions (unarmed gating is directionally right, but the implemented crosshair policy is not) | `Hud.cpp:219-405`: camera-mode/weapon-gated textured sights; test mode/weapon matrix |
| `tests_parity_vehicles.vi` | `1045-1051` | Floater 3-value column tables (`0.75,0.95,0.4`; `0.9,1.0`; `0.3`) | `Floater.cpp:12-41,76-119`: 9-entry 3x3 tables indexed by x and y |
| `tests_parity_vehicles.vi` | `2622-2624` | Test comment/sequence treats `car_gen_switch_on` without timer as leaving `g.timer` unchanged (no assertion checks the timer) | `CarGen.cpp:39-49`: `SwitchOn` sets `m_nTimer = CalcNextGen()` |
| `tests_parity_vehicles.vi` | `2719` | Generated vehicle status is `CAR_GEN_STATUS_SIMPLE` | `CarGen.cpp:129`: `STATUS_ABANDONED` |
| `tests_parity_control_script_game.vi` | `2006-2010` | Raw object `rot_velocity == (1,2,3)` after `SET_OBJECT_ROTATION_VELOCITY` | `Script8.cpp:467-477`: stores input divided by `GAME_SPEED_TO_METERS_PER_SECOND`; getter multiplies |
| `tests_parity_control_script_game.vi` | `2037-2042` | Corner-style rectangle inputs and only a `true` overlap assertion | `Script8.cpp:499-520`: inputs are center x/y + width/height; add true/false non-square cases |

Tree-wide, many script tests (`tests_parity_control_script_game.vi:1984-2011` and condition branches) execute commands only to check stream completion or state fields, not reference formulas; they do not catch constant-false/true handlers or missing label consumption. Future tests should assert exact reference outputs and IP deltas, and where possible compare against golden data derived from reference algorithms.

---

## Systemic patterns and recommendations

1. **Two parallel runtimes are still present.** `play.vi`, `slice.vi` and `freeroam.vi` use the free-camera/custom vehicle/static-pose runtime while full reVC systems now exist in `core/cam.vi`, `peds/`, `vehicles/`, `animation/`. This is the largest blocker to "Vice City on Vine": make the reVC loop the only runtime and keep the old loop as an explicit debug/demo backend if still useful.
2. **Script VM handlers were hand-written without an arity/label contract.** Missing `CollectParameters`, missing 8-byte label reads and unimplemented commands silently desynchronize the instruction pointer. Generate or table-drive command argument specs from reference `ScriptDebug`/switch cases (including text labels), assert `m_nIp` deltas in tests, and remove invented handlers for commented-out/unsupported commands.
3. **Constant stubs masquerade as implementations.** Many handlers consume parameters and return `false`/`true`/`0` or ignore state. Add a generated command coverage report that flags every `return -1`, no-op block, and constant compare flag, and prioritize commands actually used by mission/script files. Port each from the reference switch case rather than approximating.
4. **Manual enum/table extraction creates silent numeric drift.** Garage states (`10/11/12` instead of `3/2/6`), `garage_type == 2` instead of `GARAGE_CRUSHER=13`, CarGen status, and Floater 3x3 tables all came from approximations or copied constants. Prefer shared named enum constants and auto-compare tables/arrays against reference headers/source in tests (the weather table comparison is a good example of how to verify tables mechanically).
5. **Documented "faithful subset/deferred" comments are now stale or hide semantic debt.** Audit every marker (`simplif`, `approx`, `deferred`, `stub`, `fallback`, `not ported`, `TODO`, `inferred`) and split them into (a) acceptable hardware/backend capability deferrals and (b) semantic divergences with tracked parity work. `ped_ik.vi`, `ped.vi` wander path and `wanted.vi` cop reset are already stale because the referenced subsystems exist.
6. **HUD/radar should use real game assets.** The HUD tests currently reward invented bars/fallbacks/crosshairs/dark disc because the asset pipeline only loaded loose `hud.txd`/`fonts.txd`. Extend asset loading to weapon TXDs and radar tiles, then delete the fallback drawing paths rather than polishing them.
7. **Prefer reference-derived tests over pixel-count tests.** Tests should assert reference formulas/state transitions (ammo string, distance/speed scaling, rectangle semantics, camera input math, garage audio branches) and only use pixel tests for final asset/layout conformance with correct reference expectations.
8. **Recommended fix order:** (1) wire the real runtime (C-1), (2) fix script arity/IP and constant stubs (C-2, H-1/H-2), (3) fix high-impact constants/tables/state (H-3 to H-7), (4) camera input/mode parity (H-8/H-9), (5) vehicle physics/setup (H-10/H-11), (6) HUD/radar asset parity (C-3/C-4), (7) rewrite test expectations alongside each fix.

---

## Coverage note

- **Inventory:** 262 Vine `.vi` files under `vine-city/revc/**` (plus experiments) were compared against 250 reference `.cpp` files under `vine-city/references/reVC/src/**`. File names, module layout and approximation markers were surveyed across the tree; all existing `slop/REVC_PARITY_*.md` notes were consulted.
- **Directly audited / confirmed findings:** HUD (`renderer/hud.vi`, `renderer/radar.vi`), scripts (`control/script2/3/4/6/7/8.vi`, `script_runtime.vi`), garages (control and audio), car generation, floater, automobile/bike/plane control paths, ped AI/threat scan, camera core/processors, frontend radio input, MBlur masks, wanted reset, projectile seek, water splash particles, name grid, ped IK, vehicle setup driver, play/freeroam/slice integration and the corresponding tests listed above.
- **Verified matching (sampled/auto-compared):** weather type tables (auto-compared with Python and exact match), surface table, clock/timer, wanted core, shot info, explosion core, messages/pager, date, surface flags, path-find lane fallback.
- **Not audited in depth:** most `extras/*` (mentioned backend deferrals), deep `core/frontend.vi` menu screens (`menu_screens*`, controller config), `re3`, byte-level `save/*` layouts, most `skel/*`, many renderer modules (`coronas`, `shadows`, `particle`, `special_fx`, `sprite`, `water_cannon`, `skidmarks`, `glass`, etc.), deeper `modelinfo/*`, full collision algorithms/platform IO, full audio manager/radio implementation, detailed ped attack/cop/civilian logic, and large parts of `control/car_ai`, `car_ctrl`, `script2/4/6/7` remaining ranges. These are listed as suspected/coverage gaps rather than confirmed mismatches.
- **Limitations:** static audit only; this worktree has no `target/release/hivm`, so no tests were executed and no runtime screenshots/traces were produced. Findings are based on exact source/line comparison and should be converted into failing parity tests as fixes are made.
