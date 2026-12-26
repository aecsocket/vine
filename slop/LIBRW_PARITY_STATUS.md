# LIBRW_PARITY_STATUS — final port / oracle parity audit

Branch: **`exp/librw-port`** (worktree
`/var/home/boris/Projects/worktrees/vine-city/exp-librw-port`).
All four waves merged; integration gate **15/15 suites PASS**, full oracle
parity (`librw` reference vs Vine port, incl 26-asset VC corpus and 11 scene
renders) **PASS, 0 mismatches**.

## Merged branch history (abridged)

First wave: skeleton/core/data `78ab90dd`, renderer/immediate `6f6e5a04`,
plugins/world/animation `22106c78`, kernel caps/IO `14e59b51`, oracle harness
`b458a59a`, first integration fixes/gate `c58abe3b`/`d68e6857`.
Second wave: render2 `5cfc799d`, wire `4bf1c812`, scene `d8c30034` +
`036996ba`, oracle2 `5056828e`, caps3 `16909654`; baseline gate `c9809e44`/
`5b082b10`/`fd48cb6e`.
Third wave: caps3 full scene `eed76055`, engine `4251e78e`, oracle3
`a7045db6`, world `ffbdc570`, scene3 `3c2953db`, core2 `b7b3fd16`.
Fourth wave: scene4 per-material MatFX `ab38e4bf`, world2 instanced
world `3bf9f3f9`, oracle4 corpus render parity `18a9ab52`, core3 native
formats `16242bac`. Final gate/oracle evidence commit follows this file.

## Final integration gate (`python3 vine-city/testbench/run_librw_port_tests.py`)

**15/15 PASS**, report `vine-city/testbench/librw_port_test_report.json ok=true`:
`core`, `core2`, `core3`, `wire`, `scene`, `render`, `render2`, `plugins`,
`caps`, `caps_scene`, `engine`, `world`, `oracle_data`, `oracle_scene`,
`canonical_bench`.
- Engine canonical 192×144 byte-identical golden (`golden.ppm`, checksum
  `2389332045`); 61/61 facade checks.
- caps-scene: full `#librw::scene` Infernus+wheels through Asset/Display/
  Clock/Input caps, no `&IO`; RGB/RGBA outputs byte-identical to direct scene
  reference checksum `2384160057`; 26/26 checks.
- Scene: 84/84 checks (per-material MatFX/UVAnim/dual, Skin/HAnim,
  old/legacy skin, lights/cameras, BinMesh fallback, player skin animation).
- Core/core2/core3/wire/plugins: Infernus/wheels + 26-asset corpus parse,
  writers, plugins, tristrips, PS2/Xbox/GL3/D3D9 raster decode/write,
  native instance decode, PNG/image helpers/oracle diffs.
- World: 42/42 checks; 666 littleha placements/103 sectors, 54 drawn
  placements, 61 instances, 31 unique models, 33 shared geometries, 0
  geometry copies, 13,092 tris at 640×360; deterministic SHA-256
  `b855e2db…f12c8e`; legacy-vs-instanced byte-identical.
- Oracle data (`run_parity.py --skip-build --skip-render`, final):
  - Infernus+wheels **5250/5250** checks, 0 mismatches.
  - Corpus 26 assets (14 TXD + 12 clump) **27917/27917** checks, 0 mismatches.
  - 17 deterministic GL3 fixtures captured (raw/filtered vehicles,
    skinned peds, world buildings, MatFX env, synthetic alpha/lighting/fog/
    mip/im2d+charset).
  - Scene parity 11/11 ok:
    - Infernus wheels IoU 1.0 / MAE 0.8753 / pct>8 4.543
    - Infernus body-only raw-vs-filtered IoU 0.9148 / MAE 4.7881 (known diff)
    - admiral filtered/raw IoU 1.0, MAE 0.7926 / 0.2976
    - banshee filtered/raw IoU 1.0, MAE 0.2171 / 0.1496
    - player/wmyri skinned IoU 0.9973 / 0.9979, MAE 0.0945 / 0.0725
    - lh_haiblockc1 IoU 1.0 / MAE 2.4939
    - gf_clubhouse1 IoU 1.0 / MAE 7.8485
    - LODbuildws07 IoU 1.0 (missing/dummy texture color known diff)
    - scene metadata 10/10 + per-asset 8/8 or 9/9.

## Source coverage

`slop/LIBRW_COVERAGE.md` maps every `librw/src/*.cpp` file to Vine modules
and evidence.  Architecture decisions from `slop/HANDOFF.md` are preserved:
inequality-free linear ownership/no shared mutable aliasing/no VM atomic
refcounts; RenderWare is a Vine library with kernel-minted capabilities;
inet async wires for frame timing; generic linear Buffer/Blob host memory
(memcpy/fill only accelerated); no process/thread assumptions; ring buffers
abstract.

## Remaining documented limitations (match or extend librw)

- GL3 vs Vine software rasterizer pixel differences are tolerance-based
  (llvmpipe shading/filtering/mip/blending); coverage/IoU are exact or near-
  exact; soft rasterizer intentionally does not copy GL3 fixed-function quirks.
- `LODbuildws07` missing textures: librw GL3 draws dummy black materials;
  Vine preserves unresolved refs and draws fallback material colors.
- PS2 native instance conversion needs VU1/PDS pipeline/DMA fixups (metadata
  retained; librw reference limitation). PS2 PSMZ/depth/C555 etc and oldstyle
  multi-level >0 reject with retained metadata, matching/documented reference
  limits. Xbox uncompressed writer→reader asymmetry and D3D9
  depth/float/cube/volume rejection follow reference limitations.
- PNG 16-bit precision/APNG extra frames remain out of 8-bit canonical scope;
  `decode_png_librw` matches librw reference quirks.
- `librw` itself has no World sector binary stream; GTA world loading uses
  VC IMG v1/IDE/IPL/DAT (done, curated littleha cluster/large sector render);
  full game streaming/water/sky/weather/collision/post-FX and reVC game logic
  are beyond the RenderWare library port.
- Renderer performance: canonical bench ~226 ms/frame (added feature branches
  cost ~20% vs early 189 ms); 64×64 tiling/parallel backend exists in
  `exp/mesh-vine-tiled` and is not yet wired into `#librw::render`.
- Final branch `exp/librw-port` is unmerged into main `vine-city`; commit
  history and artifacts are on this branch. `vine-city/references/` remains
  untracked/never committed.

## Reproduce final evidence

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-librw-port
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/testbench/run_librw_port_tests.py
python3 vine-city/testbench/librw/run_parity.py --skip-build --skip-render
```
