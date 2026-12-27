# REVC_PARITY_RW — reVC `rw/` RenderWare glue/helper layer + fakerw compatibility port

Branch/worktree: `exp/revc-parity-rw-glue`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-rw-glue`)
base `exp/revc-parity` @ `bc3ed3e7` (contains collision/math/text and
modelinfo/entities parity ports).

References read-only under `vine-city/references/reVC/src/rw` and
`.../src/fakerw`; `vine-city/librw` is the project RenderWare library reused
for types/stream parsing/draw helpers; `gtavc` data read-only.  New library
code is pure Vine: no raw `&IO`/host file APIs/caps/threads/shared globals;
explicit records/handles/stores; existing golden tests/behavior untouched.

## Files added / changed

Added area `vine-city/revc/rw/` (umbrella `rw.vi`) with 13 modules mirroring
reVC basenames:
- `clump_read.vi` (`rw/ClumpRead.cpp`)
- `lights.vi` (`rw/Lights.cpp/.h`)
- `memory_heap.vi` (`rw/MemoryHeap.cpp/.h`)
- `memory_mgr.vi` (`rw/MemoryMgr.cpp/.h`)
- `node_name.vi` (`rw/NodeName.cpp/.h`)
- `rw_helper.vi` (`rw/RwHelper.cpp/.h`)
- `rw_mat_fx.vi` (`rw/RwMatFX.cpp`)
- `rw_ps2_alpha_test.vi` (`rw/RwPS2AlphaTest.cpp`)
- `tex_read.vi` (`rw/TexRead.cpp`)
- `texture_pools.vi` (`rw/TexturePools.cpp/.h`)
- `txd_store.vi` (`rw/TxdStore.cpp/.h`)
- `visibility_plugins.vi` (`rw/VisibilityPlugins.cpp/.h`)
- `fake.vi` (`fakerw/fake.cpp` portable compatibility logic)

Changed minimally: `vine-city/revc/revc.vi` adds `pub mod rw;`.

Test added: `vine-city/experiments/revc-slice/tests_parity_rw.vi`
(synthetic decoded DFF clump + D3D8 TXD fixtures; no host files).

## Per-file coverage table

| Vine module | reVC source | Faithful ported | Deferred / representation notes |
|---|---|---|---|
| `rw/rw.vi` | `src/rw/` umbrella | area module declarations | no global init; callers own state. |
| `rw/clump_read.vi` | `ClumpRead.cpp` | `GeometryListStreamRead1/2` (split `numGeoms/2` first/second halves), `GeometryListDeinitialize`, `ClumpAtomicStreamRead` (rpAtomicBinary fields/flags/frame/geom selection, old embedded geometry path), `RpClumpGtaStreamRead1/2` (STRUCT counts 4/12 bytes, FRAMELIST via librw parser, GEOMETRYLIST split, root frame/atomic assembly), `RpClumpGtaCancelStream` | File statics (`numberGeometrys`, `streamPosition`, `gGeomList`, `gFrameList`, `gClumpInfo`) -> owned `ClumpReadState`; Buffer offset streams replace RwStream; atomic plugin extensions not read in this legacy path (empty plugins); version/build passed explicitly from CLUMP chunk. |
| `rw/lights.vi` | `Lights.cpp/.h` | `LightsCreate/Destroy`, ambient/direct/4 extra directional registry, frame handles/matrices (direct 160deg rotation, extra dir at=-dir), `SetLightsWithTimeOfDayColour` (blur/normal colours, LightsMult, lightning flash, brightness >256 FIX_BUGS + non-FIX branch via flag, sun frame cross-product matrix), scorched/normal replace, `AddAnExtraDirectionalLight` (strength/int truncation + weakest replacement), `RemoveExtraDirectionalLights`, `SetAmbientAndDirectionalColours`, `SetFlashyColours(_Mild)` with explicit time_ms, `SetBrightMarkerColours`, reset/deactivate/activate, full ambient, ambient/peds/road-group/colour overloads, light creation helpers + point attenuation | TimeCycle/Weather/CullZones/Frontend/MBlur globals passed via `LightEnvironmentInput`; frame store is explicit id/matrix in state; world light table stores value copies so `lights_sync_to_world` copies state lights back after updates; actual renderer upload external. |
| `rw/memory_heap.vi` | `MemoryHeap.cpp/.h` | CMemoryHeap simulated byte arena: 16-byte block descriptors, sorted general free list + six fixed-size LIFO classes (`0x10,0x20,0xE0,0x60,0x1C0,0x50`), Init two unaccounted control allocations, Malloc rounding/fixed/general scan/CombineFreeBlocks/FillInBlockData split, Realloc FIX_BUGS shrink/size0/in-place grow/relocate+copy, Free register/combine/fixed-route/pointer-slot cleanup, Push/PopMemId stack (16), per-MemID used/block accounting, RegisterMemPointer slots, WhereShouldMemoryMove/MoveHeapBlock/MoveMemory/TidyHeap, ParseHeap textual dump | No host allocation: arena offsets are synthetic `I32` handles; payload words stored sparsely in `Map[N32,N32]`; streaming/game memory-pressure fallbacks (`MakeSpaceFor`/`TidyUpMemory`/RemoveColModels/etc) and `ParseHeap` `heap.txt` file write deferred; Malloc returns nil on exhaustion; pointer registry uses explicit slot array instead of `void** gPtrList`. |
| `rw/memory_mgr.vi` | `MemoryMgr.cpp/.h` | `init_memory_mgr`/default 128 MiB heap, `memory_mgr_malloc/realloc/calloc/free` with FIX_BUGS calloc zero-fill and pMemoryTop high-water tracking, `RwMallocAlign/RwFreeAlign` FIX_BUGS pointer-before-aligned layout, `memFuncs` hook-id descriptor, heap/accounting accessors | Always routes through explicit `MemoryHeap` (no `USE_CUSTOM_ALLOCATOR` host malloc branch, no host allocation); synthetic aligned addresses relative to arena offsets; `operator new/delete` wrappers omitted. |
| `rw/node_name.vi` | `NodeName.cpp/.h` | NodeName plugin registration (24-byte buffer, ID 0x0253F2FE, stream register), constructor/destructor, `strncpy(...,23)` copy/truncation, stream read/write/getSize (strlen), `GetFrameNodeName` lookup, explicit frame handle map set/get/find/remove/count, clump frame-name bridge with librw `find_frame` | Frame handles/names stored in explicit `NodeNameState.names`; stream read caps at 23 chars for buffer safety; no raw RW plugin offset memory writes. |
| `rw/rw_helper.vi` | `RwHelper.cpp/.h` | flags/charset state (`gPS2alphaTest`, `gBackfaceCulling`, `bDebugRenderGroups`), OpenCharsetSafe/CreateDebugFont/DestroyDebugFont, OBRS buffered text queue x*8,y*16 hideSpaces, DefinedState (all legacy states + fog colour + alpha test/GS alpha), SetCullMode, render-group push/pop nesting, GetFirstChild/Object/Atomic/Texture, IsClumpSkinned, HAnim hierarchy from frame/skin/clump DFS, SkinGetBonePositionsToTable, HAnimAnimationCreateForHierarchy (numNodes*2, integer time division), atomic remove-anim callback state, RenderSkeleton segments, Im2DRenderQuad vertices + backend render, RpClumpGetBoundingSphere (mean centers/max radius/local-space inverse), CameraCreate/Destroy/CameraSize (RasterRefs/view window/topdown), ConvertPlatformAtomic platform/pipeline/native-uninstance decision, SetAlphaTest/RestoreAlphaTest | Debug GL/D3D render-group API calls deferred (stack tracked); OBRS flush returns entries rather than device-drawing Charset; actual skin weight normalisation/GPU uninstance deferred; camera raster device allocation represented by RasterRef replacement; CMBlur re-open hook deferred; `CameraSize` `RsGlobal` width/height returned in result. |
| `rw/rw_mat_fx.vi` | `RwMatFX.cpp` | explicit plugin offsets attach, `MatFXExt` two-slot union layout with explicit texture/frame handles + effect flags, setup env map/frame/fbAlpha/coefficient, bump/dual setters, `ApplyEnvMapTextureMatrix` (`scalenormal`/`scalenormal_flipU`, camera/frame matrix math), env render intensity cast, force-black/effect selection/render-plan decisions, librw `MatFXMaterial` effect bridge | Canonical stream MatFX remains in `#librw::plugins::matfx`; D3D8/PS2 draw-call callbacks/RxD3D8InstanceData rendering and `ReplaceMatFxCallback` deferred renderer hooks. |
| `rw/rw_ps2_alpha_test.vi` | `RwPS2AlphaTest.cpp` | PS2 alpha-test state enable/counters, dual-pass render plan (force-black dither/shade, vertex-alpha blend tracking, normal vs `GREATEREQUAL ref128` + `LESS ref128 zwrite off` dual pass, saved restore fields), apply pass/restore to librw `RenderState` | D3D8 callback/pipe replacement (`ReplaceAtomicPipeCallback`) and draw calls deferred renderer hooks. |
| `rw/tex_read.vi` | `TexRead.cpp` | `RwTextureGtaStreamRead` (ID_TEXTURENATIVE + librw native parse), timing `texLoadTime/texNumLoaded` stats, `RwTexDictionaryGtaStreamRead`/`Read1`/`Read2` split state with addFront ordering and error cleanup, GPUcaps read/check/write bytes + DXT policy (GL/GL3 false, other true), legacy 4-cap read/check/write, TXD image directory entry sector offset/size/padding math/name | Host file/UI/streaming conversion loop (`ConvertingTexturesScreen`, `DealWithTxdWriteError`, `CreateTxdImageForVideoCard` loop/CD directory/stream write) deferred; caps file IO externalized to Buffer/ByteWriter; anisotropy filtering hook deferred; `GS_INIT_PLAYING_GAME` constant from crossplatform enum. |
| `rw/texture_pools.vi` | `TexturePools.cpp/.h` | `TexturePool` Create/Release/FindTexture/AddTexture/Resize/GetSize (FIX_BUGS int), `PaletteList` Alloc/Free/Find/Add/Resize, explicit `TexturePoolsState` (12 pools, palette list, num pools, max palette index, bUsePaletteIndex), initialise/shutdown, CreateTexture pool lookup (preserving reference `width != pool.GetSize()` quirk), ReleaseTexture retention/new-pool/resize budget rules, available palette index find/add | D3D8 texture ids are caller-supplied `I32` handles; device CreateTexture/Release/GetLevelDesc externalized; Resize clamps `textures_num` on shrink to keep Vine array access safe (documented safety fix vs C++ stale count); D3D8-only module ported for budget logic. |
| `rw/txd_store.vi` | `TxdStore.cpp/.h` | explicit `TxdStore` with reVC `Pool[TxdDef]` (TXDSTORESIZE 1385), Initialise/Shutdown/GameShutdown, Add/Remove/Find (faststricmp) slot, GetTxdName (20-byte clamp), Push/Pop/SetCurrentTxd, Create, refs Add/Remove/RemoveWithDelete/WithoutDelete, LoadTxd stream, Start/Finish partial load with TexRead state, RemoveTxd, isTxdLoaded, handle/used/slot accessors | `RwTexDictionary*` -> `Option[TexDictionary]`; filename-load wrapper and `_rwD3D8TexDictionaryEnableRasterFormatConversion` externalized/deferred; `RemoveRef` performs the RemoveTxd data effect directly instead of CStreaming request hook; current/stored dictionary explicit fields. |
| `rw/visibility_plugins.vi` | `VisibilityPlugins.cpp/.h` | fixed-capacity sorted alpha lists (20/20/200/30) insert-sorted/capacity/clear/shutdown/reverse render order, entity insert FIX_BUGS rwObject/underwater routing, camera LOD budgets/topdown, SetupVehicleVariables pitch/distSq, distance/dot-product helpers, all vehicle/train/rotor/boat/big-vehicle render callback decision predicates incl sorted-list insertion, ped/player callbacks, material alpha/texture callbacks, RenderAlphaAtomic restore, fading alpha/lod decision, plugin attach offsets, Atomic/Frame/Clump extension stores/constructors/copy/destructors/model info/flags/render callback, SetClumpModelInfo visibility callback selection, clump alpha, built-in Default/FrustumSphere/MLO/Vehicle callbacks with camera | Entity/atomic pointers -> I32 handles; `Rendercallback` device draws/CRenderer fallback/fade loop ambient side effects deferred; plugin constructors/copy live in explicit maps rather than RW object memory; frustum callback context explicit camera/frame/col bounds; GPU texture binding for player skin represented by material texture-name update. |
| `rw/fake.vi` | `fakerw/fake.cpp` portable logic | legacy `RwRenderState` enum constants + Get/Set mapping (fogcolor R/B swap, fixed queries, unsupported returns), `rw_rgba_long`, object type/parent header helper, `RtQuatRotate` degree/3.14159 conversion, `RtQuatConvertToMatrix`, zero-size nil malloc/calloc/realloc/free wrappers over MemoryMgr, `RwTexDictionaryAddTexture` addFront helper | Thin passthrough wrappers to existing librw camera/raster/texture/world/geometry/stream/engine/anim/skin/charset/image APIs are intentionally not duplicated; host BMP/PNG/file/image wrappers excluded by pure rules; render-state texture-raster pointer is no-op/0 in data-oriented RenderState. |

## Alternatives considered

| Option | Idea | Costs / risks | Verdict |
|---|---|---|---|
| Direct transliteration of globals (`gMainHeap`, `pAmbient`, `m_alphaList`, `CTxdStore` statics, `TexRead` statics) | Keep C++ static shapes with module-level mutable values | Violates pure Vine no shared mutable globals/threads; linear ownership/normalization hazards | **Rejected**; explicit owned state passed by reference. |
| Host raw allocation for MemoryHeap/MemoryMgr | Use `Buffer::alloc`/host malloc to mirror C++ addresses | Host raw allocation not appropriate for pure library; pointer arithmetic unsound in Vine; task explicitly asks explicit accounting/state | **Rejected**; simulated arena offsets + sparse payload word map. |
| Keep `RpAtomic*`/`RpGeometry**`/`RwTexDictionary*` handles into librw | Allocate handles wrapping librw structures | Extra indirection/lifetime ownership bugs; librw records are already value records (`Clump`/`Geometry`/`TexDictionary`) | **Selected** values in explicit state + `I32` handles where reVC APIs identify objects (entities/atomics/frames). |
| Buffer/stream reimplementation | Port `RwStream` from scratch | Duplicates `#librw::stream` chunk/read/write helpers and Buffer API | **Rejected**; functions take decoded `Buffer` window + cursor offsets, reusing `#librw::stream` find/chunk parsers. |
| TXD parsing via `librw::texture::parse_txd` | Call existing full TXD parser directly | Would not preserve reVC split Read1/Read2 streaming behavior or addFront ordering/timing/error cleanup | **Rejected** for GTA stream helpers; implemented over `parse_texture_native` and returned `TexDictionary` value, while full librw parser remains available separately. |
| TexturePools full D3D8 device | Wrap host `IDirect3DTexture8`/device creation | No D3D in pure Vine; host capability forbidden | **Rejected**; budget/pool logic pure with caller-supplied texture ids and external descriptor fields; documented quirks preserved. |
| Visibility callbacks with raw function pointers | Store callbacks on librw plugin blobs | Vine has no raw pointers/shared callback graphs | **Rejected**; explicit callback id enum + render decision records and generic callers; plugin offsets still registered on librw `PluginList`. |
| Lights holding shared `RpLight` pointers | Mutate world lights directly through pointer aliases | Vine records copy by value; no pointer graph; TimeCycle global dependencies | **Rejected**; state owns `Light` records + frame matrices, world copy synced via explicit helper, environment inputs explicit. |
| Fake.cpp full wrapper duplication | Re-export all librw wrappers as fake functions | Would duplicate pure librw APIs, add fake aliases/stubs, and conflict with pure rules for file/image wrappers | **Rejected**; ported only real compatibility logic (render state mapping, degree quat, zero-size allocation wrapper, addFront, object header) and documented omitted passthroughs. |
| Big-bang replacement of existing collision/modelinfo/entities modules | Route existing free-roam through new rw layer | Risk to deterministic free-roam/golden tests; task says preserve behavior and add area minimally | **Rejected**; additive `pub mod rw;`, existing modules untouched. |
| Keep `visibility` render callbacks as no-op stubs | Provide dummy render functions | Violates no fake stubs; would hide culling/sorting bugs | **Rejected**; callback predicates return decision records and list ordering, with deferred device draw hooks explicit. |

## Verification / exact test output

Commands run in this worktree (with `export PATH="$HOME/.cargo/bin:$PATH"`):

- `cargo build --release --bin hivm` -> ok (only pre-existing warnings; `Finished release profile`).
- `hivm .../tests_parity_rw.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless`
  -> **159/159 PARITY_RW ok=true**, `ALL_REVC_PARITY_RW_TESTS ok=true` (160 lines incl. ALL).
- `hivm .../tests_parity_modules.vi ...` -> `ALL_REVC_PARITY_MODULE_TESTS ok=true`
  (73 checks, unchanged).
- `hivm .../tests_assets.vi ... --lib vine-city/kernel --lib provider=... --headless`
  -> `ALL_REVC_ASSET_TESTS ok=true` (IFP/player pose/generic TXD checks unchanged).
- `hivm .../tests_parity_modelinfo_entities.vi ...` -> `ALL_REVC_PARITY_MODELINFO_ENTITY_TESTS ok=true` (194 checks).
- `hivm .../tests_parity_collision_math_text.vi ...` -> `ALL_REVC_PARITY_COLLISION_MATH_TEXT_TESTS ok=true` (103 checks).
- `python3 .../run.py` -> **rc=0, 45/45 verification ok=true** (all unit suites + slice golden hash unchanged); tracked `out/` artifacts restored to committed baseline after run.

### Exact `tests_parity_rw.vi` output (160 lines)

```
PARITY_RW heap.init_stats ok=true
PARITY_RW heap.malloc_ptr ok=true
PARITY_RW heap.words ok=true
PARITY_RW heap.realloc_shrink ok=true
PARITY_RW heap.realloc_grow_inplace ok=true
PARITY_RW heap.free_combine ok=true
PARITY_RW heap.fixed_first_alloc ok=true
PARITY_RW heap.fixed_free_list ok=true
PARITY_RW heap.fixed_pop ok=true
PARITY_RW heap.memid_accounting ok=true
PARITY_RW heap.realloc_zero ok=true
PARITY_RW heap.where_move_adjacent ok=true
PARITY_RW heap.move_memory_content ok=true
PARITY_RW heap.parse_dump ok=true
PARITY_RW mgr.malloc ok=true
PARITY_RW mgr.calloc_zero ok=true
PARITY_RW mgr.realloc ok=true
PARITY_RW mgr.free_all ok=true
PARITY_RW mgr.align_malloc ok=true
PARITY_RW mgr.align_free ok=true
PARITY_RW mgr.funcs_descriptor ok=true
PARITY_RW fake.mem_zero_nil ok=true
PARITY_RW nodename.attach ok=true
PARITY_RW nodename.set_get ok=true
PARITY_RW nodename.truncate_23 ok=true
PARITY_RW nodename.find ok=true
PARITY_RW nodename.copy ok=true
PARITY_RW nodename.stream_roundtrip ok=true
PARITY_RW nodename.remove ok=true
PARITY_RW clump.fixture_header ok=true
PARITY_RW clump.read1_split ok=true
PARITY_RW clump.read2 ok=true
PARITY_RW helper.first_links ok=true
PARITY_RW helper.bounding_sphere ok=true
PARITY_RW helper.hanim_anim ok=true
PARITY_RW helper.skeleton_segments ok=true
PARITY_RW clump.cancel ok=true
PARITY_RW helper.skinned_clump ok=true
PARITY_RW lights.create ok=true
PARITY_RW lights.ambient_defaults ok=true
PARITY_RW lights.direct_defaults ok=true
PARITY_RW lights.tod_colours ok=true
PARITY_RW lights.sun_matrix ok=true
PARITY_RW lights.brightness_fix_bugs ok=true
PARITY_RW lights.lightning_flash ok=true
PARITY_RW lights.extra_add ok=true
PARITY_RW lights.extra_weakest_replaced ok=true
PARITY_RW lights.extra_remove_flags ok=true
PARITY_RW lights.scale_colours ok=true
PARITY_RW lights.marker_colours ok=true
PARITY_RW lights.reset_frame_colours ok=true
PARITY_RW lights.deactivate_directional ok=true
PARITY_RW lights.activate_directional ok=true
PARITY_RW lights.road_group_colours ok=true
PARITY_RW lights.full_ambient ok=true
PARITY_RW lights.sync_world ok=true
PARITY_RW lights.point_helpers ok=true
PARITY_RW lights.destroy ok=true
PARITY_RW tex.fixture_txd ok=true
PARITY_RW tex.read_texture ok=true
PARITY_RW tex.read_timing_stats ok=true
PARITY_RW tex.dictionary_full ok=true
PARITY_RW tex.dictionary_split ok=true
PARITY_RW tex.caps_roundtrip ok=true
PARITY_RW tex.caps_mismatch ok=true
PARITY_RW tex.caps4_default_max ok=true
PARITY_RW tex.caps4_roundtrip ok=true
PARITY_RW tex.txd_dir_entry ok=true
PARITY_RW txd.add_slots ok=true
PARITY_RW txd.find_case_insensitive ok=true
PARITY_RW txd.name_truncated ok=true
PARITY_RW txd.create ok=true
PARITY_RW txd.refs ok=true
PARITY_RW txd.remove_ref_nodelete ok=true
PARITY_RW txd.remove_ref_delete ok=true
PARITY_RW txd.load_stream ok=true
PARITY_RW txd.loaded_textures ok=true
PARITY_RW txd.set_current ok=true
PARITY_RW txd.pop_current ok=true
PARITY_RW txd.load_partial ok=true
PARITY_RW txd.remove_slot ok=true
PARITY_RW txd.game_shutdown ok=true
PARITY_RW txd.shutdown ok=true
PARITY_RW tp.add_capacity_bug ok=true
PARITY_RW tp.find_lifo ok=true
PARITY_RW tp.resize_shrink ok=true
PARITY_RW tp.release ok=true
PARITY_RW tp.palette_grow ok=true
PARITY_RW tp.palette_empty ok=true
PARITY_RW tp.palette_indices ok=true
PARITY_RW tp.auto_pool ok=true
PARITY_RW tp.create_texture_match ok=true
PARITY_RW tp.unsupported_size_released ok=true
PARITY_RW tp.shutdown ok=true
PARITY_RW vis.initialise ok=true
PARITY_RW vis.sorted_atomic_order ok=true
PARITY_RW vis.alpha_list_capacity ok=true
PARITY_RW vis.entity_insert ok=true
PARITY_RW vis.camera_budgets_topdown ok=true
PARITY_RW vis.camera_cull_comps_normal ok=true
PARITY_RW vis.setup_vehicle_vars ok=true
PARITY_RW vis.dot_product ok=true
PARITY_RW vis.vehicle_cull_decision ok=true
PARITY_RW vis.vehicle_alpha_sort ok=true
PARITY_RW vis.alpha_list_full_render_fallback ok=true
PARITY_RW vis.alpha_atomic_restore ok=true
PARITY_RW vis.fading_decision ok=true
PARITY_RW vis.plugin_attach ok=true
PARITY_RW vis.atomic_ext_modelinfo ok=true
PARITY_RW vis.atomic_ext_flags ok=true
PARITY_RW vis.atomic_ext_clear_flag ok=true
PARITY_RW vis.atomic_render_cb ok=true
PARITY_RW vis.frame_hierarchy_id ok=true
PARITY_RW vis.clump_constructor ok=true
PARITY_RW vis.clump_vehicle_big_cb ok=true
PARITY_RW vis.clump_alpha ok=true
PARITY_RW vis.frustum_callback ok=true
PARITY_RW vis.shutdown ok=true
PARITY_RW helper.flags_defaults ok=true
PARITY_RW helper.defined_state ok=true
PARITY_RW helper.set_cull_mode ok=true
PARITY_RW helper.cull_disabled ok=true
PARITY_RW helper.alpha_test_set ok=true
PARITY_RW helper.alpha_test_restore ok=true
PARITY_RW helper.debug_groups ok=true
PARITY_RW helper.obrs_queue ok=true
PARITY_RW helper.im2d_quad_vertices ok=true
PARITY_RW helper.camera_size_initial ok=true
PARITY_RW helper.camera_size_resize ok=true
PARITY_RW helper.camera_destroy ok=true
PARITY_RW helper.convert_platform_no_native ok=true
PARITY_RW matfx.plugin_attach ok=true
PARITY_RW matfx.env_setup ok=true
PARITY_RW matfx.env_setters ok=true
PARITY_RW matfx.bumpenv_slots ok=true
PARITY_RW matfx.scalenormal ok=true
PARITY_RW matfx.env_matrix_none ok=true
PARITY_RW matfx.env_matrix_identity ok=true
PARITY_RW matfx.render_intensity ok=true
PARITY_RW matfx.force_black ok=true
PARITY_RW matfx.render_plans ok=true
PARITY_RW matfx.librw_bridge ok=true
PARITY_RW alpha.disabled_single ok=true
PARITY_RW alpha.enabled_dual ok=true
PARITY_RW alpha.force_black_single ok=true
PARITY_RW alpha.apply_pass ok=true
PARITY_RW alpha.restore ok=true
PARITY_RW alpha.state_counters ok=true
PARITY_RW fake.render_state_fogcolor_swap ok=true
PARITY_RW fake.render_state_cull ok=true
PARITY_RW fake.render_state_fixed_queries ok=true
PARITY_RW fake.render_state_stencil_unsupported ok=true
PARITY_RW fake.object_helpers ok=true
PARITY_RW fake.rtquat_rotate_degrees ok=true
PARITY_RW fake.rtquat_matrix ok=true
PARITY_RW fake.malloc ok=true
PARITY_RW fake.free ok=true
PARITY_RW fake.txd_add_front ok=true
ALL_REVC_PARITY_RW_TESTS ok=true
```

### Exact `tests_parity_modules.vi` tail (unchanged suite)

```
PARITY physical.air_resistance_gt_0_1 ok=true
PARITY physical.air_resistance_quadratic ok=true
PARITY physical.air_resistance_ghost_noop ok=true
PARITY physical.air_resistance_pow ok=true
PARITY building.defaults ok=true
ALL_REVC_PARITY_MODULE_TESTS ok=true
```

### Exact `tests_assets.vi` tail

```
ASSET ifp idle_seqs=22 armed_seqs=21 root=true root_frames=76
ASSET ifp.parse_idle_and_armed ok=true
ASSET player_pose ok=true size=(0.642902136,0.387518764,1.8352282) z=(-1.01473498,0.820493281)
ASSET player.ifp_pose_upright_human_height ok=true
ASSET generic_txd pinned=true reg=0 pave_idx=17 road_idx=16 miamiland176_unresolved=0 mats_tex=2
ASSET generic_txd.pavement_material_resolved ok=true
ALL_REVC_ASSET_TESTS ok=true
```

### `run.py` result (exact summary lines from run; full log 311 lines)

```
+ tests_core rc=0 elapsed=5.40s (ALL_REVC_CORE_TESTS ok=true)
+ tests_script rc=0 elapsed=2.98s (ALL_REVC_SCRIPT_TESTS ok=true)
+ tests_vehicle rc=0 elapsed=6.09s (ALL_REVC_VEHICLE_TESTS ok=true)
+ slice rc=0 elapsed=187.08s (ALL_REVC_SLICE ok=true)
wrote .../out/verification.json ok=True (45/45)
RUNPY_RC=0
Timings: {"tests_core": 5.4, "tests_script": 2.981, "tests_vehicle": 6.091, "slice": 187.081}
```
