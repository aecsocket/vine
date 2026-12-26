#!/usr/bin/env python3
"""Independent verification for the librw-scene experiment.

Checks:
- scene/mip tests log;
- Infernus+wheels scene metadata against the librw NULL oracle fixture
  (all 16 textures / 49 mip levels / hashes / sizes / alpha, geometry,
  material, MatFX and BinMesh batch metadata);
- rendered PPM metrics against the corrected mesh-tiled reference and the
  librw GL3 oracle fixture;
- multi-asset smoke outputs (admiral/banshee/player or fallback).
Writes out/infernus_comparison.json and out/verification.json.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out"
CLEAR = (27, 34, 44)
ADDR_MAP = {"WRAP": 1, "MIRROR": 2, "CLAMP": 3, "BORDER": 4}


class Results:
    def __init__(self):
        self.checks = {}

    def check(self, name, cond, detail=""):
        self.checks[name] = bool(cond)
        if not cond:
            print(f"FAIL {name}" + (f" :: {detail}" if detail else ""))
        else:
            print(f"PASS {name}" + (f" :: {detail}" if detail else ""))


def read_ppm(path: Path):
    data = path.read_bytes()
    m = re.match(rb"P6\n(\d+) (\d+)\n255\n", data)
    if not m:
        raise ValueError(f"{path}: not a P6 PPM")
    w, h = int(m.group(1)), int(m.group(2))
    pix = data[m.end():]
    if len(pix) != w * h * 3:
        raise ValueError(f"{path}: bad pixel count")
    return w, h, pix


def img_stats(img, clear=CLEAR):
    w, h, p = img
    non = 0
    colors = set()
    mask = set()
    bbox = [w, h, 0, 0]
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 3
            c = (p[i], p[i + 1], p[i + 2])
            colors.add(c)
            if c != clear:
                non += 1
                mask.add((x, y))
                if x < bbox[0]: bbox[0] = x
                if y < bbox[1]: bbox[1] = y
                if x > bbox[2]: bbox[2] = x
                if y > bbox[3]: bbox[3] = y
    return {"width": w, "height": h, "non_background_pixels": non,
            "unique_colors": len(colors), "bbox": bbox}, mask


def compare(a, b, clear=CLEAR):
    w, h, pa = a
    _, _, pb = b
    n = w * h
    total_abs = 0
    max_diff = 0
    any_diff = 0
    gt8 = 0
    both = 0
    only_a = 0
    only_b = 0
    for i in range(n):
        ia = i * 3
        ca = (pa[ia], pa[ia + 1], pa[ia + 2])
        cb = (pb[ia], pb[ia + 1], pb[ia + 2])
        d = [abs(ca[k] - cb[k]) for k in range(3)]
        total_abs += sum(d)
        md = max(d)
        if md > max_diff: max_diff = md
        if md > 0: any_diff += 1
        if md > 8: gt8 += 1
        na = ca != clear
        nb = cb != clear
        if na and nb: both += 1
        elif na: only_a += 1
        elif nb: only_b += 1
    non_a = both + only_a
    non_b = both + only_b
    return {
        "width": w, "height": h,
        "mean_abs_channel": round(total_abs / (3.0 * n), 4),
        "max_channel_diff": max_diff,
        "pct_pixels_any_diff": round(100.0 * any_diff / n, 3),
        "pct_pixels_diff_gt8": round(100.0 * gt8 / n, 3),
        "nonbg_a": non_a, "nonbg_b": non_b,
        "nonbg_only_a": only_a, "nonbg_only_b": only_b,
        "nonbg_iou": round(both / max(1, non_a + non_b - both), 4),
    }


def approx(a, b, tol=1e-3):
    return abs(float(a) - float(b)) <= tol


def verify_imports(r: Results):
    src = (HERE / "infernus.vi").read_text()
    uses = [l.strip() for l in src.splitlines() if l.strip().startswith("use ")]
    allowed_prefixes = (
        "use #root::",
        "use #hivm::",
        "use #librw::scene",
        "use #librw::render",
    )
    ok = (len(uses) > 0
          and not any("mesh_lib" in u for u in uses)
          and all(u.startswith(allowed_prefixes) for u in uses))
    r.check("imports.infernus_new_modules_only_no_mesh_lib", ok, "; ".join(uses))


def verify_tests(r: Results):
    verify_imports(r)
    log_path = OUT / "tests.log"
    if not log_path.exists():
        r.check("tests.log_present", False)
        return
    text = log_path.read_text()
    lines = [l for l in text.splitlines() if l.startswith(("scene_load", "mip_meta", "mip_render_data", "material_batches", "camera_helpers", "missing_uv_normals", "rw_camera_parse", "ALL_SCENE_TESTS"))]
    got = {}
    for l in lines:
        name = l.split()[0]
        ok = re.search(r"ok=(\w+)", l)
        got[name] = ok is not None and ok.group(1) == "true"
    for name in ("scene_load", "mip_meta", "mip_render_data", "material_batches",
                 "camera_helpers", "missing_uv_normals", "rw_camera_parse"):
        r.check(f"tests.{name}", got.get(name, False), next((l for l in lines if l.startswith(name)), ""))
    r.check("tests.all_scene_tests", got.get("ALL_SCENE_TESTS", False))


def verify_metadata(r: Results):
    meta = json.loads((OUT / "infernus_metadata.json").read_text())
    oracle_path = ROOT / "vine-city/testbench/librw/fixtures/librw_oracle_infernus_wheels.json"
    oracle = json.loads(oracle_path.read_text())
    details = {}

    # --- textures / all mip levels vs oracle ---
    o_tex = [t for td in oracle["txds"] for t in td["textures"]]
    r.check("metadata.texture_count", len(meta["textures"]) == 16 == len(o_tex),
            f"ours={len(meta['textures'])} oracle={len(o_tex)}")
    tex_ok = True
    level_count = 0
    level_details = []
    for i, (mt, ot) in enumerate(zip(meta["textures"], o_tex)):
        ras = ot["raster"]
        c = {}
        c["name"] = mt["name"] == ot["name"]
        c["mask"] = mt["mask"] == ot["mask"]
        c["dims"] = mt["width"] == ras["width"] and mt["height"] == ras["height"]
        c["format"] = mt["format"] == ras["format"]
        c["filter_addr"] = mt["filter_addressing"] == ot["filter_addressing"]
        c["filter"] = mt["filter"] == ot.get("filter_raw", 6)
        c["address"] = (mt["address_u"] == ADDR_MAP.get(ot["address_u"], 1)
                        and mt["address_v"] == ADDR_MAP.get(ot["address_v"], 1))
        c["levels_count"] = (mt["source_levels"] == mt["render_levels"] == len(mt["levels"]) == ras["num_levels"])
        c["decode_ok"] = mt["decode_ok"] is True
        lv_ok = True
        for li, (ml, ol) in enumerate(zip(mt["levels"], ras["levels"])):
            dec = ol.get("decoded") or {}
            lc = {
                "dims": ml["width"] == ol["width"] and ml["height"] == ol["height"],
                "size": ml["size"] == ol["raw_bytes"],
                "hash": ml["hash64"] == dec.get("rgba_hash"),
                "alpha_kind": ml["alpha_kind"] == dec.get("alpha_kind"),
                "decode_ok": ml.get("decode_ok") is True,
            }
            if not all(lc.values()):
                lv_ok = False
                level_details.append({"texture": mt["name"], "level": li, "checks": lc})
            level_count += 1
        c["all_levels"] = lv_ok
        if not all(c.values()):
            tex_ok = False
            details[mt["name"]] = c
    r.check("metadata.textures_all_levels_match_oracle", tex_ok,
            "" if tex_ok else json.dumps(details)[:500])
    r.check("metadata.total_mip_levels_49", level_count == 49 and meta["counts"]["texture_levels"] == 49,
            f"levels={level_count} count_field={meta['counts']['texture_levels']}")
    r.check("metadata.wheels_single_level", all(
        mt["source_levels"] == 1 and mt["render_levels"] == 1 and len(mt["levels"]) == 1
        for mt in meta["textures"][5:]
    ))
    r.check("metadata.infernus_mip_level_counts", [mt["source_levels"] for mt in meta["textures"][:5]] == [7, 8, 7, 8, 8])
    r.check("metadata.alpha_kinds", [mt["alpha_kind"] for mt in meta["textures"][:5]] == [2, 2, 0, 0, 0])

    # --- geometry / material / BinMesh batches vs oracle clump0 + wheel geo ---
    ours = meta["geometries"]
    c0 = oracle["clumps"][0]
    c1 = oracle["clumps"][1]
    r.check("metadata.geometry_count", len(ours) == 13 == len(c0["geometries"]) + 1,
            f"ours={len(ours)} body_oracle={len(c0['geometries'])}")
    geo_bad = []
    mat_bad = []
    mesh_bad = []
    total_mats = 0
    total_tris = 0
    total_verts = 0

    def check_geom(mg, og, tag):
        mtris = 0
        m = og.get("mesh")
        if m is not None:
            if not (mg["mesh_count"] == m["num_meshes"]
                    and mg["mesh_indices"] == m["total_indices"]
                    and mg["mesh_header_flags"] == m["flags"]
                    and mg["mesh_material_indices"] == [x["material_index"] for x in m["meshes"]]
                    and mg["mesh_index_counts"] == [x["num_indices"] for x in m["meshes"]]):
                mesh_bad.append(tag)
        if not (mg["vertices"] == og["num_vertices"]
                and mg["triangles"] == og["num_triangles"]
                and mg["materials"] == len(og["materials"])
                and mg["used_binmesh"] is False
                and sum(mg["material_triangle_counts"]) == mg["triangles"]
                and mg["skipped_triangles"] == 0):
            geo_bad.append(tag)
        for mm, om in zip(mg["materials_meta"], og["materials"]):
            mc = {
                "color": mm["color_raw"] == om["color_word_le"] and mm["color_rw"] == om["color_word_le"],
                "surface": (approx(mm["surface"][0], om["surface_props"]["ambient"])
                            and approx(mm["surface"][1], om["surface_props"]["specular"])
                            and approx(mm["surface"][2], om["surface_props"]["diffuse"])),
                "textured": mm["textured"] == om["textured"],
                "texture": True,
                "matfx": (mm["has_matfx"] == (om.get("matfx") is not None)),
            }
            if om["textured"] and om.get("texture"):
                mc["texture"] = (mm["texture_name"] == om["texture"]["name"]
                                 and mm["texture_mask"] == om["texture"]["mask"]
                                 and mm["texture_resolved"] is True)
            if om.get("matfx") is not None and om["matfx"].get("fx"):
                fx = om["matfx"]["fx"][0]
                mc["matfx"] = (mc["matfx"]
                               and mm["matfx_effect_type"] == om["matfx"]["type"]
                               and approx(mm["matfx_coefficient"], fx.get("coefficient", 0.0))
                               and mm["matfx_fb_alpha"] == bool(fx.get("fb_alpha", 0))
                               and fx.get("texture") is not None
                               and mm["matfx_texture_name"] == fx["texture"]["name"]
                               and mm["matfx_texture_resolved"] is True)
            if not all(mc.values()):
                mat_bad.append((tag, mc))
        return sum(mg["material_triangle_counts"])

    for i, og in enumerate(c0["geometries"]):
        mg = ours[i]
        total_verts += mg["vertices"]
        total_tris += mg["triangles"]
        total_mats += mg["materials"]
        check_geom(mg, og, f"body{i}")
    wfi = next(f["index"] for f in c1["frames"] if f["name"] == "wheel_rim_l0")
    wgi = next(a["geometry"] for a in c1["atomics"] if a["frame"] == wfi)
    wg = c1["geometries"][wgi]
    mgw = ours[12]
    total_verts += mgw["vertices"]
    total_tris += mgw["triangles"]
    total_mats += mgw["materials"]
    check_geom(mgw, wg, "wheel")
    r.check("metadata.geometry_metadata_matches_oracle", not geo_bad, str(geo_bad))
    r.check("metadata.material_metadata_matches_oracle", not mat_bad, str(mat_bad[:3]))
    r.check("metadata.binmesh_batches_match_oracle", not mesh_bad, str(mesh_bad))
    r.check("metadata.totals", total_verts == 2542 and total_tris == 2025 and total_mats == 44,
            f"verts={total_verts} tris={total_tris} mats={total_mats}")
    r.check("metadata.matfx_counts", meta["counts"]["matfx_materials"] == 21
            and meta["counts"]["matfx_textures_resolved"] == 21
            and meta["counts"]["unresolved_texture_refs"] == 0)

    # --- atomics / preprocessing / bounds / lights ---
    hidden_suffix = ("_dam", "_vlo", "_lo")
    visible_names = [a["frame_name"] for a in c0["atomics"]
                     if not any(a["frame_name"].endswith(s) for s in hidden_suffix)]
    ours_base = [a["frame_name"] for a in meta["atomics"] if not a["is_wheel"]]
    ours_wheels = [a["frame_name"] for a in meta["atomics"] if a["is_wheel"]]
    r.check("metadata.base_atomics_match_visible_oracle", ours_base == visible_names,
            f"ours={ours_base} oracle={visible_names}")
    r.check("metadata.wheel_atomics_attached", sorted(ours_wheels) == sorted(
        ["wheel_rf_dummy", "wheel_rb_dummy", "wheel_lf_dummy", "wheel_lb_dummy"])
        and meta["counts"]["wheel_atomics"] == 4 and meta["counts"]["wheel_geometry_index"] == 12,
        str(ours_wheels))
    r.check("metadata.hidden_atomics", meta["counts"]["hidden_atomics"] == 6
            and meta["counts"]["requested_atomics"] == 12
            and meta["counts"]["base_atomics"] == 6
            and meta["counts"]["atomics"] == 10)
    r.check("metadata.atomics_pipeline_matfx_base", all(
        a["pipeline"] == 2 and a["matfx_enabled"] for a in meta["atomics"] if not a["is_wheel"]))
    r.check("metadata.wheel_atomics_default_pipeline", all(
        a["pipeline"] == 0 and not a["matfx_enabled"] for a in meta["atomics"] if a["is_wheel"]))
    bounds = meta["bounds"]
    lb = ROOT / "vine-city/experiments/librw-port/result.json"
    if lb.exists():
        exp = json.loads(lb.read_text())["dff"]["bounds"]
        b_ok = (all(approx(a, b, 1e-4) for a, b in zip(bounds["min"], exp["min"]))
                and all(approx(a, b, 1e-4) for a, b in zip(bounds["max"], exp["max"]))
                and approx(bounds["radius"], exp["radius"], 1e-4))
        r.check("metadata.bounds_match_verified_preprocessed", b_ok,
                f"ours={bounds['radius']} exp={exp['radius']}")
    r.check("metadata.lights_default", len(meta["lights"]) == 2
            and meta["counts"]["default_lights_applied"] is True
            and meta["lights"][0]["kind"] == 2 and approx(meta["lights"][0]["color"][0], 0.4)
            and meta["lights"][1]["kind"] == 1 and approx(meta["lights"][1]["color"][0], 0.7))
    r.check("metadata.no_cameras_in_clump", len(meta["cameras"]) == 0)
    return meta, oracle


def verify_renders(r: Results, meta):
    full_img = read_ppm(OUT / "infernus_wheels_front34.ppm")
    now_img = read_ppm(OUT / "infernus_nowheels_front34.ppm")
    won_img = read_ppm(OUT / "infernus_wheels_only_front34.ppm")
    ref_img = read_ppm(ROOT / "vine-city/experiments/mesh-tiled/screenshots/front34.ppm")
    oracle_img = read_ppm(ROOT / "vine-city/testbench/librw/fixtures/librw_render_infernus_front34.ppm")

    full_st, full_mask = img_stats(full_img)
    now_st, now_mask = img_stats(now_img)
    won_st, won_mask = img_stats(won_img)
    ref_st, ref_mask = img_stats(ref_img)
    oracle_st, _ = img_stats(oracle_img)

    verif_out = {
        "implementation": "Vine librw core+scene+render (new scene loader, real TXD mips, MatFX)",
        "outputs": {
            "wheels": "out/infernus_wheels_front34.ppm",
            "nowheels": "out/infernus_nowheels_front34.ppm",
            "wheels_only": "out/infernus_wheels_only_front34.ppm",
        },
        "render_stats": {
            "wheels": full_st, "nowheels": now_st, "wheels_only": won_st,
            "corrected_reference": ref_st, "librw_gl3_oracle": oracle_st,
        },
        "comparisons": {},
    }
    c_ref = compare(full_img, ref_img)
    verif_out["comparisons"]["wheels_vs_corrected_reference"] = {
        "reference": "vine-city/experiments/mesh-tiled/screenshots/front34.ppm",
        **c_ref,
        "note": "coverage/bbox identical to corrected mesh-tiled reference; color differs mainly due "
                "to librw oracle MatFX env-map enablement and RenderWare material color order.",
    }
    r.check("render.wheels_coverage_matches_corrected_reference",
            full_st["bbox"] == ref_st["bbox"]
            and full_st["non_background_pixels"] == ref_st["non_background_pixels"] == 12359
            and c_ref["nonbg_iou"] == 1.0,
            f"bbox={full_st['bbox']} nonbg={full_st['non_background_pixels']} iou={c_ref['nonbg_iou']}")

    c_or = compare(now_img, oracle_img)
    verif_out["comparisons"]["nowheels_vs_librw_gl3_oracle"] = {
        "reference": "vine-city/testbench/librw/fixtures/librw_render_infernus_front34.ppm",
        **c_or,
        "note": "oracle is raw unprocessed clump GL3 (all atomics incl hidden); Vine side is the "
                "corrected filtered body clump with same camera/lights/MatFX data; coverage differs "
                "from filtered hidden atomics, colors from rasterizer/mip/matfx differences.",
    }
    r.check("render.nowheels_iou_vs_oracle", c_or["nonbg_iou"] >= 0.90, str(c_or["nonbg_iou"]))
    r.check("render.nowheels_mae_vs_oracle", c_or["mean_abs_channel"] <= 6.0, str(c_or["mean_abs_channel"]))
    r.check("render.nowheels_coverage", now_st["non_background_pixels"] == 11983
            and now_st["bbox"] == [91, 82, 268, 201], f"nonbg={now_st['non_background_pixels']} bbox={now_st['bbox']}")

    c_full_or = compare(full_img, oracle_img)
    verif_out["comparisons"]["wheels_vs_librw_gl3_oracle"] = {
        "reference": "vine-city/testbench/librw/fixtures/librw_render_infernus_front34.ppm",
        **c_full_or,
    }
    # Wheels-only stats and exact coverage union relation.
    verif_out["comparisons"]["wheels_only_vs_full"] = {
        "wheels_only_nonbg": won_st["non_background_pixels"],
        "wheels_only_bbox": won_st["bbox"],
        "wheels_only_unique_colors": won_st["unique_colors"],
        "union_now_wheels_only": len(now_mask | won_mask),
        "full_mask": len(full_mask),
        "full_equals_union": full_mask == (now_mask | won_mask),
        "wheels_only_outside_full": len(won_mask - full_mask),
    }
    r.check("render.wheels_only_nonempty", won_st["non_background_pixels"] > 1000
            and won_st["unique_colors"] > 50, f"pixels={won_st['non_background_pixels']}")
    r.check("render.full_mask_is_union_of_body_and_wheels_only",
            full_mask == (now_mask | won_mask)
            and won_st["bbox"][0] >= full_st["bbox"][0] and won_st["bbox"][1] >= full_st["bbox"][1]
            and won_st["bbox"][2] <= full_st["bbox"][2] and won_st["bbox"][3] <= full_st["bbox"][3],
            f"union={len(now_mask | won_mask)} full={len(full_mask)}")

    old_full = ROOT / "vine-city/experiments/librw-render/out/infernus_front34.ppm"
    if old_full.exists():
        old_img = read_ppm(old_full)
        verif_out["comparisons"]["wheels_vs_old_librw_render"] = {
            "reference": "vine-city/experiments/librw-render/out/infernus_front34.ppm",
            **compare(full_img, old_img),
            "note": "old librw-render experiment used mesh_lib parser and no MatFX.",
        }
    (OUT / "infernus_comparison.json").write_text(json.dumps(verif_out, indent=2) + "\n")
    return verif_out


def verify_smoke(r: Results):
    log_path = OUT / "smoke.log"
    if not log_path.exists():
        r.check("smoke.log_present", False)
        return {}
    text = log_path.read_text()
    assets = []
    bad_lines = []
    for line in text.splitlines():
        m = re.match(r"smoke asset=(\w+) ok=(true|false) .* wrote=(\d+)", line)
        if m:
            if m.group(2) != "true" or int(m.group(3)) == 0:
                bad_lines.append(line)
            assets.append(m.group(1))
    summary = re.search(r"smoke summary rendered=(\d+)", text)
    r.check("smoke.assets_rendered", len(assets) >= 2 and not bad_lines and summary is not None
            and int(summary.group(1)) == len(assets), f"assets={assets}")
    expected_any = {"admiral", "banshee", "player"} & set(assets)
    r.check("smoke.multi_asset_or_fallback", len(expected_any) >= 1 or len(assets) >= 2,
            f"assets={assets}")
    info = {}
    for name in assets:
        ppm_path = OUT / f"smoke_{name}.ppm"
        meta_path = OUT / f"smoke_{name}.json"
        if not ppm_path.exists() or not meta_path.exists():
            r.check(f"smoke.{name}.artifacts", False)
            continue
        img = read_ppm(ppm_path)
        st, mask = img_stats(img)
        meta = json.loads(meta_path.read_text())
        counts = meta["counts"]
        tex_ok = all(t["decode_ok"] and t["source_levels"] == len(t["levels"]) == t["render_levels"]
                     and all(l["decode_ok"] and len(l["hash64"]) == 16 for l in t["levels"])
                     for t in meta["textures"])
        info[name] = {
            "nonbg": st["non_background_pixels"],
            "unique_colors": st["unique_colors"],
            "bbox": st["bbox"],
            "textures": counts["textures"],
            "texture_levels": counts["texture_levels"],
            "geometries": counts["geometries"],
            "atomics": counts["atomics"],
            "triangles": sum(g["triangles"] for g in meta["geometries"]),
            "unresolved_texture_refs": counts["unresolved_texture_refs"],
        }
        r.check(f"smoke.{name}.render", img[0] == 160 and img[1] == 120
                and st["non_background_pixels"] > 0 and st["unique_colors"] > 10,
                f"nonbg={st['non_background_pixels']} colors={st['unique_colors']}")
        r.check(f"smoke.{name}.metadata", counts["textures"] > 0 and counts["geometries"] > 0
                and counts["atomics"] > 0 and tex_ok and counts["unresolved_texture_refs"] == 0,
                f"tex={counts['textures']} levels={counts['texture_levels']} geo={counts['geometries']} "
                f"atomics={counts['atomics']} unresolved={counts['unresolved_texture_refs']}")
    return info


def main() -> int:
    r = Results()
    verify_tests(r)
    meta, _oracle = verify_metadata(r)
    comparisons = verify_renders(r, meta)
    smoke_info = verify_smoke(r)
    ok = all(r.checks.values())
    report = {
        "ok": ok,
        "passed": sum(1 for v in r.checks.values() if v),
        "total": len(r.checks),
        "checks": r.checks,
        "smoke": smoke_info,
        "comparisons": comparisons.get("comparisons", {}),
    }
    (OUT / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"\n{'ALL CHECKS PASS' if ok else 'CHECKS FAILED'}: {report['passed']}/{report['total']}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
