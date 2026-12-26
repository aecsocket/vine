# REVC_RENDER_BACKEND — swappable render backend + native HIVM prototype

Branch: `exp/revc-render-backend` (worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-revc-render-backend`),
based on `exp/revc-port` @ `b2bba3fc` (BULK selective linear decode + flat
growable Buffer/Blob API; no VM paging). Main implementation note.

## Goal / outcome

Abstract `#librw::render` behind a small, coarse-grained, ordered command
stream so the game/scene/immediate/HUD code can render through:

1. **`VineSoftwareBackend`** — pure-Vine wrapper over the existing
   `render::Device` software rasterizer, byte-identical to baseline; and
2. **`NativeBackend`** — opt-in isolated native Rust software rasterizer in
   `hivm/` consuming the same streamed commands (no GPU, no packed frame Blob).

The native path is an **explicit, isolated exception** to the host-memory rule
("no host rasterizer/GPU/fixed-function/tile/depth/blend/sampler semantics in
host/Vine memory"). It lives only in `hivm/src/native_render.rs` +
`hivm/hivm/native_render/` + the experiment adapter
`vine-city/experiments/revc-render-backend/native_backend/`. `librw` and
`revc` contain no native types and keep `revc/` pure (no `&IO`, host paths,
kernel/caps, shared mutability or threads). Color/depth/stencil targets remain
explicit caller-owned linear `Buffer`s; textures remain immutable `Blob`s;
native commands cross the boundary as a linear `NativeSession` handle (like
`Buffer`) so interaction-net scheduling cannot reorder commands.

## Architecture

### Backend interface / command stream (`librw/render/backend.vi`)

- `RenderBackend[T]` trait:
  - `backend_execute(&self, &color, &depth, &stencil, cmd: RenderCommand)`
    consumes one ordered coarse frame command;
  - scalar/f32 state/bind/save/restore/query/stats/flush methods used by
    immediate/HUD helpers without exposing backend internals;
  - `backend_flush_targets` commits backend working targets into the explicit
    linear Buffers (no-op for pure Vine; native readback for native backend);
  - `backend_destroy` consumes a backend (releases native linear session).
- `RenderCommand` coarse variants (frame/order level, **not** per-pixel or
  per-triangle host calls):
  - `BeginCamera(Camera)`, `EndCamera`, `SetViewport`, `SetScissor`,
    `Clear(rgba, mode)`;
  - `DrawGeometryInstance(command)` (geometry ref + world M4 + light set +
    pass filter + pipeline id + skin + MatFX);
  - `DrawAtomic(command)` (atomic ref + light set + pass filter);
  - `DrawGeometry(command)` (immediate/3D helper path);
  - `DrawScreenTriangle(command)` (screen-space/immediate/HUD primitive;
    one command per screen triangle; HUD glyphs/quads are a handful of
    triangles each).
- Emitters `emit_begin_camera`, `emit_clear`,
  `emit_draw_geometry_instance`, `emit_draw_atomic`, `emit_draw_geometry`,
  `emit_draw_screen_triangle` are generic over `[B; RenderBackend[B]]`.
- `VineSoftwareBackend` wraps `render::Device`; `RenderBackend` is also
  implemented directly for `render::Device` so existing tests/callers of
  `Device`, `scene::draw`, `immediate`, `hud_draw` keep working. Genericized
  `librw::immediate` (im2d/im3d/Charset) and `revc::renderer::hud` now take
  any `RenderBackend`; existing calls with `Device` infer
  `RenderBackend[Device]`.
- `scene::configure_scene_backend[B]` added; `configure_scene_device` kept as
  wrapper. Existing concrete `render::Device` draw functions are untouched.
- Compile-time backend selection in the experiments:
  `--lib backend_select=vine-city/experiments/revc-render-backend/select_vine.vi`
  or `select_native.vi`; both expose `new_backend(w,h)` with the same concrete
  generic return used by `slice.vi` / `freeroam.vi` (no game logic duplicated).
  `run.py` / `run_freeroam.py` select `select_vine.vi` by default.

### Native HIVM backend (`hivm/src/native_render.rs`)

- Gated behind Cargo feature `native-render` (default on; `--no-default-features`
  removes the Rust module/extrinsics entirely).
- Isolated host session table keyed by linear `NativeSessionHandle`
  (`COPY = false`): every command consumes/returns the handle. This was a key
  finding: an early copyable `N32` session id allowed IVM to schedule `destroy`
  or readback out of order with commands; using a linear handle (same pattern
  as `Buffer`) enforces stream order without global locks on the Vine side.
- Internal working color/depth/stencil Vecs for native rasterization; explicit
  linear buffers are read back on `backend_flush_targets` (three ext calls per
  frame copying ~3×W×H words; targets stay explicit linear Buffers).
- Resource uploads are separate streamed commands/ext calls (not a frame blob):
  - **Texture**: key = `Blob.id()` + sampling metadata (`resource_key` on
    `render::Texture`); `tex_lookup` -> if missing `tex_upload_pixels` copies
    immutable Blob words via `BufferRuntime::blob_words_clone`, `tex_meta`,
    and `tex_level` per mip level. Dedup across frames and across multiple
    native sessions.
  - **Mesh**: `Geometry.id` is a bounded structural fingerprint (full
    metadata/materials + sampled vertices/triangles, computed in
    `Geometry::new`; full vertex hashing was too slow in the Vine
    interpreter). On first draw `mesh_lookup` miss -> Vine packs flat words
    into a growable linear `Buffer` (header, vertices 13 words, triangles 4,
    materials 68 incl. MatFX) and calls `mesh_upload`; native parses into
    native Mesh. Subsequent draws reuse the cached mesh.
  - **Camera**: 3 small numeric ext calls (view 16 f32, proj 16 f32, window/
    scissor/fog) at `BeginCamera`; no per-frame buffer pack.
  - **Lights**: `LightSet` hashed in Vine; `set_lights` packs a Buffer only
    when changed.
  - **Skin**: bones packed/uploaded when non-empty; `clear_skin` when leaving.
  - **Atomic MatFX**: active env/dual/UV MatFX packed (58 words) when active;
    `clear_matfx` otherwise (material MatFX is part of the mesh).
  - **Draw mesh**: one ext call `draw_mesh(session, mesh_key, pass_filter,
    pipeline_kind, world 16 f32)`.
  - **Screen/HUD triangle**: one ext call with 3 screen verts (22 inputs).
  - **State/bind**: `set_state` mirrors RW `RenderState.set` semantics natively;
    `bind_texture` mirrors `RenderState.bind_texture`; `save/restore_state`
    diff-syncs only changed fields via `set_raw_field` + raw texture key
    (exact, avoids full-state packing per HUD glyph).
  - **Stats**: `stats(session)` returns 11 words (`RenderStats`); `reset_stats`.
- Native rasterizer is a line-for-line Rust port of `render.vi` semantics:
  exact Vine `F32::ln/exp` algorithms for mip LOD/fog, texture addressing,
  nearest/linear/mip/trilinear/anisotropic sampling, MatFX env/dual/UV, vertex
  lighting/prelit/modulate/specular, skinning, 6-plane clipping + Sutherland-
  Hodgman polygon clip, screen-space triangle rasterizer (top-left-ish fill
  convention identical to Vine), depth/stencil/alpha/blend/fog, RGBA/RGB888
  target words, scissor/viewport, clear.
- Supports all features exercised by real free-roam frames: streamed world
  textured/mip/lit/prelit with blend/depth/clip, car MatFX/untextured, skinned
  player, HUD/immediate textured sprites/glyphs, state save/restore.

### Host rule exception / isolation

- Native intrinsic declarations live in `hivm/hivm/native_render/` (raw
  numeric/Buffer/Blob/NativeSession only). No render/game types cross.
- Native Vine adapter lives under `vine-city/experiments/revc-render-backend/`
  and is loaded only via `--lib native_backend=...` for experiments/tests that
  opt in. `librw.vi` does not declare or import it.
- `render::Device` and `librw` remain pure Vine + generic linear Buffer/Blob
  memory/commands; the exception is only the opt-in native host module.
- No shared mutable aliasing in Vine data: `Geometry`/`Texture`/`Skin` are
  immutable values, targets are linear Buffers, `NativeSession` is linear.
  Host session table uses a Rust Mutex inside the isolated native module
  (explicitly outside the normal rule; single-threaded per session in
  practice; removable).

## Options/alternatives considered

- **Static generic trait vs runtime enum dispatch**: selected static generic
  `RenderBackend[T]` (compile-time monomorphization, zero dispatch overhead,
  easy removal via missing module/feature). A runtime wrapper enum was
  considered for runtime switching in one binary, but would add a match per
  draw/state call and force all backends into one built artifact; the
  `RenderCommand` enum can still be captured/replayed by a future runtime
  dispatcher. Deferred.
- **Trait methods only vs explicit command enum**: chose hybrid — coarse frame
  commands are an explicit `RenderCommand` value passed to `backend_execute`;
  state/query helpers are trait methods because immediate/HUD need state
  save/restore/fog queries without target buffers. This kept a clean stream
  for frame/scene/HUD draw commands without packing unrelated state into
  commands.
- **Packed frame command Blob**: rejected (explicitly not required/desired);
  commands are streamed synchronously, uploads are chunked resource commands,
  and native receives coarse per-draw ext calls.
- **Per-triangle host calls for geometry**: rejected — geometry is packed
  once per unique `Geometry.id` and drawn with one ext call per
  geometry-instance/atomic/pass, avoiding per-vertex/per-triangle host calls.
- **Per-pixel host calls/native framebuffer readback every draw**: rejected —
  native keeps internal working targets and copies explicit linear Buffers at
  frame flush only.
- **Copyable session id**: tested and rejected; IVM reordered independent
  copyable-session calls (destroy/readback could pass commands). Linear
  `NativeSession` handle selected (matches Buffer pattern and ordering
  guarantees).
- **Texture dedup by full hash vs Blob identity**: selected generic
  `Blob.id()` + texture metadata key; immutable blob identity is cheap and
  collision-free within runtime lifetime, with sampling metadata in the key
  so `with_filter/with_address` variants upload correctly.
- **Geometry key by full content hash vs sampled fingerprint**: full hash over
  all vertices was too slow in the Vine interpreter; bounded sampled
  fingerprint (full metadata/materials + up to 48 vertices/128 triangles) is
  O(1)-bounded per mesh and avoids collisions in practice for prototype.
  Alternative future: assign explicit mesh resource ids at scene/world
  load/upload time (removes hash collision possibility and lets native assign
  ids); deferred as it requires touching game/world caches or a separate
  resource registrar.
- **HUD/internal immediate genericization vs separate native HUD path**:
  chose genericizing `librw::immediate` + `revc::renderer::hud` over the trait
  so no HUD code is duplicated. This is why `hud_draw`/im2d/im3d/Charset became
  generic functions; Device still implements the trait so existing callers
  compile unchanged.
- **Native geometry id field vs external side table**: added `id` field to
  `render::Geometry` and resource key fields to `render::Texture`; all
  constructors updated. Rejected external side tables because scene/world
  caches hand values (not stable pointers) across generic APIs.
- **Removal strategy options**: Cargo feature gate (selected for Rust native
  module/extrinsics) plus keeping the Vine adapter in a separate
  experiment/top-level module not declared by `librw.vi` (selected for Vine
  side). Deleting `native_backend/`, `select_native.vi`,
  `hivm/src/native_render.rs`, `hivm/hivm/native_render/`, and the Cargo
  feature block removes the native path; default scripts use `select_vine.vi`
  and continue to build/run with no native code loaded. No compile-time flags
  inside `librw`/`revc`.

## Verification / measurements

Measured on this host (`target/release/hivm --headless`,
`python3 vine-city/experiments/revc-render-backend/run_experiment.py`):

- **Parity**: `bench.vi` real scene (320×180: streamed Littleha world +
  Infernus MatFX/untextured + skinned/posed player + HUD/immediate glyphs;
  5,644 triangles, 54,991 pixels written, 62,756 fragments) renders
  **byte-identical** PPM on Vine and native backends:
  `vine.ppm` SHA-256 == `native.ppm` SHA-256 ==
  `e6101d9ab0d9b78c332cc98490b7a5f4dc8505625eb618a3c43b40875df9270f`,
  0 changed pixels / 57,600, max channel diff 0, mean abs diff 0.
  Both backends report identical stats (triangles=5644, pixels=54991,
  fragments=62756, passed=54991).
- **Timing/FPS/speedup** (`out/benchmark.json`):
  - Vine steady-state group: 5 frames = 24,340.6 ms -> **4,868.12 ms/frame**
    (**0.205 FPS**); ~94.4M IVM interactions/frame (~25.2M ext interactions).
  - Native steady-state group: 10 frames = 537.9 ms -> **53.79 ms/frame**
    (**18.59 FPS**).
  - **Steady-state speedup: 90.5×** (Vine mean 4,868.12 ms / Native mean
    53.79 ms).
  - Native fresh-session first frame (upload/setup + render): **367.7 ms**
    -> one-time mesh/texture upload+setup overhead ~**314 ms** (+314ms over
    steady frame; packing happens in Vine once per unique mesh/texture).
  - Whole bench process wall 221.7s is dominated by the one-time lazy
    scene/asset normalization in the first Vine frame (marker 1: 192.0 s,
    2.61B interactions); warm-up frames are excluded from steady numbers.
- Vine-selected V0 slice (`slice.vi` with `select_vine.vi`): state hash
  `1848565296`, all 3 PPM SHA-256s unchanged from golden
  (`6700278f…` 000, `5d9b2704…` 060, `b3ee5acf…` 120); `ALL_REVC_SLICE
  ok=true`.
- HUD native smoke: 640×360 HUD render byte-identical to baseline
  `hud_test_640x360.ppm` (`1c10d3cf…`).
- Existing suites re-run on the branch: `tests_core`, `tests_buffer`,
  `tests_hud`, `tests_assets` all `ok=true`; `cargo test --release -p hivm
  --lib` passes.
- **Removal/disable check**: built `cargo build --release --bin hivm
  --no-default-features` (no `native-render` module/extrinsics) and ran the
  pure-Vine path (`tests_hud`/`tests_buffer` with `select_vine.vi`, no
  `native_backend` lib) successfully; default build then restored.

### Full-city drive demo on native backend (Littleha -> Little Haiti)

Added `drive_demo.vi` + `run_drive_demo.py` (see `slop/REVC_DRIVE_DEMO.md`):
the full `gta_vc.dat` city is streamed while an Infernus drives from the
Littleha road (`-1094.5,-448.0`) north, east along the cross street, and
north on the `x~-1031.7` connector across `y=-319` into Little Haiti, with
chase camera, collision, HUD and sector streaming on the native selector.
Fast route validation (`route_probe9.vi`, same route/controller and
`time_step=1.66665`) completed in 350 ticks with health 1000 and no
collisions; the full native demo captures one frame per tick, encodes
MP4/GIF/contact sheet and verifies crossing + streaming in
`out/drive/drive_demo_report.json` — 343 frames / 350 ticks, route
`(-1094.5,-447.6) -> (-1032.0,-307.6)` (Littleha -> Little Haiti, first
Little Haiti frame 319), `waypoint_index=14/14`, health 1000, streaming
loaded 24 / unloaded 10 sectors, collision instances added 168 / removed 78,
warnings 0, MP4 H.264 640x360 30 fps 343 frames 11.43 s (3.99 MB), GIF
480x270 10 fps (7.97 MB); render elapsed 755 s. A first full attempt with
the old 55/70 m streaming window fell through the road after a huge ground
mesh (`miamiland039`) was unloaded; widening to 75/120 m + cache 128/80
fixed it (details in `slop/REVC_DRIVE_DEMO.md`).

### Remaining tests / limits

- Geometry `id` is a bounded fingerprint, not a full cryptographic content
  hash; collisions possible in pathological scenes (all real scenes tested
  distinct; if two geometries collided after upload, native would reuse wrong
  mesh).
- Native renderer currently ignores cube/volume textures (same as free-roam
  subset); material/pipeline registry custom ids resolve via mirror
  `Device.pipeline_kind`; only default/skin/matfx kinds implemented natively.
- Native internal framebuffer mirrors targets; code that reads target Buffers
  mid-frame before `backend_flush_targets` sees previous contents (harness and
  frame renderers flush before export; pure Vine backend is live).
- Screen/HUD commands are per screen triangle (not batched); still tiny
  compared to world triangles and HUD native frames ~ms. Future: batch
  screen/primitives into a screen-triangle list command if HUD grows.
- Native upload packing of meshes happens in Vine loops (one-time per mesh);
  setup frame cost measured separately from steady frames. Future: cache
  packed Blobs or assign mesh ids/upload at scene load to reduce setup.
- `im3d` free Vine helper genericized but only exercised by existing Device
  tests; native im3d not separately benchmarked beyond command support.
- Native path stores duplicate texture/mesh copies in host memory (prototype,
  not 256 MB FPGA budget); linear Buffer/Blob ownership and command ordering
  are preserved.
- Native host session table uses a Mutex and internal duplicate resources;
  explicitly documented isolated exception; future HIVM hardware target should
  replace with native linear memory/command processor (no host rasterizer).
- Existing free-roam HUD pixel parity verified for the benchmark scene and
  HUD test; full 4-frame `freeroam.vi` with native backend not run due to
  full-city runtime cost in this pass (Vine-selected slice/HUD/tests run).
