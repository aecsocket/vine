# librw-world — GTA VC IMG/IDE/IPL world pipeline

Vine library modules under `vine-city/librw/gta/` provide:
- IMG v1 reader over a generic random-access `ByteSource` provider (chunked
  streaming; `#librw::gta::img::buffer_source` for Buffers, external
  `asset_source.vi` impl for kernel `Asset` capability);
- IDE/IPL/DAT text parsers (`text`, `ide`, `ipl`, `dat`);
- placement/transform, VC 80×80 sector grid, shared fast TXD/model cache,
  LOD/draw-distance/occlusion/frustum culling, shared-geometry instanced
  world assembly + render helper and stats JSON (`world`, `texture_fast`).

No `&IO`, host paths, `from_file` or `Asset` coupling appears in the library;
the experiment (kernel `Asset` cap -> `ByteSource`) plugs in outside it.
See `slop/LIBRW_WORLD.md` for API, decisions, alternatives and limitations.

## Files
- `tests.vi` — synthetic IMG/IDE/IPL/DAT + cull-zone/occlusion/stream-option
  unit tests.
- `parse_vc.vi` — real VC manifest/default/littleha parsing + IMG v1
  directory/extraction samples (Infernus, Admiral, Banshee, Player, world
  DFF/TXD) through kernel `Asset` streaming (never loads 313 MiB img whole).
- `bench_world.vi` — legacy Atomic-per-placement vs instanced shared-geometry
  parity/benchmark on the 3-placement curated cluster (geometry copies vs 0,
  byte-identical 320×240 PPMs).
- `render_scene.vi` — real larger littleha exterior sector: 666 placements
  queried, instanced streaming around a 640×360 camera with 54 drawn
  placements / 61 instances / 31 models / 19 TXDs / 5.5 MB IMG streamed,
  fast DXT world textures, LOD skip + strict draw-distance + frustum culling,
  cull-zone/occlusion metadata, to `out/scene_littleha.ppm` and
  `out/scene_stats.json` (Vine stats + host wall timing injected by `run.py`).
- `asset_source.vi` — experiment-side `ByteSource[Asset]` adapter.
- `run.py` / `verify.py` — run all scripts with stage timings, write logs/out,
  verify boundary, parses, independent Python IMG oracle for 12 samples,
  large-scene stats/cache/culling/draw counts, nonblank PPM/stats, golden
  deterministic PPM SHA-256 and legacy-vs-instanced benchmark parity.
- `out/` — logs, PPMs, stats JSON, timings, verification JSON.

## Reproduce
```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-world/run.py
```

Latest evidence:
- Synthetic tests all pass (incl cull-zone/occlusion/stream options); real
  `gta_vc.dat` 71 directives (31 IDE/36 IPL), IDE 845 models, littleha IPL 666
  instances, 103 nonempty sectors, 666 placements resolved, 12 IMG sample
  extracts match independent Python oracle (bytes, magic 0x10/0x16, FNV-1a32).
- Larger exterior render: 54 drawn placements / 61 instances / 31 unique
  models / 33 unique geometries, 19 TXDs loaded (26 reused), 45 models loaded
  (55 reused), 64 IMG reads = 5,541,888 bytes streamed; 13,092 triangles;
  640×360 PPM nonblank 141,078 pixels / 55,476 unique colors with recorded
  SHA-256.
- Geometry sharing benchmark: legacy path 3/3 geometry copies, instanced path
  0 copies/3 avoided, identical triangles/pixels and byte-identical PPM.
- Fast DXT world texture decode: 211 textures / 570,782 block texels,
  0 fallbacks; final scene run wall 79.3 s host (load 49.6 s, render 28.7 s).

Limitations: larger sector is still one exterior littleha camera (not full
city); no collision/dynamic cars/peds/scripts/timecycle/weather; texture fast
path is quarter-resolution block LOD (full reference path retained via
`cache_new_full_textures`); simple LOD heuristic + optional coarse occlusion
box segment test, not reVC screen-space occlusion; IMG v1 only (`gta3.img`,
not audio `cuts.img` IMG v2/ANPK); assembly/render remain single-threaded.
Details/open work in `slop/LIBRW_WORLD.md`.

## 720p renders (1280×720)

Artifacts in `screenshots_720p/` (PNG previews + PPM captures + exterior stats):
- `littleha_exterior_720p.png` — 54 drawn placements, 61 instances, 33
  shared geometries, 13,092 triangles from real warm-up littleha IDE/IPL/IMG.
- `lh_haiblockc1_720p.png`, `gf_clubhouse1_720p.png` — real VC buildings
  rendered through `#librw::scene` (full mip decode).

Reproduce exterior:
```sh
./target/release/hivm vine-city/experiments/librw-world/render_720p_world.vi \
  --lib vine-city/librw --lib hivm/hivm --lib vine-city/kernel \
  --lib provider=vine-city/experiments/librw-world/asset_source.vi --headless
```
Building close-ups (extract archive entries to temp first):
```sh
python3 vine-city/testbench/img_archive.py --out-dir /tmp/opencode/librw_corpus/720p \
  --extract lh_haiblockc1.dff --extract lh_haiblockc1.txd \
  --extract gf_clubhouse1.dff --extract golf_clubhouse1.txd
./target/release/hivm vine-city/experiments/librw-world/render_720p_buildings.vi \
  --lib vine-city/librw --lib hivm/hivm --headless
```
Convert PPM to PNG with ImageMagick if desired (`magick x.ppm x.png`).
