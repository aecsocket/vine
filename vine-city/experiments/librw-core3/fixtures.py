#!/usr/bin/env python3
"""Synthetic fixtures for librw core3 parity experiment.

Writes everything under /tmp/opencode/librw-core3 (never committed assets).
Reuses the core2 fixture builders/derivations (which now emit librw-valid empty
ID_EXTENSION chunks) and adds PS2 multi-level/PAL4/palette-C1555/depth, Xbox
uncompressed/PAL4/custom-format, D3D9 depth/custom-unknown, PNG reference
semantics, and native geometry instance-data fixtures.
"""
from __future__ import annotations
import importlib.util, json, struct, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
C2 = HERE.parent / "librw-core2"
_spec = importlib.util.spec_from_file_location("librw_core2_fixtures", str(C2 / "fixtures.py"))
c2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c2)

OUT = Path("/tmp/opencode/librw-core3")
FIX = OUT / "fixtures"

ID_STRUCT = 1
ID_STRING = 2
ID_EXTENSION = 3
ID_TEXTURENATIVE = 0x15
ID_TEXDICTIONARY = 0x16

def chunk(typ, payload=b"", version=0x34003, build=0xFFFF):
    return struct.pack("<III", typ, len(payload), c2.libid(version, build)) + payload

def fixed_name(s, n=32):
    b = s.encode("ascii")[:n]
    return b + b"\0" * (n - len(b))

def write_fix(name, data):
    (FIX / name).write_bytes(data)

def simple_png(w, h, pixels, color_type=6, bit_depth=8, palette=None, trns=None, interlace=0):
    def pchunk(t, d):
        import zlib
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    import zlib
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            p = pixels[y*w+x]
            raw += bytes(p if isinstance(p, (tuple, list, bytes)) else [p])
    out = bytearray(b"\x89PNG\r\n\x1a\n")
    out += pchunk(b"IHDR", struct.pack(">IIBBBBB", w, h, bit_depth, color_type, 0, 0, interlace))
    if palette is not None:
        out += pchunk(b"PLTE", bytes(c for p in palette for c in p[:3]))
    if trns is not None:
        out += pchunk(b"tRNS", bytes(trns))
    out += pchunk(b"IDAT", zlib.compress(bytes(raw), 6))
    out += pchunk(b"IEND", b"")
    return bytes(out)

# ---------------------------------------------------------------------------
# PS2 helpers
# ---------------------------------------------------------------------------

def ps2_texture(name, w, h, depth, rformat, style_version, header_version,
                pixel_size, palette_size, total_size, tex0, tex1low,
                pixel_packet, palette_packet, miptbp1=0, miptbp2=0,
                mipmap_val=0xFC0, version=0x34003, build=0xFFFF):
    first = chunk(ID_STRUCT, struct.pack("<II", 0x00325350, 0x1106), version, build)
    namec = c2.string_chunk(name.encode("ascii"), version, build)
    maskc = c2.string_chunk(b"", version, build)
    ext = struct.pack("<iiiHhQIIQQIIII", w, h, depth, rformat,
                      style_version, tex0, 0, tex1low, miptbp1, miptbp2,
                      pixel_size, palette_size, total_size, mipmap_val)
    assert len(ext) == 64
    inner = chunk(ID_STRUCT, ext, header_version, build)
    data_chunk = chunk(ID_STRUCT, pixel_packet + palette_packet, header_version, build)
    wrap = chunk(ID_STRUCT, inner + data_chunk, version, build)
    return chunk(ID_TEXTURENATIVE, first + namec + maskc + wrap, version, build)

def make_ps2_palette_packet(w, h, indices, swizzle8, swizzle4, header=True):
    if swizzle4:
        packed = c2.pack_pal4_low_first(indices)
        sw = c2.ps2_encode_swizzled4(packed, w, h)
    else:
        lin = bytearray(indices)
        if swizzle8:
            sw = c2.ps2_encode_swizzled8(lin, w, h)
        else:
            sw = bytes(lin)
    return (bytes(b"\0"*0x50) if header else b"") + bytes(sw)

def ps2_palette_c8888(indices_count, seed=0):
    raw = bytearray()
    entries = []
    for i in range(indices_count):
        r = (i * 3 + seed) & 255
        g = (i * 5 + seed) & 255
        b = (i * 7 + seed) & 255
        a128 = (i * 2) % 129
        raw += bytes((r, g, b, a128))
        entries.append((r, g, b, ((a128 * 255) // 128) & 255))
    return bytes(raw), entries

def csm1_swap(entries):
    e = list(entries)
    for i in range(len(e)):
        if (i & 0x18) == 0x10:
            j = i ^ 0x18
            if j < len(e):
                e[i], e[j] = e[j], e[i]
    return e

# ---------------------------------------------------------------------------
# Native geometry fixture builders
# ---------------------------------------------------------------------------

def pack_libid(version, build):
    return c2.libid(version, build)

def plugin_payload(platform, body, version=0x34003, build=0xFFFF):
    payload = struct.pack("<I", platform) + body
    return chunk(ID_STRUCT, payload, version, build)

def pack_compnorm(x, y, z):
    def c(v):
        return int(v)
    n = (((c(z * 511.0)) & 0x3FF) << 22) | (((c(y * 1023.0)) & 0x7FF) << 11) | ((c(x * 1023.0)) & 0x7FF)
    return n & 0xFFFFFFFF

def make_xbox_vertex_data(verts, normals, colors, uvs, fmt):
    out = bytearray()
    sel_pos = fmt & 0xF
    sel_nor = (fmt >> 4) & 0xF
    has_col = (fmt & 0x1000000) != 0
    tex_sels = [(fmt >> (8 + i * 4)) & 0xF for i in range(4)]
    for i in range(len(verts)):
        if sel_pos == 5:
            out += struct.pack("<fff", *verts[i])
        if sel_nor != 0:
            if sel_nor == 4:
                out += struct.pack("<I", pack_compnorm(*normals[i]))
            elif sel_nor == 5:
                out += struct.pack("<fff", *normals[i])
        if has_col:
            r, g, b, a = colors[i]
            out += bytes((b, g, r, a))  # D3DCOLOR ARGB memory order BGRA
        for ts in range(4):
            sel = tex_sels[ts]
            if sel == 0:
                break
            if ts < len(uvs) and sel == 5:
                out += struct.pack("<ff", *uvs[ts][i])
            else:
                out += b"\0" * 8
    return bytes(out)

def make_xbox_geo_case(name, verts, normals, colors, uvs, flags_raw, vfmt, indices, mesh_flags=1):
    num_meshes = 1
    total_indices = len(indices)
    stride = 0
    sel = vfmt & 0xF
    stride += 4 if sel == 4 else 3 * [0,1,2,2,4,4][sel]
    nsel = (vfmt >> 4) & 0xF
    stride += 4 if nsel == 4 else 3 * [0,1,2,2,4,4][nsel]
    if vfmt & 0x1000000:
        stride += 4
    for i in range(4):
        t = (vfmt >> (8 + i * 4)) & 0xF
        stride += 4 if t == 4 else 2 * [0,1,2,2,4,4][t]
    vdata = make_xbox_vertex_data(verts, normals, colors, uvs, vfmt)
    assert len(vdata) == stride * len(verts), (name, len(vdata), stride * len(verts))
    nvert = len(verts)
    idx_padded = sum((len(indices) * 2 + 0xF) & ~0xF for _ in range(num_meshes))
    blob_size = 0x24 + num_meshes * 0x18 + 0x10 + idx_padded
    idx_abs = (0x18 + 0x24 + num_meshes * 0x18 + 0xF) & ~0xF
    idx_blob = idx_abs - 0x18
    blob = bytearray(blob_size)
    struct.pack_into("<iHHIIIIIII", blob, 0,
                     blob_size, 1, num_meshes, 6, nvert, stride, 0, 0, 0, 0)
    # mesh entries start at blob offset 36? writer layout: size4+serial2+num2+prim4+numV4+stride4+vbptr4+valpha4+begin4+end4 = 36
    mo = 36
    struct.pack_into("<IiiII", blob, mo, 0, nvert, len(indices), idx_abs, 0)
    # index data at blob offset idx_blob
    for j, ix in enumerate(indices):
        struct.pack_into("<H", blob, idx_blob + j * 2, ix)
    body = blob + vdata
    payload = plugin_payload(5, body, version=0x35000)
    return {
        "name": name, "platform": 5, "flags_raw": flags_raw,
        "num_vertices": nvert, "num_triangles": 2, "num_meshes": num_meshes,
        "mesh_flags": mesh_flags, "mesh_num_indices": [len(indices)],
        "mesh_mat_index": [0], "vertex_fmt": vfmt, "payload": payload,
    }

def make_d3d8_geo_case(name, verts, normals, colors, uvs, indices, mesh_flags=1):
    stride = 12 + 12 + 4 + 8
    vdata = bytearray()
    for i in range(len(verts)):
        vdata += struct.pack("<fff", *verts[i])
        vdata += struct.pack("<fff", *normals[i])
        r, g, b, a = colors[i]
        vdata += bytes((b, g, r, a))
        vdata += struct.pack("<ff", *uvs[0][i])
    blob_size = 4 + 1 * 0x2C
    blob = bytearray(blob_size)
    struct.pack_into("<HH", blob, 0, 1, 1)
    e = 4
    struct.pack_into("<IIIIIIIIII", blob, e, 0, stride, len(verts), len(indices), 0, 0, 5, 0, 0, 0)
    blob[e + 40] = 0
    blob[e + 41] = 1
    blob[e + 42] = 0
    idx = b"".join(struct.pack("<H", i) for i in indices)
    body = struct.pack("<i", blob_size) + bytes(blob) + idx + bytes(vdata)
    payload = plugin_payload(8, body)
    return {
        "name": name, "platform": 8, "flags_raw": 0x01000000 | 0x10 | 0x08 | 0x04,
        "num_vertices": len(verts), "num_triangles": len(indices) - 2,
        "num_meshes": 1, "mesh_flags": mesh_flags,
        "mesh_num_indices": [len(indices)], "mesh_mat_index": [0],
        "vertex_fmt": 0, "payload": payload,
    }

def make_d3d9_geo_case(name, verts, normals, colors, uvs, indices, mesh_flags=1):
    stride = 12 + 4 + 8 + 12
    vdata = bytearray()
    for i in range(len(verts)):
        vdata += struct.pack("<fff", *verts[i])
        r, g, b, a = colors[i]
        vdata += bytes((b, g, r, a))
        vdata += struct.pack("<ff", *uvs[0][i])
        vdata += struct.pack("<fff", *normals[i])
    blob_size = 64 + 1 * 36
    blob = bytearray(blob_size)
    struct.pack_into("<IIII", blob, 0, 1, 1, 0, 5)
    # bytes 16..48 vertex stream placeholders zero, useOffsets at48
    struct.pack_into("<III", blob, 48, 0, 0, len(indices))
    struct.pack_into("<I", blob, 60, len(verts))
    e = 64
    struct.pack_into("<IIIIIIIII", blob, e,
                     len(indices), 0, 0, 0, 0, 0, len(verts), 0, len(indices) - 2)
    decls = [
        (0, 0, 2, 0, 0, 0),   # POSITION FLOAT3
        (0, 12, 4, 0, 10, 0), # COLOR D3DCOLOR
        (0, 16, 1, 0, 5, 0),  # TEXCOORD0 FLOAT2
        (0, 24, 2, 0, 3, 0),  # NORMAL FLOAT3
        (0xFF, 0, 17, 0, 0, 0),  # D3DDECL_END (UNUSED)
    ]
    dbytes = struct.pack("<I", len(decls))
    for d in decls:
        dbytes += struct.pack("<HHBBBB", *d)
    idx = b"".join(struct.pack("<H", i) for i in indices)
    desc0 = struct.pack("<IIHBB", 0xBADEAF00, 0, stride, 0, 0) # wrong order fix below
    desc0 = struct.pack("<IIIHBB", 0xBADEAF00, 0, stride, 0, 0, 0)
    desc1 = struct.pack("<IIIHBB", 0, 0, 0, 0, 0, 0)
    body = struct.pack("<i", blob_size) + bytes(blob) + dbytes + idx + desc0 + bytes(vdata) + desc1
    payload = plugin_payload(9, body)
    return {
        "name": name, "platform": 9, "flags_raw": 0x01000000 | 0x10 | 0x08 | 0x04,
        "num_vertices": len(verts), "num_triangles": len(indices) - 2,
        "num_meshes": 1, "mesh_flags": mesh_flags,
        "mesh_num_indices": [len(indices)], "mesh_mat_index": [0],
        "vertex_fmt": 0, "payload": payload,
    }

def make_ps2_geo_case(name):
    # One mesh: i32 dataSize, u32 second, raw DMA bytes (opaque to core).
    data = bytes([0x3C, 0x01, 0x02, 0x03, 0x00, 0x00, 0x00, 0x00] + list(range(24)))
    body = struct.pack("<Ii", len(data), 0) + data
    payload = plugin_payload(4, body)
    return {
        "name": name, "platform": 4, "flags_raw": 0x01000000,
        "num_vertices": 4, "num_triangles": 2,
        "num_meshes": 1, "mesh_flags": 1,
        "mesh_num_indices": [4], "mesh_mat_index": [0],
        "vertex_fmt": 0, "payload": payload,
    }

def write_native_geo():
    verts = [(0.0, 0.5, 1.25), (1.5, -0.25, 2.0), (-0.75, 1.0, -1.5), (2.0, 0.125, 0.5)]
    normals = [(0.5, 0.25, -0.5), (-0.5, 0.25, 0.5), (0.25, -0.75, 0.5), (0.75, 0.5, 0.25)]
    colors = [(10, 20, 30, 40), (200, 150, 100, 255), (1, 2, 250, 128), (77, 88, 99, 0)]
    uvs = [
        [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
        [(0.25, 0.5), (0.75, 0.5), (0.75, 0.25), (0.25, 0.25)],
    ]
    indices = [0, 1, 2, 3]
    vfmt = 0x01005545  # FLOAT3 pos, COMPNORM normal, PRELIT, 2x FLOAT2 UV
    cases = [
        make_xbox_geo_case("xbox_strip", verts, normals, colors, uvs,
                           0x01000000 | 0x10 | 0x08 | 0x04 | (2 << 16), vfmt, indices),
        make_d3d8_geo_case("d3d8_strip", verts, normals, colors, uvs, indices),
        make_d3d9_geo_case("d3d9_strip", verts, normals, colors, uvs, indices),
        make_ps2_geo_case("ps2_opaque"),
    ]
    buf = bytearray(struct.pack("<I", len(cases)))
    meta = []
    for c in cases:
        nb = c["name"].encode("ascii")[:16]
        buf += nb + b"\0" * (16 - len(nb))
        buf += struct.pack("<IIIIIII", c["platform"], c["flags_raw"],
                           c["num_vertices"], c["num_triangles"],
                           c["num_meshes"], c["mesh_flags"], c["vertex_fmt"])
        for k in range(c["num_meshes"]):
            buf += struct.pack("<II", c["mesh_num_indices"][k], c["mesh_mat_index"][k])
        buf += struct.pack("<I", len(c["payload"])) + c["payload"]
        meta.append({k: v for k, v in c.items() if k != "payload"} |
                    {"payload_len": len(c["payload"])})
    (OUT / "native_geo.bin").write_bytes(bytes(buf))
    return meta

# ---------------------------------------------------------------------------
# Fixture generation
# ---------------------------------------------------------------------------

def write_all():
    OUT.mkdir(parents=True, exist_ok=True)
    FIX.mkdir(parents=True, exist_ok=True)
    c2meta = c2.write_all()
    meta = {"core2_png": {}, "txd": {}, "png": {}, "native_geo": []}

    # ---- PS2 fixtures ----------------------------------------------------
    # Multi-level newstyle C8888 16x16, 2 levels (level 0=16x16, level 1=8x8)
    w, h = 16, 16
    lv0 = bytearray(); px0 = []
    for i in range(w*h):
        r = (i * 3) & 255; g = (i * 5) & 255; b = (i * 7) & 255; a128 = (i * 2) % 128
        lv0 += bytes((r, g, b, a128))
        px0.append((r, g, b, ((a128 * 255) // 128) & 255))
    lv1 = bytearray(); px1 = []
    for i in range(8*8):
        r = (i * 11 + 3) & 255; g = (i * 7 + 5) & 255; b = (i * 3 + 9) & 255; a128 = (i * 4 + 1) % 128
        lv1 += bytes((r, g, b, a128))
        px1.append((r, g, b, ((a128 * 255) // 128) & 255))
    pp = bytes(b"\0"*0x50) + bytes(lv0) + bytes(b"\0"*0x50) + bytes(lv1)
    assert len(pp) == 1440
    tx = ps2_texture("ps2_multi_new", w, h, 32, 0x0504 | 0x8000, 2, 0x34003,
                     1440, 0, 1024,
                     0x0000000012340000, 4, pp, b"",
                     miptbp1=0x1122334455667788, miptbp2=0x99AABBCCDDEEFF00,
                     mipmap_val=0x00000123)
    write_fix("ps2_multi_new.txd", c2.txd([tx]))
    meta["txd"]["ps2_multi_new"] = {
        "platform": 4, "w": w, "h": h, "depth": 32, "fmt": "0x8500",
        "type": 4, "levels": 2, "pal": 0, "ok": True,
        "level_hashes": [c2.fnv_pixels(px0), c2.fnv_pixels(px1)],
        "newstyle": True, "sw8": False, "sw4": False,
    }

    # Multi-level PAL8 C8888 newstyle 16x16 2 levels, 256-color palette
    w, h = 16, 16
    lin16 = bytearray((x + y * 3) % 256 for y in range(h) for x in range(w))
    sw16 = c2.ps2_encode_swizzled8(lin16, w, h)
    lin8 = bytearray(((x + y * 5) % 256) for y in range(8) for x in range(8))
    # PSMT8 swizzled transfer min width is 16 (transferMinSize SWIZZLED8);
    # level width 8 is padded to 16 columns for the swizzle/layout.
    pad16 = bytearray(16 * 8)
    for y in range(8):
        for x in range(8):
            pad16[y * 16 + x] = lin8[y * 8 + x]
    sw8 = c2.ps2_encode_swizzled8(pad16, 16, 8)
    pixel_packet = bytes(b"\0"*0x50) + sw16 + bytes(b"\0"*0x50) + sw8
    assert len(pixel_packet) == 544
    rawpal, entries = ps2_palette_c8888(256, 1)
    entries = csm1_swap(entries)
    pal_packet = bytes(b"\0"*0x50) + rawpal
    tx = ps2_texture("ps2_multi_pal8", w, h, 8, 0x2504 | 0x8000, 2, 0x34003,
                     len(pixel_packet), len(pal_packet), 16*16 + 256,
                     (0x13 << 20), 4, pixel_packet, pal_packet)
    write_fix("ps2_multi_pal8.txd", c2.txd([tx]))
    meta["txd"]["ps2_multi_pal8"] = {
        "platform": 4, "w": w, "h": h, "depth": 8, "fmt": "0xa500",
        "type": 4, "levels": 2, "pal": 256, "ok": True,
        "level_hashes": [
            c2.fnv_pixels([entries[lin16[y*w+x]] for y in range(h) for x in range(w)]),
            c2.fnv_pixels([entries[lin8[y*8+x]] for y in range(8) for x in range(8)]),
        ],
        "newstyle": True, "sw8": True, "sw4": False,
    }

    # PS2 PAL8 version1 oldstyle: swizzled data, 16x8
    w, h = 16, 8
    lin = bytearray((x + y * 3) % 16 for y in range(h) for x in range(w))
    sw = c2.ps2_encode_swizzled8(lin, w, h)
    rawpal, entries = ps2_palette_c8888(256, 0)
    entries = csm1_swap(entries)
    tx = ps2_texture("ps2_pal8_v1", w, h, 8, 0x2504, 1, 0x34003,
                     len(sw), len(rawpal), w*h + 256, (0x13 << 20), 0,
                     bytes(sw), rawpal)
    write_fix("ps2_pal8_v1.txd", c2.txd([tx]))
    meta["txd"]["ps2_pal8_v1"] = {
        "platform": 4, "w": w, "h": h, "depth": 8, "fmt": "0x2500",
        "type": 4, "levels": 1, "pal": 256, "ok": True,
        "level_hashes": [c2.fnv_pixels([entries[lin[y*w+x]] for y in range(h) for x in range(w)])],
        "newstyle": False, "sw8": True, "sw4": False,
    }

    # PS2 PAL4 version0 oldstyle unswizzled packed nibbles, 32x8
    w, h = 32, 8
    indices = [((x + y * 2) % 16) for y in range(h) for x in range(w)]
    packed = c2.pack_pal4_low_first(indices)
    rawpal4 = bytearray(); entries4 = []
    for i in range(16):
        r = (i * 17) & 255; g = (i * 23) & 255; b = (i * 31) & 255; a = (i * 8) & 255
        rawpal4 += bytes((r, g, b, a))
        entries4.append((r, g, b, ((a * 255) // 128) & 255))
    tx = ps2_texture("ps2_pal4_v0", w, h, 4, 0x4504, 0, 0x34003,
                     len(packed), len(rawpal4), w*h//2 + 16, (0x14 << 20), 0,
                     bytes(packed), bytes(rawpal4))
    write_fix("ps2_pal4_v0.txd", c2.txd([tx]))
    meta["txd"]["ps2_pal4_v0"] = {
        "platform": 4, "w": w, "h": h, "depth": 4, "fmt": "0x4500",
        "type": 4, "levels": 1, "pal": 16, "ok": True,
        "level_hashes": [c2.fnv_pixels([entries4[i] for i in indices])],
        "newstyle": False, "sw8": False, "sw4": False,
    }

    # PS2 PAL8 C1555 (2-byte palette entries; reference palette conversion broken)
    w, h = 16, 8
    lin = bytearray((x + y * 3) % 16 for y in range(h) for x in range(w))
    sw = c2.ps2_encode_swizzled8(lin, w, h)
    rawpal2 = bytearray()
    for i in range(256):
        word = ((i * 3) & 31) | (((i * 5) & 31) << 5) | (((i * 7) & 31) << 10) | ((i & 1) << 15)
        rawpal2 += struct.pack("<H", word)
    pixel_packet = bytes(b"\0"*0x50) + sw
    pal_packet = bytes(b"\0"*0x50) + bytes(rawpal2)
    tx = ps2_texture("ps2_pal8_c1555", w, h, 8, 0x2104, 2, 0x34003,
                     len(pixel_packet), len(pal_packet), w*h + 256,
                     (0x13 << 20), 0, pixel_packet, pal_packet)
    write_fix("ps2_pal8_c1555.txd", c2.txd([tx]))
    meta["txd"]["ps2_pal8_c1555"] = {
        "platform": 4, "w": w, "h": h, "depth": 8, "fmt": "0x2100",
        "type": 4, "levels": 1, "pal": 256, "ok": False,
        "level_hashes": [0], "newstyle": True, "sw8": True, "sw4": False,
    }

    # PS2 C555 (getRasterFormat rejects PS2 C555)
    raw = bytes(b"\0"*0x50) + bytes(32)
    tx = ps2_texture("ps2_c555", 4, 4, 16, 0x0A04, 2, 0x34003,
                     0x50 + 32, 0, 32, 0, 0, raw, b"")
    write_fix("ps2_c555.txd", c2.txd([tx]))
    meta["txd"]["ps2_c555"] = {
        "platform": 4, "w": 4, "h": 4, "depth": 16, "fmt": "0xa00",
        "type": 4, "levels": 1, "pal": 0, "ok": False,
        "level_hashes": [0], "newstyle": True, "sw8": False, "sw4": False,
    }

    # PS2 depth/PSMZ raster (type ZBUFFER, format D16): reference readNativeTexture
    # crashes (DONTALLOCATE raster with nil pixels); metadata retained.
    tx = ps2_texture("ps2_depth_d16", 4, 4, 16, 0x0701, 2, 0x34003,
                     0x50 + 64, 0, 16, 0, 0, bytes(b"\0"*0x50) + bytes(64), b"")
    write_fix("ps2_depth_d16.txd", c2.txd([tx]))
    meta["txd"]["ps2_depth_d16"] = {
        "platform": 4, "w": 4, "h": 4, "depth": 16, "fmt": "0x700",
        "type": 1, "levels": 1, "pal": 0, "ok": False,
        "level_hashes": [0], "newstyle": True, "sw8": False, "sw4": False,
    }

    # PS2 oldstyle multi-level (reference rasterLock adds 0x50 not present in
    # packed oldstyle allocation -> reads OOB/undefined for level > 0).
    w, h = 16, 16
    lv0o = bytearray()
    for i in range(w*h):
        r = (i * 3) & 255; g = (i * 5) & 255; b = (i * 7) & 255; a = (i * 2) % 128
        lv0o += bytes((r, g, b, a))
    lv1o = bytearray()
    for i in range(8*8):
        r = (i * 11 + 3) & 255; g = (i * 7 + 5) & 255; b = (i * 3 + 9) & 255; a = (i * 4 + 1) % 128
        lv1o += bytes((r, g, b, a))
    txx = ps2_texture("ps2_multi_old", w, h, 32, 0x0504 | 0x8000, 0, 0x34003,
                      len(lv0o) + len(lv1o), 0, 1024, 0, 4,
                      bytes(lv0o) + bytes(lv1o), b"")
    write_fix("ps2_multi_old.txd", c2.txd([txx]))
    px0o = [(r, g, b, ((a*255)//128)&255) for r, g, b, a in zip(lv0o[0::4], lv0o[1::4], lv0o[2::4], lv0o[3::4])]
    meta["txd"]["ps2_multi_old"] = {
        "platform": 4, "w": w, "h": h, "depth": 32, "fmt": "0x8500",
        "type": 4, "levels": 2, "pal": 0, "ok": True,
        "level_hashes": [c2.fnv_pixels(px0o), 0],
        "level_ok": [True, False],
        "newstyle": False, "sw8": False, "sw4": False,
    }

    # ---- Xbox fixtures ---------------------------------------------------
    # DXT3 4x4 block
    c0 = 0xF800; c1 = 0x07E0
    dxt3 = bytes([0x11] * 8) + struct.pack("<HH", c0, c1) + bytes([0x44, 0x44, 0x44, 0x44])
    tx = c2.make_xbox_texture("xbox_dxt3", 0x0200, 0x0E, 4, 4, 16, 1,
                              True, len(dxt3), dxt3)
    write_fix("xbox_dxt3.txd", c2.txd([tx]))
    px_dxt3 = c2.decode_dxt_block_level(dxt3, 4, 4, 3)
    meta["txd"]["xbox_dxt3"] = {
        "platform": 5, "w": 4, "h": 4, "depth": 16, "fmt": "0x200",
        "type": 4, "levels": 1, "pal": 0, "ok": True,
        "level_hashes": [c2.fnv_pixels(px_dxt3)],
        "newstyle": False, "sw8": False, "sw4": False,
    }

    # Xbox C555 uncompressed header byte 0 (swizzled RGB555)
    w, h = 6, 4
    rawpix = bytearray(); px555 = []
    for y in range(h):
        for x in range(w):
            r5 = (x * 3 + y * 5) & 31; g5 = (x * 7 + y * 2) & 31; b5 = (x * 11 + y * 13) & 31
            word = (r5 << 10) | (g5 << 5) | b5
            rawpix += struct.pack("<H", word)
            px555.append((r5*255//31, g5*255//31, b5*255//31, 255))
    sw, _ = c2.xbox_encode_swizzled(bytes(rawpix), w, h, 2)
    tx = c2.make_xbox_texture("xbox_c555", 0x0A00, 0x00, w, h, 16, 1,
                              True, len(sw), sw)
    write_fix("xbox_c555.txd", c2.txd([tx]))
    meta["txd"]["xbox_c555"] = {
        "platform": 5, "w": w, "h": h, "depth": 16, "fmt": "0xa00",
        "type": 4, "levels": 1, "pal": 0, "ok": True,
        "level_hashes": [c2.fnv_pixels(px555)],
        "newstyle": False, "sw8": False, "sw4": False,
    }

    # Xbox C888 uncompressed header byte 0: reference image bpp=3 vs raster
    # bpp=4 mismatch -> corrupt conversion; metadata retained.
    w, h = 4, 4
    rawpix = bytearray()
    for i in range(w*h):
        rawpix += bytes((i * 9 & 255, i * 15 & 255, i * 21 & 255, 255))
    sw, _ = c2.xbox_encode_swizzled(bytes(rawpix), w, h, 4)
    tx = c2.make_xbox_texture("xbox_c888", 0x0600, 0x00, w, h, 32, 1,
                              False, len(sw), sw)
    write_fix("xbox_c888.txd", c2.txd([tx]))
    meta["txd"]["xbox_c888"] = {
        "platform": 5, "w": w, "h": h, "depth": 32, "fmt": "0x600",
        "type": 4, "levels": 1, "pal": 0, "ok": False,
        "level_hashes": [0], "newstyle": False, "sw8": False, "sw4": False,
    }

    # Xbox PAL4 uncompressed header byte 0: 32-entry BGRA file palette,
    # one byte per pixel indices (first 16 used).
    w, h = 8, 4
    palraw = bytearray(); pal_dec = []
    for i in range(32):
        b = (i * 13) & 255; g = (i * 17) & 255; r = (i * 19) & 255; a = 255 - (i * 3 & 127)
        palraw += bytes((b, g, r, a))
        pal_dec.append((r, g, b, a))
    indices = [((x + y * 3) % 16) for y in range(h) for x in range(w)]
    sw, _ = c2.xbox_encode_swizzled(bytes(indices), w, h, 1)
    tx = c2.make_xbox_texture("xbox_pal4", 0x4500, 0x00, w, h, 4, 1,
                              True, len(sw), sw, palette=bytes(palraw))
    write_fix("xbox_pal4.txd", c2.txd([tx]))
    meta["txd"]["xbox_pal4"] = {
        "platform": 5, "w": w, "h": h, "depth": 4, "fmt": "0x4500",
        "type": 4, "levels": 1, "pal": 32, "ok": True,
        "level_hashes": [c2.fnv_pixels([pal_dec[i] for i in indices])],
        "newstyle": False, "sw8": False, "sw4": False,
    }

    # Xbox customFormat non-DXT byte (6 = A8R8G8B8): reference rasterToImage
    # returns nil; metadata retained.
    w, h = 8, 4
    rawpix = bytes((i & 255 for i in range(w*h*4)))
    sw, _ = c2.xbox_encode_swizzled(rawpix, w, h, 4)
    tx = c2.make_xbox_texture("xbox_custom_bad", 0x0500, 0x06, w, h, 32, 1,
                              True, len(sw), sw)
    write_fix("xbox_custom_bad.txd", c2.txd([tx]))
    meta["txd"]["xbox_custom_bad"] = {
        "platform": 5, "w": w, "h": h, "depth": 32, "fmt": "0x500",
        "type": 4, "levels": 1, "pal": 0, "ok": False,
        "level_hashes": [0], "newstyle": False, "sw8": False, "sw4": False,
    }

    # ---- D3D9 fixtures ---------------------------------------------------
    # D3D9 depth with RW format D32: reference toImage rejects (nil).
    tx = c2.make_d3d9_texture("d3d9_depth_d32", 0x0904, 75, 2, 1, 32, 1, 1,
                              [bytes(8)])
    write_fix("d3d9_depth_d32.txd", c2.txd([tx]))
    meta["txd"]["d3d9_depth_d32"] = {
        "platform": 9, "w": 2, "h": 1, "depth": 32, "fmt": "0x900",
        "type": 4, "levels": 1, "pal": 0, "ok": False,
        "level_hashes": [0], "newstyle": False, "sw8": False, "sw4": False,
    }
    # D3D9 customFormat flag with unknown d3dformat: reference returns nil.
    tx = c2.make_d3d9_texture("d3d9_custom_unknown", 0x0504, 0x1234, 2, 1, 32, 1, 9,
                              [b""])
    write_fix("d3d9_custom_unknown.txd", c2.txd([tx]))
    meta["txd"]["d3d9_custom_unknown"] = {
        "platform": 9, "w": 2, "h": 1, "depth": 32, "fmt": "0x500",
        "type": 4, "levels": 1, "pal": 0, "ok": False,
        "level_hashes": [0], "newstyle": False, "sw8": False, "sw4": False,
    }
    # D3D9 cube flags (reference readNativeTexture leaves raster uninitialized
    # / crashes; Vine parses metadata but rejects conversion).
    tx = c2.make_d3d9_texture("d3d9_cube_flags", 0x0504, 21, 2, 1, 32, 1, 3,
                              [bytes(8)])
    write_fix("d3d9_cube_flags.txd", c2.txd([tx]))
    meta["txd"]["d3d9_cube_flags"] = {
        "platform": 9, "w": 2, "h": 1, "depth": 32, "fmt": "0x500",
        "type": 4, "levels": 1, "pal": 0, "ok": False,
        "level_hashes": [0], "newstyle": False, "sw8": False, "sw4": False,
    }

    # ---- GL3 palette metadata (reference gl3 rasterCreateTexture rejects) --
    tx = c2.make_gl3_texture("gl3_pal8", 0x2500, 16, 8, 8, 1, 0, 0, 0,
                             [bytes([0, 1, 2, 3])])
    write_fix("gl3_pal8.txd", c2.txd([tx]))
    meta["txd"]["gl3_pal8"] = {
        "platform": 12, "w": 16, "h": 8, "depth": 8, "fmt": "0x2500",
        "type": 0, "levels": 1, "pal": 0, "ok": False,
        "level_hashes": [0], "newstyle": False, "sw8": False, "sw4": False,
    }

    # ---- PNG reference semantics fixtures --------------------------------
    def add_png(name, data, pixels, depth, ext_ok=True, ref_ok=True,
                ref_depth=None, indexed=False, palette=None, indices=None):
        write_fix(name, data)
        pw = int.from_bytes(data[16:20], "big")
        ph = int.from_bytes(data[20:24], "big")
        meta["png"][name] = {
            "w": pw, "h": ph, "depth": depth, "hash": c2.fnv_pixels(pixels),
            "extended_ok": ext_ok, "librw_ok": ref_ok,
            "librw_depth": ref_depth if ref_depth is not None else depth,
        }

    # 8-bit grayscale (reference second lodepng_decode converts to RGBA32)
    w, h = 5, 4
    g8 = [[(x * 37 + y * 23) & 255 for x in range(w)] for y in range(h)]
    add_png("gray8.png", simple_png(w, h, [[v] for row in g8 for v in row],
                                    color_type=0, bit_depth=8),
            [(v, v, v, 255) for row in g8 for v in row], 8, ref_depth=32)
    # 8-bit gray with tRNS key
    tr = 0
    add_png("gray8_trns.png", simple_png(w, h, [[v] for row in g8 for v in row],
                                          color_type=0, bit_depth=8, trns=struct.pack(">H", tr)),
            [(v, v, v, 0 if v == tr else 255) for row in g8 for v in row], 8, ref_depth=32)
    # 8-bit LA (falls through default -> RGBA32)
    w, h = 4, 3
    la = [[(x * 40 + y * 11) & 255, (x * 31 + y * 17) & 255] for y in range(h) for x in range(w)]
    add_png("la8.png", simple_png(w, h, la, color_type=4, bit_depth=8),
            [(g, g, g, a) for g, a in la], 16, ref_depth=32)
    # 8-bit palette with 20 entries (reference depth stays 8)
    pal20 = [(i * 11 & 255, i * 17 & 255, i * 23 & 255) for i in range(20)]
    w, h = 6, 4
    idx = [[(x * 5 + y * 7) % 20 for x in range(w)] for y in range(h)]
    add_png("pal8_20.png", simple_png(w, h, [[v] for row in idx for v in row],
                                      color_type=3, bit_depth=8,
                                      palette=pal20),
            [pal20[v] + (255,) for row in idx for v in row], 8, ref_depth=8,
            indexed=True, palette=[c + (255,) for c in pal20],
            indices=[v for row in idx for v in row])
    # 8-bit palette with 8 entries + tRNS (reference depth becomes 4 due
    # palettesize<=16 even though bitdepth=8)
    pal8 = [(i * 31 & 255, 255 - i * 19 & 255, i * 13 & 255) for i in range(8)]
    trns8 = [0, 64, 200, 255, 128, 30, 255, 90]
    w, h = 7, 5
    idx8 = [[(x * 3 + y * 5) % 8 for x in range(w)] for y in range(h)]
    add_png("pal8_8_trns.png", simple_png(w, h, [[v] for row in idx8 for v in row],
                                          color_type=3, bit_depth=8,
                                          palette=pal8, trns=trns8),
            [pal8[v] + (trns8[v],) for row in idx8 for v in row], 8, ref_depth=4,
            indexed=True, palette=[pal8[i] + (trns8[i],) for i in range(8)],
            indices=[v for row in idx8 for v in row])
    # even-width 4-bit palette (reference expandPal4_BE works for paired rows)
    w, h = 8, 5
    p4 = [[(x + y * 3) % 8 for x in range(w)] for y in range(h)]
    add_png("pal4_8.png", c2.make_png_adam7(w, h, 4, 3, p4, palette=pal8, trns=trns8),
            [pal8[v] + (trns8[v],) for row in p4 for v in row], 4, ref_depth=4,
            indexed=True, palette=[pal8[i] + (trns8[i],) for i in range(8)],
            indices=[v for row in p4 for v in row])
    # 16-bit gray / RGB / RGBA: reference readPNG returns nil
    w, h = 4, 3
    g16 = [[(x * 5000 + y * 2000 + 257) & 0xFFFF for x in range(w)] for y in range(h)]
    raw16 = [[struct.pack(">H", v)] for row in g16 for v in row]
    p16 = [((v >> 8) & 255,) * 3 + (255,) for row in g16 for v in row]
    write_fix("gray16.png", simple_png(w, h, [struct.pack(">H", v) for row in g16 for v in row],
                                       color_type=0, bit_depth=16))
    meta["png"]["gray16.png"] = {
        "w": w, "h": h, "depth": 16, "hash": c2.fnv_pixels(p16),
        "extended_ok": True, "librw_ok": False, "librw_depth": 0,
    }
    w, h = 3, 2
    rgba16 = [[(x * 4096 + y * 777 + 257, y * 5000 + x * 333 + 17,
                x * 777 + y * 99 + 31, x * 10000 + y * 3000 + 501) for x in range(w)] for y in range(h)]
    px16 = [((r >> 8) & 255, (g >> 8) & 255, (b >> 8) & 255, (a >> 8) & 255)
            for row in rgba16 for r, g, b, a in row]
    raw16 = bytes()
    def png16_rgba(w, h, rows):
        import zlib
        raw = bytearray()
        for row in rows:
            raw.append(0)
            for r, g, b, a in row:
                raw += struct.pack(">HHHH", r, g, b, a)
        def pchunk(t, d):
            return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
        out = bytearray(b"\x89PNG\r\n\x1a\n")
        out += pchunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 6, 0, 0, 0))
        out += pchunk(b"IDAT", zlib.compress(bytes(raw), 6))
        out += pchunk(b"IEND", b"")
        return bytes(out)
    add_png("rgba16.png", png16_rgba(w, h, rgba16), px16, 64,
            ext_ok=True, ref_ok=False, ref_depth=0)
    # APNG default image
    wap, hap = 4, 3
    apx = [(x * 50 + 10, y * 60 + 20, (x + y) * 25 + 5, 255 if x else 128)
           for y in range(hap) for x in range(wap)]
    add_png("apng.png", c2.make_apng_base(wap, hap, apx), apx, 32,
            ext_ok=True, ref_ok=True, ref_depth=32)
    # gray1/gray4 (reference readPNG returns nil; Vine extended decodes)
    w4, h4 = 9, 7
    g4 = [[(x * 3 + y * 5) % 16 for x in range(w4)] for y in range(h4)]
    add_png("gray4.png", c2.make_png_adam7(w4, h4, 4, 0, g4),
            [(v * 255 // 15,) * 3 + (255,) for row in g4 for v in row], 4,
            ext_ok=True, ref_ok=False, ref_depth=0)
    w1, h1 = 13, 5
    g1 = [[1 if (x * 5 + y * 3) % 7 < 3 else 0 for x in range(w1)] for y in range(h1)]
    add_png("gray1.png", c2.make_png_adam7(w1, h1, 1, 0, g1),
            [(v * 255,) * 3 + (255,) for row in g1 for v in row], 1,
            ext_ok=True, ref_ok=False, ref_depth=0)

    meta["native_geo"] = write_native_geo()
    meta["png"]["core2_reference"] = {
        "adam7_rgba.png": {"librw_ok": True, "extended_ok": True},
        "adam7_rgb.png": {"librw_ok": True, "extended_ok": True},
        "adam7_gray4.png": {"librw_ok": False, "extended_ok": True},
        "adam7_gray1.png": {"librw_ok": False, "extended_ok": True},
        "adam7_la.png": {"librw_ok": True, "extended_ok": True},
        "adam7_pal.png": {"librw_ok": True, "extended_ok": True},
        "adam7_pal4.png": {"librw_ok": True, "extended_ok": True},
        "adam7_rgb16.png": {"librw_ok": False, "extended_ok": True},
        "apng.png": {"librw_ok": True, "extended_ok": True},
    }
    meta["core2_txd_names"] = list(c2meta["txd_fixtures"].keys())
    (OUT / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta

if __name__ == "__main__":
    m = write_all()
    print("core3 fixtures written:", len(m["txd"]), "txd,", len(m["png"]), "png,",
          len(m["native_geo"]), "native_geo")
