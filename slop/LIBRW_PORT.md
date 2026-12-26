# LIBRW_PORT — Vine port of librw (active goal)

Status: **in progress** on integration branch `exp/librw-port` (base
`9f7f34a9`, branched from `exp/mesh-vine-tiled` handoff `eb139d3c`).
Goal from user: port librw to Vine using the established architecture
decisions, validate with librw as an oracle, continue until feature parity,
using subagents for separate subsystems.

Read `slop/HANDOFF.md` and `vine-city/librw/README.md` first. Library layout:
`vine-city/librw/librw.vi` + module directories (`base`, `stream`, `geometry`,
`clump`, `material`, `texture`, `raster`, `image`, `world`, `camera`, `light`,
`animation`, `plugins`, `render`, `immediate`).

## Active subsystem worktrees / branches

| Subsystem | Branch / worktree | Scope |
|---|---|---|
| Oracle harness | `exp/librw-oracle` / `.../exp-librw-oracle` | NULL-platform librw `librw_dump`, fixtures/comparison, GL3 offscreen render oracle feasibility; owns `vine-city/testbench/librw/**` |
| Core/data | `exp/librw-core` / `.../exp-librw-core` | `base`, `stream`, `geometry`, `clump`, `material`, `texture`, `raster`, `image`; DFF/TXD core objects/formats, image codecs |
| Render/Device | `exp/librw-render` / `.../exp-librw-render` | `render`, `immediate`; RW render states/material/lighting/clipping/pipelines/Device software backend/im2d/im3d/charset/primitives |
| Plugins/world/anim | `exp/librw-plugins` / `.../exp-librw-plugins` | `world`, `camera`, `light`, `animation`, `plugins`; WorldSector/camera/lights/Anim/HAnim/Skin/MatFX/UVAnim/UserData/geoplg/etc. |
| Kernel caps / IO | `exp/librw-caps` / `.../exp-librw-caps` | split `&IO` → `Asset`/`Display`/`Input` caps; ring buffers; inet async frame/next-frame wires; kernel minting boundary |

All branches start from skeleton `9f7f34a9` and own disjoint module paths;
integration happens by merging/cherry-picking into `exp/librw-port` and
resolving interfaces in `vine-city/librw`.

## Architecture constraints (must hold in all subsystems)

1. Inets are the async runtime; pending wires = futures. Frame timing/acquire
   waits must be unresolved wires resolved by events, not blocking host loops.
2. Capabilities: kernel/HIVM takes `&IO`, mints `Asset`/`Display`/`Input`/
   etc., and passes caps to Vine City/RenderWare. RenderWare never gets `&IO`.
3. Surface/display backend abstract enough to swap linear/tiled later; current
   linear Buffer is fine.
4. Blob/Shared use linear type ownership/Shared semantics; no VM atomic
   refcount hooks.
5. Vine assumes nothing about threads; 16 workers only for benchmark runs.
6. No hardware acceleration except memcpy/fill for Buffer; no host raster/
   fixed-function/GPU/raster-tile semantics in Rust host. All RW/raster logic
   in Vine.
7. Refs (`&T`) allowed; no cloneable mutable alias to shared mutable RW item
   (Buffer/Tile/etc.). No shared mutable state.
8. No process/domain model.
9. RenderWare is just a library.
10. Ring buffers for IO as needed, abstract so they can be revisited.

## Feature-parity matrix / integration checklist

Use this checklist as work lands; mark evidence under `vine-city/testbench/`
and topic notes.

- [x] **Core/base, streams, geometry/clump, TXD/raster/image** (merged
      `78ab90dd`, from `exp/librw-core` `c85a1c19`; `experiments/librw-port/run.py`
      passes, `verification.json ok=true`, incl. `oracle_compare: ok`):
      - base constants/IDs/errors/math (V2d/V3d/Quat/RGBA/Matrix/BBox/Sphere),
        plugin registry metadata;
      - bounds-checked stream header/find/list/string/extension/plugin hooks,
        chunk/plugin/byte writers;
      - DFF frames/LTM/NodeName, atomics, full geometry (multi-UV, prelit,
        morph targets, bounds, material list, BinMesh 32/16, native/legacy),
        materials, clump/preprocess helpers;
      - TXD D3D8/D3D9/GL3 native textures, all mip levels, DXT1-5/compressed
        and uncompressed/palette/lum/16-bit formats; uses librw RGB565
        expansion (`v*255/(31|63)`), matching oracle pixel hashes;
      - image TGA/BMP/PNG decoders/encoders; Infernus+wheels all mip hashes
        match librw oracle; synthetic TXD raster fixtures pass.
      Open: DFF/TXD/geometry/clump object **stream writers** not yet; light/
      camera object bodies skipped in core reader (plugins module has structs);
      PS2/Xbox native rasters not decoded; PNG interlace/APNG unsupported;
      16-bit PNG downscaled; DXT2/4 un-premultiply; exotic D3D9 depth/float/
      cube/volume formats. See `slop/LIBRW_CORE.md`.
- [ ] **World/camera/light**: WorldSector loading/streaming/culling, sector
      plugins/prelit, cameras/frustum/clear, ambient/dir/omni/spot lights.
- [x] **Render pipeline/Device + immediate/fonts subsystem ported** (merged
      `6f6e5a04`, from `exp/librw-render` `d6e4bdb6`; 64/64 checks in
      `experiments/librw-render/run_tests.py`): full render states (depth/
      z-bias/fog/cull/blend/alpha-test/stencil/shade/filter/addressing),
      mipmaps/filtering, 6-plane clipping, perspective UV, ambient/dir/point/
      spot Gouraud lighting/specular/prelit, default/Skin/MatFX env pipelines,
      software Device, im2d/im3d/VGA charset/primitives; canonical 192x144
      byte-identical; Infernus+wheels coverage matches; Infernus-only oracle
      IoU 0.9148/MAE 4.14. Open: destination alpha, compressed/cube/volume/
      RTT textures/anisotropy, per-fragment lighting/extra MatFX modes, world
      sector culling in renderer, tiled/parallel backend wiring; see
      `slop/LIBRW_RENDER.md` and `slop/LIBRW_INTEGRATION.md`.
- [x] **Plugins/animation subsystem ported** (merged `22106c78`, from
      `exp/librw-plugins` `dc91e078`; 97/97 tests pass in
      `experiments/librw-plugins/run.py`): World/WorldSector streaming/render
      ordering/culling/LOD hooks, Camera/light structs/stream + device hooks,
      Anim/HAnim/Skin/morph, plugin registry/stream, UserData, MatFX, UVAnim,
      BinMesh/NativeData/VertexFormat/Atomic+Material rights/Visibility/GTA
      plugins, `.col` collision parse/roundtrip/NodeName/ExtraColours/raw 2dfx.
      Open integration items: World sector binary stream uses documented
      Vine layout (librw has no sector stream; IDE/IPL text loading not yet
      ported), MatFX embedded textures raw till core texture reader, 2dfx/
      Breakable/Collision raw, native platform skin variants deferred,
      camera platform matrices and polygon scanner exact raster edge details,
      renderer pipeline/world wiring with core modules. See
      `slop/LIBRW_PLUGINS.md`.
- [x] **Capabilities/IO** (merged `14e59b51`, from `exp/librw-caps`
      `4b43a3c8`): Asset/Display/Input(Keyboard/Mouse) split, generic
      Ring<T>, ring-buffer overrun policies, Clock tick/next_frame via
      split linear Promise resolver/awaiter using unresolved output wires
      (no IVM changes), linear capability stale/generation checks; kernel
      takes `&IO` (`vine-city/kernel/kernel.vi`) and passes caps to consumer
      with no `&IO`. Evidence: `librw-caps/run_tests.sh` all checks pass;
      11 host tests pass. Open: Asset reads/legacy `present_async` remain
      sync/old path; optional future split of Clock ticker/frame caps.
- [x] **Oracle harness brought up** (merged `b458a59a`, from
      `exp/librw-oracle` `e9cd247f`):
      - NULL-platform librw C++ `librw_dump` (frames/local+LTM hashes, atomics,
        geometry arrays/hashes, mesh splits, materials, plugins, raw extension
        chunks, TXD metadata/mip data/decoded hashes);
      - `compare.py` + fixtures: Infernus+wheels structural checks all match
        existing Vine parser; TXD metadata/mips match; DXT3 pixel hashes match;
        DXT1 pixel hashes differ max 1 channel because librw uses
        `v*255/(31|63)` expansion vs Vine bit replication (action: adopt
        librw formula for parity);
      - GL3 offscreen render oracle works headless via SDL2 offscreen + Mesa
        llvmpipe (`render_capture`; Infernus front34 320x240 fixture;
        deterministic) — agent found vendored reVC SDL2 headers/lib;
      - borrows existing parser dump harness; latent Vine vicious-circle
        warning in dump harness noted in `slop/ORACLE.md`.
- [ ] **Full parity evidence** remaining: run oracle compares against the new
      Vine librw port modules (not only old mesh parser) across Infernus +
      wheels + extracted VC corpus; add GL3 render comparisons/scenarios for
      states/lighting/alpha/MatFX/skin/world/im2d; canonical 192x144 scene
      compare; regression runner in `vine-city/testbench/librw`.

## Known oracle notes

- Existing `vine-city/testbench/` is a Python golden 192×144 flat scene, not
  a librw oracle; `testbench/reference/infernus` is Python parser/renderer.
- librw Linux supports `NULL` (no renderer; data/objects/oracle parsing) and
  `GL3` (GLFW/SDL2/SDL3 + OpenGL≥2.1/ES2); D3D9 is Windows-only. Current shell
  has g++/make but no cmake and likely no GL/SDL dev headers; NULL-platform
  C++ harness can be built directly. GL3 headless oracle needs deps or
  vendored/available GL context; document exact blockers.
- librw itself is partial; use it as behavioral/asset-semantics oracle, not
  absolute ground truth for pixel-exact GPU output.


## Status after third wave

All subsystem checklist items are implemented and merged; integration gate
14/14 suites pass and oracle parity evidence is recorded in
`slop/ORACLE_PARITY_STATUS.md` / `experiments/librw-oracle/results/`.  See
`slop/LIBRW_INTEGRATION.md` for final merged commits and remaining documented
platform/native-format, mixed-material MatFX, full-city and game-side systems.


## FINAL STATUS

Port complete on `exp/librw-port`; final integration gate 15/15 suites pass,
oracle data 5250/5250 + 27917/27917, scene parity 11/11 (17 GL3 fixtures).
See `slop/LIBRW_PARITY_STATUS.md` for final evidence, commit map and documented
remaining game-side/reference limitations.
