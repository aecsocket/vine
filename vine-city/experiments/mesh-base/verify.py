#!/usr/bin/env python3
"""Independent verification for the mesh-base experiment (Python, not Vine).

Checks:
  * independent little-endian RenderWare DFF/TXD chunk parse vs mesh_info.json
  * independent DXT1/DXT3 decode vs Vine-exported texture PPMs (raw RGB and
    alpha-composited checker preview) pixel-for-pixel
  * screenshot PPM stats, non-background coverage, unique-colour richness
  * hero.tga presented through Surface+Display equals front34.ppm
  * FNV-1a checksum matches the Vine-printed Surface checksum
Writes verification.json and PNG previews for convenient viewing.
"""
from __future__ import annotations

import json
import struct
from collections import Counter
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DFF = ROOT / "vine-city/references/gtavc/extracted/infernus.dff"
TXD = ROOT / "vine-city/references/gtavc/extracted/infernus.txd"
SHOTS = HERE / "screenshots"
TEX = HERE / "textures"


def ver(lib: int) -> int:
    if lib & 0xFFFF0000:
        return (((lib >> 14) & 0x3FF00) + 0x30000) | ((lib >> 16) & 0x3F)
    return lib << 8


class RD:
    def __init__(self, data: bytes):
        self.b = data

    def u8(self, o: int) -> int:
        return self.b[o]

    def u16(self, o: int) -> int:
        return struct.unpack_from("<H", self.b, o)[0]

    def u32(self, o: int) -> int:
        return struct.unpack_from("<I", self.b, o)[0]

    def i32(self, o: int) -> int:
        return struct.unpack_from("<i", self.b, o)[0]

    def f32(self, o: int) -> float:
        return struct.unpack_from("<f", self.b, o)[0]

    def cstr(self, o: int, n: int) -> str:
        return self.b[o:o + n].split(b"\0", 1)[0].decode("latin1")

    def hdr(self, o: int, end: int):
        if o + 12 > end:
            return None
        t, l, lib = struct.unpack_from("<III", self.b, o)
        p = o + 12
        if p + l > end:
            return None
        return t, l, lib, p, p + l

    def find(self, start: int, end: int, want: int):
        p = start
        while p + 12 <= end:
            h = self.hdr(p, end)
            if h is None:
                return None
            t, l, lib, payload, nxt = h
            if t == 0:
                return None
            if t == want:
                return t, l, lib, payload, nxt
            p = nxt
        return None


def parse_dff(data: bytes, txd_names):
    r = RD(data)
    top = r.hdr(0, len(data))
    assert top and top[0] == 0x10 and top[4] <= len(data), top
    clump_ver = ver(top[2])
    st = r.find(top[3], top[4], 0x01)
    num_atomics = r.u32(st[3])
    num_lights = r.u32(st[3] + 4) if ver(st[2]) > 0x33000 else 0
    num_cameras = r.u32(st[3] + 8) if ver(st[2]) > 0x33000 else 0
    fl = r.find(st[4], top[4], 0x0E)
    fs = r.find(fl[3], fl[4], 0x01)
    nframes = r.u32(fs[3])
    frames = []
    base = fs[3] + 4
    for i in range(nframes):
        o = base + i * 56
        vals = [r.f32(o + j * 4) for j in range(12)]
        frames.append((vals, r.i32(o + 48)))
    gl = r.find(fl[4], top[4], 0x1A)
    gls = r.find(gl[3], gl[4], 0x01)
    ngeo = r.u32(gls[3])
    geoms = []
    gcur = gls[4]
    for gi in range(ngeo):
        g = r.find(gcur, gl[4], 0x0F)
        assert g, gi
        gcur = g[4]
        gs = r.find(g[3], g[4], 0x01)
        gv = ver(gs[2])
        p = gs[3]
        raw_flags, nt, nv, nm = struct.unpack_from("<4I", r.b, p)
        flags = raw_flags & 0xFF00FFFF
        ntc = (raw_flags >> 16) & 0xFF
        if ntc == 0:
            ntc = 1 if flags & 0x04 else (2 if flags & 0x80 else 0)
        q = p + 16
        if gv < 0x34000:
            q += 12
        prelit = bool(flags & 0x08)
        if prelit:
            q += 4 * nv
        q += 8 * nv * ntc
        q += 8 * nt
        verts = []
        for mi in range(nm):
            cx, cy, cz, rad = struct.unpack_from("<4f", r.b, q)
            hv, hn = struct.unpack_from("<2i", r.b, q + 16)
            q += 24
            if hv:
                if mi == 0:
                    verts = [struct.unpack_from("<3f", r.b, q + i * 12) for i in range(nv)]
                q += 12 * nv
            if hn:
                q += 12 * nv
        ml = r.find(q, g[4], 0x08)
        mstruct = r.find(ml[3], ml[4], 0x01)
        nmat = r.u32(mstruct[3])
        indices = [r.i32(mstruct[3] + 4 + 4 * i) for i in range(nmat)]
        mcur = mstruct[4]
        mats = []
        for i in range(nmat):
            if indices[i] >= 0:
                mats.append(mats[indices[i]])
                continue
            m = r.find(mcur, ml[4], 0x07)
            mcur = m[4]
            ms = r.find(m[3], m[4], 0x01)
            color = r.u32(ms[3] + 4)
            textured = r.u32(ms[3] + 12) != 0
            tex_name = ""
            if textured:
                tc = r.find(ms[4], m[4], 0x06)
                ts = r.find(tc[3], tc[4], 0x01)
                s1 = r.find(ts[4], tc[4], 0x02)
                tex_name = r.cstr(s1[3], s1[1])
            mats.append({"color": color, "textured": textured, "tex": tex_name})
        geoms.append({"verts": nv, "tris": nt, "mats": mats, "positions": verts, "flags": flags})
    # atomics
    atomics = []
    acur = gl[4]
    for _ in range(num_atomics):
        a = r.find(acur, top[4], 0x14)
        assert a
        acur = a[4]
        as_ = r.find(a[3], a[4], 0x01)
        atomics.append((r.u32(as_[3]), r.u32(as_[3] + 4), r.u32(as_[3] + 8)))
    # frames LTM + bounds
    def ltm(i):
        vals, par = frames[i]
        r0, u0, a0, p0 = vals[0:3], vals[3:6], vals[6:9], vals[9:12]
        m = [[r0[0], u0[0], a0[0], p0[0]], [r0[1], u0[1], a0[1], p0[1]], [r0[2], u0[2], a0[2], p0[2]], [0, 0, 0, 1]]
        if 0 <= par < len(frames):
            pm = ltm(par)
            return [[sum(pm[i][k] * m[k][j] for k in range(4)) for j in range(4)] for i in range(4)]
        return m

    mn = [1e30] * 3
    mx = [-1e30] * 3
    for fi, gi, flags in atomics:
        m = ltm(fi)
        for x, y, z in geoms[gi]["positions"]:
            w = [m[i][0] * x + m[i][1] * y + m[i][2] * z + m[i][3] for i in range(3)]
            for k in range(3):
                mn[k] = min(mn[k], w[k])
                mx[k] = max(mx[k], w[k])
    return {
        "version": clump_ver,
        "frames": len(frames),
        "geometries": len(geoms),
        "atomics": len(atomics),
        "materials": sum(len(g["mats"]) for g in geoms),
        "vertices": sum(g["verts"] for g in geoms),
        "triangles": sum(g["tris"] for g in geoms),
        "bounds_min": mn,
        "bounds_max": mx,
        "tex_refs": Counter(m["tex"] for g in geoms for m in g["mats"] if m["textured"]),
        "num_lights": num_lights,
        "num_cameras": num_cameras,
        "geoms": geoms,
    }


def parse_txd(data: bytes):
    r = RD(data)
    top = r.hdr(0, len(data))
    assert top and top[0] == 0x16, top
    st = r.find(top[3], top[4], 0x01)
    ntex, device = struct.unpack_from("<HH", r.b, st[3])
    textures = []
    cur = st[4]
    for _ in range(ntex):
        tn = r.find(cur, top[4], 0x15)
        assert tn
        cur = tn[4]
        ns = r.find(tn[3], tn[4], 0x01)
        p = ns[3]
        plat = r.u32(p)
        filter_addr = r.u32(p + 4)
        name = r.cstr(p + 8, 32)
        mask = r.cstr(p + 40, 32)
        fmt, has_alpha = struct.unpack_from("<II", r.b, p + 72)
        w, h = struct.unpack_from("<HH", r.b, p + 80)
        depth, num_levels, typ, comp = struct.unpack_from("<4B", r.b, p + 84)
        lv = p + 88
        if fmt & 0x4000:
            lv += 128
        elif fmt & 0x2000:
            lv += 1024
        size0 = r.u32(lv)
        off0 = lv + 4
        textures.append({
            "name": name, "mask": mask, "platform": plat, "filter": filter_addr,
            "format": fmt, "has_alpha": has_alpha, "width": w, "height": h,
            "depth": depth, "levels": num_levels, "type": typ, "compression": comp,
            "level0_offset": off0, "level0_size": size0,
            "data": data[off0:off0 + size0],
        })
    return {"version": ver(top[2]), "device": device, "textures": textures}


def rgb565(c: int):
    r5 = (c >> 11) & 31
    g6 = (c >> 5) & 63
    b5 = c & 31
    return ((r5 << 3) | (r5 >> 2), (g6 << 2) | (g6 >> 4), (b5 << 3) | (b5 >> 2))


def decode_dxt(tex):
    """Independent DXT1/DXT3 decode using standard bit replication and 4/3 blends."""
    w, h, comp, data = tex["width"], tex["height"], tex["compression"], tex["data"]
    pixels = [(0, 0, 0, 0)] * (w * h)

    def blend(a, b, wa, wb, wd):
        return tuple((a[i] * wa + b[i] * wb) // wd for i in range(3))

    for by in range(0, h, 4):
        for bx in range(0, w, 4):
            bs = 8 if comp == 1 else 16
            o = ((by // 4) * (w // 4) + (bx // 4)) * bs
            if comp == 1:
                c0, c1, idx = struct.unpack_from("<HHI", data, o)
                alpha_block = None
            else:
                alpha_block = data[o:o + 8]
                c0, c1, idx = struct.unpack_from("<HHI", data, o + 8)
            p0, p1 = rgb565(c0), rgb565(c1)
            if comp == 1 and c0 <= c1:
                pal = [p0, p1, blend(p0, p1, 1, 1, 2), (0, 0, 0)]
                alphas = [255, 255, 255, 0]
            else:
                pal = [p0, p1, blend(p0, p1, 2, 1, 3), blend(p0, p1, 1, 2, 3)]
                alphas = [255, 255, 255, 255]
            for py in range(4):
                for px in range(4):
                    x, y = bx + px, by + py
                    if x >= w or y >= h:
                        continue
                    n = py * 4 + px
                    ci = (idx >> (2 * n)) & 3
                    if comp == 1:
                        a = alphas[ci]
                    else:
                        nib = (alpha_block[n // 2] >> (4 * (n % 2))) & 0xF
                        a = (nib << 4) | nib
                    r, g, b = pal[ci]
                    pixels[y * w + x] = (r, g, b, a)
    return pixels


def alpha_preview(pixels, w, h):
    out = []
    for i, (r, g, b, a) in enumerate(pixels):
        x, y = i % w, i // w
        bg = 48 if (((x >> 4) + (y >> 4)) & 1) == 0 else 96
        inv = 255 - a
        out.append(((r * a + bg * inv) >> 8, (g * a + bg * inv) >> 8, (b * a + bg * inv) >> 8))
    return out


def pixels(im):
    return list(im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata())


def fnv(pixels):
    h = 2166136261
    for r, g, b in pixels:
        h = ((h ^ ((r << 16) | (g << 8) | b)) * 16777619) & 0xFFFFFFFF
    return h


def main():
    info = json.load(open(HERE / "mesh_info.json"))
    dff = parse_dff(DFF.read_bytes(), None)
    txd = parse_txd(TXD.read_bytes())
    checks = {}
    report = {}

    # Parser counts vs Vine mesh_info.json.
    d = info["dff"]
    checks["dff_counts"] = (
        d["version"] == dff["version"]
        and d["frames"] == dff["frames"]
        and d["geometries"] == dff["geometries"]
        and d["atomics"] == dff["atomics"]
        and d["materials"] == dff["materials"]
        and d["vertices"] == dff["vertices"]
        and d["triangles"] == dff["triangles"]
    )
    bounds_close = all(abs(d["bounds"]["min"][i] - dff["bounds_min"][i]) < 1e-4 for i in range(3)) and \
        all(abs(d["bounds"]["max"][i] - dff["bounds_max"][i]) < 1e-4 for i in range(3))
    checks["dff_bounds"] = bounds_close
    report["dff"] = {
        "version": hex(dff["version"]),
        "frames": dff["frames"], "geometries": dff["geometries"], "atomics": dff["atomics"],
        "materials": dff["materials"], "vertices": dff["vertices"], "triangles": dff["triangles"],
        "num_lights": dff["num_lights"], "num_cameras": dff["num_cameras"],
        "bounds_min": dff["bounds_min"], "bounds_max": dff["bounds_max"],
        "texture_references": dict(dff["tex_refs"]),
        "geometry_stats": [
            {"vertices": g["verts"], "triangles": g["tris"],
             "materials": [{"color": hex(m["color"]), "texture": m["tex"]} for m in g["mats"]]}
            for g in dff["geoms"]
        ],
    }

    # TXD metadata and independent decode vs exported Vine PPMs.
    tex_stats = []
    checks["txd_meta"] = len(info["textures"]) == len(txd["textures"])
    checks["texture_pixels"] = True
    checks["texture_alpha_preview"] = True
    for vt, pt in zip(info["textures"], txd["textures"]):
        pix = decode_dxt(pt)
        exp_raw = [(r, g, b) for r, g, b, a in pix]
        exp_prev = alpha_preview(pix, pt["width"], pt["height"])
        raw_im = Image.open(TEX / f"{pt['name']}.ppm").convert("RGB")
        prev_im = Image.open(TEX / f"{pt['name']}_alpha.ppm").convert("RGB")
        raw = pixels(raw_im)
        prev = pixels(prev_im)
        same_raw = raw == exp_raw
        same_prev = prev == exp_prev
        checks["texture_pixels"] &= same_raw
        checks["texture_alpha_preview"] &= same_prev
        alpha = Counter(p[3] for p in pix)
        kind = 2 if any(0 < a < 255 for a in alpha) else (1 if 0 in alpha else 0)
        checks.setdefault("alpha_kinds", True)
        checks["alpha_kinds"] &= (vt["alpha_kind"] == kind)
        checks["txd_meta"] &= (
            vt["name"] == pt["name"] and vt["mask"] == pt["mask"]
            and vt["width"] == pt["width"] and vt["height"] == pt["height"]
            and vt["format"] == pt["format"] and vt["compression"] == pt["compression"]
            and vt["levels"] == pt["levels"]
        )
        raw_im.save(TEX / f"{pt['name']}.png")
        prev_im.save(TEX / f"{pt['name']}_alpha.png")
        tex_stats.append({
            "name": pt["name"], "mask": pt["mask"], "width": pt["width"], "height": pt["height"],
            "format": hex(pt["format"]), "compression": pt["compression"], "levels": pt["levels"],
            "level0_offset": pt["level0_offset"], "level0_size": pt["level0_size"],
            "alpha_kind": kind, "unique_rgb": len(set(exp_raw)), "unique_rgba": len(set(pix)),
            "alpha_min": min(alpha), "alpha_max": max(alpha), "alpha_zero_pixels": alpha.get(0, 0),
            "raw_exact_match": same_raw, "alpha_preview_exact_match": same_prev,
        })
    report["textures"] = tex_stats
    txd_names = {t["name"] for t in txd["textures"]}
    checks["texture_refs_resolve"] = all(
        name in txd_names and (TEX / f"{name}.ppm").exists() for name in dff["tex_refs"]
    )

    # Screenshots.
    bg = (0x1B, 0x22, 0x2C)
    shot_stats = {}
    checks["screenshots_valid"] = True
    checks["screenshots_visible"] = True
    for name in ["front34", "rear34", "top"]:
        im = Image.open(SHOTS / f"{name}.ppm").convert("RGB")
        pix = pixels(im)
        nonbg = sum(1 for p in pix if p != bg)
        uniq = len(set(pix))
        greenish = sum(1 for r, g, b in pix if g > r + 20 and g > b + 10)
        xs = [i % im.width for i, p in enumerate(pix) if p != bg]
        ys = [i // im.width for i, p in enumerate(pix) if p != bg]
        bbox = [min(xs), min(ys), max(xs), max(ys)] if xs else None
        ok = im.size == (320, 240) and nonbg > 5000 and uniq > 100 and greenish > 1000
        checks["screenshots_visible"] &= ok
        im.save(SHOTS / f"{name}.png")
        shot_stats[name] = {
            "size": list(im.size), "non_background_pixels": nonbg,
            "unique_colours": uniq, "greenish_pixels": greenish, "bbox": bbox,
            "fnv_checksum": fnv(pix),
        }
    report["screenshots"] = shot_stats
    tga = Image.open(SHOTS / "hero.tga").convert("RGB")
    front = Image.open(SHOTS / "front34.ppm").convert("RGB")
    checks["tga_matches_front_ppm"] = tga.size == front.size and pixels(tga) == pixels(front)
    report["hero_tga"] = {"size": list(tga.size), "matches_front34_ppm": checks["tga_matches_front_ppm"]}
    checks["surface_checksum_matches"] = shot_stats["front34"]["fnv_checksum"] == info["renders"]["present_checksum"]

    report["checks"] = {k: bool(v) for k, v in checks.items()}
    report["ok"] = all(report["checks"].values())
    verify = HERE / "verification.json"
    with open(verify, "w") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    for k, v in report["checks"].items():
        print(f"check {k}: {'ok' if v else 'FAIL'}")
    print(f"verification: {'ok' if report['ok'] else 'FAILED'} -> {verify}")
    for name, s in shot_stats.items():
        print(f"  {name}: {s['size'][0]}x{s['size'][1]} nonbg={s['non_background_pixels']} unique={s['unique_colours']} green={s['greenish_pixels']} bbox={s['bbox']}")
    for t in tex_stats:
        print(f"  texture {t['name']}: {t['width']}x{t['height']} fmt={t['format']} comp={t['compression']} alpha_kind={t['alpha_kind']} unique_rgba={t['unique_rgba']} alpha_zero={t['alpha_zero_pixels']} raw={t['raw_exact_match']} preview={t['alpha_preview_exact_match']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
