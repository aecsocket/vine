#!/usr/bin/env python3
"""Independent verification for the librw core2 parity experiment."""
from __future__ import annotations
import json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = Path("/tmp/opencode/librw-core2")

def fnv_vals(vals):
    h = 0x811C9DC5
    for w in vals:
        w &= 0xFFFFFFFF
        for byte in (w & 255, (w >> 8) & 255, (w >> 16) & 255, (w >> 24) & 255):
            h = ((h ^ byte) * 0x01000193) & 0xFFFFFFFF
    return h

def pack(p):
    r, g, b, a = p
    return ((a & 255) << 24) | ((r & 255) << 16) | ((g & 255) << 8) | (b & 255)

def fnv_pixels(pixels):
    return fnv_vals([pack(tuple(p)) for p in pixels])

def hash_palette(pal):
    return fnv_vals([pack(tuple(p)) for p in pal])

class QNode:
    __slots__ = ("r","g","b","a","count","children","parent","in_leaf")
    def __init__(self):
        self.r = self.g = self.b = self.a = 0
        self.count = 0
        self.children = [None] * 16
        self.parent = None
        self.in_leaf = False

def make_tree_addr(c):
    r, g, b, a = c
    addr = 0; rr, gg, bb, aa = 1, 2, 4, 8
    for i in range(8):
        mask = 0x80 >> i
        if r & mask: addr |= rr
        if g & mask: addr |= gg
        if b & mask: addr |= bb
        if a & mask: addr |= aa
        rr = (rr << 4) & 0xFFFFFFFF
        gg = (gg << 4) & 0xFFFFFFFF
        bb = (bb << 4) & 0xFFFFFFFF
        aa = (aa << 4) & 0xFFFFFFFF
    return addr

def palettize_ref(pixels, depth):
    nodes = []; leaves = []
    def create(level):
        n = QNode(); idx = len(nodes); nodes.append(n)
        if level == 0:
            leaves.append(idx); n.in_leaf = True
        return idx
    root = create(8)
    def get_node(cur, addr, lv):
        while lv > 0:
            a = addr & 0xF
            ch = nodes[cur].children[a]
            if ch is None:
                ch = create(lv - 1); nodes[ch].parent = cur; nodes[cur].children[a] = ch
            cur = ch; addr >>= 4; lv -= 1
        return cur
    def destroy(idx):
        n = nodes[idx]
        if n.in_leaf:
            leaves.remove(idx); n.in_leaf = False
        for i, ch in enumerate(n.children):
            if ch is not None:
                n.children[i] = None; destroy(ch)
    def reduce_node(idx):
        n = nodes[idx]
        for i, ch in enumerate(n.children):
            if ch is not None:
                c = nodes[ch]
                n.r += c.r; n.g += c.g; n.b += c.b; n.a += c.a
                n.count += c.count
                n.children[i] = None; destroy(ch)
        leaves.append(idx); n.in_leaf = True
    for p in pixels:
        addr = make_tree_addr(p)
        idx = get_node(root, addr, 8)
        n = nodes[idx]
        n.r += p[0]; n.g += p[1]; n.b += p[2]; n.a += p[3]; n.count += 1
    num = 1 << depth
    while len(leaves) > num:
        leaf = leaves[0]
        reduce_node(nodes[leaf].parent)
    colors = []; pal_index = {}
    for ci, idx in enumerate(leaves):
        n = nodes[idx]; cnt = n.count
        colors.append((n.r // cnt, n.g // cnt, n.b // cnt, n.a // cnt) if cnt > 0 else (0,0,0,0))
        pal_index[idx] = ci
    while len(colors) < num:
        colors.append((0,0,0,0))
    outidx = []; outpx = []
    for p in pixels:
        addr = make_tree_addr(p); cur = root; lv = 8
        while lv > 0:
            ch = nodes[cur].children[addr & 0xF]
            if ch is None: break
            cur = ch; addr >>= 4; lv -= 1
        idx = pal_index.get(cur, 0)
        outidx.append(idx); outpx.append(colors[idx])
    return outpx, colors, outidx

def parse_kv_line(line):
    parts = line.split()
    if not parts:
        return None, {}
    name = parts[0]
    kv = {}
    for tok in parts[1:]:
        if "=" in tok:
            k, v = tok.split("=", 1); kv[k] = v
        elif name == "TRI_EXTRA" or name == "SELF":
            pass
    return name, kv

def main() -> int:
    meta = json.loads((OUT / "meta.json").read_text())
    log = (OUT / "main_run.log").read_text().splitlines()
    checks = {}
    detail = {}

    # ---- Tritstrip vs C++ librw oracle ------------------------------------
    oracle_path = OUT / "oracle_expected.txt"
    vine_path = OUT / "vine_tristrip.txt"
    tr_ok = False; tr_diff = None
    if oracle_path.exists() and vine_path.exists():
        oracle = oracle_path.read_text().splitlines()
        vine = vine_path.read_text().splitlines()
        if vine and vine[0] == "TRI_BEGIN":
            vine = vine[1:]
        if vine and vine[-1] == "TRI_END":
            vine = vine[:-1]
        tr_ok = oracle == vine
        if not tr_ok:
            import difflib
            tr_diff = list(difflib.unified_diff(oracle, vine, lineterm=""))[:60]
        detail["tristrip"] = {"oracle_lines": len(oracle), "vine_lines": len(vine),
                              "cases": sum(1 for l in oracle if l.startswith("CASE ")),
                              "identical": tr_ok, "diff": tr_diff}
    checks["tristrip_matches_librw_oracle"] = tr_ok

    # ---- Parse main log lines ---------------------------------------------
    lines = {}
    for l in log:
        pref = l.split()[0] if l.split() else ""
        lines.setdefault(pref, []).append(l)
    selftest = {}
    for l in lines.get("SELF", []):
        m = re.search(r"^SELF (\S+) ok=(\w+)", l)
        if m: selftest[m.group(1)] = (m.group(2) == "true")
    checks["self_checks"] = all(selftest.values()) and len(selftest) >= 3
    checks["fails_zero"] = any(l.strip() == "fails=0" for l in log)
    checks["tr_extra_empty_material"] = any("empty_material_ok=true" in l for l in lines.get("TRI_EXTRA", []))

    # ---- PNG Adam7 / APNG -------------------------------------------------
    png_names = ["adam7_rgba.png","adam7_rgb.png","adam7_gray4.png","adam7_gray1.png",
                 "adam7_la.png","adam7_pal.png","adam7_pal4.png","adam7_rgb16.png","apng.png"]
    png_rows = {}
    for l in lines.get("PNG", []):
        m = re.match(r"^PNG (\S+) ok=(\w+) w=(\d+) h=(\d+) depth=(\d+) indexed=(\w+) pal=(\d+) hash=(\d+)", l)
        if m:
            png_rows[m.group(1)] = {
                "ok": m.group(2) == "true", "w": int(m.group(3)), "h": int(m.group(4)),
                "depth": int(m.group(5)), "indexed": m.group(6) == "true",
                "pal": int(m.group(7)), "hash": int(m.group(8)),
            }
    png_ok = True; png_detail = {}
    for name in png_names:
        exp = meta[name]
        got = png_rows.get(name)
        ok = (got is not None and got["ok"] and got["w"] == exp["w"] and got["h"] == exp["h"]
              and got["depth"] == exp["depth"] and got["hash"] == exp["hash"]
              and got["indexed"] == bool(name in ("adam7_pal.png","adam7_pal4.png"))
              and got["pal"] == (8 if got["indexed"] else 0))
        png_ok &= ok
        png_detail[name] = {"ok": ok, "got": got, "expected_hash": exp["hash"]}
    checks["png_adam7_apng"] = png_ok
    detail["png"] = png_detail

    # ---- Image helpers ----------------------------------------------------
    h = {}
    for l in lines.get("IMGHELP", []):
        parts = l.split()
        key = parts[1]
        d = {}
        for tok in parts[2:]:
            if "=" in tok:
                k, v = tok.split("=", 1); d[k] = v
        h[key] = d

    rgba_px = [tuple(p) for p in meta["adam7_rgba.png"]["pixels"]]
    rgb_px = [tuple(p) for p in meta["adam7_rgb.png"]["pixels"]]
    pal_pal = [tuple(p) for p in meta["adam7_pal.png"]["palette"]]
    pal4_pal = [tuple(p) for p in meta["adam7_pal4.png"]["palette"]]
    pal_idx = meta["adam7_pal.png"]["indices"]
    pal4_idx = meta["adam7_pal4.png"]["indices"]
    pal_px = [tuple(p) for p in meta["adam7_pal.png"]["pixels"]]
    pal4_px = [tuple(p) for p in meta["adam7_pal4.png"]["pixels"]]

    mask_rgba_px = [(r, g, b, max(r, g, b)) for r, g, b, a in rgba_px]
    mask_rgba_hash = fnv_pixels(mask_rgba_px)
    mask_pal_pal = [(r, g, b, max(r, g, b)) for r, g, b, a in pal_pal]
    mask_pal_px = [mask_pal_pal[i] for i in pal_idx]
    mask_pal_hash = fnv_pixels(mask_pal_px)
    mask_pal_palhash = hash_palette(mask_pal_pal)

    exp = {}
    exp["mask_rgba"] = {"hash": mask_rgba_hash, "depth": 32}
    exp["mask_pal"] = {"hash": mask_pal_hash, "depth": 8, "palhash": mask_pal_palhash}
    exp["apply_rgba"] = {"hash": mask_rgba_hash, "depth": 32, "indexed": False}
    exp["apply_reject24"] = {"hash": fnv_pixels(rgba_px), "same": True}
    exp["apply_pal"] = {"hash": mask_pal_hash, "depth": 32, "indexed": False}
    rem_rgba_px = [(r, g, b, 255) for r, g, b, a in mask_rgba_px]
    exp["remove_rgba"] = {"hash": fnv_pixels(rem_rgba_px)}
    rem_pal_pal = [(r, g, b, 255) for r, g, b, a in mask_pal_pal]
    rem_pal_px = [rem_pal_pal[i] for i in pal_idx]
    exp["remove_pal"] = {"hash": fnv_pixels(rem_pal_px), "palhash": hash_palette(rem_pal_pal), "indexed": True}
    gray256 = [(i, i, i, 255) for i in range(256)]
    ext_rgba_idx = [a for r, g, b, a in rgba_px]
    ext_rgba_px = [(a, a, a, 255) for a in ext_rgba_idx]
    exp["extract_rgba"] = {"hash": fnv_pixels(ext_rgba_px), "depth": 8, "indexed": True,
                           "palhash": hash_palette(gray256), "idxhash": fnv_vals(ext_rgba_idx)}
    ext_pal_idx = [pal_pal[i][3] for i in pal_idx]
    ext_pal_px = [(a, a, a, 255) for a in ext_pal_idx]
    exp["extract_pal"] = {"hash": fnv_pixels(ext_pal_px), "depth": 8, "indexed": True,
                          "idxhash": fnv_vals(ext_pal_idx)}
    exp["compress_pal"] = {"depth": 4, "hash": fnv_pixels(pal_px)}
    exp["compress_pal4"] = {"depth": 4, "hash": fnv_pixels(pal4_px)}
    exp["unpal"] = {"depth": 32, "bpp": 4, "indexed": False, "hash": fnv_pixels(pal_px)}
    exp["conv_rgb"] = {"depth": 32, "bpp": 4, "hash": fnv_pixels(rgb_px)}
    exp["conv_pal4"] = {"depth": 32, "bpp": 4, "hash": fnv_pixels(pal4_px)}
    exp["rgb565"] = ["4294901760", "4278255360", "4278190335"]
    exp["argb1555"] = ["4294901760", "4278255360", "4278190335"]
    src_px = [tuple(p) for p in meta["pal_src.png"]["pixels"]]
    for depth in (4, 8):
        opx, opal, oidx = palettize_ref(src_px, depth)
        exp[f"pal{depth}"] = {"depth": depth, "indexed": True,
                              "hash": fnv_pixels(opx), "palhash": hash_palette(opal),
                              "idxhash": fnv_vals(oidx)}
    helper_ok = True; helper_detail = {}
    for key, ex in exp.items():
        got = h.get(key)
        if got is None:
            helper_ok = False; helper_detail[key] = "missing"; continue
        if isinstance(ex, list):
            vals = []
            for tok in got:
                if tok.startswith("="):
                    vals.append(tok[1:].split("=")[-1])
            # rgb565 line has no '=': parse numbers
            mvals = re.search(r"(\d+) (\d+) (\d+)", lines["IMGHELP"][-2] if key=="rgb565" else lines["IMGHELP"][-1])
            # simpler: reconstruct from original line
            orig = next(l for l in lines["IMGHELP"] if l.startswith(f"IMGHELP {key} "))
            nums = orig.split()[2:]
            helper_detail[key] = {"got": nums, "expected": ex, "ok": nums == ex}
            helper_ok &= (nums == ex)
            continue
        ok = True
        for fld, val in ex.items():
            gv = got.get(fld)
            if isinstance(val, bool):
                ok &= (gv == ("true" if val else "false"))
            else:
                try:
                    ok &= (int(gv) == val)
                except Exception:
                    ok &= (gv == val)
        helper_ok &= ok
        helper_detail[key] = {"ok": ok, "got": got, "expected": ex}
    checks["image_helpers"] = helper_ok
    detail["image_helpers"] = helper_detail

    # ---- DXT2/3/4/5 -------------------------------------------------------
    dxt_rows = {}
    for l in lines.get("DXT", []):
        m = re.match(r"^DXT (\S+) ok=(\w+) hash=(\d+) unpremul=(\d+)", l)
        if m:
            dxt_rows[m.group(1)] = {"ok": m.group(2) == "true", "hash": int(m.group(3)),
                                    "unpremul": int(m.group(4))}
    dxt_ok = True; dxt_detail = {}
    for name in ("dxt2", "dxt3", "dxt4", "dxt5"):
        expd = meta["dxt_fixtures"][name]
        got = dxt_rows.get(name)
        upx = []
        for r, g, b, a in expd["pixels"]:
            if 0 < a < 255:
                rr = min(255, r * 255 // a); gg = min(255, g * 255 // a); bb = min(255, b * 255 // a)
                upx.append((rr, gg, bb, a))
            else:
                upx.append((r, g, b, a))
        ex = {"hash": expd["hash"], "unpremul": fnv_pixels(upx)}
        ok = got is not None and got["ok"] and got["hash"] == ex["hash"] and got["unpremul"] == ex["unpremul"]
        if name in ("dxt2", "dxt3") and dxt_rows.get("dxt2") != dxt_rows.get("dxt3"): ok = False
        if name in ("dxt4", "dxt5") and dxt_rows.get("dxt4") != dxt_rows.get("dxt5"): ok = False
        dxt_ok &= ok; dxt_detail[name] = {"ok": ok, "got": got, "expected": ex}
    checks["dxt2_3_4_5"] = dxt_ok
    detail["dxt"] = dxt_detail

    # ---- TXD format fixtures ---------------------------------------------
    txd_rows = {}
    for l in lines.get("TXDFIX", []):
        m = re.match(r"^TXDFIX (\S+) tex=(\d+) platform=(\d+) w=(\d+) h=(\d+) depth=(\d+) fmt=(\S+) d3d=(\d+) levels=(\d+) pal=(\d+) ok=(\w+) hash=(\d+) ref=(\d+) ext=(\d+) xboxfmt=(\d+) style=(\d+)", l)
        if m:
            txd_rows[m.group(1)] = {
                "tex": int(m.group(2)), "platform": int(m.group(3)),
                "w": int(m.group(4)), "h": int(m.group(5)), "depth": int(m.group(6)),
                "fmt": m.group(7), "d3d": int(m.group(8)), "levels": int(m.group(9)),
                "pal": int(m.group(10)), "ok": m.group(11) == "true",
                "hash": int(m.group(12)), "ref": int(m.group(13)),
                "ext": int(m.group(14)),
                "xboxfmt": int(m.group(15)), "style": int(m.group(16)),
            }
    txd_ok = True; txd_detail = {}
    for name, ex in meta["txd_fixtures"].items():
        got = txd_rows.get(name)
        reject = ex.get("reject", False)
        ok = got is not None and got["tex"] == 1 and got["platform"] == ex["platform"]
        ok &= got is not None and got["w"] == ex["w"] and got["h"] == ex["h"]
        ok &= got is not None and got["levels"] == ex["levels"] and got["ref"] == 1
        if "palette_len" in ex:
            ok &= got is not None and got["pal"] == ex["palette_len"]
        ok &= got is not None and got["ext"] == ex.get("ext_plugins", 0)
        if reject:
            ok &= got is not None and not got["ok"] and got["hash"] == 0
        else:
            ok &= got is not None and got["ok"] and got["hash"] == ex["hash"]
        txd_ok &= ok
        txd_detail[name] = {"ok": ok, "got": got, "expected": ex}
    checks["txd_format_fixtures"] = txd_ok
    detail["txd"] = txd_detail
    sup_lines = [l for l in lines.get("D3D9SUP", [])]
    sup_ok = bool(sup_lines) and sup_lines[-1].strip() == "D3D9SUP 0 1 1 2"
    checks["d3d9_support_matrix"] = sup_ok
    detail["d3d9_support"] = {"ok": sup_ok, "got": sup_lines}

    # ---- Object / stream tests -------------------------------------------
    obj_ok = True; obj_detail = {}
    mat_line = lines.get("MATLIST", [""])[-1]
    exp_mat = ("MATLIST len=4 refs=3,3,1,3 "
               "colors=673059850,673059850,4284782280,673059850")
    obj_ok &= (mat_line == exp_mat)
    obj_detail["material_duplicates"] = {"ok": mat_line == exp_mat, "got": mat_line, "expected": exp_mat}
    lc_lines = lines.get("LC", [])
    lc_ok = any("LC parse counts=true light=true camera=true lframe=0 cframe=0" == l for l in lc_lines) and \
            any("LC roundtrip counts=true light=true camera=true lframe=0 cframe=0" == l for l in lc_lines) and \
            any("LC old_api frames=1 lights=1 cameras=1 lf=1 cf=1" == l for l in lc_lines)
    obj_ok &= lc_ok; obj_detail["lights_cameras"] = {"ok": lc_ok, "got": lc_lines}
    ng_line = (lines.get("NATIVEGEO") or [""])[-1]
    ng_ok = "native=true tris=2 mesh_flags=1 idx=4 plugins=3 vf=true ndplat=4 ok=true" in ng_line
    obj_ok &= ng_ok; obj_detail["native_geometry"] = {"ok": ng_ok, "got": ng_line}
    st_line = (lines.get("STREAM") or [""])[-1]
    exp_st = ("STREAM pad_ok=true pad_sizes=4,4,4,4,8,8,8,8,12 empty_ext=true "
              "ext_one=true fixed=true unicode_hdr=true")
    st_ok = (st_line == exp_st)
    obj_ok &= st_ok; obj_detail["stream_edges"] = {"ok": st_ok, "got": st_line, "expected": exp_st}
    checks["objects_and_stream"] = obj_ok
    detail["objects"] = obj_detail

    report = {"ok": all(checks.values()), "checks": {k: bool(v) for k, v in checks.items()},
              "detail": detail, "self_checks": selftest}
    text = json.dumps(report, indent=2) + "\n"
    (OUT / "verification.json").write_text(text)
    (HERE / "verification.json").write_text(text)
    for k, v in report["checks"].items():
        print(f"check {k}: {'ok' if v else 'FAIL'}")
    print(f"verification: {'ok' if report['ok'] else 'FAILED'} -> {OUT / 'verification.json'}")
    return 0 if report["ok"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
