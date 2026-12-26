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
    wheels_oracle_path = ROOT / "vine-city/testbench/librw/fixtures/librw_render_infernus_wheels_front34.ppm"
    if wheels_oracle_path.exists():
        wo_img = read_ppm(wheels_oracle_path)
        wo_st, _ = img_stats(wo_img)
        c_wo = compare(full_img, wo_img)
        verif_out["comparisons"]["wheels_vs_librw_gl3_wheels_oracle"] = {
            "reference": "vine-city/testbench/librw/fixtures/librw_render_infernus_wheels_front34.ppm",
            "ours_stats": full_st, "oracle_stats": wo_st,
            **c_wo,
            "note": "corrected Infernus+wheels vs librw GL3 corrected wheels fixture; "
                    "coverage/bbox match, residual MAE from MatFX env sampling LOD 0/no V flip, "
                    "GL3 llvmpipe vs Vine rasterizer rules and material shading.",
        }
        r.check("render.wheels_oracle_iou", c_wo["nonbg_iou"] >= 0.99, str(c_wo["nonbg_iou"]))
        r.check("render.wheels_oracle_mae", c_wo["mean_abs_channel"] <= 2.0, str(c_wo["mean_abs_channel"]))
        r.check("render.wheels_oracle_bbox", full_st["bbox"] == wo_st["bbox"]
                and full_st["non_background_pixels"] == wo_st["non_background_pixels"] == 12359,
                f"ours={full_st['bbox']} oracle={wo_st['bbox']}")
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


def diff_ppm(a, b):
    w, h, pa = a
    _, _, pb = b
    if len(pa) != len(pb):
        return -1
    return sum(1 for i in range(0, len(pa), 3) if pa[i:i+3] != pb[i:i+3])


def verify_per_material(r: Results):
    log_path = OUT / "per_material.log"
    if not log_path.exists():
        r.check("per_material.log_present", False)
        return {}
    text = log_path.read_text()
    lines = [l for l in text.splitlines() if l.startswith((
        "per_material.renderer", "per_material.skin_matfx",
        "per_material.fbalpha_envmatrix", "ALL_PER_MATERIAL"))]
    got = {}
    for l in lines:
        name = l.split()[0]
        m = re.search(r"ok=(\w+)", l)
        got[name] = bool(m and m.group(1) == "true")
        r.check(f"per_material.{name}", got[name], l)
    r.check("per_material.renderer_ok", got.get("per_material.renderer", False))
    r.check("per_material.skin_matfx_ok", got.get("per_material.skin_matfx", False))
    r.check("per_material.fbalpha_envmatrix_ok",
            got.get("per_material.fbalpha_envmatrix", False))
    r.check("per_material.all_ok", got.get("ALL_PER_MATERIAL", False))
    jp = OUT / "per_material.json"
    info = {}
    if jp.exists():
        info = json.loads(jp.read_text())
        r.check("per_material.json",
                info.get("ok") is True
                and info.get("renderer_ok") is True
                and abs(info.get("env_light_blue", -1) - 39) <= 2
                and abs(info.get("env_coef_green", -1) - 100) <= 2
                and abs(info.get("env_matcol_green", -1) - 223) <= 3
                and abs(info.get("dual_blue", -1) - 200) <= 2
                and info.get("plain_rgb") == [200, 100, 50]
                and info.get("uv_four_colors") is True
                and info.get("skin_matfx_ok") is True
                and abs(info.get("skin_blue", -1) - 39) <= 2
                and info.get("fb_env_ok") is True
                and abs(info.get("fb_true_green", -1) - 100) <= 3
                and abs(info.get("fb_false_green", -1) - 200) <= 3
                and info.get("env_id_rgb") == [255, 0, 0]
                and info.get("env_def_rgb") == [255, 255, 255]
                and info.get("env_shift_rgb") == [0, 255, 0],
                json.dumps(info))
    else:
        r.check("per_material.json", False)
    for name, dims in (("per_material.ppm", (180, 72)),
                       ("per_material_skin.ppm", (64, 32)),
                       ("per_material_fx.ppm", (180, 80))):
        path = OUT / name
        if not path.exists():
            r.check(f"per_material.{name}", False)
            continue
        img = read_ppm(path)
        r.check(f"per_material.{name}", (img[0], img[1]) == dims
                and img_stats(img)[0]["non_background_pixels"] > 0,
                f"{img[0]}x{img[1]}")
    return info


def verify_plugins_synth(r: Results):
    log_path = OUT / "plugins_synth.log"
    if not log_path.exists():
        r.check("plugins_synth.log_present", False)
        return {}
    text = log_path.read_text()
    lines = [l for l in text.splitlines() if l.startswith((
        "plugins_scene", "plugins_skin", "plugins_oldskin",
        "plugins_legacy_skin", "plugins_mixed", "ALL_PLUGIN_SYNTH"))]
    got = {}
    for l in lines:
        name = l.split()[0]
        m = re.search(r"ok=(\w+)", l)
        got[name] = bool(m and m.group(1) == "true")
        r.check(f"plugins_synth.{name}", got[name], l)
    meta = {}
    mpath = OUT / "plugins_synth.json"
    if mpath.exists():
        meta = json.loads(mpath.read_text())
    r.check("plugins_synth.json", meta.get("plugins_scene_ok") is True
            and meta.get("plugins_skin_ok") is True
            and meta.get("oldskin_ok") is True
            and meta.get("legacy_skin_ok") is True
            and meta.get("lights") == 1 and meta.get("cameras") == 1
            and meta.get("uvanim_materials") == 1
            and meta.get("uvanim_advance") == 1
            and meta.get("skin_rigs") == 1 and meta.get("skin_atomics") == 1
            and meta.get("mixed_ok") is True,
            json.dumps(meta))

    # Mixed-material synthetic geometry: env vs dual vs plain batches in one
    # geometry must take their own per-material MatFX state.
    mixed_path = OUT / "plugins_mixed.ppm"
    if mixed_path.exists():
        mimg = read_ppm(mixed_path)
        mw, mh, mp = mimg
        def mpx(x, y):
            i = (y * mw + x) * 3
            return (mp[i], mp[i + 1], mp[i + 2])
        r.check("plugins_synth.mixed_dims", (mw, mh) == (160, 120), f"{mw}x{mh}")
        r.check("plugins_synth.mixed_env_material", mpx(27, 60) == (0, 0, 90),
                f"{mpx(27, 60)}")
        r.check("plugins_synth.mixed_dual_material", mpx(80, 60) == (0, 180, 0),
                f"{mpx(80, 60)}")
        r.check("plugins_synth.mixed_plain_material", mpx(133, 60) == (180, 0, 0),
                f"{mpx(133, 60)}")
        r.check("plugins_synth.mixed_gaps_clear",
                mpx(54, 60) == (0, 0, 0) and mpx(106, 60) == (0, 0, 0))
    else:
        r.check("plugins_synth.mixed_ppm_present", False)

    base = read_ppm(OUT / "plugins_synth_base.ppm")
    uv = read_ppm(OUT / "plugins_synth_uv.ppm")
    rgba = read_ppm(OUT / "plugins_synth_rgba.ppm")
    sk0 = read_ppm(OUT / "plugins_synth_skin_static.ppm")
    sk1 = read_ppm(OUT / "plugins_synth_skin_anim.ppm")
    old = read_ppm(OUT / "plugins_synth_oldskin.ppm")
    leg = read_ppm(OUT / "plugins_synth_legacy.ppm")
    r.check("plugins_synth.dims", all(img[0] == 160 and img[1] == 120 for img in
            (base, uv, rgba, sk0, sk1, old, leg)))
    bst, bmask = img_stats(base)
    # dual quad outputs blue, UV quad samples red/green texture
    colors = set()
    for i in range(0, len(base[2]), 3):
        colors.add(tuple(base[2][i:i+3]))
    r.check("plugins_synth.dual_blue", (0, 0, 255) in colors
            and (255, 0, 0) in colors and (0, 255, 0) in colors,
            f"colors={sorted(colors)[:8]}")
    duv = diff_ppm(base, uv)
    r.check("plugins_synth.uvanim_changes_pixels", duv > 500, f"diff={duv}")
    r.check("plugins_synth.rgba_target_renders",
            img_stats(rgba)[0]["non_background_pixels"] > 1000)
    dsk = diff_ppm(sk0, sk1)
    r.check("plugins_synth.skin_anim_changes_pixels", dsk > 200, f"diff={dsk}")
    r.check("plugins_synth.oldskin_renders",
            img_stats(old)[0]["non_background_pixels"] > 500)
    r.check("plugins_synth.legacy_skin_renders",
            img_stats(leg)[0]["non_background_pixels"] > 500)
    return {"json": meta, "dual_blue": bst["unique_colors"],
            "uv_diff_pixels": duv, "skin_anim_diff_pixels": dsk}


def verify_skin(r: Results):
    log_path = OUT / "skin.log"
    if not log_path.exists():
        r.check("skin.log_present", False)
        return {}
    text = log_path.read_text()
    present = "skin_player present=true" in text
    if not present:
        r.check("skin.player_asset_or_skip", "skin_player present=false" in text)
        return {"present": False}
    m = re.search(r"skin_player present=true rigs=(\d+) bindings=(\d+) bones=(\d+) static_px=(\d+) hanim=(\d+)", text)
    ok = bool(m and int(m.group(1)) == 1 and int(m.group(2)) == 1
              and int(m.group(3)) == 24 and int(m.group(4)) > 0)
    r.check("skin.player_load_skin_hanim", ok, m.group(0) if m else "")
    if not (OUT / "skin_player_static.ppm").exists() or not (OUT / "skin_player_anim.ppm").exists():
        r.check("skin.player_renders_present", False)
        return {"present": True}
    st0 = read_ppm(OUT / "skin_player_static.ppm")
    st1 = read_ppm(OUT / "skin_player_anim.ppm")
    d = diff_ppm(st0, st1)
    info = {"present": True, "rigs": int(m.group(1)) if m else 0,
            "bindings": int(m.group(2)) if m else 0,
            "bones": int(m.group(3)) if m else 0,
            "static_nonbg": img_stats(st0)[0]["non_background_pixels"],
            "anim_nonbg": img_stats(st1)[0]["non_background_pixels"],
            "anim_diff_pixels": d}
    r.check("skin.player_static_render", info["static_nonbg"] > 0)
    r.check("skin.player_anim_changes_pixels", d > 100, f"diff={d}")
    jp = OUT / "skin_player.json"
    if jp.exists():
        j = json.loads(jp.read_text())
        info["json"] = j
        r.check("skin.player_anim_json", j.get("anim_set") is True
                and j.get("upd") == 1 and j.get("rigs") == 1
                and j.get("bindings") == 1 and j.get("bones") == 24,
                json.dumps(j))
    else:
        r.check("skin.player_anim_json", False)
    return info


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
        if name == "player":
            g0 = meta["geometries"][0]
            r.check("smoke.player.skin_hanim_rig",
                    counts.get("rigs") == 1 and counts.get("skin_atomics") == 1
                    and counts.get("frame_hanim_count") == 25
                    and g0.get("has_skin") is True and g0.get("skin_bones") == 24
                    and g0.get("skinned_vertices") == 1153
                    and g0.get("skin_weights") == 4,
                    f"rigs={counts.get('rigs')} skin_atomics={counts.get('skin_atomics')} "
                    f"bones={g0.get('skin_bones')} hanim={counts.get('frame_hanim_count')}")
        if name in ("admiral", "banshee"):
            r.check(f"smoke.{name}.matfx_metadata",
                    counts.get("matfx_materials", 0) > 0
                    and counts.get("matfx_materials") == counts.get("matfx_textures_resolved"),
                    f"matfx={counts.get('matfx_materials')}/{counts.get('matfx_textures_resolved')}")
    return info


def main() -> int:
    r = Results()
    verify_tests(r)
    meta, _oracle = verify_metadata(r)
    comparisons = verify_renders(r, meta)
    smoke_info = verify_smoke(r)
    plugin_info = verify_plugins_synth(r)
    per_material_info = verify_per_material(r)
    skin_info = verify_skin(r)
    comps = comparisons.get("comparisons", {})
    wo = comps.get("wheels_vs_librw_gl3_wheels_oracle", {})
    no = comps.get("nowheels_vs_librw_gl3_oracle", {})
    ref = comps.get("wheels_vs_corrected_reference", {})
    parity = {
        "infernus_wheels_front34": {
            "output": "out/infernus_wheels_front34.ppm",
            "vs_corrected_reference": {
                "reference": ref.get("reference"),
                "bbox": (wo.get("ours_stats") or {}).get("bbox"),
                "iou": ref.get("nonbg_iou"),
                "mae": ref.get("mean_abs_channel"),
            },
            "vs_oracle_wheels": {
                "reference": wo.get("reference"),
                "bbox": (wo.get("ours_stats") or {}).get("bbox"),
                "oracle_bbox": (wo.get("oracle_stats") or {}).get("bbox"),
                "iou": wo.get("nonbg_iou"),
                "mae": wo.get("mean_abs_channel"),
                "pct_any_diff": wo.get("pct_pixels_any_diff"),
                "nonbg": (wo.get("ours_stats") or {}).get("non_background_pixels"),
                "oracle_nonbg": (wo.get("oracle_stats") or {}).get("non_background_pixels"),
            },
            "vs_oracle_body": {
                "reference": no.get("reference"),
                "iou": no.get("nonbg_iou"),
                "mae": no.get("mean_abs_channel"),
            },
        },
        "render_options": {
            "rgba_target_option_tested": True,
            "plugin_scene_evidence": plugin_info.get("json", {}),
        },
        "per_material": per_material_info,
        "player_skin": skin_info,
        "smoke_assets": smoke_info,
        "known_differences": [
            "MatFX env sampler now uses derivative-based env mip LOD, but keeps the direct "
            "V convention (a 1-v flip regressed oracle MAE 0.886 -> 1.615 and was rejected); "
            "scene supplies camera-frame normal->env UV matrix; residual MAE ~0.89/channel vs "
            "librw GL3 wheels fixture with exact coverage/bbox.",
            "GL3 llvmpipe vs Vine software rasterizer fill/top-left raster rules and mip "
            "filtering differ on edge pixels; material constants/MatFX alpha use RenderWare order.",
            "Per-material MatFX/UVAnim/dual/env state is carried on render::Material overrides "
            "and selected per triangle batch; the legacy Atomic.matfx block remains only as a "
            "fallback for non-scene callers (scene atomics carry a neutral fallback).",
        ],
    }
    (OUT / "render_parity.json").write_text(json.dumps(parity, indent=2) + "\n")
    ok = all(r.checks.values())
    report = {
        "ok": ok,
        "passed": sum(1 for v in r.checks.values() if v),
        "total": len(r.checks),
        "checks": r.checks,
        "smoke": smoke_info,
        "plugins_synth": plugin_info,
        "skin": skin_info,
        "comparisons": comparisons.get("comparisons", {}),
    }
    (OUT / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"\n{'ALL CHECKS PASS' if ok else 'CHECKS FAILED'}: {report['passed']}/{report['total']}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
