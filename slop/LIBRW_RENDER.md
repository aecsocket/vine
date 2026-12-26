# LIBRW_RENDER — RenderWare rendering Device, pipeline, immediate mode

Status: **implemented, tested, benchmarked** on branch `exp/librw-render`
(base skeleton `9f7f34a9`), then extended on branch `exp/librw-render2`
(base `d7c283bc`, all subsystems merged).  Cross-links: `slop/HANDOFF.md`,
`slop/DISPLAY.md`, `slop/VINE_TILED.md`, `slop/MEMORY.md`,
`slop/LIBRW_INTEGRATION.md`.

Owned files added/changed (no edits to other librw subsystems or references):

- `vine-city/librw/render/render.vi` — RenderWare-compatible state/Device,
  cameras/lights, textures/mipmaps/anisotropy/border/cube/volume/RTT,
  clipping, lighting, software rasterizer with RGBA target/destination alpha,
  default/Skin/MatFX (env + dual + UV transform) pipelines, pipeline/plugin
  registry, world visibility/LOD loops, public screen-space bridge.
- `vine-city/librw/immediate/immediate.vi` — im2d (widths/points/two-sided/
  textured binding), im3d (widths/points/two-sided/textured binding),
  Charset/VGA font (all 256 glyphs), `BBox` (prim.cpp parity) and procedural
  primitive meshes.
- `vine-city/librw/immediate/vgafont.vi` — compact librw VGA font rows
  (full 256 glyphs, 4096 rows of 9-bit masks derived from librw `vgafont.inc`).
- `vine-city/experiments/librw-render/` — canonical benchmark, state/lighting/
  alpha/fog/mipmap/immediate/font/pipeline tests, corrected Infernus+wheels
  renderer and comparison/oracle scripts + artifacts.
- `vine-city/experiments/librw-render2/` — second-wave parity tests/evidence
  for RGBA target/destination alpha, anisotropy/border/LOD, cube/volume/RTT,
  MatFX dual/UV-transform, pipeline registry, visibility/LOD culling and
  immediate/font extensions.

## Architecture requirements (as implemented)

- **All rendering semantics are Vine code.**  The host provides only generic
  linear `Buffer` words (`alloc/free/load/store/fill/copy/read/write/freeze`)
  and immutable copyable `Blob`s.  No host raster unit, GPU fixed-function,
  tiling, blend/depth/sampler or font helper was added.  `memcpy`/`fill` in
  the host Buffer layer are the only accelerated operations.
- **RenderWare is a library, not a process.**  Nothing in `render`/`immediate`
  reads raw `&IO` or the filesystem; inputs are Buffer/Blob data and explicit
  immutable recipes supplied by the caller.  Experiments use host Buffer file
  reads only to load test assets.
- **No shared mutable aliasing / Arc<Mutex>.**  `RenderState`, `Device`,
  `Camera`, `Texture` (Blob + mip arrays), `Material`, `Geometry`, `Atomic`,
  `World`, `Light`, `ImTexture` etc. are copyable value/handle recipes with no
  interior mutable host state.  The caller owns linear `Buffer` targets
  (color/depth/stencil); `&Buffer` is only borrowed during a draw call.
  There is no global state, no global render-state singleton, no lock and no
  per-process assumption.  `Blob` texture data is immutable/fan-out safe.
- **Host scheduling independence.**  The library has no thread/worker
  parameter; `--workers 16` is only an HIVM host benchmark setting.
- **Surface/display abstraction.**  `render` never names `Display`/`Surface`;
  it writes only generic linear target buffers.  A presentation layer can
  wrap/copy the linear color buffer or swap in a tiled/scanout backend later.
- **Linear lifetime.**  Targets are passed explicitly; allocation/free remain
  visible in experiment code.  `Blob` handles are immutable snapshots frozen
  from consumed linear Buffers (pinned runtime lifetime on this host).

## Color / target conventions

- RenderWare colors (`Material.color`, `Vertex.color`, fog color, `FOGCOLOR`,
  clear color, texture texels) use RenderWare's native RGBA memory order:
  bytes R,G,B,A == `0xAABBGGRR` (`R | G<<8 | B<<16 | A<<24`). Helpers:
  `rgba(r,g,b,a)`, `rgba_r/g/b/a`, `rgba_to_rgb888`, `rgb888_to_rgba`.
- Legacy color target words are `0x00RRGGBB` so `Buffer.export_ppm` and
  `Surface::write_span` consume them directly.  `Device::with_rgba_target(true)`
  opts into an RGBA target using RenderWare-native `0xAABBGGRR` words (alpha
  preserved); `export_rgba_target_to_rgb888`/`rgba_target_to_rgb888` convert
  to the RGB888 path for PPM/presentation.
- Depth words are 24-bit fixed point (`(z*16777215) as N32`; clear
  `0xFFFFFFFF`).  Stencil target words use the low 8 bits (clear `0`).
- Note: the legacy `mesh-tiled/mesh_lib.vi` renderer treated the DFF material
  color word as `0xAARRGGBB`; `convert_geometry` in the new renderer uses the
  actual RenderWare order (`0xAABBGGRR`), matching librw oracle output (R/B
  channels are no longer swapped for Infernus material colors).

## Public API (exact key names)

All items are in module `#librw::render` unless noted.

### Math
`V2`, `V3`, `V4`, `M4` (column vectors);
`V3::{new,zero,add,sub,scale,dot,cross,length,normalize}`;
`V4::new`.
`M4::{identity,translation,scale,rotation_x/y/z,perspective_focal,
ortho,look_at,mul_vec4,mul_vec3,mul_dir,mul}`.
`sin_f32`, `cos_f32`, `tan_f32` (Vine approximations; no libm dependency).

### Render states (`RenderState` + module)
`RenderState::new()` matches librw gl3 `resetRenderState` defaults:
nearest/wrap, src blend `SRCALPHA`, dst `INVSRCALPHA`, ztest LEQUAL, zwrite,
no cull, no fog, stencil KEEP/ALWAYS mask all, alpha test GREATEREQUAL ref 10,
GS alpha ref 128, smooth shade.

Methods: `.bind_texture(tex: Option[Texture])`, `.set(state, value) -> N32`,
`.set_f32(state, value)`, `.get(state) -> N32`.

Standard librw state ids (constants `RS_*`):
`RS_TEXTURERASTER` (typed op; use `bind_texture`),
`RS_TEXTUREADDRESS/U/V`, `RS_TEXTUREFILTER`, `RS_VERTEXALPHA`,
`RS_SRCBLEND`, `RS_DESTBLEND`, `RS_ZTESTENABLE`, `RS_ZWRITEENABLE`,
`RS_FOGENABLE`, `RS_FOGCOLOR`, `RS_CULLMODE`,
`RS_STENCILENABLE/FAIL/ZFAIL/PASS/FUNCTION/FUNCTIONREF/FUNCTIONMASK/FUNCTIONWRITEMASK`,
`RS_ALPHATESTFUNC`, `RS_ALPHATESTREF`, `RS_GSALPHATEST`,
`RS_GSALPHATESTREF`.
Vine software-backend extensions:
`RS_DEPTHFUNC`, `RS_ZBIAS` (F32 bits, window-z bias), `RS_FOGDENSITY`,
`RS_FOGSTART`, `RS_FOGEND`, `RS_SHADEMODE`, `RS_BLENDENABLE`,
`RS_ALPHATESTENABLE`, `RS_FOGMODE`, `RS_SPECULARENABLE`,
`RS_SPECULARPOWER`.

Value sets:
- cull `CULL_NONE/BACK/FRONT` (1/2/3; matches rwrender.h).
- depth `DEPTH_NEVER/LESS/LEQUAL/EQUAL/GREATER/GEQUAL/NOTEQUAL/ALWAYS`
  (extension; default `DEPTH_LEQUAL` like gl3; canonical uses `DEPTH_LESS`).
- blend `BLEND_ZERO/ONE/SRCCOLOR/INVSRCCOLOR/SRCALPHA/INVSRCALPHA/DESTALPHA/
  INVDESTALPHA/DESTCOLOR/INVDESTCOLOR/SRCALPHASAT` (values 1..11).
- alpha test `ALPHA_ALWAYS/GREATEREQUAL/LESS` (0/1/2).
- stencil ops/functions match rwrender.h values 1..8.
- address `ADDRESS_WRAP/MIRROR/CLAMP/BORDER` (1..4);
  filters `FILTER_NEAREST/LINEAR/MIPNEAREST/MIPLINEAR/LINEARMIPNEAREST/
  LINEARMIPLINEAR` (1..6).
- fog modes `FOG_LINEAR/EXP/EXP2`; shade `SHADE_SMOOTH/FLAT`;
  clear bits `CLEAR_IMAGE/CLEAR_Z/CLEAR_STENCIL`;
  primitives `PRIM_LINELIST/POLYLINE/TRILIST/TRISTRIP/TRIFAN/POINTLIST`.

Automatic alpha behavior mirrors librw gl3:
`bind_texture` updates `texture_alpha`; when `vertex_alpha` is off it sets
`blend_enable`/`alpha_test_enable` from texture alpha. `RS_VERTEXALPHA`
propagates to blend/alpha-test only when no texture alpha is active.

### Device
`Device::new(width, height)` (also `.state` fields are public).
Methods: `.set_render_state`, `.set_render_state_f32`, `.get_render_state`,
`.bind_texture`, `.texture`, `.begin_camera(cam)`, `.end_camera`,
`.set_viewport(x,y,w,h)`, `.set_scissor(x,y,w,h)`,
`.reset_stats()`, `.stats()`, `.clear(&color,&depth,&stencil,color_rgba,mode)`.
`Device::begin_camera` copies viewport/scissor and (like librw beginUpdate)
sets state fog start/end from `cam.fog_start/fog_end`.
`Device::clear` clears only the current scissor rect; color uses RW RGBA,
depth writes `0xFFFFFFFF`, stencil `0`.

Free helpers: `device_save_state(&Device) -> RenderState`,
`device_restore_state(&Device, RenderState)`.

### Camera
`Camera::new(view, proj, width, height, near, far, fog_start, fog_end)`;
`Camera::look_at_fov(eye, target, up, fov_y_deg, aspect, near, far, w, h)`
(canonical OpenGL right-handed contract);
`Camera::from_rw(frame_ltm, view_window_x, view_window_y, view_offset_x,
view_offset_y, near, far, fog_plane, projection, w, h)` matching librw
camera.cpp/gl3 beginUpdate (view rows flip X as gl3 does; perspective and
parallel `RW_CAMERA_PERSPECTIVE/PARALLEL`).
Methods: `.with_viewport`, `.with_scissor`, `.with_fog`, `.eye()`, `.vp()`,
`.frustum_test_sphere(center, radius) -> 0/1/2` (outside/boundary/inside).
Camera `M4` is column-major; `projection` view space has `at` forward.

### Textures / mipmaps / rasters
`Texture` fields: `width,height,levels,data: Blob, offsets:Array[N32],
widths:Array[N32], heights:Array[N32], has_alpha, alpha_kind (0 opaque,
1 cutout, 2 smooth), filter, address_u, address_v, kind (TEX_2D/TEX_CUBE/
TEX_VOLUME/TEX_RENDER_TARGET), depth, border_color (RW RGBA), anisotropy (1..16)`.
Constructors/helpers:
`Texture::from_rgba_blob(w,h,Blob,has_alpha)`,
`Texture::from_levels(w,h,data,offsets,widths,heights,has_alpha,kind)`,
`Texture::from_rgba_target(w,h,Buffer,has_alpha)` (freezes an RGBA target
Buffer into a render-target texture), `.with_filter`, `.with_address`,
`.with_alpha_kind`, `.with_filter_address`, `.with_kind`, `.with_depth`,
`.with_border_color`, `.with_anisotropy`.
`texture_with_mipmaps(&base)` builds a box-filtered mip chain in Vine into a
new Buffer and freezes it into a new immutable Texture (preserves all fields,
including border/anisotropy/kind).  `sample_texture(&tex,u,v,filter,au,av,lod)`,
`sample_texture_plain`, `sample_texture_derivs(...derivatives...)` (LOD +
anisotropic footprint taps) and helpers `compute_lod`, `clamp_lod`,
`select_mip_level` are public.  `VolumeTexture::from_rgba_blob(w,h,d,Blob,
has_alpha).with_filter/...with_address(u,v,w)/with_border_color` and
`sample_volume(&vol,u,v,w,filter,au,av,aw)` provide trilinear software volume
sampling; `CubeTexture::from_faces(Array[Texture]).with_filter/with_address/
with_border_color` and `sample_cube(&cube,dir,lod)` select GL cube faces.
`Device::bind_cube/bind_volume` and `Device.cube()/volume()` store/bind these
on `RenderState`.  ADDRESS_BORDER returns `Texture.border_color` (default
transparent black).  Mip LOD rounding matches GL/librw: nearest uses
`floor(lod+0.5)`, linear blends `floor(lod)`/`floor(lod)+1` with 8-bit weights,
and texture derivatives are per-pixel UV derivatives scaled by top-level size.

### Device / pipeline / visibility extensions (render2)
- `Device::with_rgba_target(enabled)`, `.set_rgba_target`, `.is_rgba_target`;
  `Device::clear` writes RGBA words in RGBA mode and RGB888 words otherwise.
  `render::export_rgba_target_to_rgb888(&buffer,w,h)` converts in place;
  `rgba_target_to_rgb888` converts one word.
- `PipelineRegistry`/`Pipeline {id, kind, plugin_id, plugin_data}` with
  built-ins 0 default, 1 skin, 2 matfx; `Device.register_pipeline`,
  `.register_pipeline_id`, `.pipeline(id)`, `.pipeline_kind(id)` resolve IDs
  to implemented software kinds (unknown falls back to default).
- `MatFX` env fields plus `dual_texture`, `dual_src_blend`, `dual_dst_blend`,
  `uv_transform`, `uv_base`, `uv_dual`; constructors `MatFX::env`,
  `MatFX::dual(tex,src,dst)`, `MatFX::uv_transform(base,dual)` and
  `.with_dual`, `.with_uv_transform`, `.with_env_matrix`.  Dual second stage
  samples its texture (transformed by `uv_dual`) and combines fixed-function
  style `dual * factor(srcBlend) + base * factor(dstBlend)`; base UV uses
  `uv_base` when the transform is enabled.
- `VisibilityFilter { cull_frustum, max_distance, visible_atomic_indices,
  order_by_distance }` with builders `.with_frustum`, `.with_max_distance`,
  `.with_visible_indices`, `.with_order_by_distance`; `WorldLod
  { atomic_index, geometry, distance, sector_id, order_bucket }` with
  `.with_sector/.with_order`; `VisibilityStats` counters; public
  `draw_world_visible(&device,...,&world,pass,&filter,&lods)` performs frustum,
  distance and caller-list culling (lists can be mapped from
  `#librw::world::world_visibility_cull` results), optional near-to-far
  ordering, and LOD geometry switch, returning stats. `draw_world`/two-pass
  remain unchanged for compatibility.
- `Skin` remains fixed 4 weights/vertex to match librw GL3 `skin.vert` loop
  (`i<4`) and plugin `Skin` arrays (4 indices/weights per vertex);
  `Skin.max_weights` is metadata, not an 8-weight extension.  See limitations.

### Geometry / lighting / materials / pipelines
- `V3`, `Vertex` (`pos,normal,color,u,v,u2,v2,skin_weights,skin_indices`;
  `Vertex::new`, `.with_uv2`, `.with_skin`).
- `Material` (`color, ambient, specular, diffuse, texture: Option[Texture],
  env_texture: Option[Texture]`; `Material::new(color,tex)`, `Material::white`,
  `.with_surface`, `.with_texture`, `.with_env_texture`).
- `Tri(a,b,c,mat)`; `Geometry {flags, vertices, triangles, materials}` with
  `Geometry::new`, `.with_flags`, `.bounds_center_radius`.
- `Light {kind, position, direction, color, radius, minus_cos_angle}` with
  `Light::{ambient,directional,point,spot(...,soft,...)}`;
  `LightSet::{empty, from_lights}` aggregates ambient lights into
  `ambient: V3` and keeps directional/point/spot lights.
- `Skin {bones: Array[M4], max_weights}` (default empty); per-vertex packed
  4 weights/indices bytes (`with_skin`).
- `MatFX {env_texture, env_color, coefficient, fb_alpha, apply_light,
  use_mat_color, env_matrix}`; `MatFX::none()`, `MatFX::env(tex, coefficient)`.
  Environment projection defaults to normal2texcoord (u=0.5+0.5nx,
  v=0.5-0.5ny).
- `Atomic {geometry, world, pipeline, flags, skin, matfx}` with
  `Atomic::new(geo, world)`, `.with_pipeline`, `.with_skin`, `.with_matfx`;
  flags `ATOMIC_RENDER` (0x04) etc.
- `World {atomics, lights}`, `World::new()`.

Draw functions (all take `&Device, &color/&depth/&stencil Buffers`):
- `draw_geometry(&device, ..., &geometry, world, &lights)` — default pipeline
  material batches; matches librw gl3 default vertex/fragment formulas.
- `draw_geometry_pass(..., pass_filter)` (`PASS_OPAQUE/PASS_BLEND/PASS_ALL`);
  blend pass disables depth writes for two-pass alpha.
- `draw_geometry_two_pass(...,&geometry,world,&lights)`.
- `draw_indexed_triangles(...,&vertices,&indices,&material,world,geom_flags,&lights)`.
- `draw_atomic(...,&atomic,&lights)`, `draw_atomic_pass(...,&atomic,&lights,pass)`
  dispatch `PIPELINE_DEFAULT`, `PIPELINE_SKIN`, `PIPELINE_MATFX`.
- `draw_world(...,&world,pass)`, `draw_world_two_pass(...)`.
- `draw_screen_triangle(&device,...,a,b,c: ScreenTriVertex)` — public
  screen-space bridge used by im2d/im3d.

### Immediate (`#librw::immediate`)
- `Im2DVertex {x,y,z,w,color,u,v}` (`new`, `at`, `.with_uv`, `.with_z`).
- `im2d::{render_line, render_line_width, render_point, render_point_size,
  render_triangle, render_triangle_two_sided, render_primitive,
  render_primitive_sized, render_primitive_textured,
  render_indexed_primitive, render_indexed_primitive_textured, render_rect,
  render_sprite, get_near_z, get_far_z}`; `render_sprite`/textured helpers
  temporarily bind a Texture and restore state.  Lines/points are two-sided
  GL-style primitives (ignore CULLMODE), width/size are screen pixels.
- `Im3DVertex::new(pos,normal,color,u,v)`, `Im3DAttrib` (texture, line_width,
  point_size), `Im3D_*` flags (`IM3D_VERTEXUV/ALLOPAQUE/NOCLIP/VERTEXXYZ/
  VERTEXRGBA/LIGHTING`), `im3d::{transform, render_primitive,
  render_indexed_primitive, render_line, render_line_width, render_triangle,
  render_triangle_two_sided, end}`, `Im3DAttrib::{with_texture,
  with_line_width, with_point_size}`.
- `Charset` + `Charset::{create(fg,bg), .with_colors, .raster, .print_char,
  .print, .print_buffered, .flush}`; VGA font 9×16 glyphs in 28×10 tile grid
  256×256 texture; all 256 glyphs (0..127 + extended 128..255) embedded from
  librw `vgafont.inc`.
- `BBox` + `BBox::{new, initialize, add_point, calculate, contains_point}`
  (prim.cpp parity).
- `Primitives::{box_mesh, sphere_mesh, plane_mesh, cylinder_mesh}` producing
  normals/UVs/one-material Geometry; `with_flags` lets caller add LIGHT.

## Feature parity vs librw

| librw | Vine implementation |
|---|---|
| `rw::SetRenderState/GetRenderState` | `RenderState.set/get`; typed `Device.bind_texture`; extension ids for depthfunc/zbias/fog density/mode/shade/specular |
| `gl3device` caches & alpha semantics | gl3 `setRasterStageOnly` / `setVertexAlpha` auto blend+alpha-test rules; draw_geometry applies per-material state transitions on a local copy |
| `Device.clearCamera` | `Device.clear` in current scissor; color/depth/stencil masks |
| `Camera` beginUpdate/projection/fog planes | `Camera::look_at_fov` + `Camera::from_rw` (perspective/parallel, view offsets); `.eye`, `.vp`, `.frustum_test_sphere`; equivalence test from_rw vs look_at exact |
| `Light` ambient/directional/point/spot/softspot | `shade_vertex` formula mirrors gl3 default shaders: ambient*matAmbient + dynamic*matDiffuse, optional Blinn specular extension, per-vertex Gouraud interpolation; flat mode uses face normal/vertex0 |
| `Material` color/surface props/texture | `Material`; `GEOM_MODULATE` controls material color multiplication like gl3 `setMaterial(flags,...)` |
| `Texture` filter/address/mip levels | nearest/linear/mipnearest/miplinear/linearmipnearest/linearmiplinear; wrap/mirror/clamp/border; LOD from screen-space UV derivatives; generated box mip chain |
| `Geometry` flags + `MaterialList` | `Geometry` flags `GEOM_POSITIONS/TEXTURED/PRELIT/NORMALS/LIGHT/MODULATE/TEXTURED2`; material batches per `Tri.mat` |
| frustum clipping | full 6-plane homogeneous Sutherland-Hodgman clip then perspective fan triangulation; exact `w>0`; no guard-band approximation |
| depth/blend/alpha/stencil | 24-bit depth + LESS/LEQUAL/GREATER/GEQUAL/EQUAL/NOTEQUAL/ALWAYS + z-bias; all 11 blend factors; alpha test 3 funcs + ref; GS alpha emulation; 8 stencil funcs/ops with mask/ref/write-mask |
| fog | linear (camera fog_plane/farPlane or state overrides) mirroring gl3 `DoFog`; exp/exp2 density extension |
| default pipeline | material-batched draw with per-triangle Gouraud/flat shading, perspective-correct UV, clip, cull, textures, fog, alpha, depth/stencil/blend |
| `Skin` pipeline hooks | `PIPELINE_SKIN` + `Skin` weights/indices 4-bone transform of positions/normals before world |
| `MatFX` env-map pipeline hooks | `PIPELINE_MATFX` + `MatFX` gl3 `matfx_env` formula: pass1*tex0*a + pass2*fba, env UV from normal/env matrix, fog mix, alpha test |
| `Atomic`/`World` loops | `Atomic`, `World`, `draw_atomic*`, `draw_world*`; two-pass opaque/blend helper |
| `im2d` | vertices/indexed/primitive line (1px quad), triangle, point, rect, sprite; full state pipeline |
| `im3d` | transform + primitive/indexed triangle/strip/fan, lines/polylines/points (projected quads), lighting option, End |
| `Charset` / VGA font | embedded librw VGA rows; `Charset::create` builds RGBA texture; print/print_char/print_buffered; exact VGA bitmap test |
| `prim.cpp` BBox | `BBox` full API; plus procedural box/sphere/plane/cylinder mesh builders |

## Known limitations / deferred work

- Texture pixel data is pre-decoded RGBA8 (`Texture` receives immutable Blob).
  DXT1/2/3/4/5 decoding, TXD parsing and mip level extraction remain in the
  texture/raster/parser modules; the legacy experiment adapter decodes level 0
  via `mesh_lib` and generates a box mip chain.  No compressed GPU upload,
  palette upload, PS2 PSMCT/PSMZ or Xbox swizzled native raster sampling;
  platform raster format conversion is documented in `#librw::raster` and
  decoded before `render`.  Cube/volume/RTT support is software
  representation/sampling (not hardware texture uploads); RGBA targets and
  `Texture::from_rgba_target` provide the render-to-texture freeze path.
- **Fixed in render2:** RGBA target + real destination alpha blending
  (`DESTALPHA`/`INVDESTALPHA`, alpha writes/preservation) via
  `Device::with_rgba_target(true)`; RGB888 remains default and is converted at
  export with `export_rgba_target_to_rgb888`.  Color masks and separate
  alpha/color target formats are still not modeled.  Blending is only
  performed when `blend_enable` is set (explicit `RS_BLENDENABLE` or auto alpha
  rules).
- **Fixed in render2:** border color (`ADDRESS_BORDER` returns
  `Texture.border_color`), anisotropy (2..16 taps along major footprint in
  `sample_texture_derivs`/rasterizer), LOD helper functions and cube/volume/
  render-target texture schemas.  Texture V coordinate remains caller's
  convention (gl3 shader's `1-v` flip is not implicit).
- GS alpha emulation is per-fragment (bypass alpha test for blend + suppress
  depth write for alpha < gs_ref) rather than literally re-drawing geometry.
- Rasterizer rules: center-sampled, top/bottom span inclusive, no anti-
  aliasing, no multisampling, no polygon stipple, no dithering, 24-bit depth
  quantized window z (matching existing Vine targets), no early-z optimization.
- Clipping is done in homogeneous clip space for all 6 planes; vertices
  interpolate all attributes linearly in clip space; polygons fan-triangulated.
  There is no guard band or perspective-correct clipping of non-linear
  attributes beyond standard clip-space linear interpolation.
- Lighting is per-vertex (Gouraud) like librw GL3; specular is optional
  Blinn-Phong extension disabled by default because librw GL3 shader ignores
  `surfaceProps.specular`; no per-fragment lighting, no lightmap/vertex color
  clamp variants, no texture coordinate transforms/UV animation.
- **Extended in render2:** pipelines resolve through `Device.pipelines`
  (`PipelineRegistry`) with generic IDs and `plugin_id`/`plugin_data`
  metadata; built-ins still map to software kinds default/skin/matfx, and
  custom IDs can map to those kinds.  There are still no arbitrary C-style
  function-pointer closures in the pipeline table (hooks are data descriptors
  + built-in software stages); `MatFX` now covers env map, dual texture/blend
  factors and base/dual UV transform matrices beyond env map, while bump map/
  bump-env/UV animation playback remain caller/decode hooks.
- **Extended in render2:** `draw_world_visible` provides frustum, max-distance
  and caller visibility-list culling plus per-atomic LOD geometry selection
  (`VisibilityFilter`, `WorldLod`, `VisibilityStats`); lists/orders can be
  derived from `#librw::world::world_visibility_cull`/`RenderOrderItem`.  No
  direct dependency from `render` on the world plugin module; two-pass remains
  caller/order explicit, no per-sector streaming/camera masks inside render.
- **Extended in render2:** im2d/im3d lines/points accept explicit widths and
  point sizes, are always two-sided under face culling, and textured binding
  helpers/`with_texture` exist.  Lines/points remain screen-space quads (no
  GL round caps/antialiasing); im2d `z` is NDC converted to window depth.
- **Fixed in render2:** Charset embeds all 256 VGA glyphs (extended bytes
  128..255 included) and is verified bit-exact against librw `vgafont.inc`;
  no global batched Charset buffer (each print renders immediately;
  `print_buffered`/`flush` exist for API compatibility).
- Procedural primitive builders cover box/sphere/plane/cylinder; cone/torus
  are not yet added.
- `Camera::from_rw` matches gl3 beginUpdate view/projection formulas; RW
  frustum plane construction is expressed via `frustum_test_sphere` from VP
  rows (not `buildClipPersp` corner planes) and is equivalent for tests.
- No stencil clear op separation beyond scissor; stencil supports 8-bit ops
  only, not two-sided stencil.
- Performance: single linear color/depth/stencil Buffer per frame; single
  threaded per draw call (IVM lazy net is single task).  Tiling/parallel
  targets remain a future backend/pipeline concern; host targets are generic
  linear Buffer/Blob so a future tiled/scanout backend can implement the same
  Device API.  `draw_screen_triangle` copies a small RenderState/Texture
  recipe per call; batching im2d calls into a Geometry is a future optimization.

## Alternatives considered (and why rejected/deferred)

1. **Host/GPU rasterizer or fixed-function backend** (rejected): user
   architecture requires all rendering semantics in Vine; host may only
   provide generic linear Buffer/Blob.  Kept Device API abstract so a future
   hardware backend can replace the software rasterizer.
2. **Reuse `mesh-vine-tiled`/`mesh_lib` rasterizer as the library** (rejected):
   it is Infernus-specific (fixed atlas, fixed lighting, two-pass, nearest
   sampling, no render state/alpha test/clip/stencil/immediate) and contains
   material color channel swap.  Instead new render module is actor/caller
   agnostic and experiment adapters convert parser output.
3. **Host tile runtime / per-tile host buffers** (rejected): reintroduces host
   tile semantics and shared mutable state; already removed in earlier
   branches.  Current software backend writes a linear target; tiling can be
   done in Vine around `draw_geometry_pass`/screen bridge if needed.
4. **Global mutable RenderWare `engine->device` singleton** (rejected): shared
   mutable state violates architecture and makes concurrent render targets
   unsafe.  `Device` is per-caller value state; explicit `&Buffer` targets.
5. **Compressed texture sampling directly from TXD/DXT bits in render**:
   deferred to raster/texture modules; `Texture` is immutable decoded RGBA8
   Blob + mip table.  Experiment decodes via existing parser and converts
   channel order; DXT1 expansion formula in legacy parser still differs by at
   most 1 LSB from librw (documented in oracle report).
6. **Destination alpha channel / RGBA target**: rejected for now because host
   surface format is RGB888; target words leave high byte zero.  Documented as
   limitation; future RGBA surface format can extend `Target`/blend.
7. **Buffer-pool per pixel/fragment for parallelism** (deferred): current
   targets are linear single Buffer; no shared mutable tile state.  Future
   disjoint buffer regions / tile-major scanout can parallelize without
   changing render API semantics.
8. **Storing render callbacks as closures/function pointers in Pipeline**
   (deferred): Vine value closures are possible but plugin registration is not
   yet ported; pipeline id + data hooks (`Skin`, `MatFX`) and public
   `draw_geometry`/screen bridge cover current hooks without hidden global
   state.
9. **Per-fragment dynamic lighting** (deferred): librw GL3 default shaders are
   per-vertex/Gouraud; matching them is achieved with per-vertex shading and
   perspective-correct color interpolation.  Optional specular extension
   added disabled by default.
10. **Using `Camera::from_rw` from legacy corner-plane matrices** (deferred):
    implemented gl3 beginUpdate matrix formula directly; `.frustum_test_sphere`
    derives six planes from VP rows, verified inside/outside/boundary.

## Verification & evidence (commands run)

Build: `cargo build -q --release --bin hivm` (release).

### Canonical benchmark (`main.vi`, 1 warm-up + 5 timed frames)
```sh
python3 vine-city/experiments/librw-render/run_bench.py   # uses --workers 16
```
- `bench/out.ppm` matches `vine-city/testbench/golden.ppm` byte metrics:
  `mean_abs_channel=0.0`, `max_channel_diff=0`, `pct_pixels_any_diff=0.0`,
  `ok=true` (check_output.py).
- `bench/bench.json` (latest run): median **189.39 ms/frame**, mean **191.44**,
  total timed **957.2 ms**, workers 16, interactions_total **78,708,708**
  (all 6 frames incl. warm-up), extrinsic **9,148,601**, heap peak
  **114,695,232 B**.  `stats_line`: tris=108 clipped=12 frags=111174 passed=98946
  wrote=98946 (all 6 frames; 18 triangles/frame).
- Note: run_bench actually measured out file after final frame; final export
  outside timed frames.

### State / lighting / alpha / fog / mipmap / immediate / font tests
```sh
python3 vine-city/experiments/librw-render/run_tests.py
```
Result: **64/64 checks PASS** (`out/test_report.json`), generating images in
`vine-city/experiments/librw-render/out/`:
- texture nearest/wrap, bilinear clamp (entire panel matches Python
  reference integer sampler with maxdiff 0), mip average 128 exact, no-mip
  sample distinct.
- lighting ambient (64,128,191), directional (204,204,204), surface props
  (255,64,32), point attenuation (127±2), spot cone (178±3), specular
  (198 > 150), fog linear (228,153,140), fog exp (140,140,140).
- shading: flat vertex0 exact red + uncovered background; Gouraud probes
  match analytic barycentric interpolation within tolerance.
- blend SRCALPHA/INVSRCALPHA (100,0,100), additive (200,0,200),
  SRCCOLOR=destcolor multiply (100,50,25), material alpha auto blend
  (100,0,128).
- alpha test discard/pass; depth less/greater/zwrite-off/zbias exact;
  cull back/front; stencil mask (inside masked, outside clear).
- im2d rect/triangle/line/background; im3d triangle coverage + line; skin
  translated center; MatFX formula (0,64,128); box/sphere/cylinder coverage;
  camera `from_rw` vs `look_at_fov` **0 differing pixels** + frustum inside=2
  outside=0.
- Charset VGA bitmap **0 differing pixels** against librw `vgafont.inc`
  oracle for both lines (white fg on transparent bg over clear, and fg/bg
  colors clipped at bottom edge).

### Corrected Infernus + wheels (`infernus.vi`, `compare_infernus.py`)
```sh
python3 vine-city/experiments/librw-render/compare_infernus.py
```
- Loads real `infernus.{dff,txd}` + `wheels.{DFF,TXD}` via `mesh_lib`;
  filters hidden `_dam/_vlo/_lo`, scales `wheel_rim_l0` 0.74, attaches four
  wheel atomics; converts materials/textures to RenderWare RGBA order, builds
  generated mip chains and LINEARMIPLINEAR/WRAP from TXD filter_addressing;
  lights ambient 0.4 + directional 0.7 at RW rotate-X 150deg (matches librw
  oracle render_capture); camera front34 focal 2.1 near .5 far 200 up z,
  clear (27,34,44) 320x240.
- Outputs: `out/infernus_front34.ppm` (wheels), `out/infernus_nowheels_front34.ppm`
  (base for oracle comparison), `out/infernus_comparison.json`.
- Geometry/camera: wheels render bbox [91,82,268,201], non-background 12359,
  exactly matching existing corrected `mesh-tiled/screenshots/front34.ppm`
  coverage (nonbg IoU 1.0; MAE 3.91/channel; 16.0% pixels differ) while colors
  use RenderWare channel order (e.g. body top color `(53,223,0)` like oracle,
  vs legacy swapped `(0,219,51)`).
- Infernus-only no-wheels vs librw GL3 oracle fixture
  `librw_render_infernus_front34.ppm` (oracle branch `exp/librw-port`
  b458a59a): bbox ours [91,82,268,201] vs oracle [90,78,267,202], non-bg
  11983 vs 12875 (oracle includes raw damaged/hidden atomics; our corrected
  clump filters them), IoU **0.9148**, MAE **4.14/channel**, 16.47% pixels any
  diff (existing legacy vs oracle MAE 7.02).  Differences are DXT1 bit-rep
  expansion (max 1), generated vs TXD mip levels, GL3 llvmpipe vs Vine
  rasterizer/fill rules and filtered atomics.  Oracle camera target/radius
  differs slightly because oracle clump bounds include raw atomics.

## Render2 parity extension (branch `exp/librw-render2`)

### Selected designs
- **RGBA target via Device format bit** (`target_rgba`: word layout
  `0xAABBGGRR`) rather than an alpha plane or changing `Buffer`/raster API.
  Blending reads true dst alpha and blends alpha with
  `blend_factor_alpha`; `clear` stores RGBA words in RGBA mode; RGB888 default
  retains zero high byte and PPM export compatibility via
  `export_rgba_target_to_rgb888`.  Alternatives considered: (a) separate alpha
  `Buffer` plane — rejected because every draw signature would need an extra
  buffer and clear/export split; (b) always store RGBA and convert every draw
  in RGB mode — rejected (regression/default compatibility); (c) host surface
  format switch — rejected (no host semantics/per-process state).
- **Anisotropy in software sampler** (`sample_texture_derivs`, max 1..16 taps
  along major footprint, LOD clamped minor/major) selected over host/GL
  anisotropy (forbidden) and nearest/linear only (incomplete parity); mip LOD
  selection extracted to `compute_lod`/`clamp_lod`/`select_mip_level`, keeping
  exact old formulas when anisotropy=1.  Border color stored on Texture and
  returned by `fetch_texel`; default transparent black.
- **Cube/volume/RTT representations** are immutable Blob recipes
  (`CubeTexture` 6 faces, `VolumeTexture` z-major slices, `Texture::
  from_rgba_target` consumes an RGBA target Buffer).  Chosen over extending
  `Texture` with all face/slice layouts: keeps existing 2D mip table and
  sampler math untouched; bind hooks exist on `RenderState`/`Device` for
  custom pipelines.  Rejected: physical platform texture objects/GPU uploads
  (architecture), PS2/Xbox swizzle decode (belongs to raster/texture modules,
  documented unsupported).
- **MatFX dual + UV transform** added as `MatFX` fields/builders and fragment
  stage combination (`dual * factor(srcBlend) + base * factor(dstBlend)` with
  transformed base/dual UVs).  Chosen because GL3 librw only has env shader;
  fixed-function dual blend is represented as documented hook semantics rather
  than a full fixed-function texture stage apparatus.  Rejected: D3D9 shader
  cloning (not available on Vine host), bump map lighting (deferred; data
  fields in plugins exist).
- **Pipeline registry as data descriptors** (`Pipeline {id,kind,plugin_id,
  plugin_data}`) rather than function pointers/closures: fits value/linear
  architecture and still resolves custom IDs from plugins without host state.
  Alternative closures/function-pointer table rejected (Vine closure lifetimes
  and shared nesting; not needed for current software stages).
- **Visibility/LOD in render API** (`draw_world_visible` + `VisibilityFilter`
  + `WorldLod`) rather than importing world plugin structures or adding fields
  to `render::Atomic`/`World` (would break existing experiment literals and
  couple modules).  Caller maps `#librw::world::world_visibility_cull`
  visible atomics/render order into the filter’s index list; bounds are derived
  from `Geometry::bounds_center_radius` + world matrix max scale.
- **Skin 4-weight limit retained/documented** instead of inventing >4 weight
  vertex layout: librw GL3 `skin.vert` loops 4 weights and Skin plugin stores
  4 per vertex; any 8-weight extension would diverge from oracle and require
  changing `Vertex` packing.
- **Immediate extensions**: explicit `render_line_width`/`render_point_size`/
  `render_primitive_sized`/`textured` helpers instead of new Device state, so
  existing 1px default behavior and canonical scene remain unchanged.  Lines/
  points force CULL_NONE for two-sided GL semantics; triangles respect cull
  unless `render_triangle_two_sided`.  Extended VGA glyphs regenerated from
  librw `vgafont.inc` into the same 4096-row blob layout (buffer enlarged from
  2048 to 4096 words; texture builder loops 256).
- **Alternatives not taken / deferred:** host GPU rasterization or hardware
  texture units (forbidden); alpha plane target; direct DXT/cube/volume native
  decoding in renderer (belongs to raster/texture modules; no compressed
  upload path); per-pixel lighting/specular (librw GL3 default is per-vertex;
  optional extension exists); global tiled/parallel render target integration
  (future Device backend concern; all targets still linear Buffer API);
  batched Charset VBO-style buffer (real rendering is immediate quads; API
  `print_buffered` matches librw semantics without global mutable state).

### Verification (render2)
Commands run on `/var/home/boris/Projects/worktrees/vine-city/exp-librw-render2`
with release `hivm`:
```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-render2
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-render2/run_tests.py   # 40/40 PASS, out/test_report.json ok=true
python3 vine-city/experiments/librw-render/run_tests.py    # 64/64 PASS (existing suite)
python3 vine-city/experiments/librw-render/run_bench.py    # byte-identical golden (verification=True)
python3 vine-city/experiments/librw-render/compare_infernus.py # existing Infernus/wheels checks
```
Render2 test evidence: `out/rgba_target.ppm` panels
`p1_a=128/p2_a=127/p3_a=114/p4_a=255` with RGB destination-alpha results
`(100,0,0)`, `(0,100,0)`, `(150,50,50)`, `(40,0,100)`; legacy RGB target word
`0x00C80000`.  Texture extras: border `(10,20,30)` outside / white inside;
LOD `compute_lod` 0/1 + nearest rounding; anisotropy direct `(191,0,64)` vs
isotropic `(255,0,0)` and rasterizer panel `left=(255,0,0)` vs `right=(223,0,32)`;
volume nearest/trilinear, cube 6-face selection, bind hooks, and RTT sample
alpha 200/128.  MatFX dual `(0,128,128)` additive and `(10,10,10)`
SRCCOLOR/ZERO; UV transform quadrant rendering; custom pipeline ID 3 resolves
MATFX with plugin id/data and renders `(0,128,128)`.  Visibility stats
`3/2/1/0`, `3/1/1/1`, `3/1/list2`; LOD switch green `(0,200,0)` at distance 5
threshold 4 and no switch at threshold 10; PPMs `visibility*.ppm`/`lod.ppm`.
Immediate: wide lines survive CULL_BACK/CULL_FRONT, sized points, winding cull
vs two-sided, im2d/im3d textured binding; font_ext exact 0 differing pixels vs
librw `vgafont.inc` for glyphs 128/200/254.  Existing canonical bench after
extension: golden byte-identical (`verification.ok=true`); latest run median
**226.6 ms/frame** (prior 189.4 ms), interactions_total 86.3M (prior 78.7M),
heap peak 126.3 MB — per-fragment added RGBA/MatFX/UV/aniso feature branches
cost ~20% in the cold canonical scene; a specialized fast-path for plain RGB
unt textured opaque draws is a next optimization (semantics unchanged).

### Open / next
- Add fast path (or pass-level specialized loops) for plain RGB/no-tex/no-blend
  draws to recover canonical bench overhead; optionally vector/batch immediate
  quads.
- Wire `#librw::scene`/core plugin data (MatFX dual/UVAnim/Collision/2dfx) into
  renderer pipeline registry; test on real TXD mip levels and cube/volume RTT
  scenarios; extend oracle corpus for skin >4 weights if a platform/format
  appears (currently not in librw GL3 PC path).

## Per-material MatFX / material-batch extension (`exp/librw-scene4`)

Renderer-owned MatFX/material-batch changes only (plus scene integration):
- `Material` now carries optional `matfx: Option[MatFX]` and `pipeline: Option[N32]` overrides (`.with_matfx`, `.without_matfx`, `.with_pipeline`); defaults `None` inherit `Atomic.matfx`/pipeline so all existing render/render2 tests and canonical golden output are unchanged. `MatFX` adds builders `.with_env_color`, `.with_use_mat_color`, `.with_apply_light`, `.with_fb_alpha`.
- `draw_geometry_into` resolves effective pipeline/MatFX per material batch: material overrides win over atomic fallback; explicit `MatFX::none()` disables bleed; skin pipeline + per-material MatFX runs both stages (combined skin+MatFX). No atomic splitting needed in scene.
- Env-map sampling uses perspective-correct env UV derivatives for mip LOD (`compute_lod`/`sample_texture`, `sample_texture_derivs` when env anisotropy > 1), matching GL3 stage-1 filtering. EnvColor formula corrected to `max(preMaterialLit, clamp) * envColor` (removed erroneous extra material-color multiply). GL3 `1-v` env flip was tested and rejected: oracle wheels MAE regressed 0.8856 -> 1.6147.
- Verification: `librw-render/run_tests.py` 64/64, `librw-render2/run_tests.py` 40/40, canonical bench golden byte-identical, scene `run.py` 84/84 with `per_material.vi` covering per-material env fields/dual/plain/UV/fbAlpha/envMatrix and combined skin+MatFX. Alternatives/rejected options are documented in `slop/LIBRW_SCENE.md` (fourth-wave section).

## Reproduce

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-render
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-render/run_tests.py
python3 vine-city/experiments/librw-render/run_bench.py
python3 vine-city/experiments/librw-render/compare_infernus.py
```
