#!/usr/bin/env python3
"""Generated fixtures for the Vine librw core2 parity experiment.

Everything is synthetic and written under /tmp/opencode/librw-core2 (never
committed assets).  Expected canonical RGBA values/hashes are computed here
independently from the Vine preimage using the librw formulas.
"""
from __future__ import annotations
import json, struct, zlib
from pathlib import Path

OUT = Path("/tmp/opencode/librw-core2")
FIX = OUT / "fixtures"

def fnv_pixels(pixels):
    h = 0x811C9DC5
    for r, g, b, a in pixels:
        w = ((a & 255) << 24) | ((r & 255) << 16) | ((g & 255) << 8) | (b & 255)
        for byte in (w & 0xFF, (w >> 8) & 0xFF, (w >> 16) & 0xFF, (w >> 24) & 0xFF):
            h = ((h ^ byte) * 0x01000193) & 0xFFFFFFFF
    return h

def pack_px(p):
    r, g, b, a = p
    return ((a & 255) << 24) | ((r & 255) << 16) | ((g & 255) << 8) | (b & 255)

def chunks_to_words(data: bytes):
    out = []
    for i in range(0, len(data), 4):
        b = data[i:i+4] + b"\0" * max(0, 4 - len(data[i:i+4]))
        out.append(int.from_bytes(b, "little"))
    return out

# ---------------------------------------------------------------------------
# PNG helpers (standard + Adam7 encoder + APNG container)
# ---------------------------------------------------------------------------

def png_chunk(typ: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + typ + data + struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF)

def pack_samples(samples, bit_depth):
    out = bytearray()
    if bit_depth == 16:
        for v in samples:
            out += struct.pack(">H", v & 0xFFFF)
    elif bit_depth == 8:
        for v in samples:
            out.append(v & 0xFF)
    else:
        acc = 0
        nbits = 0
        for v in samples:
            acc = (acc << bit_depth) | (v & ((1 << bit_depth) - 1))
            nbits += bit_depth
            while nbits >= 8:
                nbits -= 8
                out.append((acc >> nbits) & 0xFF)
        if nbits:
            out.append((acc << (8 - nbits)) & 0xFF)
    return bytes(out)

def make_png_adam7(width, height, bit_depth, color_type, sample_rows, palette=None, trns=None):
    """sample_rows[y][x] = tuple of channel samples (or single int)."""
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
    passes = [(0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
              (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)]
    raw = bytearray()
    for x0, y0, dx, dy in passes:
        pw = ((width - x0 + dx - 1) // dx) if width > x0 else 0
        ph = ((height - y0 + dy - 1) // dy) if height > y0 else 0
        if pw == 0 or ph == 0:
            continue
        for py in range(ph):
            y = y0 + py * dy
            samples = []
            for px in range(pw):
                x = x0 + px * dx
                v = sample_rows[y][x]
                if channels == 1:
                    samples.append(v if isinstance(v, int) else v[0])
                else:
                    samples.extend(v)
            raw.append(0)  # filter None
            raw += pack_samples(samples, bit_depth)
    out = bytearray(b"\x89PNG\r\n\x1a\n")
    out += png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, 1))
    if palette is not None:
        out += png_chunk(b"PLTE", bytes(c for p in palette for c in p[:3]))
    if trns is not None:
        out += png_chunk(b"tRNS", bytes(trns))
    out += png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
    out += png_chunk(b"IEND", b"")
    return bytes(out)

def make_apng_base(width, height, pixels):
    out = bytearray(b"\x89PNG\r\n\x1a\n")
    out += png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    out += png_chunk(b"acTL", struct.pack(">II", 2, 0))
    out += png_chunk(b"fcTL", struct.pack(">IIIIIHHBB", 0, width, height, 0, 0, 1, 10, 0, 0))
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            raw += bytes(pixels[y * width + x])
    out += png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
    out += png_chunk(b"fcTL", struct.pack(">IIIIIHHBB", 1, width, height, 0, 0, 1, 10, 0, 0))
    frame2 = bytearray()
    for y in range(height):
        frame2.append(0)
        for x in range(width):
            frame2 += bytes((255, 0, 0, 255))
    out += png_chunk(b"fdAT", struct.pack(">I", 2) + zlib.compress(bytes(frame2), 6))
    out += png_chunk(b"IEND", b"")
    return bytes(out)

# ---------------------------------------------------------------------------
# RenderWare chunk / TXD helpers
# ---------------------------------------------------------------------------

def libid(version=0x34003, build=0xFFFF):
    if version <= 0x31000:
        return (version >> 8) & 0xFFFFFFFF
    return ((((version - 0x30000) & 0x3FF00) << 14) |
            ((version & 0x3F) << 16) | (build & 0xFFFF)) & 0xFFFFFFFF

def chunk(typ, payload=b"", version=0x34003, build=0xFFFF):
    return struct.pack("<III", typ, len(payload), libid(version, build)) + payload

ID_STRUCT=1; ID_STRING=2; ID_EXTENSION=3; ID_TEXTURENATIVE=0x15; ID_TEXDICTIONARY=0x16

def struct_chunk(payload, version=0x34003, build=0xFFFF):
    return chunk(ID_STRUCT, payload, version, build)

def string_chunk(s: bytes, version=0x34003, build=0xFFFF):
    padded = (len(s) + 4) & ~3
    return chunk(ID_STRING, s + b"\0" * (padded - len(s)), version, build)

def _ensure_ext(native_chunk, version=0x34003, build=0xFFFF):
    typ, length, lib = struct.unpack_from("<III", native_chunk, 0)
    body = native_chunk[12:12+length]
    p = 0; last = None
    while p + 12 <= len(body):
        t, l, _ = struct.unpack_from("<III", body, p)
        last = t
        p += 12 + l
    if last != ID_EXTENSION:
        body += chunk(ID_EXTENSION, b"", version, build)
    return chunk(typ, body, version, build)

def txd (native_chunks, num_tex=None, device=0, version=0x34003, build=0xFFFF):
    if num_tex is None:
        num_tex = len(native_chunks)
    native_chunks = [_ensure_ext(c, version, build) for c in native_chunks]
    payload = struct_chunk(struct.pack("<HH", num_tex, device), version, build)
    payload += b"".join(native_chunks)
    payload += chunk(ID_EXTENSION, b"", version, build)
    return chunk(ID_TEXDICTIONARY, payload, version, build)

def fixed_name(s: str) -> bytes:
    b = s.encode("ascii")[:32]
    return b + b"\0" * (32 - len(b))

def make_d3d8_texture(name, fmt, width, height, depth, num_levels, has_alpha, compression,
                      levels, palette=None, version=0x34003, build=0xFFFF, ext=b""):
    payload = bytearray()
    payload += fixed_name(name[:31])
    # patch: platform+filter then fixed fields
    hdr = bytearray()
    hdr += struct.pack("<I", 8)
    # reorder: platform, filter
    hdr = bytearray(struct.pack("<II", 8, 0x1106))
    hdr += fixed_name(name)
    hdr += fixed_name("")
    hdr += struct.pack("<I", fmt)
    hdr += struct.pack("<i", 1 if has_alpha else 0)
    hdr += struct.pack("<HH", width, height)
    hdr += struct.pack("<BBBB", depth, num_levels, 4, compression)
    if palette is not None:
        hdr += palette
    for lv in levels:
        hdr += struct.pack("<I", len(lv)) + lv
    return chunk(ID_TEXTURENATIVE, struct_chunk(bytes(hdr), version, build) + ext, version, build)

def make_d3d9_texture(name, fmt, d3dfmt, width, height, depth, num_levels, flags,
                      levels, palette=None, version=0x34003, build=0xFFFF):
    hdr = bytearray()
    hdr += struct.pack("<II", 9, 0x1106)
    hdr += fixed_name(name) + fixed_name("")
    hdr += struct.pack("<II", fmt, d3dfmt)
    hdr += struct.pack("<HH", width, height)
    hdr += struct.pack("<BBBB", depth, num_levels, 4, flags)
    if palette is not None:
        hdr += palette
    for lv in levels:
        hdr += struct.pack("<I", len(lv)) + lv
    return chunk(ID_TEXTURENATIVE, struct_chunk(bytes(hdr), version, build), version, build)

def make_gl3_texture(name, fmt, width, height, depth, num_levels, subplatform,
                     flags, compression, levels, version=0x34003, build=0xFFFF):
    hdr = bytearray()
    hdr += struct.pack("<II", 12, 0x1106)
    hdr += fixed_name(name) + fixed_name("")
    hdr += struct.pack("<IIIII", fmt, width, height, depth, num_levels)
    hdr += struct.pack("<III", subplatform, flags, compression)
    for lv in levels:
        hdr += struct.pack("<I", len(lv)) + lv
    return chunk(ID_TEXTURENATIVE, struct_chunk(bytes(hdr), version, build), version, build)

def make_ps2_texture(name, width, height, depth, rformat, style_version, header_version,
                     pixel_size, palette_size, total_size, tex0, tex1low,
                     pixel_packet, palette_packet, miptbp1=0, miptbp2=0, mipmap_val=0xFC0,
                     version=0x34003, build=0xFFFF):
    first = chunk(ID_STRUCT, struct.pack("<II", 0x00325350, 0x1106), version, build)
    namec = string_chunk(name.encode("ascii"), version, build)
    maskc = string_chunk(b"", version, build)
    ext = struct.pack("<iiiHhQIIQQIIII", width, height, depth, rformat,
                      style_version, tex0, 0, tex1low, miptbp1, miptbp2,
                      pixel_size, palette_size, total_size, mipmap_val)
    assert len(ext) == 64
    inner = chunk(ID_STRUCT, ext, header_version, build)
    data = struct.pack("<I", len(pixel_packet) + len(palette_packet)) + pixel_packet + palette_packet
    data_chunk = chunk(ID_STRUCT, pixel_packet + palette_packet, header_version, build)
    wrap = chunk(ID_STRUCT, inner + data_chunk, version, build)
    tn_payload = first + namec + maskc + wrap
    return chunk(ID_TEXTURENATIVE, tn_payload, version, build)

def make_xbox_texture(name, fmt, xbox_format, width, height, depth, num_levels,
                      has_alpha, total_size, data, palette=None, version=0x35000, build=0xFFFF,
                      tex_type=4):
    hdr = bytearray()
    hdr += struct.pack("<II", 5, 0x1106)
    hdr += fixed_name(name) + fixed_name("")
    hdr += struct.pack("<I", fmt)
    hdr += struct.pack("<hh", 1 if has_alpha else 0, 0)
    hdr += struct.pack("<HH", width, height)
    hdr += struct.pack("<BBBB", depth, num_levels, tex_type, xbox_format)
    hdr += struct.pack("<i", total_size)
    if palette is not None:
        hdr += palette
    hdr += data
    return chunk(ID_TEXTURENATIVE, struct_chunk(bytes(hdr), version, build), version, build)

# ---------------------------------------------------------------------------
# DXT/PS2/Xbox binary helpers
# ---------------------------------------------------------------------------

def dxt_color_words(c0, c1):
    return struct.pack("<HH", c0, c1)

def dxt1_block(c0, c1, indices16):
    v = 0
    for i, idx in enumerate(indices16):
        v |= (idx & 3) << (2 * i)
    return struct.pack("<HHI", c0, c1, v)

def dxt3_block(alphas16, c0, c1, indices16):
    a = 0
    for i, nib in enumerate(alphas16):
        a |= (nib & 15) << (4 * i)
    v = 0
    for i, idx in enumerate(indices16):
        v |= (idx & 3) << (2 * i)
    return struct.pack("<QHHI", a, c0, c1, v)

def dxt5_block(a0, a1, aidx16, c0, c1, cidx16):
    av = 0
    for i, idx in enumerate(aidx16):
        av |= (idx & 7) << (3 * i)
    cv = 0
    for i, idx in enumerate(cidx16):
        cv |= (idx & 3) << (2 * i)
    return struct.pack("<BB6sHHI", a0, a1, av.to_bytes(6, "little"), c0, c1, cv)

def rgb565_parts(c):
    return (((c >> 11) & 31) * 255 // 31,
            ((c >> 5) & 63) * 255 // 63,
            (c & 31) * 255 // 31)

def blend(a, b, wa, wb, wd):
    return tuple((a[i] * wa + b[i] * wb) // wd for i in range(3))

def decode_dxt_block_level(data, w, h, comp):
    explicit = comp in (2, 3)
    interp = comp in (4, 5)
    out = [(0, 0, 0, 0)] * (w * h)
    bw = (w + 3) // 4
    for by in range(0, h, 4):
        for bx in range(0, w, 4):
            bi = (by // 4) * bw + (bx // 4)
            off = bi * (16 if (explicit or interp) else 8)
            if explicit:
                alphas = struct.unpack_from("<Q", data, off)[0]
                coff = off + 8
            elif interp:
                a0, a1 = data[off], data[off + 1]
                abits = int.from_bytes(data[off + 2:off + 8], "little")
                if a0 > a1:
                    ap = [a0, a1] + [((6-i)*a0 + (i+1)*a1)//7 for i in range(6)]
                    # redo correct order
                    ap = [a0, a1,
                          (6*a0 + 1*a1)//7, (5*a0 + 2*a1)//7,
                          (4*a0 + 3*a1)//7, (3*a0 + 4*a1)//7,
                          (2*a0 + 5*a1)//7, (1*a0 + 6*a1)//7]
                else:
                    ap = [a0, a1,
                          (4*a0 + 1*a1)//5, (3*a0 + 2*a1)//5,
                          (2*a0 + 3*a1)//5, (1*a0 + 4*a1)//5, 0, 255]
                coff = off + 8
            else:
                alphas = 0; abits = 0; coff = off; ap = [255]*8
            c0, c1, idx = struct.unpack_from("<HHI", data, coff)
            p0, p1 = rgb565_parts(c0), rgb565_parts(c1)
            if not explicit and not interp and c0 <= c1:
                pal = [p0, p1, blend(p0, p1, 1, 1, 2), (0, 0, 0)]
                cutout = True
            else:
                pal = [p0, p1, blend(p0, p1, 2, 1, 3), blend(p0, p1, 1, 2, 3)]
                cutout = False
            for py in range(4):
                for px in range(4):
                    x, y = bx + px, by + py
                    if x >= w or y >= h:
                        continue
                    n = py * 4 + px
                    ci = (idx >> (2 * n)) & 3
                    r, g, b = pal[ci]
                    if explicit:
                        nib = (alphas >> (4 * n)) & 15
                        a = (nib << 4) | nib
                    elif interp:
                        ai = (abits >> (3 * n)) & 7
                        a = ap[ai]
                    else:
                        a = 0 if (cutout and ci == 3) else 255
                    out[y * w + x] = (r, g, b, a)
    return out

def ps2_swizzle(x, y, logw):
    x1 = x ^ ((((y >> 1) & 1) ^ ((y >> 2) & 1)) << 2)
    nx = (x1 & 7) | ((x1 >> 1) & 0xFFFFFFF8)
    ny = (y & 1) | ((y >> 1) & 0xFFFFFFFE)
    nn = ((y >> 1) & 1) | (((x1 >> 3) & 1) << 1)
    return (nn | (nx << 2) | (ny << (logw - 1 + 2))) & 0xFFFFFFFF

def ps2_logw(w):
    lw = 0; sz = 1
    while sz < w:
        sz <<= 1; lw += 1
    return lw, sz

def ps2_encode_swizzled8(linear, w, h):
    logw, stride = ps2_logw(w)
    mask = (1 << (logw + 2)) - 1
    raw = bytearray(stride * h)
    for y in range(0, h, 4):
        tmp = bytearray(4 * stride)
        for i in range(4):
            yy = y + i
            for x in range(w):
                a = yy * stride + x
                s = ps2_swizzle(x, yy, logw) & mask
                tmp[s] = linear[a]
        base = y * stride
        raw[base:base + 4 * stride] = tmp
    return bytes(raw)

def ps2_encode_swizzled4(linear_nibbles_packed, w, h):
    logw, stride = ps2_logw(w)
    mask = (1 << (logw + 2)) - 1
    rowbytes = stride // 2
    raw = bytearray(rowbytes * h)
    for y in range(0, h, 4):
        tmp = bytearray(2 * stride)
        for i in range(4):
            yy = y + i
            for x in range(w):
                a = yy * stride + x
                s = ps2_swizzle(x, yy, logw) & mask
                byte = linear_nibbles_packed[a >> 1]
                c = (byte >> 4) & 0xF if (a & 1) else byte & 0xF
                bi = s >> 1
                if s & 1:
                    tmp[bi] = (tmp[bi] & 0xF) | (c << 4)
                else:
                    tmp[bi] = (tmp[bi] & 0xF0) | c
        base = y * rowbytes
        raw[base:base + 2 * stride] = tmp
    return bytes(raw)

def pack_pal4_low_first(indices):
    out = bytearray()
    for i in range(0, len(indices), 2):
        hi = indices[i + 1] if i + 1 < len(indices) else 0
        out.append((indices[i] & 0xF) | ((hi & 0xF) << 4))
    return bytes(out)

def xbox_unswizzle_map(w, h):
    maskU = maskV = 0
    i = j = 1
    while True:
        c = 0
        if i < w:
            maskU |= j; j <<= 1; c = j
        if i < h:
            maskV |= j; j <<= 1; c = j
        i <<= 1
        if not c:
            break
    mapping = {}
    v = 0
    for y in range(h):
        u = 0
        for x in range(w):
            mapping[(y, x)] = u | v
            u = (u - maskU) & maskU
        v = (v - maskV) & maskV
    assert len(set(mapping.values())) == w * h, (w, h, len(set(mapping.values())))
    return mapping

def xbox_encode_swizzled(linear_pixels_bytes, w, h, bpp):
    assert len(linear_pixels_bytes) == w * h * bpp
    raw = bytearray(w * h * bpp)
    mp = xbox_unswizzle_map(w, h)
    for y in range(h):
        for x in range(w):
            src_px = mp[(y, x)]
            d = (y * w + x) * bpp
            s = src_px * bpp
            raw[s:s + bpp] = linear_pixels_bytes[d:d + bpp]
    return bytes(raw), mp

# ---------------------------------------------------------------------------
# Tristrip test cases (shared binary with C++ oracle + Vine)
# ---------------------------------------------------------------------------

def write_cases():
    cases = []

    def add(name, mats, tris):
        cases.append((name, mats, tris))

    add("single", 1, [(0, 1, 2, 0)])
    add("pair_strip", 1, [(0, 1, 2, 0), (1, 0, 3, 0)])
    add("chain3", 1, [(0, 1, 2, 0), (1, 0, 3, 0), (3, 0, 4, 0)])
    add("fan", 1, [(0, 1, 2, 0), (0, 2, 3, 0), (0, 3, 4, 0), (0, 4, 5, 0)])
    add("disconnected", 1, [(0, 1, 2, 0), (3, 4, 5, 0)])
    add("same_directed", 1, [(0, 1, 2, 0), (0, 1, 3, 0)])
    add("multi_mat", 3, [(0, 1, 2, 0), (1, 0, 3, 0), (2, 3, 4, 2),
                         (4, 3, 5, 2), (5, 6, 7, 1)])
    add("split_strip", 1, [(0, 1, 2, 0), (2, 1, 3, 0), (4, 5, 6, 0)])
    add("quad_grid", 1, [(0, 1, 2, 0), (2, 1, 3, 0), (1, 4, 3, 0),
                         (3, 4, 5, 0), (2, 3, 6, 0), (6, 3, 7, 0)])
    # 6x6 grid of quads -> 72 triangles stress strip builder
    tris = []
    w = 6
    for y in range(w - 1):
        for x in range(w - 1):
            a = y * w + x; b = a + 1; c = a + w; d = c + 1
            if (x + y) % 2 == 0:
                tris += [(a, c, b, 0), (b, c, d, 0)]
            else:
                tris += [(a, c, d, 0), (a, d, b, 0)]
    add("grid6", 1, tris)
    path = OUT / "cases.bin"
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = bytearray(struct.pack("<I", len(cases)))
    for name, mats, tris in cases:
        nb = name.encode("ascii")
        buf += nb[:16] + b"\0" * (16 - len(nb))
        buf += struct.pack("<II", mats, len(tris))
        for v0, v1, v2, m in tris:
            buf += struct.pack("<IIII", v0, v1, v2, m)
    path.write_bytes(bytes(buf))
    return cases

def write_real_manifest():
    real = []
    if Path("vine-city/references/gtavc/extracted/infernus.dff").exists():
        real.append(("infernus_g4", "vine-city/references/gtavc/extracted/infernus.dff", 4))
        real.append(("infernus_g5", "vine-city/references/gtavc/extracted/infernus.dff", 5))
    wpath = "vine-city/references/gtavc/models/generic/wheels.DFF"
    if Path(wpath).exists():
        real.append(("wheels_g0", wpath, 0))
        real.append(("wheels_g10", wpath, 10))
    buf = bytearray(struct.pack("<I", len(real)))
    for name, path, gidx in real:
        nb = name.encode("ascii")
        pb = path.encode("ascii")
        buf += nb[:16] + b"\0" * (16 - len(nb))
        buf += struct.pack("<I", len(pb)) + pb
        buf += struct.pack("<I", gidx)
    (OUT / "real.bin").write_bytes(bytes(buf))
    return real

# ---------------------------------------------------------------------------
# Fixture writers
# ---------------------------------------------------------------------------

def write_all():
    OUT.mkdir(parents=True, exist_ok=True)
    FIX.mkdir(parents=True, exist_ok=True)
    meta = {}

    # ---- PNG Adam7 / APNG fixtures ----------------------------------------
    w, h = 11, 9
    rgba = [[( (x*23+y*7)&255, (x*11+y*31)&255, (x*y*13)&255,
               [0, 64, 200, 255][(x + y) % 4]) for x in range(w)] for y in range(h)]
    flat = [(r, g, b, a) for row in rgba for r, g, b, a in row]
    FIX.joinpath("adam7_rgba.png").write_bytes(
        make_png_adam7(w, h, 8, 6, rgba))
    meta["adam7_rgba.png"] = {"w": w, "h": h, "depth": 32, "hash": fnv_pixels(flat), "pixels": flat}

    w2, h2 = 13, 10
    rgb = [[((x*9+3)&255, (y*17+5)&255, ((x+y)*29)&255) for x in range(w2)] for y in range(h2)]
    FIX.joinpath("adam7_rgb.png").write_bytes(make_png_adam7(w2, h2, 8, 2, rgb))
    meta["adam7_rgb.png"] = {"w": w2, "h": h2, "depth": 24,
        "hash": fnv_pixels([(r, g, b, 255) for row in rgb for r, g, b in row]),
        "pixels": [(r, g, b, 255) for row in rgb for r, g, b in row]}

    w3, h3 = 9, 7
    # grayscale 4-bit raw samples directly
    g4 = [[(x*3 + y*5) % 16 for x in range(w3)] for y in range(h3)]
    FIX.joinpath("adam7_gray4.png").write_bytes(make_png_adam7(w3, h3, 4, 0, g4))
    meta["adam7_gray4.png"] = {"w": w3, "h": h3, "depth": 4,
        "hash": fnv_pixels([(v*255//15,)*3 + (255,) for row in g4 for v in row])}

    w4, h4 = 15, 6
    g1 = [[1 if (x*5 + y*3) % 7 < 3 else 0 for x in range(w4)] for y in range(h4)]
    FIX.joinpath("adam7_gray1.png").write_bytes(make_png_adam7(w4, h4, 1, 0, g1))
    meta["adam7_gray1.png"] = {"w": w4, "h": h4, "depth": 1,
        "hash": fnv_pixels([(v*255,)*3 + (255,) for row in g1 for v in row])}

    w5, h5 = 8, 6
    la = [[(((x*37)&255), [0, 90, 255, 128][(x+y) % 4]) for x in range(w5)] for y in range(h5)]
    FIX.joinpath("adam7_la.png").write_bytes(make_png_adam7(w5, h5, 8, 4, la))
    meta["adam7_la.png"] = {"w": w5, "h": h5, "depth": 16,
        "hash": fnv_pixels([(g, g, g, a) for row in la for g, a in row])}

    # palette Adam7 8-bit with tRNS
    pal = [((i*29)&255, (255-i*17)&255, (i*13)&255) for i in range(8)]
    trns = bytes([0, 64, 255, 128, 255, 255, 10, 255])
    wp, hp = 10, 6
    pidx = [[(x*3 + y*5) % 8 for x in range(wp)] for y in range(hp)]
    FIX.joinpath("adam7_pal.png").write_bytes(
        make_png_adam7(wp, hp, 8, 3, pidx, palette=pal, trns=trns))
    meta["adam7_pal.png"] = {"w": wp, "h": hp, "depth": 8,
        "hash": fnv_pixels([pal[i] + (trns[i],) for row in pidx for i in row]),
        "pixels": [pal[i] + (trns[i],) for row in pidx for i in row],
        "palette": [pal[i] + (trns[i] if i < len(trns) else 255,) for i in range(8)],
        "indices": [i for row in pidx for i in row]}

    # palette 4-bit Adam7
    wq, hq = 9, 7
    p4 = [[(x + y*2) % 8 for x in range(wq)] for y in range(hq)]
    FIX.joinpath("adam7_pal4.png").write_bytes(
        make_png_adam7(wq, hq, 4, 3, p4, palette=pal, trns=trns))
    meta["adam7_pal4.png"] = {"w": wq, "h": hq, "depth": 4,
        "hash": fnv_pixels([pal[i] + (trns[i],) for row in p4 for i in row]),
        "pixels": [pal[i] + (trns[i],) for row in p4 for i in row],
        "palette": [pal[i] + (trns[i] if i < len(trns) else 255,) for i in range(8)],
        "indices": [i for row in p4 for i in row]}

    # 16-bit RGB Adam7 (high-byte downscale)
    w16, h16 = 5, 4
    rgb16 = [[((x*4096 + y*1024 + 257), (y*5000 + x*333 + 17), (x*777 + y*99 + 31)) for x in range(w16)] for y in range(h16)]
    FIX.joinpath("adam7_rgb16.png").write_bytes(make_png_adam7(w16, h16, 16, 2, rgb16))
    meta["adam7_rgb16.png"] = {"w": w16, "h": h16, "depth": 48,
        "hash": fnv_pixels([((r >> 8) & 255, (g >> 8) & 255, (b >> 8) & 255, 255)
                            for row in rgb16 for r, g, b in row])}

    # APNG base image + ignored animation chunks
    wap, hap = 4, 3
    apx = []
    for y in range(hap):
        for x in range(wap):
            apx.append((x * 50 + 10, y * 60 + 20, (x + y) * 25 + 5, 255 if x else 128))
    FIX.joinpath("apng.png").write_bytes(make_apng_base(wap, hap, apx))
    meta["apng.png"] = {"w": wap, "h": hap, "depth": 32, "hash": fnv_pixels(apx)}

    # ---- DXT2/4 fixtures + DXT3/5 reference blocks -----------------------
    # 4x4 blocks with pixels varying so index bits exercise alpha/color.
    c0 = 0xF800  # red
    c1 = 0x07E0  # green: c0 > c1 (4-color mode)
    idxs = [0, 1, 2, 3] * 4
    alphas = [min(15, i + 1) for i in range(16)]
    aidx = [0, 1, 2, 3, 4, 5, 6, 7] * 2
    blk2 = dxt3_block(alphas, c0, c1, idxs)
    blk3 = blk2
    blk4 = dxt5_block(200, 40, aidx, c0, c1, idxs)
    blk5 = blk4
    mt = {}
    def add_dxt_fixture(name, comp, block):
        tx = make_d3d8_texture(name, 0x0200, 4, 4, 16, 1, True, comp, [block])
        FIX.joinpath(name + ".txd").write_bytes(txd([tx]))
        pixels = decode_dxt_block_level(block, 4, 4, comp)
        mt[name] = {"platform": 8, "w": 4, "h": 4, "levels": 1,
                    "hash": fnv_pixels(pixels), "pixels": pixels}
    add_dxt_fixture("dxt2", 2, blk2)
    add_dxt_fixture("dxt3", 3, blk3)
    add_dxt_fixture("dxt4", 4, blk4)
    add_dxt_fixture("dxt5", 5, blk5)
    # DXT1 cutout used for Xbox removeMask test
    cut_idx = [3 if i % 4 == 3 else i % 3 for i in range(16)]
    blk1_cut = dxt1_block(0x001F, 0xFFE0, cut_idx)  # c0 <= c1
    meta["dxt_fixtures"] = mt
    mt = {}

    # ---- D3D8/D3D9 palette / extended format fixtures --------------------
    p8pal = b"".join(bytes(((i*7)&255, (i*13)&255, (i*29)&255, (i*11)&255)) for i in range(256))
    p4pal = b"".join(bytes(((i*17)&255, (i*9)&255, (i*5)&255, 128+(i*4)&127)) for i in range(32))
    raw8 = bytes([0, 1, 2, 3, 4, 5, 6, 7])
    # Include a retained raw plugin extension (UserData id 0x11F) to cover
    # texture plugin/extension metadata and ref_count=1.
    ext_plugin = chunk(0x11F, bytes([1, 0, 0, 0]), 0, 0)
    ext_chunk = chunk(ID_EXTENSION, ext_plugin, 0x34003, 0xFFFF)
    tx = make_d3d8_texture("d3d8_pal8_noalpha", 0x2500, 4, 2, 8, 1, False, 0,
                           [raw8], palette=p8pal, ext=ext_chunk)
    FIX.joinpath("d3d8_pal8_noalpha.txd").write_bytes(txd([tx]))
    exp = []
    for idx in raw8:
        r, g, b, a = p8pal[idx*4:idx*4+4]
        exp.append((r, g, b, 255))  # has_alpha false -> palette alpha forced 255
    mt["d3d8_pal8_noalpha"] = {"platform": 8, "w": 4, "h": 2, "levels": 1,
                               "hash": fnv_pixels(exp), "ext_plugins": 1}

    raw4 = bytes([0x31, 0x42, 0x53, 0x64])  # low nibble first
    tx = make_d3d8_texture("d3d8_pal4_alpha", 0x4500, 4, 2, 4, 1, True, 0,
                           [raw4], palette=p4pal)
    FIX.joinpath("d3d8_pal4_alpha.txd").write_bytes(txd([tx]))
    exp = []
    for byte in raw4:
        for nib in (byte & 0xF, (byte >> 4) & 0xF):
            r, g, b, a = p4pal[nib*4:nib*4+4]
            exp.append((r, g, b, a))
    mt["d3d8_pal4_alpha"] = {"platform": 8, "w": 4, "h": 2, "levels": 1,
                              "hash": fnv_pixels(exp)}

    # D3D9 P8 palette alpha + A8P8 + 16-bit channels + L16
    rawidx = bytes([3, 2, 1, 0])
    tx = make_d3d9_texture("d3d9_p8", 0x2500, 41, 4, 1, 8, 1, 1, [rawidx], palette=p8pal)
    FIX.joinpath("d3d9_p8.txd").write_bytes(txd([tx]))
    exp = [tuple(p8pal[i*4:i*4+4]) for i in rawidx]
    mt["d3d9_p8"] = {"platform": 9, "w": 4, "h": 1, "levels": 1, "hash": fnv_pixels(exp)}

    a8p8 = bytes([2, 100, 1, 255, 0, 0, 3, 128])
    tx = make_d3d9_texture("d3d9_a8p8", 0x2500, 40, 2, 2, 16, 1, 1, [a8p8], palette=p8pal)
    FIX.joinpath("d3d9_a8p8.txd").write_bytes(txd([tx]))
    exp = []
    for k in range(4):
        idx = a8p8[k*2]; a = a8p8[k*2+1]
        r, g, b, _ = p8pal[idx*4:idx*4+4]
        exp.append((r, g, b, a))
    mt["d3d9_a8p8"] = {"platform": 9, "w": 2, "h": 2, "levels": 1, "hash": fnv_pixels(exp)}

    g16 = struct.pack("<II", 0x1234ABCD, 0x5678EF01)
    tx = make_d3d9_texture("d3d9_g16r16", 0x0500, 34, 2, 1, 32, 1, 1, [g16])
    FIX.joinpath("d3d9_g16r16.txd").write_bytes(txd([tx]))
    exp = []
    for v in struct.unpack("<II", g16):
        r = (v & 0xFFFF) >> 8; g = (v >> 16) >> 8
        exp.append((r, g, 0, 255))
    mt["d3d9_g16r16"] = {"platform": 9, "w": 2, "h": 1, "levels": 1, "hash": fnv_pixels(exp)}

    a16 = struct.pack("<HHHH", 0x1122, 0x3344, 0x5566, 0x7788)
    tx = make_d3d9_texture("d3d9_a16b16g16r16", 0x0500, 36, 1, 1, 64, 1, 1, [a16])
    FIX.joinpath("d3d9_a16b16g16r16.txd").write_bytes(txd([tx]))
    exp = [(0x11, 0x33, 0x55, 0x77)]
    mt["d3d9_a16b16g16r16"] = {"platform": 9, "w": 1, "h": 1, "levels": 1, "hash": fnv_pixels(exp)}

    l16 = struct.pack("<HH", 0x7F80, 0x1234)
    tx = make_d3d9_texture("d3d9_l16", 0x0500, 81, 2, 1, 16, 1, 1, [l16])
    FIX.joinpath("d3d9_l16.txd").write_bytes(txd([tx]))
    exp = [(0x7F, 0x7F, 0x7F, 255), (0x12, 0x12, 0x12, 255)]
    mt["d3d9_l16"] = {"platform": 9, "w": 2, "h": 1, "levels": 1, "hash": fnv_pixels(exp)}

    # D3D9 depth / float formats must reject decode (librw rasterToImage ERR).
    tx = make_d3d9_texture("d3d9_depth_reject", 0x0500, 75, 2, 1, 32, 1, 1, [bytes(8)])
    FIX.joinpath("d3d9_depth_reject.txd").write_bytes(txd([tx]))
    mt["d3d9_depth_reject"] = {"platform": 9, "w": 2, "h": 1, "levels": 1, "reject": True}
    tx = make_d3d9_texture("d3d9_float_reject", 0x0500, 114, 2, 1, 32, 1, 1, [bytes(8)])
    FIX.joinpath("d3d9_float_reject.txd").write_bytes(txd([tx]))
    mt["d3d9_float_reject"] = {"platform": 9, "w": 2, "h": 1, "levels": 1, "reject": True}

    # GL3 native C8888/C1555 (GL3 write has no palette).
    gl3raw = bytes([1,2,3,128, 10,20,30,255])
    tx = make_gl3_texture("gl3_c8888", 0x500, 2, 1, 32, 1, 0, 0, 0, [gl3raw])
    FIX.joinpath("gl3_c8888.txd").write_bytes(txd([tx]))
    mt["gl3_c8888"] = {"platform": 12, "w": 2, "h": 1, "levels": 1,
                       "hash": fnv_pixels([(1,2,3,128), (10,20,30,255)])}

    gl3rgb = bytes([10,20,30, 40,50,60, 70,80,90])
    tx = make_gl3_texture("gl3_c888", 0x600, 3, 1, 24, 1, 0, 0, 0, [gl3rgb])
    FIX.joinpath("gl3_c888.txd").write_bytes(txd([tx]))
    mt["gl3_c888"] = {"platform": 12, "w": 3, "h": 1, "levels": 1,
                      "hash": fnv_pixels([(10,20,30,255),(40,50,60,255),(70,80,90,255)])}

    # GL3 C1555 is RGBA5551: A bit0, B bits1-5, G bits6-10, R bits11-15
    gwords = [ (31<<11)|(16<<6)|(8<<1)|1, (10<<11)|(20<<6)|(31<<1)|0 ]
    gl3_1555 = b"".join(struct.pack("<H", wd) for wd in gwords)
    tx = make_gl3_texture("gl3_c1555", 0x100, 2, 1, 16, 1, 0, 0, 0, [gl3_1555])
    FIX.joinpath("gl3_c1555.txd").write_bytes(txd([tx]))
    def glc1555(wd):
        a = 255 if (wd & 1) else 0
        r = ((wd >> 11) & 31) * 255 // 31
        g = ((wd >> 6) & 31) * 255 // 31
        b = ((wd >> 1) & 31) * 255 // 31
        return (r,g,b,a)
    mt["gl3_c1555"] = {"platform": 12, "w": 2, "h": 1, "levels": 1,
                       "hash": fnv_pixels([glc1555(w) for w in gwords])}

    # ---- PS2 fixtures ----------------------------------------------------
    # PSMCT32 C8888 newstyle (data packet starts with 0x50 header), alpha /128
    w, h = 4, 4
    px32 = []
    raw = bytearray(b"\xAA" * 0x50)
    for y in range(h):
        for x in range(w):
            r = (x*50 + y*10) & 255; g = (y*60 + x*7) & 255; b = (x*y*13) & 255
            a128 = [0, 16, 64, 128][(x + y) % 4]
            raw += bytes((r, g, b, a128))
            px32.append((r, g, b, ((a128 * 255) // 128) & 0xFF))
    tx = make_ps2_texture("ps2_ct32_new", w, h, 32, 0x0504, 2, 0x34003,
                          0x50 + w*h*4, 0, w*h*4, (0 << 20), 0,
                          bytes(raw), b"")
    FIX.joinpath("ps2_ct32_new.txd").write_bytes(txd([tx]))
    mt["ps2_ct32_new"] = {"platform": 4, "w": w, "h": h, "levels": 1,
                          "hash": fnv_pixels(px32)}

    # old style PSMCT32 (version 0) raw pixels at offset 0
    pxold = []
    raw = bytearray()
    for i in range(16):
        r = i * 11 & 255; g = i * 7 & 255; b = i * 3 & 255; a128 = (i * 8) & 127
        raw += bytes((r, g, b, a128))
        pxold.append((r, g, b, ((a128 * 255) // 128) & 0xFF))
    tx = make_ps2_texture("ps2_ct32_old", 4, 4, 32, 0x0504, 0, 0x34003,
                          len(raw), 0, len(raw), 0, 0, bytes(raw), b"")
    FIX.joinpath("ps2_ct32_old.txd").write_bytes(txd([tx]))
    mt["ps2_ct32_old"] = {"platform": 4, "w": 4, "h": 4, "levels": 1,
                          "hash": fnv_pixels(pxold)}

    # PSMCT24 C888 stored in 4-byte slots, alpha 255
    px24 = []
    raw = bytearray(b"\0" * 0x50)
    for i in range(16):
        r = (i*13)&255; g = (i*17)&255; b = (i*19)&255
        raw += bytes((r, g, b, 0x80))
        px24.append((r, g, b, 255))
    tx = make_ps2_texture("ps2_ct24", 4, 4, 24, 0x0604, 2, 0x34003,
                          0x50 + 64, 0, 64, 0, 0, bytes(raw), b"")
    FIX.joinpath("ps2_ct24.txd").write_bytes(txd([tx]))
    mt["ps2_ct24"] = {"platform": 4, "w": 4, "h": 4, "levels": 1,
                      "hash": fnv_pixels(px24)}

    # PSMCT16S C1555 ABGR1555
    words = [0x8000 | ((i*3)&31)<<10 | ((i*5)&31)<<5 | ((i*7)&31) for i in range(16)]
    raw = bytearray(b"\0" * 0x50)
    px1555 = []
    for wd in words:
        raw += struct.pack("<H", wd)
        a = 255 if (wd & 0x8000) else 0
        r = (wd & 31) * 255 // 31
        g = ((wd >> 5) & 31) * 255 // 31
        b = ((wd >> 10) & 31) * 255 // 31
        px1555.append((r, g, b, a))
    tx = make_ps2_texture("ps2_c1555", 4, 4, 16, 0x0104, 2, 0x34003,
                          0x50 + 32, 0, 32, 0, 0, bytes(raw), b"")
    FIX.joinpath("ps2_c1555.txd").write_bytes(txd([tx]))
    mt["ps2_c1555"] = {"platform": 4, "w": 4, "h": 4, "levels": 1,
                       "hash": fnv_pixels(px1555)}

    # PSMCT16S C555 (opaque, ABGR1555 bits with alpha forced 255)
    words = [((i*3)&31)<<10 | ((i*5)&31)<<5 | ((i*7)&31) for i in range(16)]
    raw = bytearray(b"\0" * 0x50)
    px555 = []
    for wd in words:
        raw += struct.pack("<H", wd)
        r = (wd & 31) * 255 // 31
        g = ((wd >> 5) & 31) * 255 // 31
        b = ((wd >> 10) & 31) * 255 // 31
        px555.append((r, g, b, 255))
    tx = make_ps2_texture("ps2_c555", 4, 4, 16, 0x0A04, 2, 0x34003,
                          0x50 + 32, 0, 32, 0, 0, bytes(raw), b"")
    FIX.joinpath("ps2_c555.txd").write_bytes(txd([tx]))
    mt["ps2_c555"] = {"platform": 4, "w": 4, "h": 4, "levels": 1, "reject": True}

    # PS2 PAL8 SWIZZLED8 newstyle, CSM1 palette swap + alpha /128
    w, h = 16, 8
    logw, stride = ps2_logw(w)
    # desired linear indices (padded stride==w)
    lin = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            lin[y*w + x] = (x + y * 3) % 16
    sw = ps2_encode_swizzled8(lin, w, h)
    # raw palette bytes RGBA with alpha <= 128; expected applies swap then scale
    rawpal = bytearray()
    for i in range(256):
        r = (i * 3) & 255; g = (i * 5) & 255; b = (i * 7) & 255
        a128 = (i * 2) % 129
        rawpal += bytes((r, g, b, a128))
    # expected decoded palette: swap CSM1 then scale alpha
    dec_pal = []
    entries = [tuple(rawpal[i*4:i*4+4]) for i in range(256)]
    for i in range(256):
        if (i & 0x18) == 0x10:
            j = i ^ 0x18
            entries[i], entries[j] = entries[j], entries[i]
    for i in range(256):
        r, g, b, a = entries[i]
        dec_pal.append((r, g, b, ((a * 255) // 128) & 0xFF))
    px = [dec_pal[lin[y*w + x]] for y in range(h) for x in range(w)]
    pixel_packet = bytes(b"\0" * 0x50) + sw
    palette_packet = bytes(b"\0" * 0x50) + bytes(rawpal)
    assert len(pixel_packet) == 0x50 + w*h
    assert len(palette_packet) == 0x50 + 1024
    tx = make_ps2_texture("ps2_pal8_new", w, h, 8, 0x2504, 2, 0x34003,
                          len(pixel_packet), len(palette_packet),
                          w*h + 256, (0x13 << 20), 0,
                          pixel_packet, palette_packet)
    FIX.joinpath("ps2_pal8_new.txd").write_bytes(txd([tx]))
    mt["ps2_pal8_new"] = {"platform": 4, "w": w, "h": h, "levels": 1,
                          "palette_len": 256, "hash": fnv_pixels(px)}

    # PS2 PAL8 oldstyle version 0: unswizzled (SWIZZLED8 cleared) data
    # at offset 0, palette after pixel bytes
    sw = bytes(lin)
    rawpal2 = bytes(rawpal)
    # oldstyle palette in file is after pixelSize; expected same formula
    entries2 = [tuple(rawpal2[i*4:i*4+4]) for i in range(256)]
    for i in range(256):
        if (i & 0x18) == 0x10:
            j = i ^ 0x18
            entries2[i], entries2[j] = entries2[j], entries2[i]
    dec_pal2 = [(r, g, b, ((a*255)//128)&0xFF) for r, g, b, a in entries2]
    px2 = [dec_pal2[lin[y*w + x]] for y in range(h) for x in range(w)]
    tx = make_ps2_texture("ps2_pal8_old", w, h, 8, 0x2504, 0, 0x34003,
                          len(sw), len(rawpal2), w*h + 256, (0x13 << 20), 0,
                          sw, rawpal2)
    FIX.joinpath("ps2_pal8_old.txd").write_bytes(txd([tx]))
    mt["ps2_pal8_old"] = {"platform": 4, "w": w, "h": h, "levels": 1,
                          "palette_len": 256, "hash": fnv_pixels(px2)}

    # PS2 PAL4 SWIZZLED4 (header_version > 0x31000) newstyle
    w, h = 32, 8
    indices = [((x + y * 2) % 16) for y in range(h) for x in range(w)]
    packed_lin = pack_pal4_low_first(indices)
    sw4 = ps2_encode_swizzled4(packed_lin, w, h)
    rawpal4 = bytearray()
    for i in range(16):
        rawpal4 += bytes(((i*17)&255, (i*23)&255, (i*31)&255, (i*8)&255))
    dec_pal4 = []
    for i in range(16):
        r, g, b, a = rawpal4[i*4:i*4+4]
        dec_pal4.append((r, g, b, ((a*255)//128)&0xFF))
    px4 = [dec_pal4[idx] for idx in indices]
    pixel_packet = bytes(b"\0" * 0x50) + sw4
    palette_packet = bytes(b"\0" * 0x50) + bytes(rawpal4)
    assert len(pixel_packet) == 0x50 + len(packed_lin)
    assert len(palette_packet) == 0x50 + 64
    tx = make_ps2_texture("ps2_pal4_new", w, h, 4, 0x4504, 2, 0x34003,
                          len(pixel_packet), len(palette_packet),
                          w*h//2 + 16, (0x14 << 20), 0,
                          pixel_packet, palette_packet)
    FIX.joinpath("ps2_pal4_new.txd").write_bytes(txd([tx]))
    mt["ps2_pal4_new"] = {"platform": 4, "w": w, "h": h, "levels": 1,
                          "palette_len": 16, "hash": fnv_pixels(px4)}

    # ---- Xbox fixtures ---------------------------------------------------
    # DXT1 no alpha -> removeMask bits set to 255; cutout block
    raw = blk1_cut
    tx = make_xbox_texture("xbox_dxt1_noalpha", 0x0200, 0x0C, 4, 4, 16, 1,
                           False, len(raw), raw)
    FIX.joinpath("xbox_dxt1_noalpha.txd").write_bytes(txd([tx]))
    pixels = [(r, g, b, 255) for r, g, b, a in decode_dxt_block_level(raw, 4, 4, 1)]
    mt["xbox_dxt1_noalpha"] = {"platform": 5, "w": 4, "h": 4, "levels": 1,
                               "hash": fnv_pixels(pixels)}

    tx = make_xbox_texture("xbox_dxt1_alpha", 0x0200, 0x0C, 4, 4, 16, 1,
                           True, len(raw), raw)
    FIX.joinpath("xbox_dxt1_alpha.txd").write_bytes(txd([tx]))
    pixels = decode_dxt_block_level(raw, 4, 4, 1)
    mt["xbox_dxt1_alpha"] = {"platform": 5, "w": 4, "h": 4, "levels": 1,
                             "hash": fnv_pixels(pixels)}

    # Xbox DXT5 block
    raw = blk4
    tx = make_xbox_texture("xbox_dxt5", 0x0100, 0x0F, 4, 4, 16, 1,
                           True, len(raw), raw)
    FIX.joinpath("xbox_dxt5.txd").write_bytes(txd([tx]))
    pixels = decode_dxt_block_level(raw, 4, 4, 5)
    mt["xbox_dxt5"] = {"platform": 5, "w": 4, "h": 4, "levels": 1,
                       "hash": fnv_pixels(pixels)}

    # Xbox C8888 swizzled 8x4, raw BGRA memory order
    w, h = 8, 4
    desired = []
    rawpix = bytearray()
    for y in range(h):
        for x in range(w):
            r = (x*33 + y*11) & 255; g = (y*47 + x*5) & 255; b = (x*y*17 + 9) & 255; a = (x*29 + y*7) & 255
            desired.append((r, g, b, a))
            rawpix += bytes((b, g, r, a))  # linear raw bytes stored as BGRA
    sw, _ = xbox_encode_swizzled(bytes(rawpix), w, h, 4)
    tx = make_xbox_texture("xbox_c8888", 0x0500, 0x00, w, h, 32, 1, True, len(sw), sw)
    FIX.joinpath("xbox_c8888.txd").write_bytes(txd([tx]))
    mt["xbox_c8888"] = {"platform": 5, "w": w, "h": h, "levels": 1,
                        "hash": fnv_pixels(desired)}

    # Xbox C1555 swizzled 6x4 (non-power-of-two width exercises mask algorithm)
    w, h = 6, 4
    rawpix = bytearray()
    desired = []
    for y in range(h):
        for x in range(w):
            a = 1 if (x + y) % 2 else 0
            r5 = (x * 5 + y * 3) & 31
            g5 = (x * 2 + y * 7) & 31
            b5 = (x * 11 + y * 13) & 31
            word = (a << 15) | (r5 << 10) | (g5 << 5) | b5
            rawpix += struct.pack("<H", word)
            desired.append((r5*255//31, g5*255//31, b5*255//31, 255 if a else 0))
    sw, _ = xbox_encode_swizzled(bytes(rawpix), w, h, 2)
    tx = make_xbox_texture("xbox_c1555", 0x0100, 0x00, w, h, 16, 1, True, len(sw), sw)
    FIX.joinpath("xbox_c1555.txd").write_bytes(txd([tx]))
    mt["xbox_c1555"] = {"platform": 5, "w": w, "h": h, "levels": 1,
                        "hash": fnv_pixels(desired)}

    # Xbox P8 palette (BGRA palette bytes in file) + swizzled indices
    w, h = 4, 4
    palraw = bytearray()
    dec_pal = []
    for i in range(256):
        b = (i * 3) & 255; g = (i * 5) & 255; r = (i * 7) & 255; a = 255 - (i & 127)
        palraw += bytes((b, g, r, a))
        dec_pal.append((r, g, b, a))
    idxs = [(x + y * 2) % 16 for y in range(h) for x in range(w)]
    sw, _ = xbox_encode_swizzled(bytes(idxs), w, h, 1)
    tx = make_xbox_texture("xbox_p8", 0x2500, 0x00, w, h, 8, 1, True, len(sw), sw,
                           palette=bytes(palraw))
    FIX.joinpath("xbox_p8.txd").write_bytes(txd([tx]))
    mt["xbox_p8"] = {"platform": 5, "w": w, "h": h, "levels": 1,
                     "palette_len": 256, "hash": fnv_pixels([dec_pal[i] for i in idxs])}

    # Xbox unsupported C565 -> librw xbox rasterToImage asserts unsupported
    tx = make_xbox_texture("xbox_c565_reject", 0x0200, 0x00, 4, 4, 16, 1,
                           True, 32, bytes(32))
    FIX.joinpath("xbox_c565_reject.txd").write_bytes(txd([tx]))
    mt["xbox_c565_reject"] = {"platform": 5, "w": 4, "h": 4, "levels": 1, "reject": True}


    # small RGBA image for palettize/quantizer tests (distinct colors <= palette)
    wq, hq = 4, 4
    psrc = []
    for y in range(hq):
        for x in range(wq):
            idx = (x + y * 2) % 6
            psrc.append(((idx*40+10)&255, (idx*30+20)&255, (idx*20+35)&255, [255,255,128,255,64,255][idx]))
    def make_simple_png(w, h, pixels):
        raw = bytearray()
        for y in range(h):
            raw.append(0)
            for x in range(w):
                raw += bytes(pixels[y*w+x])
        out = bytearray(b"\x89PNG\r\n\x1a\n")
        out += png_chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        out += png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        out += png_chunk(b"IEND", b"")
        return bytes(out)
    FIX.joinpath("pal_src.png").write_bytes(make_simple_png(wq, hq, psrc))
    meta["pal_src.png"] = {"w": wq, "h": hq, "depth": 32, "hash": fnv_pixels(psrc), "pixels": psrc}

    # GL3 bottom-up row order fixtures (height 2) + DXT1 4x4 bottom-up flip.
    raw2rows = bytes([1,2,3,128, 10,20,30,255]) + bytes([100,110,120,255, 200,210,220,64])
    # stored bottom-up: last row first in raster memory
    gl3rows = bytes([100,110,120,255, 200,210,220,64]) + bytes([1,2,3,128, 10,20,30,255])
    tx = make_gl3_texture("gl3_c8888_rows", 0x500, 2, 2, 32, 1, 0, 0, 0, [gl3rows])
    FIX.joinpath("gl3_c8888_rows.txd").write_bytes(txd([tx]))
    mt["gl3_c8888_rows"] = {"platform": 12, "w": 2, "h": 2, "levels": 1,
                            "hash": fnv_pixels([(1,2,3,128),(10,20,30,255),(100,110,120,255),(200,210,220,64)])}
    gl3rgbrows = bytes([40,50,60, 70,80,90, 100,110,120]) + bytes([10,20,30, 4,5,6, 7,8,9])
    tx = make_gl3_texture("gl3_c888_rows", 0x600, 3, 2, 24, 1, 0, 0, 0, [gl3rgbrows])
    FIX.joinpath("gl3_c888_rows.txd").write_bytes(txd([tx]))
    mt["gl3_c888_rows"] = {"platform": 12, "w": 3, "h": 2, "levels": 1,
                           "hash": fnv_pixels([(10,20,30,255),(4,5,6,255),(7,8,9,255),
                                               (40,50,60,255),(70,80,90,255),(100,110,120,255)])}
    # GL3 DXT1 bottom-up 4x4 block (one block flipped row pairs = bytes 4..7 reversed)
    topblk = blk1_cut
    glblk = bytearray(topblk)
    glblk[4], glblk[5], glblk[6], glblk[7] = topblk[7], topblk[6], topblk[5], topblk[4]
    tx = make_gl3_texture("gl3_dxt1", 0x0200, 4, 4, 16, 1, 0, 2, 1, [bytes(glblk)])
    FIX.joinpath("gl3_dxt1.txd").write_bytes(txd([tx]))
    mt["gl3_dxt1"] = {"platform": 12, "w": 4, "h": 4, "levels": 1,
                      "hash": fnv_pixels(decode_dxt_block_level(topblk, 4, 4, 1))}

    tx = make_d3d9_texture("d3d9_cube_reject", 0x0500, 21, 2, 1, 32, 1, 3, [bytes(8)])
    FIX.joinpath("d3d9_cube_reject.txd").write_bytes(txd([tx]))
    mt["d3d9_cube_reject"] = {"platform": 9, "w": 2, "h": 1, "levels": 1, "reject": True}
    meta["txd_fixtures"] = mt
    write_cases()
    meta["real"] = write_real_manifest()
    (OUT / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta

if __name__ == "__main__":
    m = write_all()
    print("wrote fixtures", len(m.get("txd_fixtures", {})), "txd")
