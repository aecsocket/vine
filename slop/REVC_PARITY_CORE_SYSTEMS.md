# REVC_PARITY_CORE_SYSTEMS — reVC core game-system modules

Branch/worktree: `exp/revc-parity-core-systems` at
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-core-systems`
based on `exp/revc-parity` @ `2ecfe38c`.
Reference: read-only `vine-city/references/reVC/src/core` and
`vine-city/references/gtavc/data`.
Cross-links: `slop/REVC_PARITY.md` (overall plan/status/inventory),
`slop/REVC_STRUCTURE.md`, `slop/REVC_PORT_INDEX.md`.  Another pass owns
`core/References.cpp` and `core/SurfaceTable.cpp`; existing
`core/surface_table.vi` was left untouched and not duplicated.
ControllerConfig/frontend/game boot were intentionally skipped as requested.

## 1. Files ported

All modules are pure Vine under `vine-city/revc/core/` with no `&IO`,
host paths/`from_file`, kernel/caps, globals, threads, or raw pointers.
Static reVC state was converted to explicit owned records; pointers became
integer handles/indices (`-1` nil); fixed pools/arrays became owned
`Array` values; RNG state is an explicit `RandomState`.

| Vine module | reVC source(s) | Faithful coverage | Deferred / bounded parts |
|---|---|---|---|
| `general.vi` (helper) | `core/General.h`, `core/re3.cpp` (`myrand`) | `GetRandomNumber`/`myrand` PC `USE_PS2_RAND` 64-bit LCG (`MYRAND_MAX=65535`), `GetRandomTrueFalse`, float/int ranges, `GetATanOfXY`, `LimitAngle`, `LimitRadianAngle`, `faststricmp`; explicit `RandomState` | Platform random seed global replaced by explicit state |
| `stats.vi` | `Stats.cpp/.h` | Full field set (counters, arrays, budgets, property list, radio list), `Init` (incl. untouched `TotalProgressInGame`/`BestTimeBombDefusal`), fastest/highest/best registration, checkpoint helpers, mission/fire/ambulance/criminal helpers, budget/num helpers, property ownership, favorite radio population, criminal rating formula/tokens, chase tokens, percentage progress | `BuildStatLine`/`ConstructStatLine` (Font/Text/Frontend) and binary `SaveStats`/`LoadStats` deferred |
| `player_info.vi` | `PlayerInfo.cpp/.h` | Full CPlayerInfo field set/handles, `Clear`, kill/arrest/critical-failure WB states + stats counters, `IsRestartingAfter*`, remote-mode helpers, `EvaluateCarPosition`, `MakePlayerSafe` proof flags, taxi money timer, car two-wheel/bike wheelie/stoppie timers + Longest* stats, visible-money counter animation, road density clamp, remote fade/exit events, upside-down counter/events, distance/flight stats, media attention + HighestChaseValue, process core with explicit `PlayerProcessInput`; owned `wanted` replaces ped wanted pointer; signed/unsigned/ref semantics checked | Ped control/enter-exit-car/search/fade/audio/replay/message hooks, `CancelPlayerEnteringCars`, BlowUpRCBuggy, Binary Save/LoadPlayerInfo, skin texture deferred. Weapon state remains the existing `weapons/weapon.vi`/`PlayerPed` subsystem; suite exercises PlayerInfo health/armour/wanted/proof flags + real weapon.dat `WeaponState` integration |
| `zones.vi` | `Zones.cpp/.h` | Full zone arrays/state/defaults (`CITYINF`, `VICE_C`, `THEMAP`, 20/169/39/14 capacities, 2*169 ZoneInfos with car/boat/gang/ped thresholds), `CreateZone` (swap/upper/truncate 7, info day/night IDs), hierarchy recursive insertion, containment/point tests, level/info/smallest-navigation lookups, label/index/next lookup cursor, audio zone traversal/array/find, all SetZone* info setters, FIX_BUGS time-of-day interpolation, overlap diagnostic count | Binary `SaveAllZones`/`LoadAllZones`/one-zone serializer deferred (fixed-layout save subsystem not wired yet) |
| `zone_cull.vi` | `ZoneCull.cpp/.h` | 704 attribute zones with reference float→int16 truncation, wanted-level max + flag OR, frame counter case dispatch (0/4 beach,2 camera,6 player), flags predicates, stairs zone search, subway visibility reverse-iteration on explicit `SubwayState` parallel arrays (buildings/treadables/trains except `TRACK_ELTRAIN`), `IsPointWithinArbitraryArea` fixed formula | `ForceCullZoneCoors` no-op as reference; camera position used for both GameCam/GetPosition because free camera state is single vector; entity pool iteration parameterized by `SubwayState` |
| `wanted.vi` | `Wanted.cpp/.h`, `Crime.h` | Full eCrimeType values, CrimeBeingQd queue, `Initialise`, level feature predicates, heli count, `SetWantedLevel` chaos table/clear crimes, `NoDrop`, cheat/max-level tables, `RegisterCrime`/queue/add/dedupe, `RegisterCrime_Immediately` (baseline `FIX_SIGNIFICANT_BUGS` undefined path), `ReportCrimeNow` all coefficients + frenzy/drop/police-doesn't-care truncation, `UpdateWantedLevel` thresholds/stats (signed stars), `WorkOutPolicePresence` explicit ped/vehicle lists, `Update` decay/cops count/order repair, `UpdateCrimesQ` 500ms report/10s expire, `Suspend`, `ResetPolicePursuit`/`Reset` | Audio `ReportCrime` callback and cop-entity state mutation deferred; `GOODBOY` big-message/ped-state branch in EventList deferred; max wanted levels are instance fields instead of static globals |
| `fire.vi` | `Fire.cpp/.h` | `Fire` defaults/fields, manager 40-slot pool, start at position/entity (existing fire/control/engine guards, player3333ms / vehicle random4000–5000 / other random10000–11000), script fires + `IsScriptFireExtinguish`/remove/remove-all/audio flag, flame-add schedule/water countdown, timeout extinguish, nearest/furthest range queries, point extinguish + range, water extinguish point/steam RNG/countdown, total active fires semantics, event registration (`EVENT_FIRE`, ped/cop/car set-on-fire) | Entity damage/ignition/flee/AI state, CCarAI occupant flee, particle/shadow/point-light/audio hooks, engine-status mutation in StartScriptFire deferred |
| `ropes.vi` | `Ropes.cpp/.h` | 8 ropes x 32 nodes, register/update existing top node semantics, timer 20s, alternating initial node layout, `Update` pow(0.85,dt)/gravity/shape/speed recompute/top fall deactivate, `SetSpeedOfTopNode`, `FindCoorsAlongRope` clamp/interpolate, SWAT rope id/counter creation sequence, capacity | `Render`, SWAT ped spawn/collision/animation state in `CreateRopeWithSwatComingDown` deferred |
| `event_list.vi` | `EventList.cpp/.h` | 64-slot `Event`, eEventType/eEventEntity/exact states, `Initialise`/`Update` timeout + CLEAR→CANDELETE→clear cycle, entity/position register with dedupe timeout refresh, GUNSHOT clear state, get/clear/find-closest 60-unit radius, full event→crime mapping, player-crime reporting (immediate vs queued, no-drop levels for assault/shoot cop), optional reporting wrapper while queue-only callers (Fire) avoid Wanted coupling | `GOODBOY` ped-chase/message/money special case deferred (needs world/text/ped); criminal pointer stored as handle |
| `file_mgr.vi` | `FileMgr.cpp/.h` | Explicit `FileManager` with virtual files + fd table (1..19), root/current dir path rules, case-insensitive slash-normalized virtual path lookup, text CRLF↔LF translation, read/write/append/create/truncate, `Read`/`Write`/`ReadLine` (len-1 max, newline kept), `LoadFile` 0x4000 chunks + NUL, `Seek` (including faithful inverted `!!fseek` false-on-success return), `Close`/EOF/GetErrorReadWrite, `ResolveBundledGameFile` baseline false | Host OS filesystem/dirs, Apple bundle path resolution, real `chdir`/user-folder OS calls replaced by explicit state/caller-supplied folders |
| `directory.vi` | `Directory.cpp/.h` | Owned entries/max/number, 32-byte `DirectoryInfo` binary read/write via FileManager, 24-byte name parsing/padding, FIX_BUGS duplicate-name skip, `AddItem` + imgId high-byte offset, case-insensitive `FindItem` offset/size, capacity handling | None beyond virtual file layer |
| `ini_file.vi` | `IniFile.cpp/.h` | Default multipliers 0.6, ped/car clamp [0.5,3.0], leading-token `%f` parse (spaces/sign/exponent/prefix garbage; invalid keeps previous), derived max peds/interior/cars values, missing-file path still applies derived defaults | No host gta3.ini; uses virtual FileManager |
| `debug.vi` | `Debug.cpp/.h` | 15x80 text ring with exact 79-char copy/ring cursor, `DebugInitTextBuffer`, `DebugAddText`, pure ordered display-line scan/y progression behind `debug_stuff_in_release`, screen string queue 100x256 with reset, debug line queue 100 with reset | CFont text drawing and CLines rendering are external renderer hooks; pure queues replace them |
| `obrstr.vi` | `obrstr.cpp/.h` | `IntToStr`, ObrInt1..6 spacing and Debug ring insertion; faithfully reproduces reVC negative sign-overwrite bug (`-123`→`"0123"`) | None |
| `lists.vi` | `Lists.cpp/.h` | `PtrNode`/`PtrList` head-insert doubly-linked list with find/insert existing/new/remove/delete/remove-all/flush/len/item/prev/next using reusable owned node handles; `EntryInfoNode`/`EntryInfoList` insert item/listnode/sector, remove/delete/flush traversal | Pool allocator replaced by per-list reusable handle arena |
| `profile.vi` | `Profile.cpp/.h` | eProfile enum, arrays/strings/colours, `Initialise` exact names/colours/max resets, `SuspendProfile` negative end/cumulative subtract, `ShowResults` max end/cumulative updates | Results drawing/printing external |
| `range2d.vi` / `range3d.vi` | `Range2D.cpp/.h`, `Range3D.cpp/.h` | Strict min<v<max checks, random point with integer-truncated widths and `% dist`, explicit RNG; debug no-op | Zero-width modulus guarded to min (C++ UB) |
| `time_step.vi` | `TimeStep.cpp/.h` | Explicit `TimeStep` struct with 1.0 defaults/reset/setters/getters | None (unused class in reVC) |
| `user.vi` | `User.cpp/.h` | `PlaceName` state/init/process exact navig/default/timer transitions/display/root fallback/frontend-shutdown, `CurrentVehicle` state/process/display+shortcut-taxi guard, `UserDisplay` init/process composition with existing Pager | CHud global text side effects captured as display strings; OnscreenTimer/Pager processing hooks deferred |
| `timebars.vi` | `timebars.cpp/.h` | `TimeBars` state (50 timer bars, 40 ms ring), `tbInit` frame-counter reset quirk, start/end timer (last duplicate match), `Diag_GetFPS`, `tbDisplay` sample/max times/max frame time numeric output | CFont/RSGlobal drawing replaced by pure `TimeBarsDisplay` data |
| `accident.vi` | `Accident.cpp/.h` | 20-slot manager, next-free, report filters/duplicate/vertical-line result, update from `EVENT_INJURED_PED` with ped validity + clear-event behavior, nearest accident CPR/medic/z-distance search + far default distance, active count/work-to-do/unattended predicates | Vertical line/entity collision itself supplied via `AccidentPed.ground_hit`; ped reference/accident pointer field callbacks represented by handles |
| `anim_viewer.vi` | `AnimViewer.cpp/.h` | `LastPedModelId`, `FirstCarModelId`, `NextModelId` (skip IDs 5/6/405, 2 boundary trials), viewer selection state machine for ped/vehicle switch keys, anim ID cycle/wrap/association clamp, DPad model stepping, target reset, IFP reload request/done, carcols reload event, `AnimPlayRequest` descriptor | Boot/streaming/RW/camera/world/ped creation, target rendering, `PlayAnimation` RpAnimBlend clump mutations deferred to animation subsystem |

`core/core.vi` umbrella now declares all the new modules plus `general` and
`surface_table`; existing modules/APIs untouched.

## 2. Design decisions / constraints discovered

- **Vine syntax/type constraints:** reference parameters must be written
  `&x: &T` to permit field access/mutation (plain `x: &T` compiles as a
  different linear/captured form or fails to expose fields); `I32` literals
  need unary `+` (`+0`), while `N32` literals are bare; no `else if` chains
  (nested `else { if ... }` or `when`); `type` is a reserved field name
  (renamed `zone_type`); array/list literals need `as Array`/`as List` when
  bound. All modules use consistent N32 counts/times vs I32 signed ratings/
  handles/offsets where needed.
- **Aliasing/linear IO constraints:** passing `&obj` while reading the same
  object's field in the same call can create a Vine borrow cycle; e.g.
  `Wanted::SetWantedLevelNoDrop` snapshots `min_level`/`cur_level` into locals
  before calling `SetWantedLevel`, and Zone tests avoid nested calls on the
  same `&TheZones`. `Diagnostics`/`check` helpers must propagate the `ok`
  accumulator to keep linear IO success tracking honest.
- **Explicit global replacement:** RNG (`RandomState`), timer/time inputs
  (`&Timer`), stats (`&Stats`), wanted (`&Wanted`), event list (`&EventList`),
  file manager (`&FileManager`), directory/cull/zones/fire/ropes managers are
  owned values passed explicitly; no static mutable globals.
- **Fidelity quirks retained:** `IntToStr` negative bug; `FileMgr::Seek`
  inverted bool; `FileMgr` text CRLF translation (octal `015`/`012` = 13/10);
  `IniFile` prefix `%f` + invalid-line keep + derived maxima even if file
  missing; `Zones` root always a default candidate and F32 truncation in
  time-of-day (e.g. 20:00 ped density 27 not 28); `ZoneCull` float→int16
  truncation, Init leaves `b_at_beach_for_audio`, and fixed beach polygon
  formula uses swapped-axis products (returns false for sampled points);
  `Wanted` `FIX_SIGNIFICANT_BUGS` absent; `Fire` non-player ped random
  10–11s vs player 3333ms/vehicle 4–5s and script fires excluded from
  total_fires; `Ropes` re-register only moves top node; `Debug` ring/y layout.

## 3. Alternatives considered (all solutions)

| Option | Idea | Attractive | Costs / failure modes | Verdict |
|---|---|---|---|---|
| A. Explicit owned-state faithful subset per reVC basename (selected) | Each reVC file becomes a Vine module with record state, handles for pointers, explicit RNG/timer/stats/wanted inputs, pure hooks for renderer/IO/world/ped/audio; defer only systems not yet ported and document | Matches existing `revc/` conventions, pure linear code, testable in isolation without host IO, keeps all existing suites/APIs working, faithful formulas/tables preserved | Bounded subsets for large entity-coupled functions (`PlayerInfo::Process`, `Fire::ProcessFire`, `EventList` GOODBOY, `AnimViewer` boot); temporary duplicate representations during migration | **Selected** for this pass |
| B. Full literal C++ transliteration with raw handles/vtables/global singletons | Mirror classes/globals/pointers directly | Appears quick/close | Violates pure Vine no-globals/no-raw-IO/linear rules, unsound aliasing, compile/tooling issues | **Rejected** |
| C. Wait for entity/world/audio/frontend first then port in one sweep | Only port data records now; defer all behavior | Avoids temporary bounded APIs | Leaves core logic untested/unused; blocks script/frontend integration progress; cannot validate parity formulas early | **Rejected**; bounded pure logic + explicit hooks selected |
| D. Host-backed file manager using real filesystem | Keep CFileMgr semantics with host `from_file`/paths | Less virtual FS code; real directory tests | Violates pure revc boundary (no host IO/paths in library); non-deterministic on hardware | **Rejected**; virtual `FileManager` + test seeding chosen |
| E. Use callbacks/closures for entity/damage/render/audio hooks | Port full `ProcessFire`/`Process` via Vine function pointers | Could run full game-side effects later | Vine linear/callback complexity, hard to test serialization/borrow, hooks belong to future entity/rendering/audio APIs | **Deferred**; explicit input records/event result records now, wire later |
| F. Convert all integer fields to N32 or all I32 for type simplicity | Use one integer width everywhere | Fewer casts/literals | Signed stats/ratings/chaos/handles and N32 time/array APIs both need representation; uniform choice breaks API compatibility or needs wraparound | **Rejected**; mixed N32/I32 with explicit signed where reference is signed, and tests cover transitions |
| G. Integrate new suite into `run_freeroam.py`/`verify_freeroam.py` now | Add to existing runner list | One command runs all | Changes existing expected test inventory/verify expectations while other agents merge; unnecessary for this pass | **Deferred**; suite runs directly with same CORE_LIBS; can be added when merging branches |
| H. Store stats/wanted as F32 | Avoid literal width issues | Simple arithmetic | Loses integer truncation/rating/queue semantics, wrong parity | **Rejected** |

## 4. Verification

Built with `cargo build --release --bin hivm`; ran suites with
`./target/release/hivm <test> --lib vine-city/revc --lib vine-city/librw
--lib hivm/hivm --headless`:

| Suite | Result |
|---|---|
| `tests_parity_core_systems.vi` (new) | **301/301 `CORE_SYS` checks pass**, `ALL_REVC_PARITY_CORE_SYSTEMS ok=true` (302 ok=true markers incl. final) |
| `tests_core.vi` | **133/133** pass, `ALL_REVC_CORE_TESTS ok=true` |
| `tests_script.vi` | **9/9** pass, `ALL_REVC_SCRIPT_TESTS ok=true` |
| `tests_parity_modules.vi` | **73/73** pass, `ALL_REVC_PARITY_MODULE_TESTS ok=true` |

New suite coverage highlights: General RNG sequence/atan/limit/faststricmp;
Range2D/3D random points; TimeStep/Profile; Stats counters/ratings/tokens/
percentage/misc/properties/radio/reset; Wanted level tables/features/crimes/
immediate/drop/frenzy/presence/decay/reorder/reset/suspend/signed stars;
PlayerInfo defaults/clear/kill/arrest/critical/eval/2-wheel/wheelie/stoppie/
taxi/visible money/road density/remote/upside-down/distances/media/weapon.dat
integration; Zones synthetic hierarchy/info/audio/time-of-day/real
`info.zon`+`map.zon`+`navig.zon` counts/lookup; ZoneCull flags/bounds/stairs/
subway/beach formula/init; User place/vehicle; Fire lifecycle/scripts/events/
entity/RNG windows/nearest/furthest/water; Ropes register/find/update/fall/
capacity/SWAT; EventList queue/timeouts/clear/closest/crime map/report;
FileMgr dirs/virtual files/text CRLF/binary/seek/readline/load/write; Directory
write/read roundtrip/imgId/capacity; IniFile load/clamp/prefix/missing;
Lists ptr/entry; Debug ring/display/screen/lines; Obrstr spacing/negative
quirk; Timebars init/start/end/FPS/max; Accident report/filters/update/nearest;
AnimViewer navigation/switch/anim cycle/IFP/carcols/play request.

## 5. Open questions / next experiments

1. Wire explicit entity/particle/shadow/light/audio hooks into
   `fire.vi`, `ropes.vi`, `player_info.vi`, `wanted.vi`, `event_list.vi`
   once those subsystems land; replace input-record/event-record boundaries
   with direct handle lookups while preserving current pure APIs.
2. Add fixed-layout binary save/load for `Zones` and `Stats` plus
   `PlayerInfo` when explicit save serializer/handle mapping is chosen; test
   against PC layout or document format divergence.
3. Decide whether `Stats` should be all signed I32 (currently nonnegative
   counters are N32 and only wanted-star counters are signed I32) if scripts/
   cheats can produce negative values beyond wanted stars.
4. Add `ZoneCull` separate GameCam vs camera position params and entity pool
   adapters once camera/pool wiring is used by game loop; keep beach formula
   documented (its swapped-axis expression effectively never selects the
   fixed polygon).
5. Revisit OnscreenTimer/Pager/CHud text integration for `user.vi` and
   `Debug`/`Timebars` renderer hooks when frontend/HUD state merge lands.
6. Consider adding `tests_parity_core_systems` to the combined free-roam
   runner/verify inventory at branch merge time.
