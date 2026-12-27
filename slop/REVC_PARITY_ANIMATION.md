# REVC_PARITY_ANIMATION — reVC animation subsystem port

Branch/worktree: `exp/revc-parity-animation` @
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-animation`
(base `exp/revc-parity` @ `b2b1c6a0`).

Scope: faithful pure-Vine port of `vine-city/references/reVC/src/animation/`
(11 `.cpp` / 12 `.h` files, 5,446 lines) plus the animation-facing pieces of
`core/config.h`, `modelinfo/PedModelInfo.h` (`PedNode`), `audio/audio_enums.h`
and `core/Directory.h` (`CUTS.DIR`).  References and `vine-city/librw/animation`
were treated as read-only.  All state is explicit with integer handles/indices
and callback handles; no raw `&IO`, host paths, `#kernel`/`#hivm::caps`,
globals, threads, or shared mutable aliasing were added to `revc/`.

## 1. File coverage map

Directory/umbrella:
- `vine-city/revc/animation/animation.vi` — area umbrella, declares all
  modules below; `vine-city/revc/revc.vi` adds `pub mod animation;`.

| reVC reference source(s) | Vine module | Coverage / status |
|---|---|---|
| `animation/AnimationId.h` | `animation_id.vi` | **Faithful** — all 247 enumerators including synonyms and exact values (`ANIM_STD_NUM`..`ANIM_STRIP_G`), `NUM_ANIMATIONS=450`. |
| `animation/AnimBlendList.h` | `anim_blend_list.vi` | **Faithful** — `AnimBlendLink {next,prev}` with `-1` nil and explicit `prepend/remove` over link arrays. |
| `animation/AnimBlendSequence.cpp/.h` | `anim_blend_sequence.vi` | **Faithful** — `KeyFrame` (unified with `KeyFrameTrans` translation field), `KeyFrameCompressed` explicit integer fields, runtime `SetName`/`SetBoneTag`/`SetNumFrames`, `RemoveQuaternionFlips`, `Uncompress`, `CompressKeyframes`, `RemoveUncompressedData`, keyframe getters, `HasTranslation`. `MoveMemory` custom allocator omitted (deferred). |
| `animation/AnimBlendNode.cpp/.h` | `anim_blend_node.vi` | **Faithful** — slerp `theta/invSin` precompute, `Update`/`UpdateCompressed`, `NextKeyFrame`/`NextKeyFrameCompressed`, `FindKeyFrame`, `SetupKeyFrameCompressed`, `CalcDeltas`/compressed (including the reference's compressed cos<0 negate/write-back quirk), current/end translation helpers, exact repeat loop / non-repeat clamp semantics. Node `association` pointer is represented by scalar association state passed per call; `sequence` is a sequence index. |
| `animation/AnimBlendHierarchy.cpp/.h` | `anim_blend_hierarchy.vi` | **Faithful** — name truncation to 24, shutdown, `CalcTotalTime` (FIX_BUGS skip empty sequences; absolute->relative delta conversion), compressed variant, flip removal, `Uncompress`/`RemoveUncompressedData`, `IsCompressed`, `in_cache` replacing `linkPtr`. `MoveMemory` omitted. |
| `animation/AnimBlendClumpData.cpp/.h` | `anim_blend_clump_data.vi` | **Faithful** — `AnimBlendFrameData` flags (2/4/8/16/32/64), resetPos, frame/hanim handles, nodeID, name and FrameUpdate output (`out_rot`, `out_pos`); clump owns frame array, association storage slots/free list/linked-list head, velocity output + mode. Init helpers for skinned (`bone_tags`, `reset_pos`, frame/hanim handles), non-skinned (`frame_names`), and `#librw::scene::HAnimRig` bridge; `FindFrame` (skinned bone-name conversion / non-skinned node name), `FindBone`, `FillFrameArray` (PedNode -> frame index), add/remove/remove-mask/blend-deltas/list queries. `ForAllFrames` callback becomes direct loops. |
| `animation/AnimBlendAssociation.cpp/.h` | `anim_blend_association.vi` | **Faithful** — all `ASSOC_*` flags, `CB_*`, constructor defaults, `Init(clump,hier)` sequence->frame mapping by bone tag/name, copy-constructor clone semantics (interpolation fields reset to defaults), blend/callback/time/update APIs, `SyncAnimation`, `Start`, `UpdateTimeStep`, `UpdateTime`, `UpdateBlend`, predicates, time-left/progress. Callback pointers become `callback_type + callback_handle + callback_arg` and emitted `AnimCallbackEvent` records; deletion returns `false` to the clump owner. |
| `animation/AnimBlendAssocGroup.cpp/.h` | `anim_blend_assoc_group.vi` | **Faithful with explicit rig hook** — group state, `DestroyAssociations`, template `GetAnimation` by id/name, `CopyAnimation` by id/name (uncompresses hierarchy first), `CreateAssociations` from explicit rig/name list (`from_rig`, count variant), from definition (sets groupId/firstAnimId and ORs descriptor flags), and from block (cutscene path, names from loaded block). `GetModelFromName`/`CreateInstance`/RW clump creation are replaced by caller-supplied template `AnimBlendClumpData`; per-animation model-name lookup deferred. |
| `animation/AnimManager.cpp/.h` | `anim_manager.vi` | **Faithful** — full 61 `AssocGroupId` values (including `PC_PLAYER_CONTROLS`), full `AnimAssocDefinition` table (61 groups, 173 standard animations/descriptors, all name arrays and descriptor flag arrays, `aSunbathe` `numAnims=1` quirk preserved, `model_index=MI_COP=1`), `AnimBlock`, owned `AnimManager {definitions, blocks, animations, assoc_groups, cache, cache_capacity, num_animations}`, `new/Initialise/Shutdown`, block lookup/register/refcounts, LRU 25-entry uncompress cache with eviction/recompression, remove block/remove last file, animation name lookups, group name/definition getters, template creation/clone, `AddAnimation`, `AddAnimationAndSync`, `BlendAnimation` (fade-out/in, partial preservation, movement sync), `CreateAnimAssocGroups`, Buffer-based `LoadAnimFile` (uncompressed and compressed paths + uncompressed whitelist), `LoadAnimFiles` wrappers. Host file open replaced by caller Buffer; streaming `RemoveAnimBlockRef` returns explicit `should_remove` bool instead of calling globals. |
| `animation/RpAnimBlend.cpp/.h` | `rp_anim_blend.vi` | **Faithful** — clump association list helpers (`GetNextAssociation`/mask), blend-delta/remove wrappers, frame/bone/fill-frame wrappers, `GetAssociation`, `GetMainAssociation`/second blend (strict `>` semantics), main partial, `_N` variants, first-association mask/default, `NodeUpdateKeyframes`, full `ClumpUpdateAnimations` two-pass blend/time update, 11-association update window, movement relative speed (`totalLength/speed * blend`, `totalBlend/totalLength`), keyframe refresh/offscreen flag, compressed frame path, finish/delete callback events. `gpAnimBlendClump` global replaced by explicit `clump` parameter. |
| `animation/FrameUpdate.cpp` | `frame_update.vi` | **Faithful** — explicit `AnimBlendFrameUpdateContext {foobar, assoc_handles, node_indices}`; non-skinned/skinned normal callbacks, 2D/3D velocity extraction non-skinned/skinned, offscreen callback, compressed non-skinned/skinned callbacks; exact FIX_BUGS rotation sign handling, partial blend sum, translation blend weighting, velocity/z-fade formulas, frame flags ignore rotation/translation. Outputs write `out_rot`/`out_pos` on `AnimBlendFrameData` instead of RwMatrix/HAnim interp frames. |
| `animation/CutsceneMgr.cpp/.h` | `cutscene_mgr.vi` | **Faithful core + explicit host hooks** — owned `CutsceneMgr` state (`running`, `processing`, `loaded`, `anim_loaded`, `use_lod_multiplier`, name, cutscene association group, offset, timer, skipped, load status, shadows, objects, dir entries, uncompressed anims, audio track, external flag hooks), CUTS.DIR 32-byte entry parser with FIX_BUGS duplicate skip and case-insensitive `FindItem`, audio track table (74 entries with exact enum ids), `Initialise/Shutdown`, `LoadCutsceneData` over decoded Buffer/template clump, `FinishCutscene`, `SetupCutsceneToStart` (offset z++, first-assoc translation/attach flag, RUNNING), `SetCutsceneAnim` (compressed keepCompressed + copy + time 0 + HAS_TRANSLATION/no RUNNING + prepend + COMPRESSED frame flag), `SetCutsceneAnimToLoop`, `CreateCutsceneObject` (explicit clump + handle/model/shadow), `DeleteCutsceneData` (rolls back last anim block/objects/flags), `Update` 5-state loading machine + non-clipped timer, `HasCutsceneFinished`, `GetCutsceneTimeInMillise(c)onds`, `LoadAnimationUncompressed`, parent/frame/bone attachment tracking, world-strip state/weapon snapshot helpers, and header inline getters/setters. Camera/streaming/audio/player/pad/world/pool effects are explicit state/flags or caller hooks; `AddCutsceneHead` stays `-1` as in reference. |
| `animation/Bones.cpp/.h` + `modelinfo/PedModelInfo.h` PedNode | `bones.vi` | **Faithful** — all BoneTag constants and lower-case aliases, PedNode constants, exact `ConvertPedNode2BoneTag` switch (`-1` for no-bone/unknown), exact `ConvertBoneTag2BoneName` strings (`""` for nil/unknown). |

## 2. Key design decisions and faithful reference behavior

- **Explicit state instead of globals/pointers.** `AnimManager` owns definitions,
  blocks, hierarchies, association groups and cache; every `CAnimBlendAssociation`
  refers to `hierarchy` by manager index; every `AnimBlendNode` refers to a
  `sequence` index; clump associations use stable array slot handles + intrusive
  `AnimBlendLink {next, prev}` indices. Raw `RwFrame*`/`RpHAnimStdInterpFrame*`
  become explicit `frame`/`hanim_frame` handles and outputs on frame records.
- **IFP parser over decoded Buffer.** `anim_manager_load_anim_file` implements
  the complete reference chunk walk (`ANPK/INFO`, block name/count,
  `NAME/DGAN/INFO/CPAN/ANIM`, `KR00/KRT0/KRTS`, 20/32/44-byte key strides),
  quaternion x/y/z inversion on load, flip removal via
  `RemoveQuaternionFlips`, absolute times converted to relative deltas by
  `CalcTotalTime`, and `compress`/`uncompressedAnims` whitelist selection.  It
  does not touch host paths or rely on mutable globals.
- **Compressed keyframe support retained.** Although baseline `config.h` leaves
  `ANIM_COMPRESSION` disabled, every compressed public structure/function is
  ported (sequence compress/uncompress/remove, compressed node setup/deltas/
  update/translations, hierarchy compressed total-time/uncompress/remove,
  compressed FrameUpdate callbacks, `keepCompressed` cutscene path, and the
  cache eviction/recompression path).  Tests cover real `ped.ifp` compressed
  load, uncompress accuracy and LRU eviction.
- **Exact quirks preserved** (verified in tests/reading):
  - `UpdateTime` on a non-repeating clip reaching its end sets `currentTime =
    totalLength` and fires `CB_FINISH`, but clears `ASSOC_RUNNING` only on the
    next call when `currentTime >= totalLength` is observed first.
  - `ASSOC_FADEOUTWHENDONE` sets `ASSOC_DELETEFADEDOUT` and `blendDelta=-4`;
    `UpdateBlend` deletes when `blendAmount <= 0 && blendDelta < 0`, emits
    `CB_DELETE`/`CB_FINISH`, and clamps only when `blendAmount > 1.0` (exactly
    1.0 preserves a positive delta until the next update).
  - `GetMainAssociation` picks first/second by strictly greater blend amount,
    skipping partials.
  - `BlendAnimation` only fades same-partiality associations; partial animations
    preserve movement animations; found clips restart from 0 when stopped at
    `totalLength`.
  - `RpAnimBlendClumpUpdateAnimations` caps active node associations at 11,
    computes `foobar` when any loaded association is non-movement, sums partial
    blend amounts only when `foobar != 0`, computes relative movement speed
    `totalBlend/totalLength` (or 1 when zero), updates time steps before frame
    callbacks and clip times after them, and toggles `UPDATE_KEYFRAMES` on
    offscreen frames.
  - `Root` (frame 0) gets `VELOCITY_EXTRACTION`; velocity/offscreen behavior
    branches on frame flags and union velocity pointer presence
    (`velocity_mode != 0`).
  - `aSunbathe` keeps `numAnims=1` despite 4 name strings; `PC_PLAYER_CONTROLS`
    adds 9 groups (61 total); `PedNode` conversions and bone names match.
- **Vine linearity/net-cycle notes discovered during testing.** Constructing a
  keyframe or value while holding a nested interior reference to the same
  parent struct (e.g. calling a helper with `&seq` in one argument and reading
  `seq.field` in another, or holding a borrowed field reference across a call
  that also takes `&parent`) can produce a latent `hivm` net cycle
  (`Error: the net did not return its IO handle / created a vicious circle`)
  even when output looks valid.  The port computes scalar/field locals before
  nested borrows and uses helper scopes/local values where necessary (notably
  `CalcTotalTime`, `GetEndTranslation`, `CutsceneMgr::SetCutsceneAnim`).

## 3. Alternatives considered (all options)

| Option | Idea / how it works | Attractive | Costs / risks / failure modes | Verdict |
|---|---|---|---|---|
| A. Port into `revc/animation/` with explicit manager/handles + Buffer IFP loader (selected) | Mirror reference basenames; own all static state in `AnimManager`/`CutsceneMgr`; handles/indices for pointers; parse IFP from decoded Buffer; keep compressed support and exact update math. | Pure Vine compliant, reviewable file-by-file, reuses real assets and existing `#librw` math/math types; tests can exercise real IFP + synthetic timing exactly. | More adapter code around pointer lists/callbacks; callers must supply rig/clump template and external hooks; some derivation costs vs raw pointers. | **Selected** — implemented and tested (85 checks + full free-roam integration). |
| B. Reuse `#librw::animation::ifp::ifp_find_animation` directly | Call existing librw IFP reader for each animation name. | Less parser code; reuses existing tested parser. | `librw/animation` is read-only for this task; its API parses one named animation, doesn't expose block metadata/compressed path/uncompressed whitelist/quaternion-flip timing conversion; repeatedly scanning 2.2 MB for 173 templates is slow. | **Rejected** — wrote full Buffer parser in `anim_manager.vi` instead. |
| C. Extend `vine-city/librw/animation/ifp.vi` | Add multi-animation/block/compressed APIs to librw. | Single IFP parser implementation. | Explicit instruction treats `librw/animation` as read-only; also mixes game/source-semantics (flip removal/CalcTotalTime) into generic renderware library. | **Rejected** (read-only boundary). |
| D. Single-file `animation.vi` aggregate | Put all structs/functions in one file. | Less import boilerplate. | Violates requested dir/basename parity and reVC alignment; hard to diff against reference sources. | **Rejected**. |
| E. Raw pointer/global emulation | Global arrays/indices for `ms_aAnimations`, `ms_aAnimAssocGroups`; raw `&` aliasing to emulate C++ pointers. | Closer textual transliteration. | Violates pure Vine rules (no globals/shared mutable aliasing, linear ownership); fragile and unidiomatic. | **Rejected**. |
| F. Value-copy hierarchy inside each association | Store `AnimBlendHierarchy` by value in every association. | No manager lookup needed. | Duplicates large keyframe arrays per association; breaks shared `UncompressAnimation` cache/`keepCompressed` mutation semantics. | **Rejected** — hierarchy stays manager-owned and referenced by index. |
| G. Sparse `Map` for clump associations | Key associations by stable handle in a Map. | Easy delete/reuse. | Extra map lookups/order semantics; reference uses linked list order for first/main/next and prepending; preserving order easier with intrusive links/handles. | **Rejected** — slot array + free list + link indices; still stable handles. |
| H. Function-pointer callback callbacks | Store Vine function values or closures in association. | Closest callback API. | Closures/function values complicate serialization/linear ownership and not needed by pure library callers; callback identity should be an explicit handle/arg. | **Rejected** — `callback_type/handle/arg` + emitted `AnimCallbackEvent` array; caller dispatches. |
| I. Closure-based model/clump resolver for `CreateAssociations(name)` | Pass callback that resolves animation name -> model clump. | Automatic per-animation model matching like `GetModelFromName`. | Model registry/streaming/RW clump creation is outside this pure animation scope and model names match animations only via game ModelInfo; callback would be an incomplete hook. | **Deferred** — explicit template `AnimBlendClumpData` hooks (`from_rig`, `from_block`); per-model lookup deferred until modelinfo/streaming integration. |
| J. Write RwMatrix/HAnim interp frames in FrameUpdate | Mutate scene/rig matrices directly like C++. | Direct renderer/rig update without extra copy. | Couples animation runtime to scene/clump plugin internals and pointer-like graph; Vine linear ownership dislikes shared frame mutation. | **Rejected** — FrameUpdate writes explicit `out_rot/out_pos`; caller (scene bridge) applies to rig; `init_from_hanim_rig` bridge provided. |
| K. Keep compressed path as stubs / omit | Treat `ANIM_COMPRESSION` as off forever. | Smaller port. | Public headers/methods and cutscene `keepCompressed` path would be fake/incomplete; user asked faithful port and real logic, no fake stubs. | **Rejected** — implemented and tested compressed sequence/node/cache/cutscene behavior. |
| L. Emulate global cutscene side effects with no-op hooks | Provide functions that silently do nothing (like ref globals absent). | Simpler signatures. | Fake stubs violate task rules and hide missing behavior. | **Rejected** — real state transitions/flags/return hooks plus documented deferred subsystems; attachments/state/anim/object logic implemented. |
| M. Test only real assets | Load `ped.ifp` and inspect a few fields. | Minimal synthetic code. | Misses exact numeric timing/blend/callback edge cases and cannot test synthetic deterministic pose math easily. | **Rejected** — both real `ped.ifp` (uncompressed/compressed) and synthetic animation timing tests included. |
| N. Use `get` copies everywhere vs reference/at | Copy structs out of arrays for safety. | Avoid borrow issues. | Copies/fork nested arrays (hierarchy/association/clump) and can still trigger Vine net cycles when crossing borrows; expensive on 76-frame skeletons. | **Mixed** — use `.at`/`&` with scalar extraction in library hot loops; small value copies for `KeyFrame`/locals and test snapshots. |

## 4. Deferred / explicit external hooks

- **Model/clump provider for association groups:** reference
  `CAnimBlendAssocGroup::CreateAssociations(const char*)` searches
  `CModelInfo` via `GetModelFromName` (ignoring digits) and instantiates RW
  clumps.  In this pure port the caller passes an explicit template
  `AnimBlendClumpData` (`anim_manager_load_anim_files_with_rig`,
  `anim_manager_create_anim_assoc_groups`, `anim_blend_assoc_group_create_associations_from_block`).
  `GetModelFromName`/`ModelIndices`/RW clump creation deferred to modelinfo/RW
  integration; this is documented in module comments.
- **Streaming residency/eviction:** `anim_manager_remove_anim_block_ref`
  decrements and returns `true` when refcount reaches 0; the streaming layer
  should call `anim_manager_remove_anim_block` on that signal.  No host
  streaming globals are referenced.
- **IFP host file loading:** reference `LoadAnimFiles()` reads
  `ANIM\\PED.IFP`; pure library receives the decoded `Buffer` (experiments load
  via `kernel::open_asset("anim/ped.ifp")`).
- **Rig/scene application:** FrameUpdate outputs `out_rot`/`out_pos` and
  `AnimBlendFrameData` keeps frame/hanim handles; applying them to scene
  atomics/HAnim matrices is caller-side.  `anim_blend_clump_init_from_hanim_rig`
  builds clump frame data from `#librw::scene::HAnimRig` (bind positions, node
  ids, frame handles).  Full scene rig pose integration was not wired into
  `PlayerPed`/peds/vehicles in this pass (animation runtime + hooks only).
- **CutsceneMgr external effects:** streaming zone/model removal, CUTS.IMG
  host slicing (caller passes the extracted `.ifp` buffer or `has_cuts_img_anim`
  flag), camera spline/wide-screen/offset control, audio music preload/play
  (audio track id exposed), `FindPlayerPed` visibility/wanted/stamina, pad
  control disable/clear, world Add/Remove and `UpdateRpHAnim`, custom collision
  models/bounding box updates, pool removals, radar section removal,
  cutscene-skip input checks, and `CGame::DrasticTidyUpMemory` are represented
  by explicit `CutsceneMgr` state/flags, return values, and `saved_weapon_*`
  snapshot helpers.  `cutscene_mgr_update` takes the non-clipped time step
  explicitly.  `AddCutsceneHead` returns `-1` matching reference stub.
- **Clump `ForAllFrames` callback and `MoveMemory`:** direct loops replace
  callback iteration; custom allocator `MoveMemory` omitted (unused without
  custom allocator build).
- **`CAnimBlendSequence`/`Hierarchy` `MoveMemory`** deferred with the custom
  allocator.

## 5. Tests and verification

New suite: `vine-city/experiments/revc-slice/tests_parity_animation.vi`
(85 checks) covering:
- Real `anim/ped.ifp` parse: block/name/count (234), `IDLE_stance` hierarchy
  (22 sequences, Root 76 frames, total length 2.5, first delta 1/30, KF_ROT|
  KF_TRANS, flip invariant across all frames), case-insensitive lookup.
- Compressed `ped.ifp` load: packed shape, quantized rotation, uncompress
  matching raw rotations within quantization, uncompressed whitelist, LRU cache
  eviction/capacity 2 with recompression.
- Manager definitions (61 groups, standard/sunbathe/definitions), group names,
  block register/refcount/release, create groups with explicit skeleton rig,
  template node mapping, clone semantics, add idle/movement sync/blend
  fade-in/out/partial preservation, remove block/remove last/shutdown/initialise.
- Synthetic hierarchy/sequence/node: total time/delta conversion, exact slerp/
  translation at mid length and `t=0.5/1.5`, repeat wrap/looped flag,
  non-repeat clamp, past-end find clamp, partial blend weighting,
  current/end translation helpers, compressed setup/update/quarter-time.
- Link list prepend/remove, association init mapping, finish callback event
  and second-call RUNNING clear, fade-out delete callback/clamp, FADEOUTWHEN
  DONE marking, main association ordering/second blend, blend deltas and
  mask removal.
- Clump update normal pose, offscreen UPDATE_KEYFRAMES toggling, 2D velocity
  extraction, skinned translation weighting, ignore rotation/translation
  flags, compressed frame callback path.
- Bones conversions all mapping branches, skinned/non-skinned clump frame and
  bone lookups, `FillFrameArray` PedNode mapping.
- CutsceneMgr: CUTS.DIR real parse/find, inline accessors, state-only load,
  finish/skip/timer, 5-state loading machine, uncompressed list, delete state,
  compressed cutscene anim load, create object, set anim/loop, setup-to-start
  translation/offset/RUNNING, attachments parent/frame/bone, world-strip flags
  and saved-weapons snapshot, delete rollback of last anim block.

Verification commands and results:

| Command | Result |
|---|---|
| `cargo build --release --bin hivm` | ok (exit 0; existing warnings only) |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_animation.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless --lib vine-city/kernel --lib provider=vine-city/experiments/librw-world/asset_source.vi` | **85 passed, 0 failed**, `ALL_REVC_PARITY_ANIMATION ok=true`, no latent net errors |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_assets.vi ... --lib backend_select=...` | `ALL_REVC_ASSET_TESTS ok=true` (IFP parse / player skinned pose / generic.txd unchanged) |
| `python3 vine-city/experiments/revc-slice/run_freeroam.py` | **66/66 checks PASS**, including new `tests_parity_animation`; `gameplay.golden_hash=249653925` unchanged; all existing unit suites green |

Generated `out/` artifacts/logs from running verification were left out of the
commit (only source/tests/note are committed); `run_freeroam.py` and
`verify_freeroam.py` updated to include the animation layout entries and new
suite marker.
