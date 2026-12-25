# RenderWare mesh/texture loader + textured Vine renderer (base experiment)

Loads real GTA Vice City RenderWare assets (`infernus.dff`, `infernus.txd`)
using a small RenderWare-compatible chunk/mesh/texture library written in
**Vine**, decodes the DXT1/DXT3 textures in Vine, and renders the textured
Infernus from three auto-framed cameras through the existing
`Surface` + `Display` split and a linear pixel `Buffer`.

The reference game assets are read-only through the ignored symlink
`vine-city/references/gtavc/extracted/` and are never copied into the repo.

## Files

- `mesh_lib.vi` — all Vine library code:
  - RenderWare chunk stream (`ChunkHdr`, `read_chunk_hdr`/`find_chunk` porting
    librw `readChunkHeaderInfo`/`findChunk`, `unpack_version`/`unpack_build`),
    bounds-safe little-endian reads through a flat `Buffer`.
  - DFF (`Clump`) parser: clump `STRUCT`, `FRAMELIST` (right/up/at/pos/parent),
    `GEOMETRYLIST` (12 `GEOMETRY` chunks with flags/version handling, optional
    prelit colours, texcoords, 16-bit indexed triangle list, morph target
    bounding sphere/vertices/normals), `MATLIST`/`MATERIAL` (colour, textured
    flag, surface properties, `TEXTURE` name/mask references resolved against
    the TXD dictionary), `ATOMIC` (frame, geometry, flags). Plugins/extensions
    and any lights/cameras are skipped by chunk bounds.
  - TXD parser: `TEXDICTIONARY` `STRUCT` (num textures, device), each
    `TEXTURENATIVE` D3D8 native texture header (platform 8, filter/addressing,
    name/mask, format, hasAlpha, width/height/depth, levels, type,
    compression) and level-0 data; all mip levels and palettes are skipped
    safely.
  - DXT decoder written in Vine: DXT1 (4-colour + 1-bit cutout mode), DXT3
    (explicit 4-bit alpha + 4-colour) and basic DXT5; plus simple uncompressed
    32/24/16-bit fallbacks. Decoded level 0 -> RGBA8888 words
    (`0xAARRGGBB`) in a linear atlas `Buffer`; raw RGB PPMs and
    alpha-composited checkerboard previews are exported from Vine.
  - Textured software rasterizer in Vine: frame LTM hierarchy, model bounds
    and camera auto-fit, perspective projection, backface culling, scanline
    triangle rasterization with affine screen-space plane gradients for depth
    and perspective-correct `u/w`, `v/w`, `1/w` interpolation, depth test/write
    against a linear `Buffer`, nearest texture sampling with wrap addressing,
    material colour multiplication, flat directional lighting folded into
    material RGB, and a two-pass alpha scheme (opaque/cutout pass then
    depth-tested smooth-alpha blend pass).
  - `run_mesh_base`: parse, dump stats/JSON, decode/export textures, render
    three views, present the front view through `Surface` + `Display`.
- `main.vi` — entrypoint calling `run_mesh_base`.
- `verify.py` — independent Python DFF/TXD parser and DXT1/DXT3 decoder that
  compares counts, names, bounds, textures pixel-for-pixel (raw + alpha
  preview), checks screenshots for visible coverage/colour richness, TGA ==
  PPM, and the Surface FNV checksum; writes `verification.json` and PNG
  previews.
- `run.py` — creates output dirs, runs `hivm` with the exact flags, saves
  `run.log`, then runs `verify.py`.
- `mesh_info.json`, `verification.json`, `run.log` — parsed scene/texture/
  render stats, independent verification report, and raw run log.
- `screenshots/` — `front34`, `rear34`, `top` in P6 PPM + PNG previews, and
  `hero.tga` written by the headless `Display::present` path.
- `textures/` — per-texture raw RGB PPM/PNG and alpha-composited
  `_alpha.ppm/_alpha.png` previews.

## Reproduce

Run from the worktree root:

```sh
cd /var/home/boris/Projects/worktrees/vine-city/exp-mesh-base
export PATH="$HOME/.cargo/bin:$PATH"

cargo build -q --release --bin hivm

# One-shot run + verification (writes screenshots, textures, mesh_info.json,
# verification.json, run.log):
python3 vine-city/experiments/mesh-base/run.py

# Equivalent direct render command (run from the worktree root):
./target/release/hivm \
  vine-city/experiments/mesh-base/main.vi \
  --lib vine-city/experiments/mesh-base/mesh_lib.vi \
  --lib hivm/hivm \
  --headless --width 320 --height 240 \
  --screenshot vine-city/experiments/mesh-base/screenshots/hero.tga

# Independent verification only:
python3 vine-city/experiments/mesh-base/verify.py
```

The program currently takes ~5.3 s total in release IVM at 320x240
(parse + DXT decode/previews + 3 camera renders + Surface flush/present); the
verification script takes ~0.15 s.

## Parsed asset stats (verified against independent Python parse)

DFF (`infernus.dff`, 122,880 B, clump version `0x34003`, build 0xFFFF):

- 12 atomics, 27 frames, 12 geometries, 41 materials, 0 lights, 0 cameras.
- Totals: 2,429 vertices, 1,915 triangles, all 12 geometries have 1 texcoord
  set and normals; geometry flags are `0x77` (or `0x119`-style raw flags with
  1 texcoord set in bits 16..23; no `PRELIT`/`NATIVE` on this car).
- World-space bounds (after frame hierarchy LTM):
  `min=(-1.35936618, -2.71438336, -0.711904883)`,
  `max=(1.3593154, 2.8181076, 0.707159936)`,
  center `(-0.0000254, 0.0518621, -0.0023725)`, radius `3.16280842`.
- Geometry vertex/triangle counts: `(1721,1420)`, `(10,8)`, `(10,8)`,
  `(98,76)`, `(109,70)`, `(87,62)`, `(106,71)`, `(87,62)`, `(84,54)`,
  `(66,50)`, `(31,18)`, `(20,16)`.
- 25 textured materials resolve to 4 dictionary names:
  `infernus86body128a` (10 refs), `infernus868bit128` (8),
  `white64a` (4, mask `scratcha64`), `white128a` (3, mask
  `crackedglass128a`).

TXD (`infernus.txd`, 53,248 B, dictionary version `0x34003`, device 0,
5 textures):

| name | size | format | compression | levels | alpha kind | decoded RGBA unique |
|---|---|---|---|---:|---|---:|
| `white64a` (mask `scratcha64`) | 64x64 | `0x8300` | 3 (DXT3) | 7 | 2 smooth (3215 alpha=0 px) | 11 |
| `white128a` (mask `crackedglass128a`) | 128x128 | `0x8300` | 3 (DXT3) | 8 | 2 smooth (alpha 51..204) | 9 |
| `infernus86speca` | 64x64 | `0x8200` | 1 (DXT1) | 7 | 0 opaque | 125 |
| `infernus86body128a` | 128x128 | `0x8200` | 1 (DXT1) | 8 | 0 opaque | 965 |
| `infernus868bit128` | 128x128 | `0x8200` | 1 (DXT1) | 8 | 0 opaque | 863 |

`white64a`/`white128a` are white RGB with alpha masks (scratch marks and
cracked glass), so their raw RGB PPMs are uniform white; the `_alpha` previews
show the masks.

## Verification results (`verification.json`, all ok)

- Independent Python DFF/TXD parse matches counts, bounds, texture metadata
  and material texture names (`dff_counts`, `dff_bounds`, `txd_meta` ok).
- Independent DXT1/DXT3 decode matches every Vine-exported texture pixel
  exactly for raw RGB PPM and alpha-checker preview PPM (`texture_pixels`,
  `texture_alpha_preview`, `alpha_kinds` ok). Note the decoder uses standard
  RGB565 bit replication; an independent floor-based decoder differs by at
  most 1 channel value.
- Screenshots (320x240, dark clear `0x1b222c`):
  - `front34`: non-background 12,848 px, 1,096 unique colours, 10,113 greenish
    body pixels, bbox `[90,78,267,202]`.
  - `rear34`: non-background 11,798 px, 771 unique colours, 10,279 greenish,
    bbox `[83,91,278,190]`.
  - `top`: non-background 18,394 px, 983 unique colours, 15,537 greenish,
    bbox `[108,20,211,231]`.
- `hero.tga` from `Display::present` equals `front34.ppm` pixel-for-pixel and
  the Surface FNV-1a checksum matches `979205580`.
- Raster stats (no depth/backface issues visible): rear34 943 triangles
  (887 opaque/cutout + 56 blend), top 976 (885 + 91), front34 1,043
  (957 + 86).

The car visibly renders complete: green body from the `0xff00ff3c` material
tint and `infernus86body128a` texture, dark trim/grilles from
`infernus868bit128`, wheels/tyres, lights, and cracked glass / scratch alpha
overlays from the DXT3 masks.

## Host Rust changes (minimal plumbing only)

All DFF/TXD parsing, DXT decode, frame transforms, rasterization and texture
sampling live in `mesh_lib.vi`. Host Rust only provides the flat linear
`Buffer` primitive copied/adapted from `exp/flat-buffer`:

- `hivm/src/buffer.rs`, `hivm/hivm/buffer/buffer.vi`: linear `Buffer` handles
  over contiguous `Vec<u32>` extents (alloc/free/load/store/read/write/fill/
  copy/export_ppm/stats) plus new `from_file` (load bytes once into a Buffer),
  `byte_len`, `load_u8`, `load_u16_le`, `load_u32_le` (bounds-checked file
  reads; `store_u32` was already in the flat-buffer primitive).
- `hivm/src/lib.rs`, `hivm/src/main.rs`, `hivm/hivm/hivm.vi`: register the
  buffer extrinsics in HIVM (headless and window threads) and expose the
  `hivm::buffer` Vine module.
- Existing `Display`/`Surface` host and Vine code is unchanged and reused as
  is. Screenshot/present, timing and PNG conversion are host/Python tooling;
  no DFF/TXD or raster logic is in Rust.

## Known limitations

- Only level-0 mipmaps are decoded/sampled; no trilinear/bilinear filtering
  (nearest texel + wrap addressing only). Mip levels and palette formats are
  skipped safely.
- Plugins/extensions are not interpreted: skinning/animation, matfx, UV
  animation, user data, etc. are ignored (the car renders in its static rest
  pose). Lights/cameras in clumps are not parsed.
- Geometries with `NATIVE` stream format are not decoded; prelit vertex
  colours are parsed but not used for shading (this asset has no prelit).
- Older clump/atomic layouts (`version < 0x30400`, geometry embedded in
  atomics) are not parsed; geometry `<0x34000` surface-property bytes and
  material `<0x30400` default surface properties are handled.
- No near-plane polygon clipping: triangles with any clip `w <= 0.001` are
  rejected. Auto-framed cameras keep the whole model in front of the camera.
- Backface culling is always on (right-handed CCW winding, verified against
  vertex normals); there is no per-material two-sided flag.
- Two-pass alpha: opaque/cutout with depth write, then smooth-alpha blended
  without depth write; transparent triangles are not depth-sorted against
  each other. Alpha arithmetic uses `>> 8` approximation.
- Flat per-face directional lighting only (no Gouraud/specular/point lights).
- DXT5 and uncompressed fallbacks are implemented from spec but not exercised
  by this car's TXD (which is DXT1/DXT3 only).
- `Array[T]` geometry storage is O(log n) per vertex/triangle access; enough
  for this 1.9k-triangle car at 320x240 but not a long-term hot-path layout.
- No `Shared<T>` freeze yet; parsed data uses copyable `struct*`/`Array`
  values and the texture atlas is a single linear `Buffer`.

## 1080p render / tile chunking / IVM fixes (Dec 2026)

- Fixed `Allocator::fork` off-by-one: `len / (count - index)` instead of
  `len / (count - index + 1)`. With `workers=1` the single worker previously got
  only half the IVM heap; now it gets the whole heap.
- Bumped the 64-bit IVM heap target in `ivm/src/runtime/heap.rs` from 4 GiB to
  8 GiB (`HEAP_SIZE_BYTES`, with automatic fallback if allocation fails).
- Renderer now processes 32-row bands with 32-pixel inner span chunks
  (`render_view_bands`, effectively 32x32 tile-sized work units), bounding the
  lazy interaction graph per tile instead of per frame.
- For width >= 1600, `run_mesh_base` renders a single 1080p front view and
  exports `screenshots_1080p/front34.ppm` directly from the Vine Buffer
  (skipping the three-view pass and the 16-pixel `Surface` present flush, whose
  ~130k span calls at 1080p would create another huge graph).
- Verified 1920x1080 render (`front34.ppm`, 6,220,815 B; `front34.png` preview):
  43.3 s wall (42.8 s normalize), 630,620,884 interactions, 144,487,706
  extrinsic interactions, IVM heap peak 110,318,832 B. Command:

```sh
./target/release/hivm vine-city/experiments/mesh-base/main.vi \
  --lib vine-city/experiments/mesh-base/mesh_lib.vi --lib hivm/hivm \
  --headless --width 1920 --height 1080 \
  --bench-raw /tmp/bench_1080.json
```

## Vehicle part selection / wheels fix (Dec 2026)

The first Infernus renders looked misaligned because the raw DFF contains
multiple overlapping vehicle variants and the wheels are a separate model:

- `*_dam` atomics are damaged variants (e.g. cracked `windscreen_hi_dam`,
  deformed `door_*_hi_dam`, `bonnet_hi_dam`, `bump_front_hi_dam`). reVC hides
  all `_dam` atomics at load (`HideDamagedAtomicCB`) and shows the `_ok` part.
  We were rendering both, causing doubled/misaligned windows, doors and hood.
- `chassis_vlo` is a very-low-detail duplicate chassis; reVC assigns it the
  VLO LOD path (not normal high-detail rendering). We were drawing it on top of
  `chassis_hi`, creating z-fighting/extra car surfaces.
- Vehicle wheels are not part of `infernus.dff`: it has only `wheel_*_dummy`
  frames. reVC attaches wheel model `wheel_rim` (ID 237 from
  `data/default.ide`, scale `0.74`) from `models/generic/wheels.DFF` /
  `wheels.TXD` to those four dummy frames. We now parse DFF frame NodeName
  plugins (`0x0253F2FE`), load the wheel DFF/TXD, merge the wheel texture
  dictionary, select `wheel_rim_l0` geometry, scale it by 0.74 around its
  origin, and add four atomics at the wheel dummy frames.
- `mesh_lib.vi` now parses frame names and performs this static vehicle
  preprocessing for the Infernus scene; the corrected 320x240 and 1080p renders
  are in `screenshots/` and `screenshots_1080p/`.
