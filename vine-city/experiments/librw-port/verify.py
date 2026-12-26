#!/usr/bin/env python3
"""Independent verification for the Vine librw core/data port experiment.

Verifies:
  * DFF Infernus + wheels parse/preprocessing counts, bounds, material metadata
    against the independently-verified mesh-base/mesh-tiled Python parser.
  * TXD parse + all mip levels DXT/uncompressed decode hashes and metadata
    against an independent Python parser/decoder (canonical RGBA, FNV-1a).
  * Image codec fixtures (PNG/TGA/BMP incl. palette/16-bit/bitfields/RLE/tRNS,
    all PNG filter types) and VC player.bmp against expected canonical pixels,
    plus TGA/BMP/PNG encode roundtrips and stream chunk read/write.
Writes verification.json.
"""
from __future__ import annotations

import importlib.util
import json
import re
import struct
import sys
from pathlib import Path

from PIL import Image as PILImage

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import fixtures  # noqa: E402


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mv = load_module("mesh_tiled_verify", ROOT / "vine-city/experiments/mesh-tiled/verify.py")


def hash_pixels_words(pixels):
    h = 0x811C9DC5
    for r, g, b, a in pixels:
        w = ((a & 255) << 24) | ((r & 255) << 16) | ((g & 255) << 8) | (b & 255)
        for byte in (w & 0xFF, (w >> 8) & 0xFF, (w >> 16) & 0xFF, (w >> 24) & 0xFF):
            h = ((h ^ byte) * 0x01000193) & 0xFFFFFFFF
    return h


def alpha_kind(pixels):
    saw_zero = any(a == 0 for _, _, _, a in pixels)
    saw_smooth = any(0 < a < 255 for _, _, _, a in pixels)
    return 2 if saw_smooth else (1 if saw_zero else 0)


def rgb565(c):
    # librw image.cpp decompressDXT expansion: v*255/(31|63)
    r5 = (c >> 11) & 31
    g6 = (c >> 5) & 63
    b5 = c & 31
    return (r5 * 255 // 31, g6 * 255 // 63, b5 * 255 // 31)


def decode_dxt_level(data, w, h, comp):
    explicit3 = comp in (2, 3)
    interp5 = comp in (4, 5)
    bs = 16 if (explicit3 or interp5) else 8
    pal_out = [(0, 0, 0, 0)] * (w * h)

    def blend(a, b, wa, wb, wd):
        return tuple((a[i] * wa + b[i] * wb) // wd for i in range(3))

    bw = (w + 3) // 4
    for by in range(0, h, 4):
        for bx in range(0, w, 4):
            bi = (by // 4) * bw + (bx // 4)
            o = bi * bs
            if o + bs > len(data):
                continue
            if explicit3:
                a_lo, a_hi = struct.unpack_from("<II", data, o)
                coff = o + 8
            elif interp5:
                a0, a1 = data[o], data[o + 1]
                bits = int.from_bytes(data[o + 2:o + 8], "little")
                ap = [a0, a1]
                if a0 > a1:
                    ap += [(6*a0 + 1*a1)//7, (5*a0+2*a1)//7, (4*a0+3*a1)//7,
                           (3*a0+4*a1)//7, (2*a0+5*a1)//7, (1*a0+6*a1)//7]
                else:
                    ap += [(4*a0+1*a1)//5, (3*a0+2*a1)//5, (2*a0+3*a1)//5,
                           (1*a0+4*a1)//5, 0, 255]
                coff = o + 8
            else:
                a_lo = a_hi = bits = 0
                ap = [255] * 8
                coff = o
            c0, c1, idx = struct.unpack_from("<HHI", data, coff)
            p0, p1 = rgb565(c0), rgb565(c1)
            if not explicit3 and not interp5 and c0 <= c1:
                pal = [p0, p1, blend(p0, p1, 1, 1, 2), (0, 0, 0)]
                cut = True
            else:
                pal = [p0, p1, blend(p0, p1, 2, 1, 3), blend(p0, p1, 1, 2, 3)]
                cut = False
            for py in range(4):
                for px in range(4):
                    x, y = bx + px, by + py
                    if x >= w or y >= h:
                        continue
                    n = py * 4 + px
                    ci = (idx >> (2 * n)) & 3
                    rr, gg, bb = pal[ci]
                    if explicit3:
                        nib = ((a_lo if n < 8 else a_hi) >> (4 * (n % 8))) & 15
                        aa = (nib << 4) | nib
                    elif interp5:
                        aa = ap[(bits >> (3 * n)) & 7]
                    else:
                        aa = 0 if (cut and ci == 3) else 255
                    pal_out[y * w + x] = (rr, gg, bb, aa)
    return pal_out


def decode_uncompressed_level(data, w, h, rw_format, level_size):
    fmt = rw_format & 0xF00
    out = []
    for i in range(w * h):
        if fmt == 0x0500:  # C8888 BGRA
            b, g, r, a = data[i*4:i*4+4]
            out.append((r, g, b, a))
        elif fmt == 0x0600:  # C888 BGR
            b, g, r = data[i*3:i*3+3]
            out.append((r, g, b, 255))
        elif fmt == 0x0200:  # C565
            c = struct.unpack_from("<H", data, i*2)[0]
            r, g, b = rgb565(c)
            out.append((r, g, b, 255))
        else:
            r, g, b, a = struct.unpack_from("<BBBB", data, (i*4) % max(1, len(data)-4))
            out.append((r, g, b, a))
    return out


def parse_txd_full(path):
    data = Path(path).read_bytes()
    r = mv.RD(data)
    top = r.hdr(0, len(data))
    assert top and top[0] == 0x16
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
        platform = r.u32(p)
        assert platform == 8, f"unexpected platform {platform}"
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
        levels = []
        for li in range(num_levels):
            size = r.u32(lv)
            off = lv + 4
            lw = max(1, w >> li)
            lh = max(1, h >> li)
            ldata = data[off:off + size]
            if comp in (1, 2, 3, 4, 5):
                pixels = decode_dxt_level(ldata, lw, lh, comp)
            else:
                pixels = decode_uncompressed_level(ldata, lw, lh, fmt, size)
            levels.append({
                "width": lw, "height": lh, "size": size,
                "pixels": pixels, "hash": hash_pixels_words(pixels),
                "alpha_kind": alpha_kind(pixels),
            })
            lv = off + size
        textures.append({
            "name": name, "mask": mask, "platform": platform,
            "filter_addressing": filter_addr, "format": fmt,
            "has_alpha": has_alpha, "width": w, "height": h, "depth": depth,
            "levels": num_levels, "type": typ, "compression": comp,
            "level0_size": levels[0]["size"] if levels else 0,
            "level_data": levels,
        })
    return {"version": mv.ver(top[2]), "build": top[2] & 0xFFFF, "device": device, "textures": textures}


def dff_expected():
    dff = mv.parse_dff((ROOT / "vine-city/references/gtavc/extracted/infernus.dff").read_bytes())
    wd = mv.parse_dff((ROOT / "vine-city/references/gtavc/models/generic/wheels.DFF").read_bytes())

    def hidden(name):
        return name.endswith("_dam") or name.endswith("_vlo") or name.endswith("_lo")

    visible = [(fi, gi, fl) for fi, gi, fl in dff["atomics_list"]
               if not hidden(dff["frame_names"][fi])]
    hidden_n = sum(1 for fi, gi, fl in dff["atomics_list"]
                   if hidden(dff["frame_names"][fi]))
    wfi = wd["frame_names"].index("wheel_rim_l0")
    wgeo = next(gi for fi, gi, fl in wd["atomics_list"] if fi == wfi)
    wg = wd["geoms"][wgeo]
    wheel_geom = {
        "verts": wg["verts"], "tris": wg["tris"],
        "positions": [(x * 0.74, y * 0.74, z * 0.74) for x, y, z in wg["positions"]],
        "mats": wg["mats"],
    }
    geoms = dff["geoms"] + [wheel_geom]
    wheel_idx = len(dff["geoms"])
    extra = []
    for dummy in ["wheel_rf_dummy", "wheel_rb_dummy", "wheel_lf_dummy", "wheel_lb_dummy"]:
        if dummy in dff["frame_names"]:
            extra.append((dff["frame_names"].index(dummy), wheel_idx, 5))
    mn = [1e30] * 3
    mx = [-1e30] * 3
    for fi, gi, fl in visible + extra:
        m = dff["ltm"][fi]
        for x, y, z in geoms[gi]["positions"]:
            w = [m[i][0]*x + m[i][1]*y + m[i][2]*z + m[i][3] for i in range(3)]
            for k in range(3):
                mn[k] = min(mn[k], w[k])
                mx[k] = max(mx[k], w[k])
    dx, dy, dz = (mx[0]-mn[0])*0.5, (mx[1]-mn[1])*0.5, (mx[2]-mn[2])*0.5
    radius = (dx*dx + dy*dy + dz*dz) ** 0.5
    return {
        "version": dff["version"], "frames": dff["frames"],
        "geometries": len(geoms), "atomics": len(visible + extra),
        "requested_atomics": len(dff["atomics_list"]), "hidden_atomics": hidden_n,
        "materials": sum(len(g["mats"]) for g in dff["geoms"]),
        "vertices": sum(g["verts"] for g in geoms),
        "triangles": sum(g["tris"] for g in geoms),
        "bounds_min": mn, "bounds_max": mx, "radius": radius,
        "geoms": dff["geoms"],
    }


def main():
    log = (HERE / "run.log").read_text().splitlines()
    info = json.loads((HERE / "result.json").read_text())
    checks = {}
    report = {}

    # ---- codec checks -----------------------------------------------------
    files, meta = fixtures.build_all()
    codec_seen = {}
    roundtrip = {}
    for line in log:
        m = re.match(r"codec fixture (\S+) ok=(\w+) (\d+)x(\d+) depth=(\d+) indexed=(\w+) hash=0x[0-9a-f]+ hash_dec=(\d+)", line)
        if m:
            name, ok, w, h, d, idx, hs = m.groups()
            codec_seen[name] = (ok == "true", int(w), int(h), int(d), idx == "true", int(hs))
        m2 = re.match(r"codec png roundtrip (\S+) ok=(\w+) hash_match=(\w+)", line)
        if m2:
            roundtrip[m2.group(1)] = (m2.group(2) == "true", m2.group(3) == "true")
    codec_ok = True
    codec_detail = {}
    for name, exp in meta.items():
        got = codec_seen.get(name)
        if got is None:
            # test.png/test.tga are covered by the explicit fixture lines too
            codec_ok = False
            codec_detail[name] = "missing"
            continue
        ok = (got[0] and got[1] == exp["width"] and got[2] == exp["height"]
              and got[5] == exp["hash"] and got[4] == exp["indexed"])
        codec_detail[name] = {"ok": ok, "hash": got[5], "expected_hash": exp["hash"]}
        codec_ok &= ok
    checks["codec_fixtures"] = codec_ok

    # Synthetic TXD fixtures: uncompressed/palette formats + D3D9 + DXT5.
    txd_files, txd_fixture_meta = fixtures.build_txd_fixtures()
    txd_fix_seen = {}
    for line in log:
        m = re.match(r"txdfix (\S+) (\S+) platform=(\d+) (\d+)x(\d+) depth=(\d+) fmt=0x[0-9a-f]+ comp=(\d+) levels=(\d+) l0=(\d+) chain=(\d+) alpha=(\d+) all_ok=(\w+) hashes=(.*)", line)
        if m:
            fname, tname, plat, w, h, dep, comp, nlev, l0, chain, ak, allok, hlist = m.groups()
            txd_fix_seen[(fname, tname)] = {
                "platform": int(plat), "width": int(w), "height": int(h),
                "depth": int(dep), "compression": int(comp), "levels": int(nlev),
                "l0": int(l0), "chain": int(chain), "alpha_kind": int(ak),
                "all_ok": allok == "true", "hashes": [int(x) for x in hlist.split(",")],
            }
    txd_fix_ok = True
    txd_fix_detail = {}
    for fname, tlist in txd_fixture_meta.items():
        for exp in tlist:
            got = txd_fix_seen.get((fname, exp["name"]))
            if got is None:
                txd_fix_ok = False
                txd_fix_detail[exp["name"]] = "missing"
                continue
            chain = 0
            for hh in exp["level_hashes"]:
                chain = ((chain * 0x01000193) ^ hh) & 0xFFFFFFFF
            ok = (got["all_ok"] and got["width"] == exp["width"] and got["height"] == exp["height"] and
                  got["depth"] == exp["depth"] and got["compression"] == exp["compression"] and
                  got["levels"] == exp["levels"] and got["l0"] == exp["level0_hash"] and
                  got["alpha_kind"] == exp["alpha_kind"] and got["hashes"] == exp["level_hashes"] and
                  got["chain"] == chain)
            txd_fix_ok &= ok
            txd_fix_detail[exp["name"]] = {"ok": ok, "got": got, "expected_hashes": exp["level_hashes"]}
    checks["txd_raster_fixtures"] = txd_fix_ok
    report["txd_raster_fixtures"] = txd_fix_detail

    # VC player.bmp independent PIL canonical check
    player = PILImage.open(ROOT / "vine-city/references/gtavc/models/generic/player.bmp").convert("RGBA")
    expected_bmp_hash = hash_pixels_words(list(player.getdata()))
    player_line = next((l for l in log if l.startswith("codec bmp player.bmp ")), "")
    m = re.search(r"hash=(\d+)", player_line)
    player_ok = bool(m and int(m.group(1)) == expected_bmp_hash)
    checks["codec_player_bmp"] = player_ok
    checks["codec_roundtrips"] = bool(roundtrip) and all(a and b for a, b in roundtrip.values())
    # Independently validate Vine's PNG encoder output with Pillow.
    enc_path = fixtures.FIX_DIR / "encoded_from_vine.png"
    enc_ok = False
    enc_detail = {}
    if enc_path.exists():
        try:
            eim = PILImage.open(enc_path).convert("RGBA")
            ref = PILImage.new("RGBA", (16, 12))
            rp = ref.load()
            for yy in range(12):
                for xx in range(16):
                    rp[xx, yy] = ((xx * 17) & 255, (yy * 21) & 255, ((xx + yy) * 13) & 255,
                                  255 if (xx + yy) % 3 else (xx * 13) & 255)
            enc_ok = (eim.size == ref.size and list(eim.getdata()) == list(ref.getdata()))
            enc_detail = {"size": eim.size, "ok": enc_ok}
        except Exception as e:
            enc_detail = {"error": str(e), "ok": False}
    checks["codec_png_encoder_pillow"] = enc_ok
    report["png_encoder"] = enc_detail
    checks["codec_tga_bmp_roundtrip"] = any("hash_match=true" in l for l in log if l.startswith("codec tga roundtrip")) and \
        any("hash_match=true" in l for l in log if l.startswith("codec bmp roundtrip"))
    checks["stream_chunk_roundtrip"] = any("stream chunk roundtrip" in l and "ok=true" in l and "typ=0x16" in l for l in log)

    # ---- DFF checks -------------------------------------------------------
    exp_dff = dff_expected()
    got_dff = info["dff"]
    dff_checks = {
        "version": got_dff["version"] == exp_dff["version"],
        "counts": all(got_dff[k] == exp_dff[k] for k in (
            "frames", "geometries", "atomics", "requested_atomics", "hidden_atomics",
            "materials", "vertices", "triangles")),
        "bounds": all(abs(got_dff["bounds"]["min"][i] - exp_dff["bounds_min"][i]) < 1e-4 for i in range(3)) and
                  all(abs(got_dff["bounds"]["max"][i] - exp_dff["bounds_max"][i]) < 1e-4 for i in range(3)) and
                  abs(got_dff["bounds"]["radius"] - exp_dff["radius"]) < 1e-4,
    }
    # Material metadata against mesh-base verified JSON (raw color, texture refs, surface props).
    mesh_info = json.loads((ROOT / "vine-city/experiments/mesh-base/mesh_info.json").read_text())
    mat_ok = len(info["geometry_stats"]) == len(mesh_info["geometry_stats"])
    for gi, (ga, gb) in enumerate(zip(info["geometry_stats"], mesh_info["geometry_stats"])):
        if len(ga["materials"]) != len(gb["materials"]):
            mat_ok = False
        for ma, mb in zip(ga["materials"], gb["materials"]):
            if (ma["color_raw"] != mb["color"] or ma["textured"] != mb["textured"] or
                    ma["texture"] != mb["texture"] or ma["mask"] != mb["mask"] or
                    ma["tex_index"] != mb["tex_index"] or
                    any(abs(ma["surface"][i] - mb["surface"][i]) > 1e-6 for i in range(3))):
                mat_ok = False
    dff_checks["materials"] = mat_ok
    dff_checks["frame_names"] = info["frame_named"] == exp_dff["frames"]
    dff_checks["binmesh"] = info["binmesh_headers"] == exp_dff["geometries"] and info["geo_plugin_chunks"] >= exp_dff["geometries"] * 2
    checks["dff"] = all(dff_checks.values())
    report["dff"] = {"checks": dff_checks, "expected": exp_dff}

    # ---- TXD checks -------------------------------------------------------
    txd_inf = parse_txd_full(ROOT / "vine-city/references/gtavc/extracted/infernus.txd")
    txd_wh = parse_txd_full(ROOT / "vine-city/references/gtavc/models/generic/wheels.TXD")
    exp_tex = txd_inf["textures"] + txd_wh["textures"]
    got_tex = info["textures"]
    txd_checks = {"count": len(got_tex) == len(exp_tex)}
    tex_detail = []
    all_ok = len(got_tex) == len(exp_tex)
    for gt, et in zip(got_tex, exp_tex):
        lvl_hashes = [lv["hash"] for lv in et["level_data"]]
        chain = 0
        for h in lvl_hashes:
            chain = ((chain * 0x01000193) ^ h) & 0xFFFFFFFF
        md_ok = (gt["name"] == et["name"] and gt["mask"] == et["mask"] and
                 gt["platform"] == et["platform"] and
                 gt["filter_addressing"] == et["filter_addressing"] and
                 gt["level0_size"] == et["level0_size"] and
                 gt["width"] == et["width"] and gt["height"] == et["height"] and
                 gt["format"] == et["format"] and gt["compression"] == et["compression"] and
                 gt["levels"] == et["levels"])
        hash_ok = (gt["level0_hash"] == lvl_hashes[0] and
                   gt["alpha_kind"] == et["level_data"][0]["alpha_kind"] and
                   gt["mip_chain_hash"] == chain and
                   gt["all_levels_ok"] is True and
                   gt["level_hashes"] == lvl_hashes)
        this_ok = md_ok and hash_ok
        all_ok &= this_ok
        tex_detail.append({
            "name": gt["name"], "ok": this_ok, "metadata_ok": md_ok, "hashes_ok": hash_ok,
            "levels": et["levels"], "level0_hash": lvl_hashes[0],
            "mip_chain_hash": chain, "level_hashes": lvl_hashes,
        })
    txd_checks["metadata_and_all_level_hashes"] = all_ok
    # Cross-check texture metadata against mesh-base train asset metadata.
    mi_tex = mesh_info["textures"]
    meta_vs_baseline = len(mi_tex) == len(got_tex) and all(
        all(gt[k] == mt[mk] for k, mk in [("name", "name"), ("mask", "mask"), ("width", "width"),
                                          ("height", "height"), ("format", "format"),
                                          ("compression", "compression"), ("levels", "levels"),
                                          ("level0_size", "level0_size"),
                                          ("filter_addressing", "filter_addressing"),
                                          ("alpha_kind", "alpha_kind")])
        for gt, mt in zip(got_tex, mi_tex))
    txd_checks["matches_existing_mesh_info"] = meta_vs_baseline
    checks["txd"] = all(txd_checks.values())
    report["txd"] = {"checks": txd_checks, "textures": tex_detail}

    # ---- Optional librw oracle comparison (sibling oracle worktree/fixtures) ----
    oracle_candidates = [
        ROOT / "vine-city/testbench/librw/fixtures/librw_oracle_infernus_wheels.json",
        ROOT.parent / "exp-librw-port/vine-city/testbench/librw/fixtures/librw_oracle_infernus_wheels.json",
    ]
    oracle_path = next((p for p in oracle_candidates if p.exists()), None)
    if oracle_path is not None:
        o = json.loads(oracle_path.read_text())
        oracle_checks = {}
        o_tex_checks = {}
        oracle_txds = o["txds"]
        check_offset = 0
        all_tex_ok = True
        for td_idx, our_td_path in enumerate([
            ROOT / "vine-city/references/gtavc/extracted/infernus.txd",
            ROOT / "vine-city/references/gtavc/models/generic/wheels.TXD",
        ]):
            our_td = parse_txd_full(our_td_path)
            ot_list = oracle_txds[td_idx]["textures"]
            for our_t, ot in zip(our_td["textures"], ot_list):
                tc = {}
                r = ot["raster"]
                tc["name_mask"] = (our_t["name"] == ot["name"] and our_t["mask"] == ot["mask"])
                tc["filter"] = our_t["filter_addressing"] == ot["filter_addressing"]
                tc["dims"] = (our_t["width"] == r["width"] and our_t["height"] == r["height"])
                tc["format"] = our_t["format"] == r["format"]
                comp_map = {"DXT1": 1, "DXT2": 2, "DXT3": 3, "DXT4": 4, "DXT5": 5}
                if our_t["compression"] in comp_map.values():
                    tc["compression"] = comp_map.get(r["d3d_format_name"]) == our_t["compression"]
                else:
                    tc["compression"] = True
                tc["levels_count"] = len(our_t["level_data"]) == r["num_levels"] == our_t["levels"]
                olevels = r["levels"]

                def fnv64_rgba(pixels):
                    h = 1469598103934665603
                    for rr, gg, bb, aa in pixels:
                        for byte in (rr, gg, bb, aa):
                            h = ((h ^ byte) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
                    return f"{h:016x}"

                lvl_ok = True
                for li, (our_lv, olv) in enumerate(zip(our_t["level_data"], olevels)):
                    od = olv.get("decoded") or {}
                    pix = our_lv["pixels"]
                    if not (olv["width"] == our_lv["width"] and olv["height"] == our_lv["height"], "dim"):
                        lvl_ok = False
                    if olv["width"] != our_lv["width"] or olv["height"] != our_lv["height"]:
                        lvl_ok = False
                    if od.get("rgba_hash") != fnv64_rgba(pix):
                        lvl_ok = False
                    if od.get("alpha_kind") != our_lv["alpha_kind"]:
                        lvl_ok = False
                    unique = len(set(pix))
                    if od.get("unique_rgba") != unique:
                        lvl_ok = False
                    mins = min(p[3] for p in pix)
                    maxs = max(p[3] for p in pix)
                    if od.get("alpha_min") != mins or od.get("alpha_max") != maxs:
                        lvl_ok = False
                tc["all_level_pixels"] = lvl_ok
                tc["level0_size"] = our_t["level0_size"] == olevels[0]["raw_bytes"]
                tc["ok"] = all(tc.values())
                all_tex_ok &= tc["ok"]
                o_tex_checks[our_t["name"]] = tc
        oracle_checks["txd_all_levels_match_librw_pixels"] = all_tex_ok
        oracle_checks["textures"] = o_tex_checks

        # Geometry/material parity against oracle clumps.
        geom_ok = True
        geo_details = []
        clump0 = o["clumps"][0]
        clump1 = o["clumps"][1]
        wheel_fi = next(f["index"] for f in clump1["frames"] if f["name"] == "wheel_rim_l0")
        wheel_geo_idx = next(a["geometry"] for a in clump1["atomics"] if a["frame"] == wheel_fi)
        our_geos = info["geometry_stats"]
        if len(our_geos) != len(clump0["geometries"]) + 1:
            geom_ok = False
        for i, og in enumerate(clump0["geometries"]):
            gg = our_geos[i]
            mc = (gg["vertices"] == og["num_vertices"] and
                  gg["triangles"] == og["num_triangles"] and
                  gg["uv_sets"] == og["num_texcoord_sets"] and
                  gg["morph_targets"] == og["num_morph_targets"] and
                  bool(gg["prelit"]) == bool(og["has_colors"]) and
                  bool(gg["has_binmesh"]) == bool(og["has_mesh_header"]))
            if og.get("mesh"):
                mc = mc and gg["mesh_count"] == og["mesh"]["num_meshes"] and \
                    gg["mesh_indices"] == og["mesh"]["total_indices"] and \
                    gg["mesh_flags"] == og["mesh"]["flags"]
            mats_ok = len(gg["materials"]) == len(og["materials"])
            for gm, om in zip(gg["materials"], og["materials"]):
                if gm["color_raw"] != om["color_word_le"] or gm["textured"] != om["textured"]:
                    mats_ok = False
                if gm["textured"]:
                    otx = om.get("texture") or {}
                    if gm["texture"] != otx.get("name", "") or gm["mask"] != otx.get("mask", ""):
                        mats_ok = False
                if any(abs(gm["surface"][k] - om["surface_props"][["ambient", "specular", "diffuse"][k]]) > 1e-6 for k in range(3)):
                    mats_ok = False
            ok = mc and mats_ok
            geom_ok &= ok
            geo_details.append({"geom": i, "counts": mc, "materials": mats_ok})
        # Appended scaled wheel geometry (result geo index 12).
        wg = our_geos[-1]
        owg = clump1["geometries"][wheel_geo_idx]
        wm = (wg["vertices"] == owg["num_vertices"] and wg["triangles"] == owg["num_triangles"] and
              wg["uv_sets"] == owg["num_texcoord_sets"] and wg["morph_targets"] == owg["num_morph_targets"] and
              bool(wg["has_binmesh"]) == bool(owg["has_mesh_header"]))
        if owg.get("mesh"):
            wm = wm and wg["mesh_count"] == owg["mesh"]["num_meshes"] and wg["mesh_indices"] == owg["mesh"]["total_indices"]
        wmats = len(wg["materials"]) == len(owg["materials"])
        for gm, om in zip(wg["materials"], owg["materials"]):
            if gm["color_raw"] != om["color_word_le"] or gm["textured"] != om["textured"]:
                wmats = False
            if gm["textured"]:
                otx = om.get("texture") or {}
                if gm["texture"] != otx.get("name", "") or gm["mask"] != otx.get("mask", ""):
                    wmats = False
        geom_ok &= wm and wmats
        geo_details.append({"geom": "wheel_scaled", "counts": wm, "materials": wmats})
        oracle_checks["geometry_materials"] = geom_ok
        oracle_checks["geometry_detail"] = geo_details
        checks["oracle_compare"] = all(v for k, v in oracle_checks.items() if isinstance(v, bool))
        report["oracle"] = {"path": str(oracle_path), "checks": oracle_checks}
    else:
        report["oracle"] = {"path": None, "skipped": True}

    report["checks"] = {k: bool(v) for k, v in checks.items()}
    report["ok"] = all(report["checks"].values())
    report["codec_detail"] = codec_detail
    report["codec_player_bmp"] = {"expected_hash": expected_bmp_hash, "ok": player_ok}
    with open(HERE / "verification.json", "w") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    for k, v in report["checks"].items():
        print(f"check {k}: {'ok' if v else 'FAIL'}")
    print(f"verification: {'ok' if report['ok'] else 'FAILED'} -> {HERE / 'verification.json'}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
