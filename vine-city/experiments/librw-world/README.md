# librw-world — GTA VC IMG/IDE/IPL world pipeline

Vine library modules under `vine-city/librw/gta/` provide:
- IMG v1 reader over a generic random-access `ByteSource` provider (chunked
  streaming; `#librw::gta::img::buffer_source` for Buffers, external
  `asset_source.vi` impl for kernel `Asset` capability);
- IDE/IPL/DAT text parsers (`text`, `ide`, `ipl`, `dat`);
- placement/transform, VC 80×80 sector grid, shared TXD/model cache,
  stream-distance/frustum culling, visible-world render helper and stats JSON
  (`world`).

No `&IO`, host paths, `from_file` or `Asset` coupling appears in the library;
the experiment (kernel `Asset` cap -> `ByteSource`) plugs in outside it.
See `slop/LIBRW_WORLD.md` for API, decisions, alternatives and limitations.

## Files
- `tests.vi` — synthetic IMG/IDE/IPL/DAT unit tests.
- `parse_vc.vi` — real VC manifest/default/littleha parsing + IMG v1
  directory/extraction samples (Infernus, Admiral, Banshee, Player, world
  DFF/TXD) through kernel `Asset` streaming (never loads 313 MiB img whole).
- `render_scene.vi` — real littleha exterior scene: 3 curated IPL placements
  (havanahouse02, havanahouse10 sharing `lithahouse.txd` + miamiland176 ground),
  `#librw::scene` loaders, visibility-filtered render to 320×240 PPM and
  `out/scene_stats.json`.
- `asset_source.vi` — experiment-side `ByteSource[Asset]` adapter.
- `run.py` / `verify.py` — run all scripts, write logs/out, verify boundary,
  parses, independent Python IMG oracle for 12 samples, nonblank PPM/stats.
- `out/` — logs, `scene_littleha.ppm`, `scene_stats.json`,
  `verification.json` (30/30 checks pass).

## Reproduce
```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-world/run.py
```

Latest evidence:
- Synthetic tests all pass; real `gta_vc.dat` 71 directives (31 IDE/36 IPL),
  IDE 845 models, littleha IPL 666 instances, 103 nonempty sectors, 666
  placements resolved, 12 IMG sample extracts match independent Python oracle
  (bytes, magic 0x10/0x16, FNV-1a32).
- Scene render: 3 placements/atomics, 718 triangles, 2 shared TXDs, 5 IMG
  reads = 755,712 bytes streamed; 320×240 PPM nonblank 4611 pixels / 3088
  unique colors / bbox `[90,106,319,180]`; `VERIFY ok=true 30/30`.

Limitations: curated 3-placement scene (not full city); no LOD switching,
collision/CULL zones/occlusion, dynamic cars/peds, async/parallel streaming;
geometry is copied per placement because renderer `Atomic` owns `Geometry`;
software TXD decode is slow (~43 s for the scene); IMG v1 only (`gta3.img`,
not audio `cuts.img` IMG v2/ANPK).  Details/open work in
`slop/LIBRW_WORLD.md`.
