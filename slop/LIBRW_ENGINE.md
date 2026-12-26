# LIBRW_ENGINE — Engine / Driver / Device / Pipeline / plugin facade

Status: **implemented and tested** on branch `exp/librw-engine` (base
`fd48cb6e`, all subsystems + second wave merged).  Worktree:
`/var/home/boris/Projects/worktrees/vine-city/exp-librw-engine`.

Cross-links: `slop/HANDOFF.md` (architecture decisions),
`slop/LIBRW_INTEGRATION.md` (parity roadmap / remaining gaps),
`slop/LIBRW_RENDER.md` (software Device/pipelines/states),
`slop/LIBRW_PLUGINS.md` (World/Camera/Light/Animation/plugins),
`slop/LIBRW_SCENE.md` (core DFF/TXD → scene), `slop/LIBRW_CAPS.md`
(`Asset`/`Display`/`Surface`/`Clock` capabilities), `slop/MEMORY.md`
(linear `Buffer`/`Blob`).

Owned files added/changed:

- `vine-city/librw/engine/types.vi` — records/constants (Engine state,
  Driver, Device, ObjPipeline, RasterHooks, memory/file function descriptors,
  PluginLifecycleRegistry, DeviceSystemState, ShowRasterRequest).
- `vine-city/librw/engine/engine.vi` — top-level lifecycle
  (`Engine::new/init/init_with/open/start/stop/close/term`), error/state
  bookkeeping, memory/file adapters, `pub mod Engine` static-method facade,
  re-exports.
- `vine-city/librw/engine/driver.vi` — per-platform Driver registry,
  raster conversion hooks, driver plugin lifecycle helpers.
- `vine-city/librw/engine/device.vi` — Device facade, DeviceSystem queries,
  render state/clear/draw hooks, im2d/im3d wrappers, showRaster hooks.
- `vine-city/librw/engine/pipeline.vi` — `ObjPipeline` lifecycle/impl
  metadata and renderer `PipelineRegistry` bridge.
- `vine-city/librw/engine/plugin.vi` — plugin lifecycle registry seeded from
  existing `wire::default_plugin_registry`, stream/rights/always hooks.
- `vine-city/librw/engine/scene.vi` — opaque camera/world ids, dirty frame
  ids, camera begin/end/clear/showRaster, plugin camera command application,
  `World.render`/`renderVisible`.
- `vine-city/librw/librw.vi` — added `pub mod engine;` (only edit outside
  owned files).
- `vine-city/experiments/librw-engine/` — `main.vi`, `canonical.vi`,
  `run_tests.py`, `README.md`, `out/` evidence.

No edits were made to other librw subsystem modules, reference clones, or
assets.

---

## Architecture compliance

- **Vine library only.**  All lifecycle, dispatch, pipeline, plugin metadata
  and rendering logic is Vine code; the host still provides only generic
  linear `Buffer`/`Blob` memory.  The software backend delegates to the
  existing `#librw::render` implementation.
- **No raw `&IO` in RenderWare.**  `engine/**` never imports `#root::IO` or
  accepts `&IO`.  Kernel-minted capabilities are passed explicitly:
  `engine_file_read(&engine, &asset, ...)` takes an `Asset`;
  `device_show_raster_cap(&engine, &display, &surface, ...)` takes
  `Display`/`Surface`.  The experiment's `main(&io)` is the only place that
  touches `&IO` and minting is done via `#kernel`.
- **No shared mutable aliasing.**  The Engine is an explicit caller-owned
  value (`&Engine` threaded through lifecycle calls), not a global singleton.
  There are no `Arc<Mutex<...>>`, VM atomics, raw pointers or reference graph
  cycles.  Camera/world/frame references in Engine are opaque `I32`/`N32` ids
  and the dirty frame list is an owned `Array[N32]`.
- **No function pointers in shared objects.**  librw callbacks
  (`Constructor`, `Destructor`, `StreamRead`, `RightsCallback`, etc.) are
  represented as registration flags/hook ids in records; actual callbacks are
  generic Vine closures (`fn F(...)`) invoked at explicit call sites.  See
  "Data-oriented plugin adaptation" below.
- **No process/thread assumptions.**  No module spawns threads or encodes a
  worker count; `--workers` remains an HIVM experiment flag only.
- **Linear lifetimes stay explicit.**  Color/depth/stencil targets are
  caller-owned linear `Buffer`s passed to clear/draw/showRaster hooks; tools
  never hide or alias them inside Engine.  Display/Surface/Asset capabilities
  are borrowed for the duration of a capability call; Engine does not embed
  linear capabilities.

---

## librw → Vine mapping

### Engine lifecycle (`rwengine.h`, `engine.cpp`)

| librw | Vine (`#librw::engine`) |
|---|---|
| `Engine::State { Dead, Initialized, Opened, Started }` | `ENGINE_DEAD` (0), `ENGINE_INITIALIZED` (1), `ENGINE_OPENED` (2), `ENGINE_STARTED` (3) in `Engine.state` |
| global `Engine *engine` / `static State state` | caller-owned `Engine` value; returned by `engine::Engine::new()` / `engine_new()` |
| `Engine::init(memfuncs)` | `Engine::init(&e)` or `Engine::init_with(&e, MemoryFunctions)`; rejects non-Dead with `base::ERR_ENGINEINIT` |
| `Engine::open(EngineOpenParams*)` | `Engine::open(&e, EngineOpenParams)`; requires Initialized else `ERR_ENGINEOPEN`; validates dimensions/backend |
| `Engine::start()` | `Engine::start(&e)`; requires Opened else `ERR_ENGINESTART`; bumps plugin construct counters, metadata image formats (`tga/bmp/png`) |
| `Engine::stop()` | `Engine::stop(&e)`; requires Started else `ERR_GENERAL`; bumps destruct counters |
| `Engine::close()` | `Engine::close(&e)`; requires Opened else `ERR_GENERAL`; resets device to NULL/0 and clears dummy pipeline |
| `Engine::term()` | `Engine::term(&e)`; requires Initialized else `ERR_GENERAL`; resets plugin registries/drivers to Dead (mirrors `PluginList::close`) |
| `RWERROR` global error handler | `Engine.last_error` and `engine_last_error()` on failed lifecycle transitions; `base::error_name` available for names |
| `currentCamera`, `currentWorld`, `frameDirtyList` | `current_camera: I32` (-1 none), `current_world: I32`, `frame_dirty_list: Array[N32]` + `engine_mark_frame_dirty`/`contains`/`remove`/`clear`/`count` |
| `Engine::getNumSubSystems` / `getCurrentSubSystem` / `setSubSystem` / `getSubSystemInfo` | `Engine::get_num_subsystems` etc. / `device_system(DEVICE*)` |
| `getNumVideoModes` / `getCurrentVideoMode` / `setVideoMode` / `getVideoModeInfo` | `Engine::get_num_video_modes` etc.; info returned as `Option[VideoMode]` |
| `getMaxMultiSamplingLevels` / `getMultiSamplingLevels` / `setMultiSamplingLevels` | `Engine::get_max_multisampling_levels` etc. |
| `EngineOpenParams` (platform window pointers) | platform-neutral `EngineOpenParams { width, height, depth, driver_platform, device_backend, surface_format, fullscreen, title }`; no window pointer or `&IO` |

`EngineOpenParams` helpers: `engine_open_params_default(w,h)` selects
`PLATFORM_VINE` (13) + `DEVICE_BACKEND_VINE`; `engine_open_params_null(w,h)`
selects `PLATFORM_NULL` + `DEVICE_BACKEND_NULL`.  State transitions return
`Bool`; failures set `last_error` to the librw-equivalent error code.

### Driver registry (`rwengine.h` Driver)

| librw | Vine |
|---|---|
| `Driver *driver[NUM_PLATFORMS]` | `Engine.drivers: Array[Driver]`, one record per platform `0..NUM_PLATFORMS-1` (`NUM_PLATFORMS = 14`: base ids `0..12` plus `PLATFORM_VINE = 13`) |
| `DefaultPipeline` pointer | `Driver.default_pipeline: ObjPipeline` value; initially `obj_pipeline_new(platform)` with `registry_id = -1`; `driver_default_pipeline` / `driver_set_default_pipeline` |
| `rasterNativeOffset` | `Driver.raster_native_offset: I32` + getter/setter |
| raster lock/create/format/from/to hooks | `Driver.hooks: RasterHooks` booleans + `Driver.hook_impl` (`DRIVER_HOOKS_NULL`/`DRIVER_HOOKS_VINE`); `driver_raster_create`, `driver_raster_num_levels`, `driver_image_find_raster_format`, `driver_raster_from_image`, `driver_raster_to_image` |
| `Driver::s_plglist[platform]` | `Driver.plugins: PluginLifecycleRegistry`; `engine_driver_register_plugin`/`engine_driver_register_stream`; engine start/stop increments compile-time counters for driver plugins |
| NULL driver default hooks | `driver_hooks_null()` all false; `driver_lookup(PLATFORM_NULL)` returns it; raster conversion calls return `Err(ERR_FORMAT_UNSUPPORTED)` instead of asserting |
| Vine software driver | `driver_hooks_vine()` all true on `PLATFORM_VINE`; raster conversion uses `#librw::raster` (`calculate_num_levels`, canonical RGBA) and `#librw::image` (`Image` pixels ↔ RW-order `RasterPixels`) |

Driver lookup returns `Option[Driver]` value copy (or `driver_index`); the
engine-owned slot is mutated through the `driver_set_*`/`engine_driver_*`
functions, keeping single-owner mutation discipline.

### Device (`rwengine.h` Device, `render.cpp`)

`Device` is a record with `backend` (`DEVICE_BACKEND_NULL` /
`DEVICE_BACKEND_VINE`), width/height, active flag, embedded
`render::Device`, `DeviceSystemState`, im3d transform state, last
`ShowRasterRequest`, and call counters.  Dispatch functions:

| librw Device hook | Vine facade |
|---|---|
| `beginUpdate(Camera*)` | `device_begin_update(&e, render::Camera)`; `camera_begin_update(&e, cam, camera_id)` also sets opaque current camera |
| `endUpdate(Camera*)` | `device_end_update(&e)`; `camera_end_update(&e)` |
| `clearCamera(Camera*, RGBA*, mode)` | `device_clear(&e, &color, &depth, &stencil, rgba, mode)`; `camera_clear` increments request count |
| `showRaster(Raster*, flags)` | `device_show_raster_buffer` (pending metadata), `device_show_raster_cap` (kernel `Display`/`Surface` present via `#librw::caps::present`), `device_show_raster_ppm` (generic `Buffer.export_ppm` debug/export path) |
| `setRenderState` / `getRenderState` | `device_set_render_state(&e, state, value)` / `device_set_render_state_f32` / `device_get_render_state`; set returns renderer status 0 on success, NULL is a no-op returning 0 |
| `im2DRenderLine/Triangle/Primitive/IndexedPrimitive` | `device_im2d_render_line` / `_triangle` / `_primitive` / `_indexed_primitive` forwarding to `#librw::immediate::im2d` |
| `im3DTransform/RenderPrimitive/RenderIndexedPrimitive/End` | `device_im3d_transform` (stores `Im3DAttrib`), `device_im3d_render_primitive`, `device_im3d_render_indexed_primitive`, `device_im3d_end` |
| `device.system(req,arg,n)` | `device_system(&e, req, n)` + typed info helpers; request constants `DEVICEINIT..DEVICESETMULTISAMPLINGLEVELS` mirror `DeviceReq` |
| extra draw hooks | `device_draw_geometry`, `device_draw_indexed` wrap `render::draw_geometry` / `render::draw_indexed_triangles` |
| `zNear`/`zFar` | existing `render::Device` / `render::Camera` fields remain; no separate singleton values |

NULL backend behavior: all render-state/draw hooks are deterministic no-ops
(`set` returns 0, `get` returns 0, clear/draw return true after `start`, stats
are zero), matching librw `null::renderdevice` semantics.  DeviceSystem for
NULL returns 0 subsystems, 0 current subsystem, no subsystem info, one default
video mode (`width x height x 32`), current mode 0, max/current MSAA 0.  (See
"Rejected/deferred alternatives" for the librw null-device fallthrough
difference.)

Vine backend: DeviceSystem reports one subsystem `"Vine Software"`, one video
mode `width x height x 32`, max MSAA 1/current 1; `setSubsystem`/`setVideoMode`/
`setMultisamplingLevels` validate ranges.  `render::Device` still owns all
render state; existing renderer API remains untouched/working.

### Pipeline (`rwpipeline.h`, `pipeline.cpp`, renderer registry)

| librw | Vine |
|---|---|
| `Pipeline { pluginID, pluginData, platform }` | `ObjPipeline { plugin_id, plugin_data, platform, kind, registry_id, instance_impl, uninstance_impl, render_impl }` |
| `ObjPipeline::init/create/destroy` | `obj_pipeline_init(&p, platform)`, `obj_pipeline_create()` (PLATFORM_NULL, no-op hooks), `obj_pipeline_destroy(&p)` (resets registration/hooks) |
| `impl.instance/uninstance/render` function pointers | `instance_impl`/`uninstance_impl`/`render_impl` data ids (`PIPELINE_HOOK_NONE/DEFAULT/SKIN/MATFX`); `obj_pipeline_set_impl`/`obj_pipeline_set_hooks` |
| `findMinVertAndNumVertices`/vertex inst helpers | already implemented in renderer/immediate scope; no duplicate in engine |
| platform pipeline registry | renderer `render::PipelineRegistry` embedded in `render::Device`; `pipeline_register`, `pipeline_register_id`, `pipeline_lookup`, `pipeline_kind`; `obj_pipeline_register_render(_id)` connects an `ObjPipeline` record and stores `registry_id` |
| built-ins | `obj_pipeline_builtin(PIPELINE_DEFAULT/SKIN/MATFX)`; renderer ids 0/1/2; custom ids map to implemented software kinds and unknown ids resolve to default (render2 behavior) |

### Plugin lifecycle & stream hooks (`rwplg.h`, `plg.cpp`)

`PluginLifecycleRegistry` owns 12 domains (`DOMAIN_ENGINE/FRAME/GEOMETRY/
ATOMIC/CLUMP/MATERIAL/TEXTURE/CAMERA/LIGHT/IMAGE/RASTER/DRIVER`).  Each
`PluginDomain` wraps the existing `#librw::plugins::registry::PluginList` plus
`names: Array[PluginMeta]` and callback counters (construct/destruct/copy/
read/write/rights/always).  `plugin_lifecycle_default()` imports the six core
lists from `#librw::plugins::wire::default_plugin_registry()` (frame, geometry,
atomic, clump, material, texture), copying entries and filling names from
known `base`/`plugins` ids (`BinMesh PLG`, `Native Data PLG`, `Skin`, `MatFX`,
`NodeName`, etc.).  Existing `plugins::registry`, `plugins::wire`, `base`
APIs are unchanged.

Data-oriented Vine adaptation (no raw pointers / function pointers in shared
objects):

| rwplg.h | Vine |
|---|---|
| `PluginList::registerPlugin` (size/id/ctor/dtor/copy) | `plugin_register(&e, domain, id, name, size)` → offset via existing `registry::register_plugin`; callbacks not stored |
| `registerStream(id, read, write, getSize)` | `plugin_register_stream(&e, domain, id)` sets read/write/size flags/offset |
| `setStreamRightsCallback` / `setStreamAlwaysCallback` | `plugin_set_rights_callback` / `plugin_set_always_callback` |
| `getPluginOffset` | `plugin_get_offset(&e, domain, id)` |
| `PluginList::construct/destruct/copy` | `plugin_construct_with`, `plugin_destruct_with`, `plugin_copy_with` generic closures `(id, offset, size)` invoked in registration order (matches `FORLIST` append order); engine start/stop also increments per-domain lifecycle counters (`plugin_lifecycle_construct_all`/`destruct_all`) |
| `PluginList::streamRead` | `plugin_stream_read_with(&e, domain, &buf, start, end, |chunk| ...)` finds `ID_EXTENSION`, uses `registry::extension_chunks` rules (registered + read callback dispatch, unknown skipped), returns `PluginStreamReport { found, total, dispatched, skipped }`; updates read counter |
| `streamWrite`/`streamGetSize` | `plugin_stream_size_with(&e, domain, |id,off,size| -> I32)` sums `12 + payload` for registered stream plugins with positive size, returns `PluginStreamPlan { total_size, count }` |
| always callbacks | `plugin_stream_always_with(&e, domain, |id,off,size| ...)` invokes every registered plugin with `has_always` |
| `assertRights` | `plugin_rights_with(&e, domain, plugin_id, data, closure)` invokes only matching plugin with `has_rights`; updates rights counter |
| global `allPlugins` open/close | no global list; `Engine.init` builds registry, `Engine.term` resets lists/counters (`plugin_lifecycle_reset`) |

Offsets/sizes use the existing `plugins::registry` 8-byte alignment (e.g.
size 8 then 12 gives offsets 0 and 8, next 24).  Plugin extension payload
words remain in existing `PluginObject`/parser modules; engine only manages
registration, lifecycle and stream-hook metadata/dispatch.

### Camera / World / Scene facade

- `camera_begin_update(&e, render::Camera, camera_id)` calls
  `device_begin_update` (renderer `Device.begin_camera`) and sets opaque
  `current_camera`/`camera_active`; `camera_end_update`, `camera_clear`,
  `camera_show_raster_buffer/cap/ppm` map to Device hooks.  The existing
  `#librw::camera` plugin command stream (`camera_begin_update`,
  `camera_end_update`, `camera_clear`, `camera_show_raster`) is bridged by
  `camera_apply_commands(&e, &cmds, &color, &depth, &stencil)`, which records
  view/projection matrices, clears via the software Device, and logs
  showRaster requests.
- `world_render(&e, ..., &render::World, pass)` and
  `world_render_two_pass` dispatch to `render::draw_world` /
  `draw_world_two_pass`; `world_render_visible` dispatches to
  `render::draw_world_visible` with `VisibilityFilter`/`WorldLod` and stores
  `VisibilityStats` on the Engine.  This works directly with
  `#librw::scene::Scene.world` and `scene::Scene.lights`; the Infernus scene
  smoke renders through `world_render_two_pass` and matches the direct scene
  renderer byte-for-byte (MatFX env transform disabled in the smoke so the
  direct scene's private `world_for_camera` env-matrix step is not needed).
- Dirty frame list helpers and `current_camera`/`current_world` opaque ids
  live on Engine; no object pointer graph aliases.

### Memory / File functions (`rwengine.h`)

- `MemoryFunctions` is a data descriptor (`mode`, hook ids).  Actual memory
  is still Vine values / generic `Buffer`/`Blob`; `engine_memory_alloc_with`,
  `engine_memory_realloc_with`, `engine_memory_free_with` accept generic
  closures when `mode == MEM_MODE_CALLBACK` and otherwise provide generic
  bookkeeping (alloc/realloc/free counts, live/peak bytes).  `init_with`
  selects default/managed/custom descriptors.
- `FileFunctions` is a data descriptor with modes `FILE_MODE_NONE`,
  `FILE_MODE_ASSET`, `FILE_MODE_CALLBACK`.  No stdio default (RenderWare never
  gets host paths): the capability path is `engine_file_read(&e, &asset,
  offset, len)` using `#librw::caps::asset::read_span`; the generic callback
  path is `engine_file_read_with(&e, offset, len, |off,len| -> Result[...])`.
  Byte counters are maintained on success; wrong mode returns `ERR_FILE`.

---

## Verification / evidence

Commands from worktree root:

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-engine
python3 vine-city/experiments/librw-engine/run_tests.py
```

Result: **61 PASS / 0 FAIL**, `out/verification.json` `ok=true`:
- Engine NULL lifecycle and error transitions (dead/initialized/opened/
  started state machine, double init/open/start/stop/close/term errors,
  invalid open params, managed-mem reinit).
- Vine software Engine open/start with Driver lookup (`PLATFORM_NULL` +
  `PLATFORM_VINE`), DeviceSystem subsystem/video mode/MSAA queries,
  ObjPipeline + custom pipeline registry, driver raster create/levels/image
  conversion roundtrip, seeded wire plugin metadata, custom plugin offsets/
  flags, construct/destruct/copy/stream/always/size/rights closures, memory
  callbacks, file callback + Asset capability read.
- Canonical 192x144 render through `Engine` facade:
  `out/canonical.ppm` is **byte-identical** (82959 bytes) to testbench
  `golden.ppm`; stats `triangles=18 wrote=16491`; Display capability
  `present_buffer` status 0 and `surface_checksum=2389332045` matches the
  independently computed FNV-1a checksum.  `world_render_visible` draws 1 and
  distance-culls 1.
- Device render state get/set (including f32 state), explicit geometry/
  indexed draws, im2d/im3d hooks, camera plugin command bridge, showRaster
  PPM/Buffer/Display paths.
- `#librw::scene` Infernus DFF/TXD loaded through Asset capability read and
  rendered 192x144 via `world_render_two_pass`: `out/infernus_engine.ppm` is
  **byte-identical** to direct `scene::render_scene_to_ppm`
  `out/infernus_direct.ppm` (82959 bytes, `triangles=1618 wrote=8229`).
- Static boundary lint passes: no `&IO`, `#root::IO`, `from_file`,
  `Arc<Mutex>`, `Mutex`, or thread assumptions in `librw/engine/**`.

Reference files consulted: `vine-city/references/librw/src/rwengine.h`,
`engine.cpp`, `render.cpp`, `rwplg.h`, `plg.cpp`, `rwpipeline.h`,
`pipeline.cpp`, `rwbase.h`.

---

## Alternatives considered / rejected or deferred

1. **Global mutable `Engine` singleton / static state** (rejected): violates
   no shared mutable aliasing and makes tests/concurrent render targets
   unsafe.  Chose an explicit caller-owned `Engine` value with `&Engine`
   lifecycle calls and a `pub mod Engine` static-method-style facade.  Cost:
   callers pass `&e`; benefit: no hidden state and capability lifetimes stay
   explicit.
2. **Store C-style function pointers / closures in Engine, Driver, Device,
   Pipeline or Plugin records** (rejected): Vine shared records cannot safely
   own fat function objects/lifetimes, and hook tables would create hidden
   aliasing.  Chose data descriptors (flags/hook ids/offsets) plus generic
   call-site closures (`plugin_*_with`, `engine_memory_*_with`,
   `engine_file_read_with`).  Cost: engine start/stop cannot magically call
   user constructors; caller invokes generic callbacks for per-object work.
3. **Trait-object `Device` backend vtable** (deferred): a Vine trait could
   model backend dispatch, but the renderer's existing `render::Device` is a
   concrete value record and NULL/Vine dispatch is a simple two-way record
   flag; record dispatch avoids generic type parameters leaking through the
   Engine and keeps copy/value semantics.  Future backends can add a backend
   enum/trait without changing call signatures.
4. **Embedding linear `Display`/`Surface`/`Asset` capabilities inside
   `Engine`/`EngineOpenParams`** (rejected for now): would make `Engine`
   linear or require capability ownership/moving through lifecycle calls;
   passing capabilities explicitly at file-read/showRaster call sites keeps
   the kernel boundary clear and Engine a plain value.  Cost: callers thread
   caps into those calls; benefit: no stale capability hidden in engine state
   and no raw `&IO`.
5. **Default host stdio `FileFunctions`** (rejected): RenderWare library
   must not receive host file functions or paths.  Chose `FILE_MODE_NONE`
   default plus Asset-capability reads and generic callbacks.  `engine.cpp`'s
   `fopen/fread` assignment maps to kernel capability adapters instead.
6. **Engine-managed render targets / scratch buffers** (rejected): linear
   `Buffer`s are caller-owned; the Device facade takes explicit `&Buffer`
   targets so ownership/freeing stays visible and no interior mutable target
   aliasing can occur.  Cost: wrapper calls carry target refs like existing
   renderer API.
7. **Copying `wire::default_plugin_registry` `PluginList` references
   in-place** (changed): deep-copy `PluginEntry`s into engine-owned domains so
   later engine registrations/term reset cannot mutate shared list state.
   `base::PluginList` metadata is left untouched for existing APIs; engine
   names/registration metadata connect via known ids.
8. **Mirroring librw null-device `deviceSystem` default-1 fallthrough**
   (rejected): `null::deviceSystem` returns 0 for only three query cases and
   1 for everything else, leaving uninitialized info fields.  Vine returns
   deterministic NULL results: 0 subsystems/current/info, one default video
   mode, 0 MSAA levels, and `setVideoMode(0)` succeeds while invalid indices
   fail.  This is a documented behavioral deviation for safer tests; state
   transition errors/plugin/stream alignment/order match `engine.cpp`/
   `plg.cpp`.
9. **Clearing driver registrations on `Engine.close`** (deferred/partial):
   librw frees driver objects in close but keeps `Driver::s_plglist` static
   registrations until term.  Vine retains `Driver` records/plugin
   registrations across close and clears them in `term`; hooks/default
   pipelines reset on next `open`.  Observable lifecycle states/errors match;
   driver plugin registrations survive close like the static lists.
10. **Storing real per-plugin extension memory words on Engine** (deferred):
    core/plugins already keep `PluginObject` words and `PluginChunk` ranges in
    their own value modules; engine keeps lifecycle/stream metadata and
    delegates stream chunk parsing to existing `plugins::registry` helpers.
    Wiring every core object's plugin callbacks through Engine is future
    work (existing `plugins::wire` resolution remains the object path).
11. **Calling `scene::world_for_camera` MatFX env transform inside engine**
    (not duplicated): it is private to `scene/draw.vi`; the facade passes the
    `render::World` through unchanged.  The scene smoke disables MatFX env to
    obtain byte-exact direct-vs-facade equality; callers needing env maps can
    still use `scene` helpers or pre-transform atoms.  Future work could make
    the env transform a public scene/engine helper.
12. **Implementing `World.renderVisible` against plugin World sector IDs
    directly** (deferred): renderer visibility takes `render::World` indices
    and `VisibilityFilter`; plugin `world::world_visibility_cull` yields
    model IDs.  Caller maps IDs to render indices (existing render2 design);
    mapping helper/world streaming remains in world/scene integration.

---

## Limitations / next work

- No arbitrary stored callback closures; start/stop only counters and
  metadata, call-site closures needed for actual plugin constructor/stream
  side effects.  This is deliberate under the no-function-pointer/no-shared-
  mutable-aliasing rules.
- `Driver` raster lock/palette/unlock hooks are metadata flags only; raster
  creation/level/image conversion paths are implemented.  Real raster objects
  / lock buffers remain in `#librw::raster` value/decoder APIs; no raw
  pointer locking.
- Only `PLATFORM_NULL` and `PLATFORM_VINE` (13) have active driver/device
  behavior; D3D/PS2/Xbox/GL3 platform ids are registered with NULL hooks.
  No backends beyond the existing Vine software renderer.
- `device_show_raster_ppm` uses generic `Buffer.export_ppm` for debug/export;
  the kernel/Display path is `device_show_raster_cap` (sync `present_buffer`,
  RGB888 surface format, 16-pixel span upload).  No async present/page-flip
  or tiled scanout backend yet (surface abstraction remains in caps/display).
- Plugin defaults are seeded from `wire::default_plugin_registry` (six object
  domains); camera/light/image/raster domains start empty.  The duplicate
  `base::PluginList` value metadata remains untouched and not merged into
  registries (only ids/names connected).
- No `RWERROR` callback/global error queue; `Engine.last_error` is per-engine
  last lifecycle failure.  Writer/reader stream serialization remains in
  `stream`/`plugins` modules; engine stream hook only dispatches metadata.
- Matrix/light environment transform in scene rendering is caller/scene-owned
  (see alternative 11); `world_render_visible` expects render-world indices.
- Engine `close` keeps driver records until `term` (see alternative 9).
- Physical/asset loading beyond capability read is not in engine; capability
  root policy and minting stay in `#kernel` (experiment demonstrates
  Infernus DFF/TXD read via `Asset` capability).
- `Engine` is a copyable Vine record (`pub struct*`); copying it is a value
  copy, not a shared mutable alias.  Practice is one owned Engine per
  application/host; no global state is created.
