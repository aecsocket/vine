# REVC_FREEROAM_VEHICLE — free-roam vehicle physics / contact / movement

Owner: vehicle subagent (branch `exp/revc-port`, worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-port`).
Owned files: `vine-city/revc/vehicles/vehicle.vi`,
`vine-city/experiments/revc-slice/tests_vehicle.vi`,
`slop/REVC_FREEROAM_VEHICLE.md`.

Status: **selected and implemented** — 3D rigid-body free-roam vehicle with
real reVC handling/transmission values, 4-wheel ground suspension contact,
swept-line wall contact, occupancy/health/reset hooks.  Legacy kinematic slice
API is preserved unchanged for `slice.vi`/`video.vi` and old exact tests.

## API additions (all in `#revc::vehicles::vehicle`)

Vehicle state fields added (existing fields unchanged):
- `velocity: Vec3` (world, game units per 1/50s step; displacement = `v*dt`)
- `angular_velocity: Vec3` (world, radians per 1/50s step; reVC turn speed)
- `pitch: F32`, `roll: F32` (derived from the 3x3 orientation matrix)
- `on_ground: Bool`, `wheel_contact_count: N32`
- per-wheel `wheel_{fl,fr,rl,rr}_contact: Bool`,
  `wheel_{fl,fr,rl,rr}_compression: F32` (0 extended .. 1 fully compressed),
  `wheel_{fl,fr,rl,rr}_skid: Bool`
- gameplay hooks: `occupied: Bool` (default true so spawned cars work before
  explicit `vehicle_enter`), `health: F32` (default 1000), `horn: Bool`,
  `handbrake_on: Bool`

New functions:
- `vehicle_update_physics(&v,&h,&pad,&db,&w,time_step)` — suggested pad-driven
  integration entry point. Reads accelerate/brake/handbrake/steering/horn via
  `Pad` getters; ignores drive/steer inputs while `!occupied` (coasts/brakes).
- `vehicle_update_physics_inputs(&v,&h,gas,brake,handbrake,steer,&db,&w,time_step)`
  — explicit-input variant (`gas/brake/handbrake` in [0,1], `steer` [-1,1]
  +left, `time_step` = `CTimer::ms_fTimeStep`, 1 at 50Hz, 50/30 at 30Hz).
- `vehicle_enter(&v)`, `vehicle_exit(&v)`, `vehicle_reset(&v,pos,heading)`
  (clears kinematic/wheel/pedal state, preserves health/occupancy),
  `vehicle_upright(&v)`, `vehicle_is_upright(&v)`.
- inspection helpers: `vehicle_forward_speed`, `vehicle_lateral_speed`,
  `vehicle_vertical_speed`, `vehicle_yaw_rate`, `surface_adhesion_limit(surface)`.
- `vehicle_matrix` / `vehicle_forward` now return `v.matrix` /
  `v.matrix.forward` so pitch/roll are visible.  `vehicle_update_slice` still
  produces bit-identical legacy output (it refreshes a yaw-only matrix before
  computing forward).

## Selected physics model (reVC mapping / equations)

Chosen: **single 3D rigid body with 4 ground-sampled spring wheels** using the
shared `collision_world_ground_z` / `collision_world_line` contract.  No
changes to `collision.vi` or other modules.

Units: reVC mixed game units after `ConvertDataToGameUnits`, velocities and
angular velocities per 1/50s timer step.  `time_step` is `CTimer::ms_fTimeStep`
(1 at 50Hz, 50/30 at 30Hz): gravity/deceleration add `*dt`, displacement is
`velocity*dt`, orientation is `axis += cross(angular_velocity*dt, axis)` then
re-orthogonalized (mirrors `CPhysical::ApplyMoveSpeed/ApplyTurnSpeed`).

1. **Controls (`CAutomobile::ProcessControlInputs`)**
   - steering smoothing `steering += (steer - steering) * 0.2 * dt`, clamped
     [-1,1]; wheel angle `DEGTORAD(fSteeringLock) * sign(steering)*steering^2`.
     Added speed-sensitive lock factor `1/(1 + 0.35*|fwd_speed|/max_velocity)`
     (documented deviation from base reVC, keeps high-speed playability).
   - forward speed `dot(velocity, forward)`.  At `|speed| < 0.01`, net
     gas-brake input becomes signed `gas_pedal` (holding brake at rest gives
     `gas_pedal=-1`, selects reverse).  Moving: opposite input = service brake
     `|accel|`, same direction = throttle.  `gas_pedal`/`brake_pedal` fields
     are updated exactly as the legacy slice did.
   - transmission via existing `transmission_calculate_drive_acceleration`
     (real converted gear ratios, max/cruise/reverse velocity, engine accel
     flags, `HANDLING_2G_BOOST`/`1G_BOOST`).  Drive type `'F'`/`'R'`/`'4'`
     chooses drive wheels; 4WD gets all four, and `ConvertDataToGameUnits`
     already scaled engine acceleration (`/4` for '4', `/2` otherwise), so the
     summed wheel thrust reproduces reVC's total acceleration magnitude.

2. **Suspension (`SetupSuspensionLines`, `ApplySpringCollisionAlt`,
   `ApplySpringDampening`)**
   - Derived wheel geometry from handling dimensions (no model wheel nodes in
     this module): radius `clamp(dim.z*0.28,0.25,0.55)`, half track
     `dim.x*0.42`, half axle `dim.y*0.32`; wheel local z=0.
   - spring line `p0 = (x,y, upper_limit)`, `p1 = (x,y, lower_limit-radius)`,
     `line_len = upper-lower+radius`; `radius_frac = radius/line_len`
     (`1 - spring_len/line_len` in reVC is `radius/line_len`).
   - ground queried under each wheel center via
     `collision_world_ground_z(db,w,cx,cy,p0.z+0.75,line_len+2.0)`.
     `raw = ((p0.z-ground_z)/max(up.z,0.2))/line_len`;
     `ratio = clamp((raw-radius_frac)/(1-radius_frac),0,1)`, contact if
     `raw<1`, `compression = 1-ratio`.
   - static rest: spring impulse magnitude
     `GRAVITY*mass*dt*fSuspensionForceLevel*compression*bias*2` along ground
     normal, front bias=`fSuspensionBias`, rear=`1-bias`.  Four wheels balance
     gravity at `compression = 1/(4*fSuspensionForceLevel)`; for real
     Infernus (`force=1.8`) that is `0.138889`, rest height `0.4756666`
     (matches `SetupSuspensionLines::m_fHeightAboveRoad` formula).
   - ground plane normal fitted from the four wheel ground points
     (`cross(right_avg-left_avg, front_avg-rear_avg)`, upward, fallback +Z),
     giving slope roll/pitch.
   - damping `-fSuspensionDampingLevel*vn*mass*dt*0.53` with reVC a/b angular
     clamp, in a **second phase after** spring impulses (matches reVC order:
     springs then contact speeds then dampers).
   - all four wheel spring/damper impulses are computed on a snapshot and
     summed before applying once.  This is essential for order-independent
     symmetry (see experiments below).
   - hard floor safety net at full compression: if wheel `p0` is closer than
     `radius` to ground, lift body `+Z` by deepest penetration and zero
     downward `velocity.z`; prevents fast free-fall sinking.

3. **Wheel traction / brakes / handbrake (`CVehicle::ProcessWheel`)**
   - `traction = 0.004 * fTractionMultiplier / 4.0`;
     `adhesion = adhesive_limit * traction`; default road/rubber limit from
     `SurfaceTable.cpp`/`surface.dat` is 4.5 (full surface table lookup
     helper exists; `ground_z` currently returns no surface so wheels use
     `SURFACE_DEFAULT` road).
   - per contact: `adhesion_eff = adhesion*dt`; if previous skid multiply
     `fTractionLoss`; lateral target `-contactSpeedRight/wheelsOnGround`;
     driving `fwd=thrust` with lateral clamp; braking overrides thrust and
     locks wheel when `brake>adhesion`; coasting brake
     `fWheelFriction/mass*dt` (`fWheelFriction=0.9`); vector magnitude clamped
     to `adhesion_eff` (using `fTractionLoss` when skidding), setting per-wheel
     skid flags.
   - service brake `brake_pedal*fBrakeDeceleration*dt`, bias front
     `2*fBrakeBias`, rear `2.0-fBrakeBias` (faithful reVC III-era quirk);
     handbrake forces rear brake `20000*dt` (locks/skids rear, front keeps
     rolling, so steering+handbrake produces slide).
   - impulses: linear `speed*mass` along total wheel velocity direction;
     angular via `turnImpulse = speed * GetMass(r,dir)` where
     `GetMass = 1/(|r×dir|^2/fTurnMass + 1/fMass)` (reVC `Physical.h`).
   - all four traction responses are computed on the same pre-force snapshot
     and summed before applying once (symmetric, order-independent).

4. **Air / gravity (`CPhysical::ApplyGravity`, `ApplyAirResistance`)**
   - `velocity.z -= GRAVITY*dt` (`GRAVITY=0.008`).
   - `m_fAirResistance = dim.x*dim.z/mass`; velocity scaled by
     `1/(1+0.5*air_res*|v|^2*dt)`; angular velocity mild `0.99^dt` damping.
   - no engine braking when airborne (wheels only create forces with contact).

5. **Wall / obstacle contact (`collision_world_line`)**
   - 12 footprint boundary probes (4 corners, front/rear/left/right centers,
     4 side mid-points) at local z=0; pure translation swept from old to new
     pose inside collision substeps capped at `COLLISION_STEP_MAX=0.25` units
     displacement (reVC-style substepping; prevents tunneling through walls
     at max speed).
   - two-pass earliest-hit search; simultaneous hits (e.g. both front corners
     on a flat wall) have their contact points averaged so head-on impacts do
     not spuriously yaw.
   - normal orientation is made consistent with contact velocity (stub
     `collision_world_line` returns entering-face normal with opposite sign to
     ray direction; future contract says outward normal).  Position stops at
     contact minus `0.002` back-off.
   - normal impulse `j = -(1+e)*vn / (1/m + |r×n|^2/I)` with
     `e=COLLISION_ELASTICITY=0.05`, `r` from centre of mass; applied to linear
     and angular velocity.  Mild tangential friction capped at
     `COLLISION_FRICTION=0.15*|j|/m`.  Impact speed >0.03 reduces
     `health` by `impact * collision_damage_multiplier * 100` (clamped >=0).
   - resting against a wall under throttle: line sweep cancels inward velocity
     every tick, position stays at wall (jitter < 1e-3 units in tests), no
     repeated damage.

6. **Ground contact safety per substep** re-samples wheels after movement and
   lifts out of full-compression penetration; `update_vehicle_derived` sets
   `heading=atan2(-f.x,f.y)`, `pitch`, `roll`, `speed=dot(velocity,forward)`.

## Alternatives considered (including rejected/deferred)

- **Full 5911-line `CAutomobile` port** (articulated wheels, suspension line
  collision models, buoyancy, flying, sand/weather, damage panels, AI, horn
  state, etc.).  Attractive for exact parity but out of scope and high risk:
  needs model wheel node positions/col model lines/surface per contact not
  available in current V0 module; would also couple to collision workstream
  prematurely.  Rejected for this pass; selected subset keeps equations/units
  faithful and leaves extension points.
- **Articulated wheel bodies / unsprung masses / wheel spin state** (raycast
  vehicle style).  Would unlock tire slip curves, rolling wheel visuals,
  burnout/abs nuance, but adds 4 bodies, constraint solver, spin/friction
  coupling and tuning; risk of instability at 30fps.  Deferred.
- **Simple rigid body + 4 ground-contact spring wheels** — selected.  Good
  stability, slope roll/pitch, landing, wall contact, real handling.cfg
  values, manageable deterministic code.  Costs: wheel positions approximated
  from bounding dimensions (no wheel model data), no wheel rotational inertia
  / visual spin, no per-wheel surface from `ground_z`.
- **Pure kinematic 2D extension with gravity/collision** — rejected for new
  API because it cannot represent lateral slip, suspension/slopes, angular
  response or realistic wall contact.  Kept only as legacy
  `vehicle_update_slice` compatibility for existing slice/video tests.
- **Defer collision / no wall contact** — rejected (acceptance explicitly
  requires wall collision/no tunneling).  Implemented line-sweep collision.
- **Sphere-only collision using `collision_world_sphere`** — rejected for
  current pass: the current synthetic stub's vertical capsule clamp reports a
  ground hit for any sphere center xy inside the ground box regardless of
  height (and returns only the single deepest contact), which can hide wall
  contacts behind the radius-sized ground penetration.  Line sweeps use the
  contract's `collision_world_line` and cannot tunnel due substeps.  Revisit
  when collision workstream lands proper sphere/capsule behavior; API already
  allows adding it.
- **Snap-to-ground wheels instead of spring-damper** — simpler/stable but no
  compression, landing bounce/damping or slope torque; rejected in favor of
  spring-damper with hard penetration floor.
- **One-phase spring+damping from pre-force snapshot** — first implementation;
  empirically produced wrong rest height ~0.5148 and compression ~0.0456
  (3x too low) because damping saw gravity-only velocity and supported most
  of weight.  Rejected; two-phase spring then damping (matching reVC
  Automobile order) gives exact `compression=0.138889`, rest `0.4756666`.
- **Sequential per-wheel impulse application** — initially caused spurious
  left/right roll ~0.0156 rad, x drift, and asymmetric compression
  (left 0.077 vs right 0.139) because each wheel's damping saw prior wheel's
  angular velocity.  Rejected; snapshot+sum fixes exact symmetry (`roll=0`,
  equal compressions, zero drift).
- **Single earliest corner contact response** — first wall test picked front
  left probe on simultaneous front hits, injecting yaw (`av.z=0.064`),
  continuing tangential drift and instability.  Rejected; averaging
  simultaneous contact points yields centered stop (`yaw=0`, stable resting,
  one-time damage 983.2, no further damage).
- **Write against stub-only assumptions** — avoided by orienting wall normal
  from contact velocity so both current inverted-sign stub and future outward
  normal contract behave identically.

## Experiments / evidence

- Inspected reVC: `Vehicle.cpp::ProcessWheel`, `Automobile.cpp` ProcessControl
  (spring/damping/traction/brake/handbrake), `ApplySpringCollisionAlt`/
  `ApplySpringDampening`/`ApplyGravity`/`ApplyAirResistance`/`ApplyMoveForce`/
  `ApplyTurnForce`/`GetMass`, `Physical.h::GetSpeed`, `SetupSuspensionLines`,
  `Transmission.cpp`, `HandlingMgr.cpp::ConvertDataToGameUnits`,
  `SurfaceTable.cpp`/`surface.dat`.
- Tested synthetic ground box `(-100,-100,-5)..(100,100,0)`, wall box
  `(-10,5,0)..(10,6,3)`, and raised left platform
  `(-100,-100,0)..(0,100,0.2)`.
- Tested first with a temporary copy of `#revc` using the known synthetic-box
  collision stub while the collision workstream concurrently replaced
  `revc/collision/collision.vi` (mid-edit it was temporarily uncompilable; no edits were
  made to it by this agent), then re-ran the official command against the
  updated real `revc/collision/collision.vi`; both produced the same passing results.

## Verification (tests_vehicle.vi)

Command:
```
./target/release/hivm vine-city/experiments/revc-slice/tests_vehicle.vi \
  --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless
```
Result on the worktree (`--lib vine-city/revc` with updated collision.vi):
`ALL_REVC_VEHICLE_TESTS ok=true` (also verified with the synthetic-box stub
while collision.vi was being replaced).  All 38 pre-existing checks still pass
(exact legacy kinematic values unchanged), plus new checks all `ok=true`:

- `physics.surface_adhesion_table` (road 4.5, loose 3.2, sand 2.0, wet 2.4,
  hard 3.6, rubber 6.0)
- `physics.gravity_settles_to_static_compression`: pos `(0,0,0.475666642)`,
  compression `0.138889015` all 4 wheels, `wheel_contact_count=4`, vel ~1e-9
- `physics.no_sink_wheels_on_ground`
- `physics.resting_stable_no_jitter`: drift `(0,0,0)` over 60 ticks
- `physics.freefall_lands_no_sink`: from z=5, `air_seen=true`, `min_z=0.1977`,
  final `z=0.475666642`, `vz~7e-9`, 4 contacts
- `physics.slope_rolls_and_keeps_contact`: roll `0.11583`, pitch ~0, 4
  contacts, z `0.57288`
- `physics.upright_helper`
- `physics.accelerate60_forward_and_gear_shift`: pos y `29.1858`, speed
  `0.512951`, gear `1->3`, 4 contacts, z `0.47568`
- `physics.steering_left_turns_curved_path`: heading `0.73258`, x `-7.3308`,
  y `27.0867`, steer_angle `0.1140`, yaw_rate `0.01976`; mirrored right check
- `physics.service_brake_slows`: speed `0.51295 -> 0.28392` in 10 ticks
- `physics.handbrake_slows_and_slides`: speed `0.44544 -> 0.29266`, lateral
  speed `0.05322`, rear skid flags true, handbrake_on true
- `physics.brake_at_rest_selects_reverse`: speed `-0.20589`, gear 0, pos y
  `-19.1237`
- `physics.unoccupied_ignores_drive_pad`, `physics.pad_wrapper_drives_occupied_car`
  (horn true from left_shock, speed `0.51295`, pos y `29.1858`)
- `physics.reset_helper`: pose/heading reset, velocities 0, gear 1, health 250
  preserved
- `physics.wall_stops_without_tunneling`: front bumper `4.998409` vs wall at
  y=5, pos y `2.7984`, yaw 0, velocity y `1.2e-4`, health `983.2`
- `physics.wall_rest_stable_no_jitter`: over 30 throttle ticks delta
  `(0,-4.8e-7,-7.9e-5)`, health unchanged, velocity y `1.2e-4`
- `physics.deterministic_repeat`: two runs of 120 mixed-input ticks bitwise
  identical (`exact=true`, plus approx checks) for pos/velocity/angular
  velocity/heading/speed/steering/compression/contact count
- `physics.state_invariants_no_nan`: all state finite, matrix orthonormal
  (lengths ~1, dots ~0), forward matches matrix
- `physics.freefall`/slope/etc all print values and `ALL_REVC_VEHICLE_TESTS
  ok=true`.

## Known limitations / next experiments

- Wheel positions/radius are estimated from handling `dimension` (no model
  wheel node data); if model wheel positions become available, replace
  `wheel_radius_for_handling`/`wheel_half_track`/`wheel_half_axle`.
- Wheel contact surface unavailable from `ground_z`; all wheels use default
  road adhesive 4.5.  `surface_adhesion_limit` is ready for per-surface data.
- No wheel spin/visual rotation, no per-wheel damage/burst, no buoyancy/water,
  no AI/autopilot, no engine/brake audio hooks.  Health only wall-impact
  scalar hook.
- `vehicle_update_slice` remains the old 2D kinematic model (kept for slice/
  video compatibility); free-roam integration should call
  `vehicle_update_physics`/`_inputs`.
- Collision spheres are not used yet; once `collision_world_sphere` returns
  proper per-hit penetration/depth for walls without ground false positives,
  add capsule/sphere end-caps for rounded corners/oblique wall stability.
- Steering speed-sensitivity factor is a small addition beyond base reVC;
  tune or expose per-handling if exact reVC steering lock behavior is needed.
