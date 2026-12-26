# librw world/camera/light/animation/plugin tests

This experiment exercises the Vine port of librw's non-core subsystems:

- `vine-city/librw/world/world.vi` — `World` / `WorldSector`, sector grid,
  binary world/sector streaming (`ID_WORLD`, `ID_ATOMICSECT`, `ID_PLANESECT`,
  world `ID_EXTENSION`), add/remove for clumps/atomics/lights/cameras, light
  enumeration, frustum culling, sector polygon scan, LOD decisions and render
  ordering hooks.
- `vine-city/librw/camera/camera.vi` — view/projection matrix, frustum
  corners/planes/bbox tests, FOV, stream IO, and a generic camera-device
  command queue (`beginUpdate`, `endUpdate`, `clear`, `showRaster`,
  `setViewMatrix`).
- `vine-city/librw/light/light.vi` — ambient/directional/point/spot/soft-spot
  lights, stream IO, cone/inner-cone metadata and renderer lighting hooks.
- `vine-city/librw/animation/` — `Anim` database/streams/interpolator,
  `HAnim` hierarchy/plugin payload, `Skin` new/old/legacy streams and bone
  palette, morph target helpers.
- `vine-city/librw/plugins/` — plugin registry, byte stream helpers, UserData,
  MatFX, UVAnim, BinMesh/NativeData/VertexFormat, GTA `.col` collision model,
  NodeName, ExtraVertColour, raw 2dfx/Breakable/CollisionModel blobs,
  Visibility plugins, Atomic/Material rights.

## Run

From the repository root:

```sh
python3 vine-city/experiments/librw-plugins/run.py
```

The runner uses `./target/release/hivm` if present, otherwise builds it. You
can pass `--bin /path/to/hivm` to reuse an existing build.

Equivalent direct command:

```sh
./target/release/hivm vine-city/experiments/librw-plugins/main.vi \
  --lib hivm/hivm --lib vine-city/librw --headless
```

`main.vi` synthesizes plugin/animation/skin/collision/world streams using the
generic host `Buffer`/`ByteWriter`, and also checks real read-only reference
assets when available:

- `vine-city/references/gtavc/extracted/infernus.dff` (NodeName, 12 BinMesh
  chunks, MatFX env-map material payload parse + byte-exact roundtrip)
- `vine-city/references/gtavc/models/generic/wheels.DFF` (NodeName + 20
  BinMesh chunks)
- `infernus.txd`, `wheels.TXD` (dictionary header accessibility)
- `models/coll/vehicles.col`, `models/coll/weapons.col` (VC PC float-vertex
  collision model parse + single-entry write/read roundtrip)

Asset tests print `SKIP ...` if the git-ignored reference assets are absent.
