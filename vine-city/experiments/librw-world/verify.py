#!/usr/bin/env python3
"""Independent verification for librw-world.

Checks synthetic unit tests, real VC IDE/IPL/DAT parses, IMG v1 extraction
against an independent Python read of gta3.dir/gta3.img (magic/bytes/FNV),
static library boundary (no &IO/from_file/Asset coupling in librw/gta), and
the rendered 320x240 littleha exterior PPM + stats JSON.
Writes out/verification.json.
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out"
GTVC = ROOT / "vine-city/references/gtavc"
CLEAR = (0x8F, 0xB6, 0xD9)


class Results:
    def __init__(self):
        self.checks: dict[str, bool] = {}
        self.details: dict[str, str] = {}

    def check(self, name: str, cond: bool, detail: str = ""):
        self.checks[name] = bool(cond)
        if detail:
            self.details[name] = detail
        print(("PASS " if cond else "FAIL ") + name + ((" :: " + detail) if detail else ""))


def kv_line(text: str, prefix: str) -> dict[str, str]:
    for line in text.splitlines():
        if line.startswith(prefix):
            out = {}
            for tok in line[len(prefix):].strip().split():
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    out[k] = v
            return out
    return {}


def fnv1a32_bytes(data: bytes) -> int:
    h = 2166136261
    for b in data:
        h = ((h ^ b) * 16777619) & 0xFFFFFFFF
    return h


def read_ppm(path: Path):
    data = path.read_bytes()
    m = re.match(rb"P6\n(\d+) (\d+)\n255\n", data)
    if not m:
        raise ValueError(f"{path}: not P6 PPM")
    w, h = int(m.group(1)), int(m.group(2))
    pix = data[m.end():]
    if len(pix) != w * h * 3:
        raise ValueError(f"{path}: bad pixel count")
    return w, h, pix


def pix_stats(img, clear=CLEAR):
    w, h, p = img
    non = 0
    colors = set()
    bbox = [w, h, 0, 0]
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 3
            c = (p[i], p[i + 1], p[i + 2])
            colors.add(c)
            if c != clear:
                non += 1
                if x < bbox[0]: bbox[0] = x
                if y < bbox[1]: bbox[1] = y
                if x > bbox[2]: bbox[2] = x
                if y > bbox[3]: bbox[3] = y
    return {
        "width": w, "height": h,
        "non_background_pixels": non,
        "unique_colors": len(colors),
        "bbox": bbox,
    }


def check_boundary(r: Results):
    lib_files = sorted((ROOT / "vine-city/librw/gta").glob("*.vi"))
    bad_io, bad_file, bad_caps, bad_conc = [], [], [], []
    for p in lib_files:
        src = "\n".join(
            line.split("//", 1)[0] for line in p.read_text().splitlines()
        )
        rel = str(p.relative_to(ROOT))
        if "&IO" in src:
            bad_io.append(rel)
        if "from_file" in src:
            bad_file.append(rel)
        if "#hivm::caps" in src or "Asset" in src:
            bad_caps.append(rel)
        if re.search(r"\b(Arc|Mutex|RwLock|thread|spawn)\b", src):
            bad_conc.append(rel)
    r.check("boundary.no_raw_io_in_gta_library", not bad_io, f"files={bad_io}")
    r.check("boundary.no_host_from_file_in_gta_library", not bad_file, f"files={bad_file}")
    r.check("boundary.no_asset_cap_coupling_in_gta_library", not bad_caps, f"files={bad_caps}")
    r.check("boundary.no_shared_mutable_or_threads", not bad_conc, f"files={bad_conc}")
    r.check("boundary.gta_files_present", len(lib_files) >= 8, f"count={len(lib_files)}")


def check_tests(r: Results):
    path = OUT / "tests.log"
    text = path.read_text() if path.exists() else ""
    for name in ("img_parse_extract", "ide_parse", "ipl_parse_transform", "dat_parse",
                 "world_cull_occlusion"):
        r.check(f"unit.{name}", kv_line(text, name + " ").get("ok") == "true",
                next((l for l in text.splitlines() if l.startswith(name)), ""))
    r.check("unit.all", "ALL_GTA_WORLD_TESTS ok=true" in text)


def check_parse_vc(r: Results):
    path = OUT / "parse_vc.log"
    text = path.read_text() if path.exists() else ""
    r.check("parse_vc.all", "ALL_PARSE_VC ok=true" in text)
    vc = kv_line(text, "vc_dat ")
    r.check("parse_vc.gta_vc_dat", vc.get("ok") == "true" and vc.get("ides") == "31"
            and vc.get("ipls") == "36" and vc.get("directives") == "71",
            " ".join(f"{k}={v}" for k, v in vc.items()))
    dd = kv_line(text, "default_dat ")
    r.check("parse_vc.default_dat", dd.get("ok") == "true" and dd.get("ides") == "1"
            and dd.get("modelfiles") == "2" and dd.get("texdictions") == "2",
            " ".join(f"{k}={v}" for k, v in dd.items()))
    ide = kv_line(text, "ide_vc ")
    r.check("parse_vc.ide_models", ide.get("ok") == "true"
            and int(ide.get("total_models", "0")) >= 800
            and int(ide.get("def_peds", "0")) == 127
            and int(ide.get("def_cars", "0")) == 107
            and int(ide.get("def_weap", "0")) == 37
            and ide.get("infernus_id") == "141" and ide.get("wheel") == "237",
            " ".join(f"{k}={v}" for k, v in ide.items()))
    ipl = kv_line(text, "ipl_vc ")
    r.check("parse_vc.ipl_littleha", ipl.get("instances") == "666",
            " ".join(f"{k}={v}" for k, v in ipl.items()))
    aux = kv_line(text, "ipl_aux ")
    r.check("parse_vc.ipl_aux_sections", int(aux.get("zones", "0")) > 10
            and int(aux.get("cull_zones", "0")) > 100
            and int(aux.get("occlusions", "0")) > 100,
            " ".join(f"{k}={v}" for k, v in aux.items()))
    wq = kv_line(text, "world_query ")
    r.check("parse_vc.world_sector_grid",
            int(wq.get("placements", "0")) == 666
            and int(wq.get("skipped_missing", "1")) == 0
            and int(wq.get("sectors_nonempty", "0")) > 50
            and int(wq.get("query_placements", "0")) > 10,
            " ".join(f"{k}={v}" for k, v in wq.items()))
    im = kv_line(text, "img_vc ")
    r.check("parse_vc.img_directory",
            im.get("ok") == "true" and im.get("entries") == "6043"
            and im.get("dff") == "4617" and im.get("txd") == "1368",
            " ".join(f"{k}={v}" for k, v in im.items()))
    dr = kv_line(text, "dictionary_resolve ")
    r.check("parse_vc.dictionary_resolve", dr.get("ok") == "true",
            " ".join(f"{k}={v}" for k, v in dr.items()))

    # Independent oracle: read gta3.dir/gta3.img in Python for the reported
    # sample entries and compare magic/size/FNV-1a-32.
    dir_path = GTVC / "models/gta3.dir"
    img_path = GTVC / "models/gta3.img"
    samples = {}
    for line in text.splitlines():
        if line.startswith("img_sample "):
            kv = dict(tok.split("=", 1) for tok in line.split()[1:] if "=" in tok)
            samples[kv["query"].lower()] = kv
    if dir_path.exists() and img_path.exists() and samples:
        raw = dir_path.read_bytes()
        entries = {}
        for i in range(0, len(raw) - 31, 32):
            off, size, name = struct.unpack_from("<II24s", raw, i)
            nm = name.split(b"\0", 1)[0].decode("ascii", "replace").lower()
            if nm:
                entries[nm] = (off, size, name.split(b"\0", 1)[0].decode("ascii", "replace"))
        ok = True
        detail = []
        with img_path.open("rb") as f:
            for q, kv in sorted(samples.items()):
                if q not in entries:
                    ok = False
                    detail.append(f"{q}:missing")
                    continue
                off, size, orig = entries[q]
                f.seek(off * 2048)
                data = f.read(size * 2048)
                magic = struct.unpack_from("<I", data, 0)[0]
                h = fnv1a32_bytes(data)
                good = (str(size * 2048) == kv.get("bytes")
                        and str(magic) == kv.get("magic")
                        and str(h) == kv.get("fnv1a")
                        and orig == kv.get("name"))
                ok = ok and good
                if not good:
                    detail.append(f"{q}: py={size*2048},{magic},{h},{orig} log={kv}")
        r.check("parse_vc.img_samples_match_python_oracle", ok and len(samples) >= 12,
                f"samples={len(samples)} " + ";".join(detail)[:300])
    else:
        r.check("parse_vc.img_samples_match_python_oracle", False, "missing refs/samples")


GOLDEN_SCENE_SHA256 = "b855e2dbb58ac8c6977bf371ca7c4400bbde260833d598f8229fc958e4f12c8e"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_render(r: Results):
    log = (OUT / "render_scene.log").read_text() if (OUT / "render_scene.log").exists() else ""
    sr = kv_line(log, "scene_render ")
    r.check("render.log_ok", "ALL_RENDER_SCENE ok=true" in log and sr.get("ok") == "true",
            " ".join(f"{k}={v}" for k, v in sr.items()))
    stats_path = OUT / "scene_stats.json"
    if not stats_path.exists():
        r.check("render.stats_json_present", False)
        return
    stats = json.loads(stats_path.read_text())
    r.check("render.schema", stats.get("schema") == "librw-world-scene/2"
            and stats.get("area") == "littleha")
    parse = stats.get("parse", {})
    r.check("render.parsed_real_data",
            parse.get("placements") == 666 and parse.get("selected_placements") == 666
            and parse.get("ipl_instances") == 666 and parse.get("selected_sectors") == 103
            and parse.get("cull_zones", 0) >= 600 and parse.get("occlusions", 0) >= 300,
            json.dumps(parse))
    asm = stats.get("assemble", {})
    r.check("render.large_sector_breadth",
            asm.get("placements_drawn", 0) >= 20
            and asm.get("instances_added", 0) >= asm.get("placements_drawn", 0)
            and asm.get("unique_models_drawn", 0) >= 10
            and asm.get("unique_geometries_drawn", 0) >= asm.get("unique_models_drawn", 0),
            json.dumps(asm))
    r.check("render.geometry_sharing",
            asm.get("geometry_copies") == 0
            and asm.get("geometry_copies_avoided") == asm.get("instances_added")
            and asm.get("instances_added", 0) > asm.get("unique_geometries_drawn", 0),
            json.dumps({k: asm.get(k) for k in (
                "instances_added", "unique_models_drawn",
                "unique_geometries_drawn", "geometry_copies",
                "geometry_copies_avoided")}))
    r.check("render.cache_reuse_and_streaming",
            asm.get("models_loaded", 0) >= asm.get("unique_models_drawn", 0)
            and asm.get("models_loaded", 0) < asm.get("placements_streamable", 0)
            and asm.get("models_reused", 0) > 0
            and asm.get("txds_loaded", 0) >= 10
            and asm.get("txds_loaded", 0) < asm.get("models_loaded", 0)
            and asm.get("txds_reused", 0) > 0
            and asm.get("img_reads", 0) >= 20
            and 0 < asm.get("img_bytes_read", 0) < 20_000_000,
            json.dumps(asm))
    r.check("render.culling_and_lods",
            asm.get("lods_skipped", 0) > 0
            and asm.get("placements_culled_draw_distance", 0) > 0
            and asm.get("placements_culled_frustum", 0) > 0
            and asm.get("placements_missing_asset") == 0,
            json.dumps(asm))
    cache = stats.get("cache", {})
    r.check("render.cache_fast_textures",
            cache.get("models") == asm.get("models_loaded")
            and cache.get("txds") == asm.get("txds_loaded")
            and cache.get("fast_tex_textures", 0) >= 100
            and cache.get("fallback_tex_textures") == 0
            and cache.get("fast_tex_pixels", 0) > 100_000
            and cache.get("img_reads") == asm.get("img_reads")
            and cache.get("img_bytes_read") == asm.get("img_bytes_read"),
            json.dumps(cache))
    rpt = stats.get("render", {})
    rr = rpt.get("render", {})
    vis = rpt.get("visibility", {})
    inst = asm.get("instances_added", 0)
    r.check("render.renderer_stats",
            rr.get("triangles", 0) > 1000 and rr.get("pixels_written", 0) > 100_000
            and vis.get("tested", 0) >= inst and vis.get("drawn", 0) > 0,
            json.dumps(rpt))
    r.check("render.instance_draw_counts",
            rpt.get("geometry_copies") == 0
            and rpt.get("draw_calls") == rpt.get("opaque_draw_calls", 0) + rpt.get("blend_draw_calls", 0)
            and rpt.get("opaque_draw_calls") == inst
            and rpt.get("blend_draw_calls", 0) < rpt.get("opaque_draw_calls", 0)
            and rpt.get("blend_objects_skipped", 0) > 0
            and vis.get("drawn") == rpt.get("draw_calls"),
            json.dumps({k: rpt.get(k) for k in (
                "draw_calls", "opaque_draw_calls", "blend_draw_calls",
                "blend_objects_skipped", "geometry_copies")}))
    timing = stats.get("timing", {})
    r.check("render.timing_stats",
            timing.get("render_seconds", 0) > 0
            and timing.get("load_seconds", 0) > 0
            and timing.get("wall_seconds", 0) >= timing.get("render_seconds", 0)
            and timing.get("wall_seconds", 0) < 600,
            json.dumps(timing))

    ppm = OUT / "scene_littleha.ppm"
    r.check("render.ppm_exists", ppm.exists() and ppm.stat().st_size > 640 * 360 * 3)
    if ppm.exists():
        img = read_ppm(ppm)
        st = pix_stats(img)
        r.check("render.ppm_640x360", st["width"] == 640 and st["height"] == 360,
                f"{st['width']}x{st['height']}")
        r.check("render.ppm_nonblank",
                st["non_background_pixels"] > 50000 and st["unique_colors"] > 1000,
                json.dumps(st))
        r.check("render.ppm_bbox_sane",
                st["bbox"][2] > st["bbox"][0] and st["bbox"][3] > st["bbox"][1]
                and st["bbox"][2] - st["bbox"][0] > 200
                and st["bbox"][3] - st["bbox"][1] > 150,
                str(st["bbox"]))
        sha = sha256_file(ppm)
        st["sha256"] = sha
        r.check("render.ppm_deterministic_checksum", sha == GOLDEN_SCENE_SHA256,
                f"sha256={sha}")
        stats["ppm"] = st
    (OUT / "verification_detailed.json").write_text(json.dumps(stats, indent=2))


def check_bench(r: Results):
    log = (OUT / "bench_world.log").read_text() if (OUT / "bench_world.log").exists() else ""
    r.check("bench.log_ok", "ALL_BENCH_WORLD ok=true" in log
            and kv_line(log, "bench_compare ").get("ok") == "true",
            next((l for l in log.splitlines() if l.startswith("bench_compare")), ""))
    path = OUT / "bench_stats.json"
    if not path.exists():
        r.check("bench.stats_present", False)
        return
    st = json.loads(path.read_text())
    la = st.get("legacy", {}).get("assemble", {})
    ia = st.get("instanced", {}).get("assemble", {})
    lr = st.get("legacy", {}).get("render", {})
    ir = st.get("instanced", {}).get("render", {})
    r.check("bench.geometry_sharing_counts",
            la.get("geometry_copies", 0) > 0
            and ia.get("geometry_copies") == 0
            and ia.get("geometry_copies_avoided") == ia.get("instances_added")
            and ia.get("unique_geometries_drawn", 0) <= ia.get("instances_added", 0)
            and la.get("instances_added") == ia.get("instances_added"),
            json.dumps({"legacy": la, "instanced": ia}))
    r.check("bench.equivalent_render_stats",
            lr.get("render", {}).get("triangles") == ir.get("render", {}).get("triangles")
            and lr.get("render", {}).get("pixels_written") == ir.get("render", {}).get("pixels_written")
            and ir.get("draw_calls", 0) > 0 and ir.get("geometry_copies") == 0,
            json.dumps({"legacy_render": lr.get("render"), "instanced_render": ir.get("render")}))
    lp = OUT / "bench_legacy.ppm"
    ip = OUT / "bench_instanced.ppm"
    ok_ppm = lp.exists() and ip.exists() and lp.stat().st_size > 320 * 240 * 3
    same = ok_ppm and sha256_file(lp) == sha256_file(ip)
    r.check("bench.instanced_ppm_identical_to_legacy", ok_ppm and same,
            f"legacy={sha256_file(lp) if lp.exists() else 'missing'} instanced={sha256_file(ip) if ip.exists() else 'missing'}")
    timings_path = OUT / "timings.json"
    if timings_path.exists():
        timings = json.loads(timings_path.read_text())
        r.check("bench.timing_present",
                timings.get("bench_world", {}).get("wall_seconds", 0) > 0
                and timings.get("render_scene", {}).get("render_seconds", 0) > 0,
                json.dumps(timings))


def main() -> int:
    r = Results()
    check_boundary(r)
    check_tests(r)
    check_parse_vc(r)
    check_render(r)
    check_bench(r)
    ok = all(r.checks.values())
    out = {"ok": ok, "passed": sum(r.checks.values()), "total": len(r.checks),
           "checks": r.checks, "details": r.details}
    (OUT / "verification.json").write_text(json.dumps(out, indent=2))
    print(f"VERIFY ok={str(ok).lower()} passed={sum(r.checks.values())}/{len(r.checks)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
