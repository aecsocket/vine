# LIBRW_COVERAGE — librw source-to-Vine port map

Reference: `vine-city/references/librw/src` (~12.6k lines C++ core/backends).
Mapping of every library source file to Vine modules and test/oracle evidence.
(Status final: fourth-wave merged; integration gate 15/15 suites pass; oracle data 5250+27917 checks and scene parity 11/11 targets pass. See `slop/LIBRW_PARITY_STATUS.md` for final audit and documented librw-reference/game-side limitations.)

| librw source | Vine port module(s) | Evidence / status |
|---|---|---|
| `base.cpp`, `error.cpp` | `librw/base/base.vi`, `librw/engine/**` (W3) | Core tests (`experiments/librw-port`); engine/API agent adding lifecycle/error facade |
| `plg.cpp` | `librw/plugins/registry.vi`, `librw/base` | Plugins tests 97/97; wire tests 89/89 |
| `userdata.cpp` | `librw/plugins/userdata.vi` | Plugins tests; wire plugin roundtrip |
| `frame.cpp`, `clump.cpp` | `librw/clump/clump.vi`, `librw/stream` | Oracle: frames/LTM/NodeName/atomics match on Infernus+wheels+corpus |
| `geometry.cpp` (Geometry/Material/MaterialList) | `librw/geometry/geometry.vi`, `librw/material/material.vi` | Oracle geometry/material/mesh hashes match; writers + oracle loads written DFF/TXD |
| `geometry.cpp` BinMesh + `geoplg.cpp` | `librw/plugins/geoplg.vi`, `librw/geometry/geometry.vi`, `librw/plugins/wire.vi` | BinMesh/Skin/MatFX/UVAnim/VertexFormat/NativeData parsed/resolved; oracle parity |
| `tristrip.cpp` | `librw/geometry/geometry.vi` (core2) | `build_tristrips`/winding/verify + C++ oracle diff (12 synthetic + 4 real meshes) pass |
| `world.cpp` | `librw/world/world.vi`; `librw/gta/{img,ide,ipl,dat,world,text}.vi` | World/sector/culling/LOD hooks; GTA IMG/IDE/IPL parsers + real littleha cluster render, 30/30 tests |
| `camera.cpp` | `librw/camera/camera.vi`, `librw/scene/rwparse.vi` | Camera stream/frustum/device hooks; scene parses camera chunks |
| `light.cpp` | `librw/light/light.vi`, `librw/scene/rwparse.vi` | Light stream/renderer hooks; scene parses lights/defaults |
| `pipeline.cpp`, `render.cpp`, `rwrender.h` | `librw/render/render.vi`, `librw/engine/**` (W3) | Renderer tests 64/64 + render2 40/40; canonical bench byte-identical; engine facade in progress |
| `raster.cpp` | `librw/raster/raster.vi`, `librw/texture/texture.vi` | Oracle TXD/mip hashes match; DXT1 librw RGB565 expansion parity; core2 closing PS2/Xbox/etc |
| `texture.cpp` | `librw/texture/texture.vi` | Oracle metadata + all mip levels match; writers roundtrip; oracle loads written TXD |
| `image.cpp`, `bmp.cpp`, `tga.cpp`, `png.cpp` | `librw/image/image.vi` | TGA/BMP/PNG decode/encode tests vs Pillow; VC player.bmp hash match; core2 closing interlace/16-bit/mask/quantize gaps |
| `anim.cpp`, `hanim.cpp`, `skin.cpp` | `librw/animation/{anim,hanim,skin,morph}.vi`, `librw/scene/rig.vi` | Plugins tests + oracle Skin/HAnim inventory; scene3 wires rigs/palettes/skin animation (player 24-bone test) |
| `matfx.cpp`, `uvanim.cpp` | `librw/plugins/{matfx,uvanim}.vi`, `librw/render` MatFX, `librw/scene` | MatFX envmap byte-exact payload/oracle; renderer env+dual+UV hooks; scene3 wiring scene materials/UVAnim in progress |
| `prim.cpp` | `librw/immediate/immediate.vi` | Box/sphere/cylinder/plane tests pass |
| `charset.cpp`, `vgafont.inc` | `librw/immediate/{immediate,vgafont}.vi` | ASCII + all 256 VGA glyphs match librw vgafont pixel-exact; im2d/im3d tests |
| `engine.cpp`, `rwengine.h` | `librw/engine/**` | Engine/Driver/Device/Pipeline/plugin lifecycle facade 61/61 checks; canonical byte-identical; scene facade parity |
| backends `gl/*` | Vine software `librw/render` + `librw/immediate`; GL3 oracle harness | Renderer parity tests + oracle GL3 fixtures; scene/scene3 parity comparing to GL3 |
| backends `d3d/*` | `librw/raster` formats + core2 native format parity | D3D8/D3D9 header/raster decode; core2 improving DXT2/4/Xbox |
| backends `ps2/*` | `librw/raster`/`texture` (core2) | PSMCT32/24/16S, PSMT8/4/CSM1/alpha decode + GL3/D3D9/Xbox formats; remaining PSMZ/depth writers/etc documented |
| `tools/*` examples/viewers | Not library; canonical scene + oracle tools replace | `testbench/librw`, `testbench/scene.json`, oracle render_capture |

## Oracle / parity evidence

- Data: `experiments/librw-oracle/results/parity_report.json` — Infernus+wheels
  **3673/3673**, corpus 16 assets **20317/20317** checks match (0 mismatches).
- Render: 7 deterministic GL3 fixtures (Infernus raw, corrected wheels,
  synthetic alpha/lighting/fog/mip/im2d+charset); corrected wheels coverage
  IoU 1.0 vs Vine render; body-only raw-vs-filtered known diff documented.
- Integration gate: `vine-city/testbench/run_librw_port_tests.py` includes
  core/wire/scene/render/render2/plugins/caps/caps_scene/canonical_bench.

## Known remaining parity items (being addressed / documented)

1. Third-wave agent tasks above (core2 format/tristrip, scene plugin/skin/anim/UVAnim, caps full scene, engine facade, oracle scene parity, GTA IDE/IPL/IMG world).
2. Native/platform-specific formats if not fully matched by core2; exact librw error strings/semantics may differ where Vine uses Result errors.
3. GL3 vs software rasterizer per-pixel differences (filtering/shading/alpha/mip) remain tolerance-based; intentional software architecture is Vine rasterizer, not GL3.
4. GTA game-side systems beyond librw (2dfx/particles/water/weather/HUD/game logic) are outside librw library parity and tracked separately in `LIBRW_INTEGRATION.md`.
