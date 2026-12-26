#!/usr/bin/env python3
"""Codec fixtures for the Vine librw port test (generated, never committed).

Each fixture records expected canonical RGBA pixels (0xAARRGGBB, top-left
origin) so both run.py (file generation) and verify.py (expected hashes) share
the same independently-defined reference data.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

FIX_DIR = Path("/tmp/opencode/librw-fixtures")


def rgb565(c):
    r5 = (c >> 11) & 31
    g6 = (c >> 5) & 63
    b5 = c & 31
    return (r5 * 255 // 31, g6 * 255 // 63, b5 * 255 // 31)


def fnv_pixels(pixels):
    h = 0x811C9DC5
    for r, g, b, a in pixels:
        w = ((a & 255) << 24) | ((r & 255) << 16) | ((g & 255) << 8) | (b & 255)
        for byte in (w & 0xFF, (w >> 8) & 0xFF, (w >> 16) & 0xFF, (w >> 24) & 0xFF):
            h = ((h ^ byte) * 0x01000193) & 0xFFFFFFFF
    return h


def png_chunk(typ: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + typ + data + struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF)


def make_png(width, height, bit_depth, color_type, rows_raw, palette=None, trns=None, filters=None):
    """rows_raw: list of rows of raw scanline bytes (unfiltered, not incl filter)."""
    out = bytearray(b"\x89PNG\r\n\x1a\n")
    ihdr = struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, 0)
    out += png_chunk(b"IHDR", ihdr)
    if palette is not None:
        out += png_chunk(b"PLTE", bytes(palette))
    if trns is not None:
        out += png_chunk(b"tRNS", bytes(trns))
    bpp = max(1, (bit_depth * {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type] + 7) // 8)
    filtered = bytearray()
    prev = bytes(len(rows_raw[0]))
    for y, row in enumerate(rows_raw):
        f = (filters[y % len(filters)] if filters else 0)
        buf = bytearray(row)
        for i in range(len(row)):
            a = row[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 0:
                pr = 0
            elif f == 1:
                pr = a
            elif f == 2:
                pr = b
            elif f == 3:
                pr = (a + b) // 2
            else:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
            buf[i] = (row[i] - pr) & 0xFF
        filtered.append(f)
        filtered += buf
        prev = row
    out += png_chunk(b"IDAT", zlib.compress(bytes(filtered), 6))
    out += png_chunk(b"IEND", b"")
    return bytes(out)


def make_tga(width, height, depth, pixels, rle=False, top=True, palette=None, cmap_depth=0, gray=False):
    out = bytearray()
    idlen = 0
    cmap_type = 1 if palette is not None else 0
    base_type = 3 if gray else (1 if palette is not None else 2)
    img_type = base_type + (8 if rle else 0)
    desc = (0x20 if top else 0) | (8 if depth == 32 else 0)
    out += struct.pack("<BBBHHBHHHHBB", idlen, cmap_type, img_type, 0,
                       len(palette) if palette is not None else 0, cmap_depth,
                       0, 0, width, height, depth, desc)
    if palette is not None:
        for r, g, b, a in palette:
            if cmap_depth == 24:
                out += bytes([b, g, r])
            else:
                out += bytes([b, g, r, a])
    # pixels list row-major top-left; TGA stored in its origin order
    rows = list(range(height)) if top else list(range(height - 1, -1, -1))
    seq = []
    for y in rows:
        for x in range(width):
            seq.append(pixels[y * width + x])

    def encode_pixel(px):
        r, g, b, a = px
        if gray:
            return bytes([r])
        if palette is not None:
            return bytes([px[0]])
        if depth == 24:
            return bytes([b, g, r])
        if depth == 32:
            return bytes([b, g, r, a])
        if depth == 16:
            r5, g5, b5 = r * 31 // 255, g * 31 // 255, b * 31 // 255
            a1 = 1 if a >= 128 else 0
            c = (a1 << 15) | (r5 << 10) | (g5 << 5) | b5
            return bytes([c & 0xFF, c >> 8])
        raise ValueError(depth)

    if not rle:
        for px in seq:
            out += encode_pixel(px)
    else:
        i = 0
        while i < len(seq):
            if i + 1 < len(seq) and seq[i] == seq[i + 1]:
                j = i + 1
                while j < len(seq) and seq[j] == seq[i] and j - i < 128:
                    j += 1
                out.append(0x80 | (j - i - 1))
                out += encode_pixel(seq[i])
                i = j
            else:
                j = i
                while j < len(seq) and j - i < 128:
                    if j + 1 < len(seq) and seq[j] == seq[j + 1]:
                        break
                    j += 1
                out.append(j - i - 1)
                for k in range(i, j):
                    out += encode_pixel(seq[k])
                i = j
    return bytes(out)


def make_bmp(width, height, bpp, pixels, palette=None, bitfields=None, top_down=False):
    out = bytearray()
    if bpp <= 8:
        row_raw = ((width * bpp + 31) // 32) * 4
        def pack_row(row):
            if bpp == 8:
                return bytes(p[0] for p in row) + bytes(row_raw - width)
            return b""
        pal_bytes = b""
        if palette is not None:
            for (r, g, b, a) in palette:
                pal_bytes += bytes([b, g, r, 0])
    elif bpp == 24:
        row_raw = ((width * 3 + 3) // 4) * 4
        def pack_row(row):
            d = bytearray()
            for r, g, b, a in row:
                d += bytes([b, g, r])
            d += bytes(row_raw - width * 3)
            return bytes(d)
        pal_bytes = b""
    elif bpp == 32:
        row_raw = width * 4
        def pack_row(row):
            d = bytearray()
            for r, g, b, a in row:
                d += bytes([b, g, r, a])
            return bytes(d)
        pal_bytes = b""
    elif bpp == 16:
        row_raw = ((width * 2 + 3) // 4) * 4
        def pack_row(row):
            d = bytearray()
            for r, g, b, a in row:
                if bitfields:
                    rm, gm, bm, am = bitfields
                    def put(v, mask):
                        sh = (mask & -mask).bit_length() - 1
                        bits = bin(mask).count("1")
                        mx = (1 << bits) - 1
                        return ((v * mx // 255) << sh) & mask
                    c = put(r, rm) | put(g, gm) | put(b, bm) | (put(a, am) if am else 0)
                else:
                    r5, g5, b5 = r * 31 // 255, g * 31 // 255, b * 31 // 255
                    c = (r5 << 10) | (g5 << 5) | b5
                d += bytes([c & 0xFF, (c >> 8) & 0xFF])
            d += bytes(row_raw - width * 2)
            return bytes(d)
        pal_bytes = b""
    else:
        raise ValueError(bpp)

    # Order: file header + DIB.
    if bitfields:
        header_size = 40
        masks = struct.pack("<IIII", *bitfields)
        palette_offset = 14 + header_size + len(masks)
    else:
        header_size = 40
        masks = b""
        palette_offset = 14 + header_size
    palette_data = bytes(pal_bytes)
    data_offset = palette_offset + len(palette_data)
    h = -height if top_down else height
    out += b"BM"
    out += struct.pack("<IHHI", data_offset, 0, 0, data_offset)
    out += struct.pack("<IiiHHIIiiII", header_size, width, h, 1, bpp,
                       3 if bitfields else 0, 0, 2835, 2835, 0, 0)
    if bitfields:
        out += masks
    out += palette_data
    rows = range(height) if top_down else range(height - 1, -1, -1)
    for y in rows:
        row = [pixels[y * width + x] for x in range(width)]
        out += pack_row(row)
    return bytes(out)


def build_all():
    """Return dict name -> (bytes, metadata dict with expected canonical hash)."""
    files = {}
    meta = {}

    def add(name, data, width, height, depth, indexed, pixels):
        files[name] = data
        meta[name] = {
            "width": width, "height": height, "depth": depth,
            "indexed": indexed, "hash": fnv_pixels(pixels),
        }

    # ---- PNG fixtures via PIL for natural encodings -----------------------
    from PIL import Image

    def pil_case(name, mode, w, h, maker, indexed=False):
        im = Image.new(mode, (w, h))
        px = im.load()
        for y in range(h):
            for x in range(w):
                px[x, y] = maker(x, y)
        rgba = im.convert("RGBA")
        pixels = list(rgba.getdata())
        import io
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        # depth expected by our metadata: bpp bits-ish; verifier only checks hash/dims
        add(name, buf.getvalue(), w, h, {"RGBA": 32, "RGB": 24, "L": 8, "LA": 16, "1": 1, "P": 8}[mode], indexed, pixels)

    pil_case("rgba.png", "RGBA", 16, 12,
             lambda x, y: ((x * 17) & 255, (y * 21) & 255, ((x + y) * 13) & 255, 255 if (x + y) % 3 else (x * 13) & 255))
    pil_case("test.png", "RGBA", 16, 12,
             lambda x, y: ((x * 17) & 255, (y * 21) & 255, ((x + y) * 13) & 255, 255 if (x + y) % 3 else (x * 13) & 255))
    pil_case("rgb.png", "RGB", 13, 11,
             lambda x, y: ((x * 19) & 255, (y * 23) & 255, (x * y * 7) & 255))
    pal = Image.new("P", (10, 9))
    pal_pixels = []
    pal.putpalette([(i * 16) & 255 for i in range(768)])
    for y in range(9):
        for x in range(10):
            pal.putpixel((x, y), (x + y * 3) % 16)
    rgba = pal.convert("RGBA")
    pixels = list(rgba.getdata())
    import io
    buf = io.BytesIO()
    pal.save(buf, format="PNG")
    add("pal.png", buf.getvalue(), 10, 9, 8, True, pixels)
    pil_case("gray.png", "L", 9, 7, lambda x, y: (x * 29 + y * 17) & 255)
    pil_case("graya.png", "LA", 8, 6, lambda x, y: ((x * 31 + y * 11) & 255, (x * y * 9) & 255))
    pil_case("bw1.png", "1", 13, 5, lambda x, y: 255 if (x + y) % 2 else 0)

    # ---- PNG manual: 16-bit gray, 16-bit RGBA, RGB tRNS, palette4+tRNS --
    w, h = 5, 4
    vals = [[(y * w + x) * 1000 + 257 for x in range(w)] for y in range(h)]
    rows = [b"".join(struct.pack(">H", v) for v in row) for row in vals]
    pixels = [((v >> 8) & 255, (v >> 8) & 255, (v >> 8) & 255, 255) for row in vals for v in row]
    add("gray16.png", make_png(w, h, 16, 0, rows, filters=[0, 1, 2, 3]), w, h, 16, False, pixels)

    w, h = 4, 3
    vals = [[[(((y * w + x) * 40 + c * 17) & 0xFFFF) for c in range(4)]
             for x in range(w)] for y in range(h)]
    rows = [b"".join(struct.pack(">H", v) for px in row for v in px) for row in vals]
    pixels = [tuple((v >> 8) & 255 for v in px) for row in vals for px in row]
    add("rgba16.png", make_png(w, h, 16, 6, rows, filters=[4, 3, 2, 1]), w, h, 64, False, pixels)

    w, h = 4, 3
    rgb = [[(10 + x * 20, 20 + y * 30, 30 + (x + y) * 15) for x in range(w)] for y in range(h)]
    rows = [b"".join(bytes(v) for v in row) for row in rgb]
    pixels = []
    for row in rgb:
        for r, g, b in row:
            a = 0 if (r, g, b) == (10, 20, 30) else 255
            pixels.append((r, g, b, a))
    trns = struct.pack(">HHH", 10, 20, 30)
    add("rgb_trns.png", make_png(w, h, 8, 2, rows, trns=trns, filters=[0, 4]), w, h, 24, False, pixels)

    w, h = 4, 3
    palette = [(i * 30, 255 - i * 25, i * 11, 255) for i in range(8)]
    indices = [[(x + y * 2) % 8 for x in range(w)] for y in range(h)]
    rows = []
    for row in indices:
        rb = bytearray()
        for i in range(0, len(row), 2):
            rb.append((row[i] << 4) | (row[i + 1] if i + 1 < len(row) else 0))
        rows.append(bytes(rb))
    trns = bytes([0, 128, 255, 64, 200, 255, 255, 255])
    pixels = []
    for row in indices:
        for idx in row:
            r, g, b, _ = palette[idx]
            pixels.append((r, g, b, trns[idx]))
    add("pal4_trns.png", make_png(w, h, 4, 3, rows, palette=bytes(c for p in palette for c in p[:3]),
                                  trns=trns, filters=[0, 1]), w, h, 4, True, pixels)

    # ---- TGA fixtures ----------------------------------------------------
    w, h = 7, 5
    pix = [((x * 31) & 255, (y * 41) & 255, ((x + y) * 19) & 255, 255 if (x + y) % 4 else 128)
           for y in range(h) for x in range(w)]
    add("tga24.tga", make_tga(w, h, 24, [(r, g, b, 255) for r, g, b, a in pix], top=False),
        w, h, 24, False, [(r, g, b, 255) for r, g, b, a in pix])
    add("tga32.tga", make_tga(w, h, 32, pix, top=True), w, h, 32, False, pix)
    add("tga_rle.tga", make_tga(w, h, 32, pix, rle=True, top=False), w, h, 32, False, pix)
    palette = [(i * 23 & 255, i * 17 & 255, i * 31 & 255, 255 if i != 3 else 99) for i in range(16)]
    indices = [(x + y * 2) % 16 for y in range(h) for x in range(w)]
    pal_pix = [(x, x, x, 0) for x in indices]
    exp = [palette[i] for i in indices]
    pal_dummy = [(i, 0, 0, 0) for i in range(16)]
    # manual palette TGA with direct indices
    def tga_pal():
        out = bytearray()
        out += struct.pack("<BBBHHBHHHHBB", 0, 1, 1, 0, 16, 32, 0, 0, w, h, 8, 0x20)
        for r, g, b, a in palette:
            out += bytes([b, g, r, a])
        for y in range(h):
            for x in range(w):
                out.append((x + y * 2) % 16)
        return bytes(out)
    add("tga_pal.tga", tga_pal(), w, h, 8, True, exp)
    # test.png/test.tga aliases from earlier simple fixture
    # (overwrite with same TGA/RGBA pattern for compatibility)
    add("test.tga", make_tga(16, 12, 32,
        [((x * 17) & 255, (y * 21) & 255, ((x + y) * 13) & 255,
          255 if (x + y) % 3 else (x * 13) & 255) for y in range(12) for x in range(16)], top=True),
        16, 12, 32, False,
        [((x * 17) & 255, (y * 21) & 255, ((x + y) * 13) & 255,
          255 if (x + y) % 3 else (x * 13) & 255) for y in range(12) for x in range(16)])

    # ---- BMP fixtures ----------------------------------------------------
    w, h = 6, 4
    pix = [((x * 37) & 255, (y * 53) & 255, ((x * 11 + y * 7)) & 255, 255 if (x + y) % 3 else 77)
           for y in range(h) for x in range(w)]
    add("bmp24.bmp", make_bmp(w, h, 24, pix, top_down=False), w, h, 24, False,
        [(r, g, b, 255) for r, g, b, a in pix])
    add("bmp32.bmp", make_bmp(w, h, 32, pix, top_down=True), w, h, 32, False,
        [(r, g, b, 255) for r, g, b, a in pix])
    # 8-bit palette BMP (16 entries)
    pal = [(i * 16, 255 - i * 15, i * 7, 255) for i in range(16)]
    indices = [((x * 3 + y * 5) % 16) for y in range(h) for x in range(w)]
    dummy = [(i, 0, 0, 255) for i in indices]
    # manual palette BMP
    def bmp8():
        row_raw = ((w * 8 + 31) // 32) * 4
        paldata = b"".join(bytes([b, g, r, 0]) for r, g, b, a in pal)
        header_size = 40
        off = 14 + header_size + len(paldata)
        out = bytearray(b"BM") + struct.pack("<IHHI", off, 0, 0, off)
        out += struct.pack("<IiiHHIIiiII", header_size, w, h, 1, 8, 0, 0, 2835, 2835, 16, 0)
        out += paldata
        for y in range(h - 1, -1, -1):
            row = bytes((x * 3 + y * 5) % 16 for x in range(w))
            out += row + bytes(row_raw - w)
        return bytes(out)
    add("bmp8.bmp", bmp8(), w, h, 8, True, [pal[i] for i in indices])
    # 16-bit BI_RGB RGB555
    w, h = 6, 5
    pix = [((x * 49) & 255, (y * 61) & 255, ((x + y) * 29) & 255, 255)
           for y in range(h) for x in range(w)]
    # make_bmp quantizes to 5-bit; expected after decoding is scale of quantized values
    def q5(v):
        return (v * 31 // 255) * 255 // 31
    add("bmp16.bmp", make_bmp(w, h, 16, pix, top_down=False), w, h, 16, False,
        [(q5(r), q5(g), q5(b), 255) for r, g, b, a in pix])
    # 16-bit BI_BITFIELDS 565 + alpha? use 565 no alpha with masks
    w, h = 5, 4
    pix = [((x * 51) & 255, (y * 67) & 255, ((x * 13 + y) * 7) & 255, 255)
           for y in range(h) for x in range(w)]
    # make_bmp's bitfields quantizes to bits per mask using *mx//255
    masks = (0xF800, 0x07E0, 0x001F, 0)
    def q(v, bits):
        mx = (1 << bits) - 1
        return (v * mx // 255) * 255 // mx
    add("bmp16_565.bmp", make_bmp(w, h, 16, pix, bitfields=masks), w, h, 16, False,
        [(q(r, 5), q(g, 6), q(b, 5), 255) for r, g, b, a in pix])

    return files, meta


def write_all(outdir: Path = FIX_DIR):
    outdir.mkdir(parents=True, exist_ok=True)
    files, meta = build_all()
    for name, data in files.items():
        (outdir / name).write_bytes(data)
    return meta


if __name__ == "__main__":
    m = write_all()
    import json
    print(json.dumps({k: {"width": v["width"], "height": v["height"], "depth": v["depth"],
                          "indexed": v["indexed"], "hash": v["hash"]} for k, v in m.items()}, indent=2))

# ---------------------------------------------------------------------------
# Synthetic TXD fixtures covering uncompressed / palette / D3D9 / DXT5 paths
# ---------------------------------------------------------------------------

def _chunk(typ, payload, lib=0x1003FFFF):
    return struct.pack("<III", typ, len(payload), lib) + payload


def _d3d8_payload(name, mask, fmt, has_alpha, w, h, depth, comp, level_datas, palette=b""):
    nm = name.encode().ljust(32, b"\0")[:32]
    mk = mask.encode().ljust(32, b"\0")[:32]
    p = struct.pack("<II", 8, 0x1106) + nm + mk
    p += struct.pack("<IIHH4B", fmt, has_alpha, w, h, depth, len(level_datas), 4, comp)
    p += palette
    for lv in level_datas:
        p += struct.pack("<I", len(lv)) + lv
    return _chunk(0x01, p)


def _d3d9_payload(name, mask, fmt, d3fmt, flags, w, h, depth, comp, level_datas, palette=b""):
    nm = name.encode().ljust(32, b"\0")[:32]
    mk = mask.encode().ljust(32, b"\0")[:32]
    p = struct.pack("<II", 9, 0x1106) + nm + mk
    p += struct.pack("<IIHH4B", fmt, d3fmt, w, h, depth, len(level_datas), 4, flags)
    p += palette
    for lv in level_datas:
        p += struct.pack("<I", len(lv)) + lv
    return _chunk(0x01, p)


def build_txd_fixtures():
    files = {}
    meta = {}

    def txd_file(textures):
        payload = _chunk(0x01, struct.pack("<HH", len(textures), 0))
        for tn in textures:
            payload += _chunk(0x15, tn)
        return _chunk(0x16, payload)

    def add_tex(meta_for_file, name, w, h, depth, levels_pixels, comp=0, fmt=0):
        hashes = []
        akinds = []
        for pix in levels_pixels:
            hashes.append(fnv_pixels(pix))
            akinds.append(2 if any(0 < a < 255 for r, g, b, a in pix)
                          else (1 if any(a == 0 for r, g, b, a in pix) else 0))
        meta_for_file.append({
            "name": name, "width": w, "height": h, "depth": depth,
            "levels": len(levels_pixels), "compression": comp, "format": fmt,
            "level_hashes": hashes, "level0_hash": hashes[0],
            "alpha_kind": akinds[0],
        })

    # ---- D3D8 uncompressed formats ----
    d8_textures = []
    d8_meta = []

    # C8888 2x2 with 2 mip levels (level1 = 1x1)
    l0 = [(200, 100, 50, 255), (10, 20, 30, 0), (40, 50, 60, 128), (70, 80, 90, 255)]
    l1 = [(11, 22, 33, 44)]
    l0b = b"".join(bytes([b, g, r, a]) for r, g, b, a in l0)
    l1b = b"".join(bytes([b, g, r, a]) for r, g, b, a in l1)
    d8_textures.append(_d3d8_payload("syn_c8888", "", 0x0500 | 0x8000, 1, 2, 2, 32, 0, [l0b, l1b]))
    add_tex(d8_meta, "syn_c8888", 2, 2, 32, [l0, l1], 0, 0x8500)

    # C565 2x1
    vals565 = [(31, 0, 0), (0, 63, 0), (0, 0, 31), (16, 32, 16)]
    c565_data = b"".join(struct.pack("<H", (r5 << 11) | (g6 << 5) | b5) for r5, g6, b5 in vals565)
    exp565 = [((r5 * 255 // 31), (g6 * 255 // 63), (b5 * 255 // 31), 255) for r5, g6, b5 in vals565]
    d8_textures.append(_d3d8_payload("syn_c565", "", 0x0200, 0, 4, 1, 16, 0, [c565_data]))
    add_tex(d8_meta, "syn_c565", 4, 1, 16, [exp565], 0, 0x0200)

    # C1555 2x1
    c1555_vals = [(1, 31, 0, 15), (0, 0, 31, 7), (1, 0, 31, 0), (1, 15, 15, 15)]
    c1555_data = b"".join(struct.pack("<H", (a << 15) | (r << 10) | (g << 5) | b) for a, r, g, b in c1555_vals)
    exp1555 = [(r * 255 // 31, g * 255 // 31, b * 255 // 31, 255 if a else 0) for a, r, g, b in c1555_vals]
    d8_textures.append(_d3d8_payload("syn_c1555", "", 0x0100, 1, 4, 1, 16, 0, [c1555_data]))
    add_tex(d8_meta, "syn_c1555", 4, 1, 16, [exp1555], 0, 0x0100)

    # C4444 2x1
    vals4444 = [(15, 8, 4, 1), (0, 15, 0, 15)]
    c4444_data = b"".join(struct.pack("<H", (a << 12) | (r << 8) | (g << 4) | b) for a, r, g, b in vals4444)
    exp4444 = [(r * 17, g * 17, b * 17, a * 17) for a, r, g, b in vals4444]
    d8_textures.append(_d3d8_payload("syn_c4444", "", 0x0300, 1, 2, 1, 16, 0, [c4444_data]))
    add_tex(d8_meta, "syn_c4444", 2, 1, 16, [exp4444], 0, 0x0300)

    # C888 2x1
    exp888 = [(1, 2, 3, 255), (250, 128, 0, 255)]
    c888_data = b"".join(bytes([b, g, r]) for r, g, b, a in exp888)
    d8_textures.append(_d3d8_payload("syn_c888", "", 0x0600, 0, 2, 1, 24, 0, [c888_data]))
    add_tex(d8_meta, "syn_c888", 2, 1, 24, [exp888], 0, 0x0600)

    # PAL8 (256 entries) 2x1
    pal8 = [(i, (i * 7) & 255, (255 - i) & 255, 255 if i % 3 else 64) for i in range(256)]
    idxs8 = [3, 200]
    pal8_bytes = b"".join(bytes([r, g, b, a]) for r, g, b, a in pal8)
    d8_textures.append(_d3d8_payload("syn_pal8", "", 0x2500, 1, 2, 1, 8, 0,
                                     [bytes(idxs8)], pal8_bytes))
    add_tex(d8_meta, "syn_pal8", 2, 1, 8, [[pal8[i] for i in idxs8]], 0, 0x2500)

    # PAL4 (32 entries, 4-bit palette index packed low nibble first) 2x1
    pal4 = [(min(255, i * 7), min(255, 255 - i * 5), min(255, i * 3), 255) for i in range(32)]
    idxs4 = [2, 9]
    pal4_bytes = b"".join(bytes([r, g, b, a]) for r, g, b, a in pal4)
    packed_pal4 = bytes([idxs4[0] | (idxs4[1] << 4)])
    d8_textures.append(_d3d8_payload("syn_pal4", "", 0x4500, 1, 2, 1, 8, 0,
                                     [packed_pal4], pal4_bytes))
    add_tex(d8_meta, "syn_pal4", 2, 1, 8, [[pal4[i] for i in idxs4]], 0, 0x4500)

    # LUM8 2x1
    d8_textures.append(_d3d8_payload("syn_lum8", "", 0x0400, 0, 2, 1, 8, 0, [bytes([0, 200])]))
    add_tex(d8_meta, "syn_lum8", 2, 1, 8, [[(0, 0, 0, 255), (200, 200, 200, 255)]], 0, 0x0400)

    files["synth_d3d8.txd"] = txd_file(d8_textures)
    meta["synth_d3d8.txd"] = d8_meta

    # ---- D3D9 formats ----
    d9_textures = []
    d9_meta = []

    # A8R8G8B8 2x1 (has alpha flag)
    px = [(10, 20, 30, 40), (200, 100, 50, 255)]
    data = b"".join(bytes([b, g, r, a]) for r, g, b, a in px)
    d9_textures.append(_d3d9_payload("syn_d9_a8r8g8b8", "", 0x8500, 21, 1, 2, 1, 32, 0, [data]))
    add_tex(d9_meta, "syn_d9_a8r8g8b8", 2, 1, 32, [px], 0, 0x8500)

    # X8R8G8B8 2x1 alpha ignored
    px8 = [(10, 20, 30, 255), (200, 100, 50, 255)]
    data8 = b"".join(bytes([b, g, r, 77]) for r, g, b, a in px8)
    d9_textures.append(_d3d9_payload("syn_d9_x8r8g8b8", "", 0x8600, 22, 0, 2, 1, 32, 0, [data8]))
    add_tex(d9_meta, "syn_d9_x8r8g8b8", 2, 1, 32, [px8], 0, 0x8600)

    # A4R4G4B4 2x1
    px4 = [(15 * 17, 8 * 17, 4 * 17, 1 * 17), (0, 15 * 17, 0, 15 * 17)]
    data4 = b"".join(struct.pack("<H", ((a // 17) << 12) | ((r // 17) << 8) | ((g // 17) << 4) | (b // 17))
                     for r, g, b, a in px4)
    d9_textures.append(_d3d9_payload("syn_d9_a4r4g4b4", "", 0x8300, 26, 1, 2, 1, 16, 0, [data4]))
    add_tex(d9_meta, "syn_d9_a4r4g4b4", 2, 1, 16, [px4], 0, 0x8300)

    # A8L8 2x1
    pxla = [(10, 10, 10, 200), (255, 255, 255, 128)]
    datala = b"".join(bytes([l, a]) for l, a in [(10, 200), (255, 128)])
    d9_textures.append(_d3d9_payload("syn_d9_a8l8", "", 0x8500, 51, 1, 2, 1, 16, 0, [datala]))
    add_tex(d9_meta, "syn_d9_a8l8", 2, 1, 16, [pxla], 0, 0x8500)

    # DXT5 4x4 block with full alpha gradient + color indices
    a0, a1 = 200, 100
    ap = [a0, a1]
    ap += [(6*a0 + a1)//7, (5*a0 + 2*a1)//7, (4*a0 + 3*a1)//7,
           (3*a0 + 4*a1)//7, (2*a0 + 5*a1)//7, (a0 + 6*a1)//7]
    c0, c1 = 0xF800, 0x001F  # red, blue
    p0, p1 = rgb565(c0), rgb565(c1)
    pal = [p0, p1,
           tuple((2*p0[i] + p1[i]) // 3 for i in range(3)),
           tuple((p0[i] + 2*p1[i]) // 3 for i in range(3))]
    alpha_bits = 0
    color_bits = 0
    exp = []
    for i in range(16):
        ai = i % 8
        ci = (i // 2) % 4
        alpha_bits |= ai << (3 * i)
        color_bits |= ci << (2 * i)
        rr, gg, bb = pal[ci]
        exp.append((rr, gg, bb, ap[ai]))
    blk = bytes([a0, a1]) + alpha_bits.to_bytes(6, "little")
    blk += struct.pack("<HHI", c0, c1, color_bits)
    d9_textures.append(_d3d9_payload("syn_d9_dxt5", "", 0x8300, 0x35545844, 1 | 8, 4, 4, 16, 5, [blk]))
    add_tex(d9_meta, "syn_d9_dxt5", 4, 4, 16, [exp], 5, 0x8300)

    files["synth_d3d9.txd"] = txd_file(d9_textures)
    meta["synth_d3d9.txd"] = d9_meta
    return files, meta


def write_all_with_txd(outdir: Path = FIX_DIR):
    outdir.mkdir(parents=True, exist_ok=True)
    files, meta = build_all()
    txd_files, txd_meta = build_txd_fixtures()
    for name, data in {**files, **txd_files}.items():
        (outdir / name).write_bytes(data)
    return meta, txd_meta


def expected_txd_meta():
    return build_txd_fixtures()[1]
