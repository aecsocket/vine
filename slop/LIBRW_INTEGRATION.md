# LIBRW_INTEGRATION — merged subsystems, gaps and parity plan

Status: all five first-wave subsystem branches merged into `exp/librw-port`;
core↔plugins wiring + DFF/TXD writers are tracked in `slop/LIBRW_WIRE.md`.
- core/data `78ab90dd` (`exp/librw-core` `c85a1c19`)
- renderer/immediate `6f6e5a04` (`exp/librw-render` `d6e4bdb6`)
- plugins/world/animation `22106c78` (`exp/librw-plugins` `dc91e078`)
- kernel caps/IO `14e59b51` (`exp/librw-caps` `4b43a3c8`)
- oracle/testbench `b458a59a` (`exp/librw-oracle` `e9cd247f`)

Current evidence:
- `python3 vine-city/experiments/librw-port/run.py` — core/DFF/TXD/image/oracle checks pass (`verification.json ok=true`, `oracle_compare: ok`).
- `python3 vine-city/experiments/librw-render/run_tests.py` — 64/64 checks pass; canonical 192x144 byte-identical; Infernus-wheels render coverage matches old screenshot; Infernus-only vs librw GL3 oracle IoU 0.9148, MAE 4.14/channel.
- `python3 vine-city/experiments/librw-render2/run_tests.py` — 40/40 new parity checks pass (RGBA dest alpha, border/aniso/LOD, cube/volume/RTT, MatFX dual/UV, pipeline registry, visibility/LOD culling, immediate widths/two-sided/binding, extended VGA glyphs exact). Canonical bench still golden byte-identical (latest median 226.6 ms/frame, ~20% slower from newly added per-fragment feature branches; fast-path noted).
- `python3 vine-city/experiments/librw-plugins/run.py` — 97/97 tests pass.
- `./vine-city/experiments/librw-caps/run_tests.sh` — all checks pass; `cargo test -p hivm -p ivm --release` passes.
- Oracle: `vine-city/testbench/librw/` NULL dump + GL3 headless capture works.

## Current gaps / duplicates to resolve

1. **Core and renderer are not wired together.** `experiments/librw-render/infernus.vi` still imports the old `mesh_lib` (`parse_txd/parse_dff/decode_texture`) and manually converts to `render::*` types. It does not use `#librw::texture`, `#librw::clump`, `#librw::geometry`, `#librw::material`, `#librw::raster`. Need a `librw/scene` (or equivalent) that loads core Clump/TexDictionary, decodes all real TXD mip levels to `render::Texture`, maps materials/textures/mesh batches, and draws with `render::Device`.
   - **[done, `exp/librw-scene`]** `#librw::scene` (`vine-city/librw/scene/`) loads core TXD/Clump/Material/camera/light/MatFX, decodes all real TXD mips, applies reVC vehicle preprocessing/wheels, converts `render::Geometry/Material/Texture`, draws via `render::Device` and exports PPM; experiment `experiments/librw-scene/` renders Infernus+wheels at 320x240 with no `mesh_lib` import (43/43 checks), multi-asset smoke passes, metadata/mips match lib rw oracle. Details/limitations/alternatives: `slop/LIBRW_SCENE.md`.
2. **Plugins are not wired into core stream/readers.** Core currently retains raw `PluginChunk`s on frames/atomics/geometries/materials/textures/clumps; `plugins/*` has typed parsers/writers for NodeName, BinMesh, MatFX, UVAnim, UserData, Skin, HAnim, ExtraColours, geoplg/native/vertexfmt, rights, GTA plugins. Need plugin read/write hooks or adapter layer invoked by core, with runtime structs shared/linked for renderer (Skin/MatFX/UVAnim/HAnim).
   - Core's `BinMesh PLG` already parsed internally; ensure it maps to geometry meshes/material batches instead of duplicate triangles.
   - MatFX embedded textures are raw ranges in plugins; wire to core Texture/TXD or embedded texture read.
   - Renderer has `render::Skin`/`render::MatFX` structs separate from `plugins/animation/skin`/`matfx`; render2 added dual/UV-transform fields + pipeline registry (IDs/plugin data), but conversion from core plugin `MatFXMaterial`/Skin to renderer structs still belongs to scene/core integration.
3. **Missing core writers**: DFF/geometry/clump/material/texture/TXD object stream writers (low-level chunk/stream writers exist). Needed for roundtrip parity/oracle write comparison and tooling.
4. **Core object gaps**: light/camera DFF objects currently skipped/recorded frame ids in core Clump; should construct/provoke plugins camera/light structs. PS2/Xbox native raster/instance layouts not decoded; DXT2/4 un-premultiply; exotic D3D9 depth/float/cube/volume raster formats; PNG interlace/APNG/16-bit precision. Plugin World has Vine-defined sector chunk layout because librw lacks sector stream and VC uses IDE/IPL text; IDE/IPL + GTA world streaming not ported.
5. **Renderer gaps** (render2 `exp/librw-render2` closed several; see `LIBRW_RENDER.md`):
   - **Fixed render2**: RGBA target/destination alpha via `Device.with_rgba_target` (legacy RGB888 default/export preserved).
   - **Fixed render2**: border color, LOD helpers + anisotropy (software taps), cube/volume/RTT representations/bind/samplers, `Texture::from_rgba_target`; compressed/platform native upload formats remain documented unsupported in renderer (handled in raster/texture decode).
   - **Partially fixed render2**: MatFX env + dual texture blend factors + base/dual UV transforms + generic `PipelineRegistry` data/plugin descriptors; per-fragment lighting still absent (per-vertex GL3 parity/optional specular); skin 4-weight is librw GL3 parity (documented); bump/UVAnim playback remains plugin/scene decode hook.
   - **Fixed render2**: `VisibilityFilter`/`WorldLod`/`draw_world_visible` frustum/distance/list culling + LOD geometry selection/stats (caller maps world visibility/order arrays); no direct world module dependency/streaming.
   - **Extended render2**: im2d/im3d line widths, point sizes, two-sided lines/points/triangles, textured binding; Charset all 256 VGA glyphs verified against librw vgafont; still single-threaded per draw call over linear targets (64x64 tiling not wired into renderer yet).
   - mip levels in legacy `infernus.vi` still generated by `texture_with_mipmaps` rather than real TXD mip chain; `#librw::scene` integration should decode all TXD mip levels.
6. **Capabilities/IO integration** (merged `16909654` from `exp/librw-caps2`
   `5bcade7d`): kernel mints Asset/Display/Input/Clock/Promise caps; RW
   `#librw::caps` provides Asset chunked linear-Buffer reader, Display/Surface
   present adapter, Clock next_frame wire adapter, abstract Keyboard ring
   consumer. `experiments/librw-caps-scene` loads Infernus DFF/TXD through
   Asset cap (no &IO in consumer), core-parses, renders 2 clock-gated frames
   (RE viewer-style minimal bridge), consumes input ring, presents via
   Display cap; 17/17 checks pass incl boundary lint (no raw IO/host
   from_file in library) and negative linear/policy tests. Remaining: wire
   shared `librw/scene` full loader through Asset cap; legacy Display present
   completion still sync token; bulk Buffer→Surface upload; no audio/ring
   beyond abstract input; synthetic input events.
7. **Oracle coverage**:
   - Oracle data compare currently uses old `mesh_lib` exporter (`run_vine_parser_dump.py`); update/additional exporter to compare `#librw` core dump directly (core agent already has `oracle_compare: ok` in experiment result using fixtures; formalize as testbench contract).
   - GL3 render oracle currently single Infernus DFF/TXD without wheels; add flags for wheels/secondary DFF-TXD pair, corrected preprocessing, camera/scene matrix, and scenario fixtures for states/lighting/alpha/mips/MatFX/skin/world/im2d; add stable tolerance metrics.
   - Extract more VC corpus from `gta3.img` (vehicles, skinned peds, world/txd, MatFX/UVAnim/2dfx) using `testbench/img_archive.py`; automate oracle dumps/compare in CI script.
8. **Feature parity matrix**: all subsystem items are implemented individually but not yet end-to-end; definition of done should be a `librw-port` demo/test suite that loads core assets/plugins and renders through renderer using capabilities and matches oracle across corpus/scenarios.

## Next parallel work packages

- **W1 core↔plugins integration**: plugin hooks in core stream; shared runtime structs for Skin/HAnim/MatFX/UVAnim/UserData/2dfx; core writers; camera/light stream objects.
- **W2 core↔renderer scene integration**: `vine-city/librw/scene/scene.vi` (or similar) load core TXD+DFF (with wheels/preprocessing), decode actual mip chains, map BinMesh/material batches, plugin pipelines, render via Device; compare to oracle (with wheels/multi-pair).
- **W3 renderer parity**: destination alpha/RGBA target, real mip selection, compressed/cube/volume/RTT/anisotropy if needed, world-sector visibility/culling/LOD, pipeline callback registry, im2d/im3d/charset gaps, tiled/parallel integration with abstraction.
- **W4 oracle/testbench expansion**: new-port dump comparison, multi-pair/GL3 scenario capture and comparison runner, VC corpus extraction/fixtures, canonical scene in library test; keep evidence artifacts.
- **W5 capabilities integration**: Asset cap-backed stream/file loader for RW library, Display cap present from Device target, Clock promise frame loop; kernel mints caps; no `&IO` in RW modules.

## Integration regression gate

`python3 vine-city/testbench/run_librw_port_tests.py` runs all current
subsystem test entrypoints (core/oracle compare, renderer, plugins, caps,
canonical bench) and writes `vine-city/testbench/librw_port_test_report.json`.

Initial merged-baseline result: **all pass** (`ok: true`; core 28.83s,
render 2.46s, plugins 1.60s, caps 0.99s, canonical bench 1.95s).
