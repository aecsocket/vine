# REVC_PARITY_COLLISION_MATH_TEXT — collision primitives/exactness, remaining math, text

Branch/worktree: `exp/revc-parity-collision-math-text`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-collision-math-text`)
based on `exp/revc-parity` @ `b2b1c6a0`.
References read-only under `vine-city/references/reVC/src`; GTA VC data
read-only under `vine-city/references/gtavc`; pure `vine-city/revc` library
code (no raw `&IO`, host paths/file IO, caps, globals, threads).

## 1. Coverage / ports added

### 1.1 `collision/` (reVC `src/collision`)

New files mirroring reVC basenames:

- `collision/col_point.vi` (`ColPoint.cpp/.h`): `ColPoint` exact fields
  (`point`, `normal`, `surface_a/b`, `piece_a/b`, `depth`), `GetNormal`,
  `GetDepth`, both `Set` overloads, `col_point_assign` faithful to reVC
  `operator=` (copies point/normal/material/pieces **not** depth), plus
  full-copy helper `col_point_copy`.
- `collision/col_box.vi` (`ColBox.cpp/.h`): `ColBox` `min/max/surface/piece`,
  `GetSize`, `Set(min,max)`, `Set(min,max,surf,piece)`.
- `collision/col_sphere.vi` (`ColSphere.cpp/.h`): `ColSphere`
  `center/radius/surface/piece`, both `Set` forms, `col_sphere_intersect_ray`
  with exact `CGeneral::SolveQuadratic`.
- `collision/col_line.vi` (`ColLine.cpp/.h`): `ColLine` `p0/p1` + `Set`.
- `collision/col_triangle.vi` (`ColTriangle.cpp/.h`): `Direction` enum,
  `ColTriangle` `a/b/c/surface`, `ColTrianglePlane` scalar (non-VU) `normal`,
  `dist`, `dir`, `Set` (cross/normalise/dot + largest-axis direction),
  `GetNormal`, `CalcPoint`.
- `collision/temp_col_models.vi` (`TempColModels.cpp/.h`): explicit
  `TempColModels` value replacing all global `ms_colModel*` statics; exact
  FIX_BUGS sphere/box data for ped1/ped2/pedGroundHit/door1/bumper1/panel1/
  bonnet1/boot1/wheel1/bodyPart1/2/bbox/5 cut objects/weapon; `empty_col_model`
  helper.
- `collision/vu_collision.vi` (`VuCollision.cpp/.h` scalar non-PS2 port):
  `distance_between_sphere_and_line`, `sign_flags`,
  `line_to_triangle_collision(_compressed)`,
  `sphere_to_triangle_collision(_compressed)`.  Global
  `vi01/vf01/vf02/vf03` become explicit `VuResult {hit, point, normal, dist}`;
  `VuTriangle` carries raw int32 compressed fields (verts /128, plane xyz
  /4096, w /128).
- `collision/collision.vi` expanded (`Collision.cpp` exact scalar parity) while
  preserving all existing `CollisionWorld`/`CollisionHit` APIs and tests:
  - Exact `Test*`: sphere-sphere, sphere-box, line-box, vertical-line-box,
    line-triangle (2D projected edge test + FIX_BUGS p0dist==0 reject),
    line-sphere (original reversed test), sphere-triangle, line-of-sight with
    `ignore_see_through`/`ignore_shoot_through` flags.
  - Exact `Process*`: sphere-sphere, sphere-box, line-box, line-sphere,
    line-triangle (+ `CStoredCollPoly` output), vertical-line-triangle,
    sphere-triangle, line-of-sight flags, vertical-line (preserves reVC bug:
    `IsSeeThroughVertical`, no shoot-through check), `ProcessColModels`
    (model A spheres + lines vs model B spheres/boxes/triangles, world-space
    results, surfaces/pieces/depth), `IsStoredPolyStillValidVerticalLine`,
    both `DistToLine` forms.
  - Triangle-plane cache: `collision_calculate_triangle_planes` plus explicit
    `CollisionCache` LRU (`NUMCOL_CACHE_LINKS = 50`, configurable capacity,
    touch/move-to-front, LRU eviction, remove/clear,
    `collision_cache_calculate_triangle_planes`).  Replaces reVC's global
    `CCollision::ms_colModelCache`/model-stored plane pointer hack with an
    explicit owned cache value.
  - Material/surface helpers live in new `core/surface_table.vi` (reVC
    `core/SurfaceTable.h/.cpp`): surface enum 0..34, adhesive groups,
    `is_see_through`, `is_see_through_vertical`, `is_shoot_through`,
    `surface_get_adhesion_group`, `surface_get_wet_multiplier(wet_roads
    explicit)`, `surface_is_soft_landing`, and `surface.dat` parser into a
    symmetric 6x6 adhesive table with `surface_table_get_adhesive_limit`.
  - Existing `CollisionWorld` synthetic box + placed COL instance queries,
    `CollisionHit`, `ground_z`/`line`/`sphere` capsule API keep their previous
    deterministic behavior and tests unchanged.
- Compatibility re-exports added at `collision.vi` root: all new primitive
  types and exact Test/Process/Cache/Temp/VU functions.

### 1.2 `math/` (reVC `src/math`)

- `math/quaternion.vi` (`Quaternion.cpp/.h`): `Quat` record, length²,
  copy/scale/invert/normalise, dot/add/sub/neg/scalar mul/div, `Multiply`
  (exact reVC term order), `Slerp`, `Get/Set(axis,angle)`, matrix conversion in
  reVC CMatrix right/forward/up mapping (RwMatrix `up`/`at` -> Mat4
  `forward`/`up`), Euler `Get(float*,float*,float*)` and `Set(f1,f2,f3)`
  (faithful, including the reference Get/Set non-inverse convention).
- `math/rect.vi` (`Rect.cpp/.h`): `CRect` defaults, `(l,t,r,b)` constructor,
  `ContainPoint/ContainRect`, `IsPointInside` + extra radius, `Translate`,
  `Grow(r)`, `Grow(l,r)`, `Grow(l,r,t,b)`, width/height.
- `math/vu_vector.vi` (`VuVector.cpp/.h`): `VuVector`/`Vec4` scalar
  `(x,y,z,w)`, magnitude², from/to Vec3, `TransformPoint` (with w preserved
  or 0 for Vec3), `TransformPoints` array map.
- `math/vector.vi` expanded: `Vec2` (`Vector2D.h` full ops: heading, length,
  normalize, add/sub/scale/div/neg, dot/cross 2D, distances, `normalize_xy`);
  `Vec3` extra neg/div/mul/eq/ne; trig/math helpers `atan_f32`, `asin_f32`,
  `acos_f32`, `tan_f32`, `recip_sqrt_f32`, `abs_f32`.
- `math/matrix.vi` expanded (`Matrix.cpp`): `ResetOrientation`, axis getters,
  `SetTranslate(x,y,z)`, translate-only/mutable translate, `Scale`/
  `Scale(sx,sy,sz)`, `SetRotateX/Y/ZOnly`, `SetRotateX/Y/Z`,
  `SetRotate(x,y,z)`, `RotateX/Y/Z`, `Rotate(x,y,z)`, `Reorthogonalise`,
  `CopyOnlyMatrix`, scalar PC `Invert` (transpose + negated rotated pos),
  `MultiplyInverse`, transposed `Multiply3x3(vec,mat)`.  Existing `Mat4` and
  existing functions unchanged (`tests_core` golden passes).
- `math/placeable.vi`: added `SetOrientation`, `SetMatrix`, `GetMatrix`;
  `math/math.vi` umbrella exports all new modules/types/functions.
- `core/surface_table.vi` added to `core/core.vi` umbrella.

### 1.3 `text/` (reVC `src/text`)

New area declared `pub mod text;` in root `revc.vi`.  `text/text.vi` is both
the `Text.cpp` port and the area umbrella (`pub mod messages; pub mod pager;`
+ explicit re-exports).

- `text/text.vi` (`Text.cpp/.h`): `Text` state (TKEY entries, TDAT UCS-2 code
  units, mission key/data, encoding, mission offset table, flags, mission
  name), `TextKeyEntry`, `MissionTextOffset`; GXT parser over decoded
  `Buffer` for `TABL`/`TKEY`/`TDAT` chunks (FIX_BUGS 12-byte TKEY entries with
  `uint32 valueOffset`), `Text::Get` binary search + mission fallback and
  `"<key> missing"` error string, `LoadMissionText` offset+8 table-check
  handling (matching reference mission offset layout), unload, encoding
  uppercase tables (exact 128-entry default/French tables extracted from
  reference), `GetUpperCase`/`UpperCase`, `UnicodeToAscii` CP1252 mapping,
  save/load + memory-card ASCII conversion, `TextCopy`, language filename
  table/constants, colour token table from `CFont::ParseToken` (FIX_BUGS 'x'
  cyan) and `FilterOutTokensFromString`.
- `text/messages.vi` (`Messages.cpp/.h`): explicit `MessagesState`
  (brief 8, flat big stack 6x4, previous briefs 5, mission title),
  `Message`, `PreviousBrief`, `KeyAction`; `Init`, `Process` (explicit
  `now_ms`), `Display`-equivalent pure format helpers
  (`messages_format_brief/big` + `_with_actions`), all Add variants
  (normal/JumpQ/Soon/Big/BigQ/WithNumber/WithString), previous-brief
  dedup/shift, `ClearMessages`, `ClearSmallMessagesOnly`,
  `ClearThisPrint`/`ClearThisBigPrint`, `ClearAllMessagesDisplayedByGame`
  (pager clear separate to avoid module cycle), wide helpers (`GetLength`,
  `WideStringCopy`, `WideStringCompare` including reference pointer-prefix
  quirk), `InsertNumberInString` (sequential `~1~` placeholders n1..n6),
  `InsertStringInString` (`~a~`), `InsertPlayerControlKeysInString` with
  explicit controller action bindings (`~k~~ACTION~` substitution).
- `text/pager.vi` (`Pager.cpp/.h`): explicit `Pager` (8 `PagerMessage`s,
  `num_display_letters`), `Init`, `Process` (expiry/shift, previous brief
  capture, display crop, position advance/restart with explicit wide-screen/
  HUD/big-message gating flags), `Display` (returns cropped string instead of
  HUD call), `AddMessage`/`AddMessageWithNumber` (priority insertion,
  shifting, number substitution for length, prev brief when top),
  `ClearMessages`, `RestartCurrentMessage`.

## 2. Parity differences / deliberate behavior notes / deferred items

Collision:
- Scalar out parameters (`mindist`/`mindistsq`) are returned as
  `(Bool, F32)` updated values instead of C++ `float&`; `ColPoint`/`Vec3` are
  still value/record state passed by reference.  This is the pure-Vine
  equivalent (mutable scalar refs are not writable value refs in Vine).
- `ColPoint::operator=` depth non-copy quirk is preserved explicitly in
  `col_point_assign`; normal value copies use `col_point_copy`.
- Existing `CollisionWorld` queries were intentionally left behaviorally
  unchanged to keep existing tests/goldens stable; exact reVC `Test*`/
  `Process*`/`ProcessColModels`/cache APIs are provided alongside for parity
  callers.  Migrating old world queries to the exact path is deferred until
  golden baselines are deliberately rebaselined.
- `CalculateTrianglePlanes`/`RemoveTrianglePlanes` model-owned plane pointer
  hack replaced by explicit `CollisionCache`; `ProcessLineOfSight`/`Test...`
  build planes via `collision_calculate_triangle_planes` unless `_cached`
  caller uses the cache helper.  Cache key is caller-supplied model/level key.
- `ProcessColModels` output arrays are returned in
  `ColModelCollisionResult {count, sphere_points, line_points, line_dists}`
  (collected rather than caller-owned fixed arrays); collisions capped at
  `MAX_COLLISION_POINTS = 64` (FIX_BUGS value; reference scalar branch lacked
  the cap assert).
- `TempColModels` sphere-backed models have no `ownsCollisionVolumes` field
  (librw `CColModel` owns its arrays); FIX_BUGS counts/surfaces/pieces and
  bounding values match reference.
- Deferred: `DrawColModel`/`DrawColModel_Coloured` debug wireframe renderer,
  `ColStore` streaming/level loading/request scheduling, world-level
  sector/level collision cache `Init/Update/LoadCollision`, `CColModel`
  assignment/deep-copy operator, remaining compressed matrix helpers, and
  PS2 VU0 microcode (scalar port selected).
- `VuCollision` is the non-PS2 scalar C++ path of `VuCollision.cpp`, not VU0
  asm; plane sign convention matches reference scalar code.

Math:
- All trig remains the existing deterministic Vine Taylor/atan helpers
  (`sin/cos/atan2`, plus new `asin/acos/tan` built from them), matching the
  branch's scalar/deterministic approach; no SSE/VU asm or host `libm`.
- `CQuaternion::Get(float*,float*,float*)` is kept faithful to the reference
  formulas (including its non-roundtrip behavior vs `Set(f1,f2,f3)`); tested
  against reference numeric output.
- Deferred: RenderWare matrix attachment/`Update`/`UpdateRW`/`CopyToRwMatrix`,
  compressed matrix classes, full C++ template operator parity beyond
  explicitly ported Vec2/Vec3/Vec4 functions.

Text:
- Wide strings use Vine `String` with each `Char` carrying one UCS-2/wchar
  code unit (0..65535); fixed-size wchar buffers/NUL padding in C++ become
  NUL-terminated/copy-truncating pure String operations.  `TextCopy` /
  `WideStringCopy` stop at NUL and cap length; the original OOB-off-by-one
  write at 256 in `UnicodeToAsciiForSaveLoad` is clamped to 255 code units.
- `CText::Load` file IO is externalized to `text_load_gxt(&Text,&Buffer,len)`
  (decoded Buffer only); language table selection is
  `text_filename_for_language(language)` (caller loads chosen file).
- `CMessages` static arrays/CTimer now explicit `MessagesState` + `now_ms`;
  Display's `CHud::SetMessage/SetBigMessage` calls are replaced by pure
  format functions; `InsertPlayerControlKeysInString` default wrapper is
  identity until `ControllerConfig` ported, while `_with` accepts explicit
  action/key bindings.  `MORE_LANGUAGES` Japanese branches omitted (baseline
  reVC config does not define it).
- `CPager` HUD call replaced by returned display string; `Process` takes
  explicit HUD gating booleans; pager-message `unused` field kept as N32.
- `messages_clear_all_messages_displayed_by_game` does not call pager clear
  to avoid a module import cycle; callers clear pager separately (noted as
  parity follow-up if `text` umbrella combined helper is desired).

## 3. Alternatives considered

| Option | Idea | Pros | Costs/risks | Verdict |
|---|---|---|---|---|
| A. Exact scalar `Process*` alongside existing CollisionWorld (selected) | Keep existing synthetic/streaming queries unchanged; add reVC `Test*`/`Process*`/`ProcessColModels`/cache/primitive modules and re-export. | Preserves deterministic existing tests/goldens; reviewable per-file reVC parity; unblocks exact vehicle/ped callers. | Two query layers temporarily; callers must choose exact APIs for material/piece/flags parity. | **Selected.** |
| B. Rewrite existing CollisionWorld queries to exact reVC Process* | Replace local line/sphere/ground logic with exact functions. | Less duplicate collision code. | Changes normals/distance/edge tolerances, risks breaking existing golden/streaming/vehicle tests; wider blast radius. | **Deferred** until oracle rebaseline; exact APIs available. |
| C. Mutable scalar out-params via `&F32` | Mirror C++ `float&`. | Signature closer literally. | Vine scalar reference params are value copies (cannot assign through), and duplicate linear refs can create net cycles; doesn't compile/work cleanly. | **Rejected**; return `(Bool, F32)`. |
| D. Keep global caches/statics (CCollision ms_colModelCache, TempColModels, CMessages/Pager/Text globals) | Direct transliteration of globals. | Fewer argument passes. | Violates pure Vine rules (no shared mutable globals/threads), breaks ownership/determinism. | **Rejected**; explicit owned state/cache values. |
| E. Per-model stored triangle planes like C++ `CColModel::trianglePlanes` | Attach planes pointer to model. | Cache lookup zero arg. | librw `CColModel` payload has no plane cache field; mutating global model state breaks pure/value design. | **Rejected**; explicit `CollisionCache` LRU. |
| F. VU0 asm port for VuCollision / VU branches | Translate PS2 microcode/asm. | Cycle-accurate. | Target is scalar faithful port; no VU hardware in Vine path; much higher effort and non-determinism/ISA mismatch. | **Rejected for now**; scalar non-PS2 branch ported, compressed raw input supported. |
| G. TempColModels as global CColModel statics | Match C++ static initialization at load. | Direct. | Violates no-globals; also CColModel deletion/copy ownership issues. | **Rejected**; `temp_col_models_new()` returns explicit bundle. |
| H. SurfaceTable inside collision.vi | Avoid extra core module. | Fewer files. | reVC has `core/SurfaceTable`; collision/vu/vehicles share surface flags. | **Rejected**; added `core/surface_table.vi` and cross-linked. |
| I. Text wide strings as fixed `Array[N32]` buffers with NUL padding | Mirror wchar arrays exactly. | Exact buffer sizes/copy semantics. | Awkward APIs, caller-managed capacities, linearity friction; String already represents code units well. | **Rejected**; String + explicit truncation helpers. |
| J. Text loading inside library via `Buffer::from_file`/host IO | `CText::Load` opens file itself. | One-call load. | Violates pure library rule (no host paths/IO in revc). | **Rejected**; decoded Buffer APIs; tests load real GXT. |
| K. Put Messages/Pager state in text.vi umbrella only | Single module no splits. | Simpler imports. | Doesn't mirror reVC basenames/files or allow independent testing. | **Rejected**; separate `messages.vi`/`pager.vi` + umbrella. |
| L. Messages/Pager keep hidden global timer/HUD | Direct transliteration with globals. | Fewer args. | Violates pure rules and prevents deterministic tests. | **Rejected**; explicit `now_ms`/flags + pure formatted strings. |
| M. Use a shared mutable controller binding global for `~k~` | Port ControllerConfig reference later. | Exact default insertion. | ControllerConfig not ported; hidden global state. | **Deferred**; `_with(actions)` implements substitution, default wrapper identity. |

## 4. Files touched/added

- New collision: `vine-city/revc/collision/{col_point,col_box,col_sphere,col_line,col_triangle,temp_col_models,vu_collision}.vi`.
- Expanded collision: `vine-city/revc/collision/collision.vi`.
- New core: `vine-city/revc/core/surface_table.vi`; updated `core/core.vi`.
- New math: `vine-city/revc/math/{quaternion,rect,vu_vector}.vi`; expanded `vector.vi`, `matrix.vi`, `placeable.vi`, `math.vi`.
- New text: `vine-city/revc/text/{text,messages,pager}.vi`; root `revc.vi` declares `pub mod text;`.
- New test: `vine-city/experiments/revc-slice/tests_parity_collision_math_text.vi`.
- Note: this file.

## 5. Verification

| Command | Result |
|---|---|
| `cargo build --release --bin hivm` | exit 0 (existing warnings only) |
| `target/release/hivm vine-city/experiments/revc-slice/tests_parity_collision_math_text.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | **102/102 checks ok=true**, `ALL_REVC_PARITY_COLLISION_MATH_TEXT_TESTS ok=true` |
| `tests_collision.vi` (existing) | `ALL_REVC_COLLISION_TESTS ok=true` (all prior synthetic/col/Littleha/determinism checks unchanged) |
| `tests_vehicle.vi` (existing) | `ALL_REVC_VEHICLE_TESTS ok=true` |
| `tests_core.vi` (existing) | `ALL_REVC_CORE_TESTS ok=true` |
| `tests_parity_modules.vi` (existing) | `ALL_REVC_PARITY_MODULE_TESTS ok=true` |
| `tests_weapon.vi` (existing) | `ALL_REVC_WEAPON_TESTS ok=true` |

New suite covers: Vec2/Vec3/matrix/quaternion/rect/VuVector math and
reference quaternion Euler output; all collision primitives and material
fields, ColPoint assign depth quirk, sphere ray quadratic, triangle plane,
Test/Process sphere/box/line/triangle, VU scalar+compressed line/sphere
triangle, TempColModels, ProcessColModels sphere+line models (incl. transform
miss), line-of-sight glass/fence flags, ProcessLineOfSight/ProcessVerticalLine
+ stored poly validity, triangle-plane LRU cache build/touch/evict/clear,
capsule synthetic push, real `generic.col` 306-model load + `bar_gatebar01`
exact LOS at world offset, real `surface.dat` parse/adhesion/flags; real
`american.gxt` 2449 keys/77443 data units/79 mission offsets and lookups
(ACCURA/ADMIRAL/AMMUHLP/missing), mission `ASSIN1` load/lookup, encoding
uppercase tables, UnicodeToAscii mappings, language filenames, color token
table/FilterOutTokens; Messages formatting/number/string/keys, wide helpers,
queues/expiry/shift, big stacks, previous-brief dedup, ClearThis/Big; Pager
fields/padding/crop/advance/widescreen restart/big-message restart/priority
insertion/number substitution/expiry+prev brief/restart.

| `python3 vine-city/experiments/revc-slice/run.py` | **45/45 checks PASS**; `slice.state_hash=1848565296`, `slice.golden_hash` unchanged, frames 480x270 nonblank/distinct. Runtime-generated `out/slice_stats.json` modification was restored before commit (not part of change). |

Existing unit suites above are the regression gate; `run_freeroam.py` not
rerun due runtime cost and no golden behavior changes in existing module
APIs (only new modules/exports and placeable additions).
