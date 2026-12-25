#!/usr/bin/env python3
"""Independent verification for the mesh-tiled experiment.

Checks:
  * independent RenderWare DFF/TXD parse vs Vine-parsed mesh/texture stats
  * independent DXT1/DXT3 decode vs Vine-exported raw + alpha preview PPMs
  * tiled screenshots (rear34/top/front34) are pixel-identical to the verified
    flat-buffer mesh-base screenshots (same mesh/camera/textures/alpha rules)
  * multi3 480x360 shows three transformed instances sharing the same mesh
  * tile-composited PPM == TGA for every screenshot
  * hero.tga presented through Surface+Display equals front34.ppm and the
    Surface FNV checksum matches both Vine and the expected value
  * host tiled stats agree with Vine per-view bin/fragment/tile counters
  * tile pool/page-table/padding invariants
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
WHEELS_DFF = ROOT / "vine-city/references/gtavc/models/generic/wheels.DFF"
WHEELS_TXD = ROOT / "vine-city/references/gtavc/models/generic/wheels.TXD"
BASE_SHOTS = ROOT / "vine-city/experiments/mesh-base/screenshots"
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


def parse_dff(data: bytes):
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
    # Frame extension NodeName plugin chunks (0x0253F2FE).
    frame_names = []
    fcur = fs[4]
    for _ in range(nframes):
        name = ""
        if fcur + 12 <= fl[4]:
            eh = r.hdr(fcur, fl[4])
            if eh is not None:
                if eh[0] == 0x03:
                    nc = r.find(eh[3], eh[4], 0x0253F2FE)
                    if nc is not None:
                        name = r.cstr(nc[3], nc[1])
                fcur = eh[4]
            else:
                fcur = fl[4]
        frame_names.append(name)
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

    def ltm(i):
        vals, par = frames[i]
        r0, u0, a0, p0 = vals[0:3], vals[3:6], vals[6:9], vals[9:12]
        m = [[r0[0], u0[0], a0[0], p0[0]], [r0[1], u0[1], a0[1], p0[1]],
             [r0[2], u0[2], a0[2], p0[2]], [0, 0, 0, 1]]
        if 0 <= par < len(frames):
            pm = ltm(par)
            return [[sum(pm[i][k] * m[k][j] for k in range(4)) for j in range(4)] for i in range(4)]
        return m

    mn = [1e30] * 3
    mx = [-1e30] * 3
    acur = gl[4]
    atomics = []
    for _ in range(num_atomics):
        a = r.find(acur, top[4], 0x14)
        assert a
        acur = a[4]
        as_ = r.find(a[3], a[4], 0x01)
        atomics.append((r.u32(as_[3]), r.u32(as_[3] + 4), r.u32(as_[3] + 8)))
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
        "frame_names": frame_names,
        "ltm": [ltm(i) for i in range(len(frames))],
        "atomics_list": atomics,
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
            "level0_offset": off0, "level0_size": size0, "data": data[off0:off0 + size0],
        })
    return {"version": ver(top[2]), "device": device, "textures": textures}


def rgb565(c: int):
    r5 = (c >> 11) & 31
    g6 = (c >> 5) & 63
    b5 = c & 31
    return ((r5 << 3) | (r5 >> 2), (g6 << 2) | (g6 >> 4), (b5 << 3) | (b5 >> 2))


def decode_dxt(tex):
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
                    rr, gg, bb = pal[ci]
                    pixels[y * w + x] = (rr, gg, bb, a)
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


def fnv(pix):
    h = 2166136261
    for r, g, b in pix:
        h = ((h ^ ((r << 16) | (g << 8) | b)) * 16777619) & 0xFFFFFFFF
    return h


def main():
    stats = json.load(open(HERE / "stats.json"))
    info = stats["mesh"]
    dff = parse_dff(DFF.read_bytes())
    wheels_dff = parse_dff(WHEELS_DFF.read_bytes())
    txd = parse_txd(TXD.read_bytes())
    wheels_txd = parse_txd(WHEELS_TXD.read_bytes())
    checks = {}
    report = {}

    # Independent reimplementation of the reVC-style static preprocessing:
    # hide *_dam/*_vlo/*_lo atomics, append wheel_rim_l0 geometry scaled 0.74
    # from wheels.DFF, attach it at the four wheel dummy frames.
    def is_hidden(name):
        return name.endswith("_dam") or name.endswith("_vlo") or name.endswith("_lo")

    hidden = sum(1 for fi, gi, fl in dff["atomics_list"] if is_hidden(dff["frame_names"][fi]))
    visible = [(fi, gi, fl) for fi, gi, fl in dff["atomics_list"]
               if not is_hidden(dff["frame_names"][fi])]
    wfi = wheels_dff["frame_names"].index("wheel_rim_l0")
    wgeo = next(gi for fi, gi, fl in wheels_dff["atomics_list"] if fi == wfi)
    wg = wheels_dff["geoms"][wgeo]
    wheel_geom = {
        "verts": wg["verts"], "tris": wg["tris"], "mats": wg["mats"], "flags": wg["flags"],
        "positions": [(x * 0.74, y * 0.74, z * 0.74) for x, y, z in wg["positions"]],
    }
    geoms = dff["geoms"] + [wheel_geom]
    wheel_geo_index = len(dff["geoms"])
    wheel_atomics = []
    for dummy in ["wheel_rf_dummy", "wheel_rb_dummy", "wheel_lf_dummy", "wheel_lb_dummy"]:
        if dummy in dff["frame_names"]:
            wheel_atomics.append((dff["frame_names"].index(dummy), wheel_geo_index, 0x5))
    visible_all = visible + wheel_atomics
    mn = [1e30] * 3
    mx = [-1e30] * 3
    for fi, gi, fl in visible_all:
        m = dff["ltm"][fi]
        for x, y, z in geoms[gi]["positions"]:
            w = [m[i][0] * x + m[i][1] * y + m[i][2] * z + m[i][3] for i in range(3)]
            for k in range(3):
                mn[k] = min(mn[k], w[k])
                mx[k] = max(mx[k], w[k])
    bdx = (mx[0] - mn[0]) * 0.5
    bdy = (mx[1] - mn[1]) * 0.5
    bdz = (mx[2] - mn[2]) * 0.5
    corrected = {
        "version": dff["version"],
        "frames": dff["frames"],
        "geometries": len(geoms),
        "atomics": len(visible_all),
        "requested_atomics": len(dff["atomics_list"]),
        "hidden_atomics": hidden,
        "materials": sum(len(g["mats"]) for g in dff["geoms"]),
        "vertices": sum(g["verts"] for g in geoms),
        "triangles": sum(g["tris"] for g in geoms),
        "bounds_min": mn,
        "bounds_max": mx,
        "radius": (bdx * bdx + bdy * bdy + bdz * bdz) ** 0.5,
    }
    checks["dff_counts"] = (
        info["version"] == corrected["version"]
        and info["frames"] == corrected["frames"]
        and info["geometries"] == corrected["geometries"]
        and info["atomics"] == corrected["atomics"]
        and info.get("requested_atomics") == corrected["requested_atomics"]
        and info.get("hidden_atomics") == corrected["hidden_atomics"]
        and info["materials"] == corrected["materials"]
        and info["vertices"] == corrected["vertices"]
        and info["triangles"] == corrected["triangles"]
    )
    checks["dff_bounds"] = (
        all(abs(info["bounds"]["min"][i] - corrected["bounds_min"][i]) < 1e-4 for i in range(3))
        and all(abs(info["bounds"]["max"][i] - corrected["bounds_max"][i]) < 1e-4 for i in range(3))
        and abs(info["bounds"]["radius"] - corrected["radius"]) < 1e-4
    )
    wheel_refs = Counter(m["tex"] for m in wg["mats"] if m["textured"] and m["tex"])
    report["dff"] = {
        "version": hex(corrected["version"]),
        "frames": corrected["frames"], "geometries": corrected["geometries"],
        "atomics": corrected["atomics"], "requested_atomics": corrected["requested_atomics"],
        "hidden_atomics": corrected["hidden_atomics"],
        "materials": corrected["materials"], "vertices": corrected["vertices"],
        "triangles": corrected["triangles"],
        "bounds_min": mn, "bounds_max": mx, "radius": corrected["radius"],
        "texture_references": dict(dff["tex_refs"]),
        "wheel": {
            "frame": "wheel_rim_l0", "frame_index": wfi, "geometry_index": wgeo,
            "geometries": len(geoms), "vertices": wg["verts"], "triangles": wg["tris"],
            "scale": 0.74, "texture_refs": dict(wheel_refs),
            "attached_frames": [f for f, g, fl in wheel_atomics],
            "hidden_names": sorted(set(dff["frame_names"][fi] for fi, gi, fl in dff["atomics_list"]
                                      if is_hidden(dff["frame_names"][fi]))),
        },
    }

    merged_txd = [
        (t, "infernus", txd) for t in txd["textures"]
    ] + [
        (t, "wheels", wheels_txd) for t in wheels_txd["textures"]
    ]
    tex_stats = []
    checks["txd_meta"] = len(stats["textures"]) == len(merged_txd) == 16
    checks["texture_pixels"] = True
    checks["texture_alpha_preview"] = True
    checks["alpha_kinds"] = True
    for idx, (vt, (pt, src_name, _src)) in enumerate(zip(stats["textures"], merged_txd)):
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
        checks["alpha_kinds"] &= (vt["alpha_kind"] == kind)
        expected_source = "infernus" if idx < len(txd["textures"]) else "wheels"
        checks["txd_meta"] &= (
            vt["name"] == pt["name"] and vt["mask"] == pt["mask"]
            and vt.get("source") == expected_source
            and vt["width"] == pt["width"] and vt["height"] == pt["height"]
            and vt["format"] == pt["format"] and vt["compression"] == pt["compression"]
            and vt["levels"] == pt["levels"]
        )
        raw_im.save(TEX / f"{pt['name']}.png")
        prev_im.save(TEX / f"{pt['name']}_alpha.png")
        tex_stats.append({
            "name": pt["name"], "mask": pt["mask"], "source": expected_source,
            "width": pt["width"], "height": pt["height"],
            "format": hex(pt["format"]), "compression": pt["compression"], "levels": pt["levels"],
            "alpha_kind": kind, "unique_rgba": len(set(pix)),
            "raw_exact_match": same_raw, "alpha_preview_exact_match": same_prev,
        })
    report["textures"] = tex_stats
    txd_names = {t[0]["name"] for t in merged_txd}
    checks["texture_refs_resolve"] = all(
        name in txd_names and (TEX / f"{name}.ppm").exists()
        for name in list(dff["tex_refs"]) + list(wheel_refs)
    )

    bg = (0x1B, 0x22, 0x2C)
    shot_stats = {}
    checks["screenshots_valid"] = True
    checks["screenshots_visible"] = True
    checks["matches_mesh_base"] = True
    checks["tga_matches_ppm"] = True
    for name, size, min_nonbg, min_green in [
        ("front34", (320, 240), 5000, 1000),
        ("rear34", (320, 240), 5000, 1000),
        ("top", (320, 240), 5000, 1000),
        ("multi3", (480, 360), 12000, 9000),
    ]:
        im = Image.open(SHOTS / f"{name}.ppm").convert("RGB")
        pix = pixels(im)
        nonbg = sum(1 for p in pix if p != bg)
        uniq = len(set(pix))
        greenish = sum(1 for r, g, b in pix if g > r + 20 and g > b + 10)
        xs = [i % im.width for i, p in enumerate(pix) if p != bg]
        ys = [i // im.width for i, p in enumerate(pix) if p != bg]
        bbox = [min(xs), min(ys), max(xs), max(ys)] if xs else None
        ok = im.size == size and nonbg > min_nonbg and uniq > 100 and greenish > min_green
        checks["screenshots_visible"] &= ok
        im.save(SHOTS / f"{name}.png")
        # PPM == TGA written by the tile compositor.
        tga = Image.open(SHOTS / f"{name}.tga").convert("RGB")
        tga_ppm_ok = tga.size == im.size and pixels(tga) == pix
        checks["tga_matches_ppm"] &= tga_ppm_ok
        entry = {
            "size": list(im.size), "non_background_pixels": nonbg,
            "unique_colours": uniq, "greenish_pixels": greenish, "bbox": bbox,
            "fnv_checksum": fnv(pix), "tga_matches_ppm": tga_ppm_ok,
        }
        if name != "multi3":
            base_im = Image.open(BASE_SHOTS / f"{name}.ppm").convert("RGB")
            base_pix = pixels(base_im)
            diff = sum(1 for a, b in zip(pix, base_pix) if a != b)
            max_diff = max((max(abs(a[k] - b[k]) for k in range(3))
                            for a, b in zip(pix, base_pix) if a != b), default=0)
            entry["mesh_base_diff_pixels"] = diff
            entry["mesh_base_max_channel_diff"] = max_diff
            checks["matches_mesh_base"] &= (base_im.size == im.size and diff == 0)
        shot_stats[name] = entry
    report["screenshots"] = shot_stats

    front = Image.open(SHOTS / "front34.ppm").convert("RGB")
    hero = Image.open(SHOTS / "hero.tga").convert("RGB")
    checks["hero_tga_matches_front_ppm"] = hero.size == front.size and pixels(hero) == pixels(front)
    front_fnv = fnv(pixels(front))
    render = stats["render"]
    checks["surface_checksum_matches"] = (
        front_fnv == render["present_checksum"]
        and render["present"] == "0"
        and render["flush_status"] == 0
        and render["composited_read"] == 320 * 240
    )
    base_info = json.load(open(ROOT / "vine-city/experiments/mesh-base/mesh_info.json"))
    checks["present_checksum_expected"] = (
        front_fnv == 2574759398 == base_info["renders"]["present_checksum"]
    )
    report["hero_tga"] = {
        "size": list(hero.size), "matches_front34_ppm": checks["hero_tga_matches_front_ppm"],
        "front34_fnv": front_fnv, "present_checksum": render["present_checksum"],
        "corrected_mesh_base_checksum": base_info["renders"]["present_checksum"],
    }

    # ---- tiled host vs Vine per-view counters ----
    views = {v["name"]: v for v in stats["views"]}
    host = stats["tiled_host"]
    ops = host["operations"]
    sum_tested = sum(v["fragments_tested"] for v in views.values())
    sum_passed = sum(v["fragments_passed"] for v in views.values())
    sum_rejected = sum(v["fragments_rejected"] for v in views.values())
    sum_blend_tested = sum(v["blend_tested"] for v in views.values())
    sum_blend_passed = sum(v["blend_passed"] for v in views.values())
    checks["host_vine_fragment_counts"] = (
        sum_tested == ops["fragment_tests_total"]
        and sum_passed == ops["fragment_puts_total"]
        and sum_rejected == ops["fragment_rejects_total"]
        and sum_blend_tested == ops["tile_blend_tests"]
        and sum_blend_passed == ops["tile_blend_puts"]
    )
    checks["host_vine_tile_counts"] = (
        sum(v["tiles_cleared"] for v in views.values()) == ops["clear_tiles"]
        and sum(v["bin_nonempty_tiles"] for v in views.values()) == ops["tile_binds"]
        and ops["tile_gets"] == 320 * 240
        and ops["saves"] == 4
        and all(v["allocated_tiles"] == v["tile_count"] for v in views.values())
        and all(v["composited_tiles"] == v["tile_count"] for v in views.values())
        and all(v["tiles_cleared"] == v["tile_count"] for v in views.values())
        and all(v["bin_entries"] > 0 and v["max_tris_tile"] > 0 for v in views.values())
        and all(v["fragments_tested"] == v["fragments_passed"] + v["fragments_rejected"]
                for v in views.values())
    )
    checks["multi_instances"] = (
        views["multi3"]["instances"] == 3
        and views["multi3"]["prepared_opaque"] > 3 * 800
        and stats["render"]["multi_size"] == [480, 360]
    )
    surf = {(s["width"], s["height"]): s for s in host["surfaces"]}
    s_small = surf.get((320, 240), {})
    s_multi = surf.get((480, 360), {})
    checks["tile_layout_and_pool"] = (
        host["tile_size"] == 32
        and host["tile_bytes"] == 8192
        and len(host["surfaces"]) == 2
        and s_small.get("tile_count") == 80
        and s_multi.get("tile_count") == 180
        and s_small.get("max_allocated") == 80
        and s_multi.get("max_allocated") == 180
        and s_small.get("allocated_at_destroy") == 80
        and s_multi.get("allocated_at_destroy") == 180
        and host["pool"]["peak_live"] == 180
        and host["pool"]["live"] == 0
        and host["pool"]["total_allocs"] == 260
        and host["pool"]["total_frees"] == 260
        and all(s["destroyed"] for s in host["surfaces"])
        and abs(s_small.get("padding_pct", 99) - 6.6667) < 0.01
        and abs(s_multi.get("padding_pct", 99) - 6.6667) < 0.01
        and abs(host["indirection"]["bind_pct_of_fragments"] - 0.0) < 0.1
    )
    hm = stats["host_metrics"]
    durations = hm.get("frame_durations_ms", [])
    checks["host_metrics_valid"] = (
        len(durations) == 4
        and [d["frame"] for d in durations] == [0, 1, 2, 3]
        and all(d["render_ms"] > 0 for d in durations)
        and hm["interactions_total"] > 0
        and hm["extrinsic_interactions"] > 0
        and hm["heap_peak_bytes"] > 0
    )
    report["tiled"] = {
        "tile_payload_bytes_per_tile": host["tile_bytes"],
        "pool": host["pool"],
        "surfaces": host["surfaces"],
        "operations": ops,
        "indirection": host["indirection"],
        "views": {
            n: {k: v[k] for k in (
                "width", "height", "tile_count", "instances", "prepared_opaque", "prepared_blend",
                "bin_entries", "max_tris_tile", "bin_nonempty_tiles", "nonempty_tiles", "rows",
                "fragments_tested", "fragments_passed", "fragments_rejected", "cutout_discarded",
                "blend_tested", "blend_passed", "blend_rejected", "blend_alpha_discarded",
                "tiles_cleared", "allocated_tiles", "composited_tiles", "tile_checksum",
            )} for n, v in views.items()
        },
        "host_metrics": hm,
    }

    report["checks"] = {k: bool(v) for k, v in checks.items()}
    report["ok"] = all(report["checks"].values())
    with open(HERE / "verification.json", "w") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    for k, v in report["checks"].items():
        print(f"check {k}: {'ok' if v else 'FAIL'}")
    print(f"verification: {'ok' if report['ok'] else 'FAILED'} -> {HERE / 'verification.json'}")
    for name, s in shot_stats.items():
        base = f" mesh_base_diff={s['mesh_base_diff_pixels']}" if "mesh_base_diff_pixels" in s else ""
        print(f"  {name}: {s['size'][0]}x{s['size'][1]} nonbg={s['non_background_pixels']} unique={s['unique_colours']} green={s['greenish_pixels']} bbox={s['bbox']}{base}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
