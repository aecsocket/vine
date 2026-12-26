#!/usr/bin/env python3
"""Run `#librw::scene` render parity checks against librw GL3 fixtures.

Covers:
  - Infernus+wheels (corrected preprocessing) and filtered Infernus no-wheels;
  - VC corpus vehicles `admiral`/`banshee` (filtered and raw hidden atomics);
  - skinned peds `player`/`wmyri` (bind pose, GL3 Skin pipeline);
  - world buildings `lh_haiblockc1`, `gf_clubhouse1` (+ golf_clubhouse1.txd);
  - world LOD `LODbuildws07` with 3 missing TXD texture refs (dummy textures).

Corpus archive entries are extracted from `corpus_manifest.json` into a temp
corpus dir (default `<out-dir>/../corpus`, i.e. outside the repo).  Scene
renders are generated as temporary Vine entrypoints (under the external build
dir) and executed in parallel (independent hivm processes).  PPMs are compared
against committed GL3 fixtures with tolerance/known-diff rules; scene metadata
JSON is checked against the oracle GL3 fixture metadata (counts/bounds/skin/
dummy textures).  Writes `scene_parity_report.json` by default.  Fast: no VC
corpus data dump needed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2].resolve()
FIXTURES = HERE / "fixtures"
BUILD = Path(os.environ.get("LIBRW_ORACLE_BUILD", "/tmp/opencode/librw-oracle-build"))
ASSETS = ROOT / "vine-city/references/gtavc"
REPORT_DEFAULT = ROOT / "vine-city/experiments/librw-oracle/results/scene_parity_report.json"
DEFAULT_OUT = Path(os.environ.get("LIBRW_SCENE_PARITY_WORK", "/tmp/opencode/librw-oracle-parity/scene"))

sys.path.insert(0, str(HERE))
import run_vine_librw_dump as vd  # noqa: E402
import run_corpus as corpus_runner  # noqa: E402

SHADING_DIFF = {
    "id": "gl3_vs_software_shading",
    "summary": "librw GL3 (Mesa llvmpipe) vs Vine #librw::render software "
               "rasterizer differ per pixel in filtering/mip/lighting/blend; "
               "geometry coverage and camera framing match.",
}
SKIN_DIFF = {
    "id": "skinning_per_vertex_differences",
    "summary": "Bind-pose skinned ped rendered with GL3 GPU Skin pipeline vs "
               "Vine software per-vertex skinning / weight quantization; "
               "coverage matches (IoU ~0.997) with tiny per-vertex/edge diffs.",
}
MISSING_DIFF = {
    "id": "missing_dummy_textures",
    "summary": "LODbuildws07 references 3 node-name textures absent from its "
               "TXD: librw creates raster-less dummy textures rendered black by "
               "GL3, while #librw::scene records 3 unresolved refs and draws "
               "material fallback colors. Correspondence/coverage matches "
               "exactly (IoU 1.0); pixel colors are intentionally not matched.",
}

# Generic corpus asset scenarios: matching GL3 fixture names and expected
# parity metrics.  `expectations` values are (min, max) inclusive; `None`
# disables that bound.  `nonbg_equal` asserts scene/oracle non-bg counts match.
ASSET_SCENARIOS = [
    {
        "name": "admiral_front34", "asset": "admiral", "width": 320, "height": 240,
        "hide_damaged": True, "fixture": "librw_render_admiral_front34.ppm",
        "description": "Admiral filtered (12 _dam/_vlo/_lo atomics hidden) front34",
        "expectations": {
            "nonbg_iou": (0.99, None),
            "mean_abs_channel": (None, 2.0),
            "pct_pixels_diff_gt8": (None, 8.0),
            "nonbg_equal": (None, None),
        },
        "known_diffs": [SHADING_DIFF],
    },
    {
        "name": "admiral_raw_front34", "asset": "admiral", "width": 320, "height": 240,
        "hide_damaged": False, "fixture": "librw_render_admiral_raw_front34.ppm",
        "description": "Admiral raw all 24 atomics (no hidden filtering) front34",
        "expectations": {
            "nonbg_iou": (0.99, None),
            "mean_abs_channel": (None, 2.0),
            "pct_pixels_diff_gt8": (None, 8.0),
            "nonbg_equal": (None, None),
        },
        "known_diffs": [SHADING_DIFF],
    },
    {
        "name": "banshee_front34", "asset": "banshee", "width": 320, "height": 240,
        "hide_damaged": True, "fixture": "librw_render_banshee_front34.ppm",
        "description": "Banshee filtered (8 _dam/_vlo/_lo atomics hidden) front34",
        "expectations": {
            "nonbg_iou": (0.99, None),
            "mean_abs_channel": (None, 2.0),
            "pct_pixels_diff_gt8": (None, 8.0),
            "nonbg_equal": (None, None),
        },
        "known_diffs": [SHADING_DIFF],
    },
    {
        "name": "banshee_raw_front34", "asset": "banshee", "width": 320, "height": 240,
        "hide_damaged": False, "fixture": "librw_render_banshee_raw_front34.ppm",
        "description": "Banshee raw all 16 atomics (no hidden filtering) front34",
        "expectations": {
            "nonbg_iou": (0.99, None),
            "mean_abs_channel": (None, 2.0),
            "pct_pixels_diff_gt8": (None, 8.0),
            "nonbg_equal": (None, None),
        },
        "known_diffs": [SHADING_DIFF],
    },
    {
        "name": "player_skinned_front34", "asset": "player", "width": 320, "height": 240,
        "hide_damaged": True, "fixture": "librw_render_player_skinned_front34.ppm",
        "description": "Skinned ped player.dff/txd bind pose (Skin/HAnim rig + palette)",
        "expectations": {
            "nonbg_iou": (0.99, None),
            "mean_abs_channel": (None, 1.0),
            "pct_pixels_diff_gt8": (None, 2.0),
        },
        "known_diffs": [SKIN_DIFF, SHADING_DIFF],
    },
    {
        "name": "wmyri_skinned_front34", "asset": "wmyri", "width": 320, "height": 240,
        "hide_damaged": True, "fixture": "librw_render_wmyri_skinned_front34.ppm",
        "description": "Skinned ped wmyri.dff/txd bind pose (Skin/HAnim rig + palette)",
        "expectations": {
            "nonbg_iou": (0.99, None),
            "mean_abs_channel": (None, 1.0),
            "pct_pixels_diff_gt8": (None, 2.0),
        },
        "known_diffs": [SKIN_DIFF, SHADING_DIFF],
    },
    {
        "name": "lh_haiblockc1_front34", "asset": "lh_haiblockc1", "width": 320, "height": 240,
        "hide_damaged": True, "fixture": "librw_render_lh_haiblockc1_front34.ppm",
        "description": "Little Haiti world building lh_haiblockc1 (51 materials, DXT/skymipmap)",
        "expectations": {
            "nonbg_iou": (0.99, None),
            "mean_abs_channel": (None, 4.0),
            "pct_pixels_diff_gt8": (None, 10.0),
            "nonbg_equal": (None, None),
        },
        "known_diffs": [SHADING_DIFF],
    },
    {
        "name": "gf_clubhouse1_front34", "asset": "gf_clubhouse1", "width": 320, "height": 240,
        "hide_damaged": True, "fixture": "librw_render_gf_clubhouse1_front34.ppm",
        "description": "Golf clubhouse building gf_clubhouse1 + golf_clubhouse1.txd",
        "expectations": {
            "nonbg_iou": (0.99, None),
            "mean_abs_channel": (None, 10.0),
            "pct_pixels_diff_gt8": (None, 18.0),
            "nonbg_equal": (None, None),
        },
        "known_diffs": [SHADING_DIFF],
    },
    {
        "name": "LODbuildws07_front34", "asset": "LODbuildws07", "width": 320, "height": 240,
        "hide_damaged": True, "fixture": "librw_render_LODbuildws07_front34.ppm",
        "description": "World LOD LODbuildws07 with 3 missing texture refs (dummy textures)",
        "expectations": {
            "nonbg_iou": (0.99, None),
            "mean_abs_channel": (None, 90.0),
            "pct_pixels_diff_gt8": (None, 45.0),
            "nonbg_equal": (None, None),
        },
        "known_diffs": [MISSING_DIFF, SHADING_DIFF],
    },
]


def vq(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def read_ppm(path: Path):
    data = path.read_bytes()
    idx = data.find(b"\n255\n")
    if not data.startswith(b"P6") or idx < 0:
        raise ValueError(f"{path}: not a P6 PPM")
    hdr = data[:idx].decode("ascii").split()
    w, h = int(hdr[1]), int(hdr[2])
    pix = data[idx + 5:]
    if len(pix) != w * h * 3:
        raise ValueError(f"{path}: bad pixel data")
    return w, h, pix


def fnv1a64(data: bytes) -> str:
    h = 1469598103934665603
    for b in data:
        h ^= b
        h = (h * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ppm_info(path: Path, clear_hex: str = "1b222c"):
    w, h, pix = read_ppm(path)
    clear = (int(clear_hex[0:2], 16), int(clear_hex[2:4], 16), int(clear_hex[4:6], 16))
    non = 0
    colors = set()
    bbox = [w, h, 0, 0]
    for y in range(h):
        row = y * w * 3
        for x in range(w):
            i = row + x * 3
            c = (pix[i], pix[i + 1], pix[i + 2])
            colors.add(c)
            if c != clear:
                non += 1
                if x < bbox[0]: bbox[0] = x
                if y < bbox[1]: bbox[1] = y
                if x > bbox[2]: bbox[2] = x
                if y > bbox[3]: bbox[3] = y
    return {
        "width": w, "height": h,
        "fnv1a64": fnv1a64(pix),
        "sha256": sha256(path),
        "non_background_pixels": non,
        "unique_colors": len(colors),
        "bbox": bbox,
    }


def compare_ppm(a: Path, b: Path, clear_hex: str = "1b222c"):
    wa, ha, pa = read_ppm(a)
    wb, hb, pb = read_ppm(b)
    if (wa, ha) != (wb, hb):
        return {"error": "dimension mismatch", "a": [wa, ha], "b": [wb, hb]}
    clear = (int(clear_hex[0:2], 16), int(clear_hex[2:4], 16), int(clear_hex[4:6], 16))
    n = wa * ha
    total_abs = 0
    max_diff = 0
    any_diff = 0
    gt8 = 0
    both = non_a = non_b = 0
    for i in range(n):
        o = i * 3
        ca = (pa[o], pa[o + 1], pa[o + 2])
        cb = (pb[o], pb[o + 1], pb[o + 2])
        da = abs(ca[0] - cb[0])
        db = abs(ca[1] - cb[1])
        dc = abs(ca[2] - cb[2])
        total_abs += da + db + dc
        md = max(da, db, dc)
        if md > max_diff: max_diff = md
        if md > 0: any_diff += 1
        if md > 8: gt8 += 1
        na = ca != clear
        nb = cb != clear
        if na: non_a += 1
        if nb: non_b += 1
        if na and nb: both += 1
    return {
        "width": wa, "height": ha,
        "mean_abs_channel": round(total_abs / (3.0 * n), 4),
        "max_channel_diff": max_diff,
        "pct_pixels_any_diff": round(100.0 * any_diff / n, 3),
        "pct_pixels_diff_gt8": round(100.0 * gt8 / n, 3),
        "nonbg_oracle": non_a,
        "nonbg_scene": non_b,
        "nonbg_iou": round(both / max(1, non_a + non_b - both), 4),
    }


def resolve_assets(asset_root: Path, corpus_dir: Path, ids: set[str]):
    manifest = json.loads((HERE / "corpus_manifest.json").read_text())
    cache: dict = {}
    out: dict[str, dict[str, Path]] = {}
    for asset in manifest["assets"]:
        if asset["id"] not in ids:
            continue
        paths = {}
        for key in ("dff", "txd"):
            if key in asset:
                paths[key] = corpus_runner.resolve_asset(
                    asset[key], asset_root, corpus_dir, cache)
        out[asset["id"]] = paths
    return out


def build_task_main(task: dict, out_dir: Path, paths: dict, vdir: Path) -> Path:
    vdir.mkdir(parents=True, exist_ok=True)
    main = vdir / f"scene_parity_{task['id']}.vi"
    if task["kind"] == "infernus":
        want_wheels = task["id"] == "infernus_wheels"
        lines = [
            "use #scene_render::{render_infernus_mode};",
            "",
            "pub fn main(&io: &IO) {",
            f"  let ok = render_infernus_mode(&io, {vq(str(out_dir))},",
            f"    {vq(str(paths['dff']))}, {vq(str(paths['txd']))},",
            f"    {vq(str(paths['wdff']))}, {vq(str(paths['wtxd']))},",
            f"    {'true' if want_wheels else 'false'}, "
            f"{'false' if want_wheels else 'true'}, 320, 240);",
            '  io.println("scene_render ok={ok}");',
            "}",
        ]
    else:
        sc = task["scenario"]
        lines = [
            "use #scene_render::{render_scene_asset};",
            "",
            "pub fn main(&io: &IO) {",
            f"  let ok = render_scene_asset(&io, {vq(str(out_dir))},",
            f"    {vq('scene_' + task['id'])}, {vq(str(paths['dff']))},",
            f"    {vq(str(paths['txd']))}, {sc['width']}, {sc['height']},",
            f"    {'true' if sc['hide_damaged'] else 'false'});",
            '  io.println("scene_render asset ok={ok}");',
            "}",
        ]
    main.write_text("\n".join(lines) + "\n")
    return main


def output_names(task: dict) -> list[str]:
    if task["id"] == "infernus_wheels":
        return ["scene_infernus_wheels_front34.ppm",
                "scene_infernus_wheels_metadata.json"]
    if task["id"] == "infernus_nowheels":
        return ["scene_infernus_nowheels_front34.ppm"]
    name = task["id"]
    return [f"scene_{name}.ppm", f"scene_{name}_metadata.json"]


def run_task(task: dict, main: Path, out_dir: Path, hivm: Path) -> dict:
    cmd = [
        str(hivm), str(main),
        "--lib", "vine-city/librw",
        "--lib", "vine-city/testbench/librw/scene_render.vi",
        "--lib", "hivm/hivm",
        "--headless",
    ]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=300)
    return {
        "task": task["id"], "cmd": cmd, "returncode": proc.returncode,
        "stdout": proc.stdout, "stderr": proc.stderr,
    }


def metadata_against_gl3(meta_path: Path, gl3_meta_path: Path):
    meta = json.loads(meta_path.read_text())
    gl3 = json.loads(gl3_meta_path.read_text())
    counts = meta["counts"]
    geoms = meta["geometries"]
    atomics = meta["atomics"]
    used = sorted({a["geometry"] for a in atomics
                   if a["geometry"] < len(geoms)})
    used_geoms = len(used)
    used_mats = sum(geoms[i]["materials"] for i in used)
    used_verts = sum(geoms[i]["vertices"] for i in used)
    used_tris = sum(geoms[i]["triangles"] for i in used)

    checks = {}
    failed = []

    def check(name, cond, detail=None):
        checks[name] = bool(cond)
        if not cond:
            failed.append({"check": name, "detail": detail})

    def near(a, b, tol=1e-3):
        return abs(a - b) <= tol * max(1.0, abs(a), abs(b))

    check("atomics_count_matches_gl3",
          counts["atomics"] == gl3.get("atomics_rendered"),
          {"scene": counts["atomics"], "gl3": gl3.get("atomics_rendered")})
    check("hidden_atomics_matches_gl3",
          counts["hidden_atomics"] == gl3.get("hidden_atomics_filtered"),
          {"scene": counts["hidden_atomics"],
           "gl3": gl3.get("hidden_atomics_filtered")})
    real_txd = gl3.get("txd_textures", 0) - gl3.get("txd_dummy_textures", 0)
    check("scene_textures_match_gl3_real_txd",
          counts["textures"] == real_txd,
          {"scene": counts["textures"], "gl3_real": real_txd})
    check("dummy_texture_refs_match_gl3",
          counts["unresolved_texture_refs"] == gl3.get("material_dummy_texture_refs", 0),
          {"scene_unresolved": counts["unresolved_texture_refs"],
           "gl3_dummy_refs": gl3.get("material_dummy_texture_refs", 0)})
    check("used_geometry_totals_match_gl3",
          (used_geoms, used_mats, used_verts, used_tris) ==
          (gl3.get("geometries"), gl3.get("materials"),
           gl3.get("vertices"), gl3.get("triangles")),
          {"scene": [used_geoms, used_mats, used_verts, used_tris],
           "gl3": [gl3.get("geometries"), gl3.get("materials"),
                   gl3.get("vertices"), gl3.get("triangles")]})
    b = meta["bounds"]
    gl3_center = gl3.get("bounds_center")
    gl3_radius = gl3.get("bounds_radius")
    bounds_ok = (
        gl3_center is not None and gl3_radius is not None
        and all(near(b["center"][i], gl3_center[i]) for i in range(3))
        and near(b["radius"], gl3_radius)
    )
    check("bounds_match_gl3", bounds_ok,
          {"scene_center": b["center"], "scene_radius": b["radius"],
           "gl3_center": gl3_center, "gl3_radius": gl3_radius})
    gl3_skin = gl3.get("skinned_atomics", 0)
    check("skin_atomics_match_gl3",
          counts.get("skin_atomics", 0) == gl3_skin,
          {"scene": counts.get("skin_atomics"), "gl3": gl3_skin})
    if gl3_skin > 0:
        check("skin_rigs_present", counts.get("rigs", 0) > 0,
              {"rigs": counts.get("rigs")})
    check("wheels_match_gl3",
          counts.get("wheel_atomics", 0) == gl3.get("wheels_attached", 0),
          {"scene_wheels": counts.get("wheel_atomics"),
           "gl3_wheels": gl3.get("wheels_attached")})
    return {
        "ok": not failed,
        "checks": len(checks),
        "passed": len(checks) - len(failed),
        "results": checks,
        "failed": failed,
        "scene_counts": counts,
        "used_geometry_totals": {
            "geometries": used_geoms, "materials": used_mats,
            "vertices": used_verts, "triangles": used_tris,
        },
        "gl3_counts": {k: gl3.get(k) for k in (
            "model", "atomics_dff", "atomics_rendered",
            "hidden_atomics_filtered", "geometries", "materials",
            "vertices", "triangles", "txd_textures",
            "txd_dummy_textures", "material_texture_refs",
            "material_dummy_texture_refs", "wheels_attached",
            "skinned_atomics", "bounds_radius")},
    }


def check_metadata(meta_path: Path, oracle_path: Path):
    meta = json.loads(meta_path.read_text())
    oracle = json.loads(oracle_path.read_text())
    checks = {}
    total_checks = 0
    failed = []

    def check(name, cond, detail=None):
        nonlocal total_checks
        total_checks += 1
        checks[name] = bool(cond)
        if not cond:
            failed.append({"check": name, "detail": detail})

    # ---- textures: every oracle TXD texture and every mip level hash ----
    o_tex = [t for td in oracle["txds"] for t in td["textures"]]
    v_tex = meta["textures"]
    check("textures.count", len(v_tex) == len(o_tex) == 16,
          {"vine": len(v_tex), "oracle": len(o_tex)})
    level_checks = 0
    tex_bad = []
    for i, (vt, ot) in enumerate(zip(v_tex, o_tex)):
        ras = ot["raster"]
        ok = (vt["name"] == ot["name"] and vt["mask"] == ot["mask"]
              and vt["width"] == ras["width"] and vt["height"] == ras["height"]
              and vt["format"] == ras["format"]
              and vt["filter_addressing"] == ot["filter_addressing"]
              and vt["source_levels"] == vt["render_levels"] == len(vt["levels"])
              and vt["render_levels"] == ras["num_levels"]
              and vt["decode_ok"] is True)
        if not ok:
            tex_bad.append({"texture": vt["name"], "meta": "mismatch"})
        for li, (vl, ol) in enumerate(zip(vt["levels"], ras["levels"])):
            dec = ol.get("decoded") or {}
            level_checks += 1
            lok = (vl["width"] == ol["width"] and vl["height"] == ol["height"]
                   and vl["size"] == ol["raw_bytes"]
                   and str(vl["hash64"]).lower() == str(dec.get("rgba_hash", "")).lower()
                   and vl["alpha_kind"] == dec.get("alpha_kind")
                   and vl.get("decode_ok") is True)
            if not lok:
                tex_bad.append({"texture": vt["name"], "level": li})
        if len(vt["levels"]) != ras["num_levels"]:
            tex_bad.append({"texture": vt["name"], "levels": len(vt["levels"]),
                            "oracle": ras["num_levels"]})
    check("textures.metadata_levels_hashes_match_oracle", not tex_bad,
          tex_bad[:8])
    check("textures.total_levels_49", level_checks == 49 and meta["counts"]["texture_levels"] == 49,
          {"level_checks": level_checks, "count": meta["counts"]["texture_levels"]})

    # ---- geometry/atomic counts vs oracle (body + wheel_rim_l0) ----
    c0 = oracle["clumps"][0]
    c1 = oracle["clumps"][1]
    wfi = next(f["index"] for f in c1["frames"] if f["name"] == "wheel_rim_l0")
    wgi = next(a["geometry"] for a in c1["atomics"] if a["frame"] == wfi)
    wg = c1["geometries"][wgi]
    v_geos = meta["geometries"]
    check("geometries.count_body_plus_wheel",
          len(v_geos) == len(c0["geometries"]) + 1 == 13,
          {"vine": len(v_geos), "oracle_body": len(c0["geometries"])})
    exp_verts = sum(g["num_vertices"] for g in c0["geometries"]) + wg["num_vertices"]
    exp_tris = sum(g["num_triangles"] for g in c0["geometries"]) + wg["num_triangles"]
    exp_mats = sum(len(g["materials"]) for g in c0["geometries"]) + len(wg["materials"])
    got_verts = sum(g["vertices"] for g in v_geos)
    got_tris = sum(g["triangles"] for g in v_geos)
    got_mats = sum(g["materials"] for g in v_geos)
    check("geometries.totals_match_oracle",
          (got_verts, got_tris, got_mats) == (exp_verts, exp_tris, exp_mats),
          {"vine": [got_verts, got_tris, got_mats],
           "oracle": [exp_verts, exp_tris, exp_mats]})

    hidden_suffix = ("_dam", "_vlo", "_lo")
    visible_names = [a["frame_name"] for a in c0["atomics"]
                     if not any(a["frame_name"].endswith(s) for s in hidden_suffix)]
    base_names = [a["frame_name"] for a in meta["atomics"] if not a["is_wheel"]]
    wheel_names = [a["frame_name"] for a in meta["atomics"] if a["is_wheel"]]
    check("atomics.base_names_match_filtered_oracle",
          base_names == visible_names and len(base_names) == 6,
          {"vine": base_names, "oracle": visible_names})
    check("atomics.wheels_attached_four",
          sorted(wheel_names) == sorted(["wheel_rf_dummy", "wheel_rb_dummy",
                                         "wheel_lf_dummy", "wheel_lb_dummy"])
          and meta["counts"]["wheel_atomics"] == 4,
          wheel_names)
    check("atomics.preprocessing_counts",
          meta["counts"]["hidden_atomics"] == 6
          and meta["counts"]["requested_atomics"] == 12
          and meta["counts"]["atomics"] == 10,
          meta["counts"])
    check("material.matfx_env_resolved_exact",
          meta["counts"]["matfx_materials"] == 21
          and meta["counts"]["matfx_textures_resolved"] == 21
          and meta["counts"]["unresolved_texture_refs"] == 0,
          meta["counts"])
    check("lights_default_oracle",
          meta["counts"]["lights"] == 2
          and meta["counts"]["default_lights_applied"] is True
          and len(meta["cameras"]) == 0,
          {"lights": meta["counts"]["lights"],
           "default": meta["counts"]["default_lights_applied"],
           "cameras": len(meta["cameras"])})
    return {
        "checks": total_checks,
        "passed": total_checks - len(failed),
        "ok": not failed,
        "failed": failed,
        "counts": meta["counts"],
        "bounds": meta["bounds"],
        "atomics_base": base_names,
        "atomics_wheels": wheel_names,
        "texture_levels_checked": level_checks,
    }


def make_render_entry(scene_ppm: Path, oracle_ppm: Path, expectations: dict,
                      known_diffs: list[dict], meta_report: dict | None = None):
    scene_info = ppm_info(scene_ppm)
    oracle_info = ppm_info(oracle_ppm)
    metrics = compare_ppm(oracle_ppm, scene_ppm)
    checks = {}
    for k, (lo, hi) in expectations.items():
        if k == "nonbg_equal":
            checks[k] = (metrics["nonbg_scene"] == metrics["nonbg_oracle"])
            continue
        if k == "nonbg_iou":
            val = metrics["nonbg_iou"]
        elif k == "mean_abs_channel":
            val = metrics["mean_abs_channel"]
        elif k == "pct_pixels_diff_gt8":
            val = metrics["pct_pixels_diff_gt8"]
        elif k == "nonbg_scene":
            val = metrics["nonbg_scene"]
        elif k == "nonbg_oracle":
            val = metrics["nonbg_oracle"]
        else:
            raise KeyError(k)
        checks[k] = (lo is None or val >= lo) and (hi is None or val <= hi)
    entry = {
        "scene": {"path": str(scene_ppm), **scene_info},
        "oracle": {"fixture": str(oracle_ppm.relative_to(ROOT)), **oracle_info},
        "metrics": metrics,
        "expectations": {
            k: ({"equal": True} if k == "nonbg_equal"
                else {"min": lo, "max": hi})
            for k, (lo, hi) in expectations.items()
        },
        "checks": checks,
        "ok": all(checks.values()),
        "known_diffs": known_diffs,
    }
    if meta_report is not None:
        entry["metadata_checks"] = meta_report
        entry["ok"] = entry["ok"] and meta_report["ok"]
    return entry


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--report", default=str(REPORT_DEFAULT))
    ap.add_argument("--asset-root", default=os.environ.get("GTAVC_ASSET_DIR", str(ASSETS)))
    ap.add_argument("--corpus-dir", default=None,
                    help="temp extraction dir (default <out-dir>/../corpus)")
    ap.add_argument("--runs", type=int, default=1,
                    help="renderer runs; >1 also verifies determinism (default 1)")
    ap.add_argument("--workers", type=int, default=4,
                    help="parallel hivm scene-render tasks (default 4)")
    ap.add_argument("--skip-assets", action="store_true",
                    help="render only the Infernus wheels/no-wheels pair")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    asset_root = Path(args.asset_root)
    corpus_dir = Path(args.corpus_dir) if args.corpus_dir else out_dir.parent / "corpus"

    oracle_wheels = FIXTURES / "librw_render_infernus_wheels_front34.ppm"
    oracle_nowheels = FIXTURES / "librw_render_infernus_front34.ppm"
    oracle_json = FIXTURES / "librw_oracle_infernus_wheels.json"
    for p in (oracle_wheels, oracle_nowheels, oracle_json):
        if not p.exists():
            print(f"missing fixture {p}", file=sys.stderr)
            return 2

    scenarios = [] if args.skip_assets else ASSET_SCENARIOS
    asset_ids = {s["asset"] for s in scenarios}
    resolved = resolve_assets(asset_root, corpus_dir, asset_ids) if asset_ids else {}
    missing_assets = [s["asset"] for s in scenarios if s["asset"] not in resolved]
    if missing_assets:
        print(f"missing corpus assets: {missing_assets}", file=sys.stderr)
        return 2
    for sc in scenarios:
        fixture = FIXTURES / sc["fixture"]
        if not fixture.exists():
            print(f"missing fixture {fixture}", file=sys.stderr)
            return 2

    inf_paths = {
        "dff": asset_root / "extracted/infernus.dff",
        "txd": asset_root / "extracted/infernus.txd",
        "wdff": asset_root / "models/generic/wheels.DFF",
        "wtxd": asset_root / "models/generic/wheels.TXD",
    }
    for p in inf_paths.values():
        if not p.exists():
            print(f"missing inference asset {p}", file=sys.stderr)
            return 2

    tasks = [
        {"id": "infernus_wheels", "kind": "infernus", "paths": inf_paths},
        {"id": "infernus_nowheels", "kind": "infernus", "paths": inf_paths},
    ]
    for sc in scenarios:
        tasks.append({
            "id": sc["name"], "kind": "asset", "scenario": sc,
            "paths": resolved[sc["asset"]],
        })
    vdir = BUILD / "vine"
    hivm = vd.ensure_hivm()
    mains = {t["id"]: build_task_main(t, out_dir, t["paths"], vdir) for t in tasks}
    all_outputs = {t["id"]: output_names(t) for t in tasks}

    run_hashes = []
    run_logs = []
    task_failures = []
    retried_tasks = []
    first_cmd = None
    for run_i in range(max(1, args.runs)):
        for names in all_outputs.values():
            for n in names:
                p = out_dir / n
                if p.exists():
                    p.unlink()
        results = {}
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = {pool.submit(run_task, t, mains[t["id"]], out_dir, hivm): t
                    for t in tasks}
            for fut in futs:
                t = futs[fut]
                try:
                    results[t["id"]] = fut.result()
                except Exception as exc:  # pragma: no cover
                    results[t["id"]] = {
                        "task": t["id"], "returncode": -1,
                        "stdout": "", "stderr": str(exc), "cmd": [],
                    }
        # Retry once sequentially if a successful task somehow left no output
        # (guards against transient filesystem/parallel hivm hiccups).
        for t in tasks:
            tid = t["id"]
            res = results[tid]
            missing = [n for n in all_outputs[tid]
                       if not (out_dir / n).exists()]
            if res.get("returncode") == 0 and missing:
                retry = run_task(t, mains[tid], out_dir, hivm)
                if retry.get("returncode") == 0:
                    still_missing = [n for n in missing
                                     if not (out_dir / n).exists()]
                    if not still_missing:
                        retry["retried_missing_outputs"] = missing
                        results[tid] = retry
                        retried_tasks.append(f"{tid}:run{run_i + 1}")
        logs = {}
        for t in tasks:
            tid = t["id"]
            res = results[tid]
            logs[tid] = res
            if run_i == 0 and first_cmd is None and res.get("cmd"):
                first_cmd = res["cmd"]
            if run_i == 0:
                if res.get("cmd"):
                    print("+", " ".join(str(c) for c in res["cmd"]), flush=True)
                if res.get("stdout", "").strip():
                    print(res["stdout"].rstrip())
                if res["returncode"] != 0:
                    sys.stderr.write(res.get("stderr", ""))
                    task_failures.append(f"scene_task_{tid}_failed")
            elif res["returncode"] != 0:
                task_failures.append(f"scene_task_{tid}_run{run_i + 1}_failed")
            if res["returncode"] == 0:
                for n in all_outputs[tid]:
                    if not (out_dir / n).exists():
                        task_failures.append(f"scene_task_{tid}_missing_{n}")
        run_logs.append(logs)
        hashes = {
            "wheels_sha256": (
                sha256(out_dir / "scene_infernus_wheels_front34.ppm")
                if (out_dir / "scene_infernus_wheels_front34.ppm").exists() else None),
            "nowheels_sha256": (
                sha256(out_dir / "scene_infernus_nowheels_front34.ppm")
                if (out_dir / "scene_infernus_nowheels_front34.ppm").exists() else None),
            "metadata_sha256": (
                sha256(out_dir / "scene_infernus_wheels_metadata.json")
                if (out_dir / "scene_infernus_wheels_metadata.json").exists() else None),
            "assets": {},
        }
        for sc in scenarios:
            name = sc["name"]
            ppm = out_dir / f"scene_{name}.ppm"
            meta = out_dir / f"scene_{name}_metadata.json"
            hashes["assets"][name] = {
                "ppm_sha256": sha256(ppm) if ppm.exists() else None,
                "metadata_sha256": sha256(meta) if meta.exists() else None,
            }
        run_hashes.append(hashes)

    determinism_verified = len(run_hashes) > 1
    deterministic = all(h == run_hashes[0] for h in run_hashes)

    wheels = out_dir / "scene_infernus_wheels_front34.ppm"
    nowheels = out_dir / "scene_infernus_nowheels_front34.ppm"
    meta_path = out_dir / "scene_infernus_wheels_metadata.json"
    missing_outputs = [str(p) for p in (wheels, nowheels, meta_path) if not p.exists()]
    for sc in scenarios:
        for n in (f"scene_{sc['name']}.ppm",
                  f"scene_{sc['name']}_metadata.json"):
            if not (out_dir / n).exists():
                missing_outputs.append(str(out_dir / n))
    if missing_outputs:
        print(f"missing scene parity outputs: {missing_outputs}", file=sys.stderr)
        for tid in ("infernus_wheels", "infernus_nowheels"):
            if tid in run_logs[0]:
                sys.stderr.write(run_logs[0][tid].get("stdout", ""))
                sys.stderr.write(run_logs[0][tid].get("stderr", ""))
        return 1

    wheels_entry = make_render_entry(
        wheels, oracle_wheels,
        {
            "nonbg_iou": (0.99, None),
            "mean_abs_channel": (None, 2.0),
            "pct_pixels_diff_gt8": (None, 8.0),
            "nonbg_scene": (None, None),
            "nonbg_oracle": (None, None),
        },
        [SHADING_DIFF],
    )
    nowheels_entry = make_render_entry(
        nowheels, oracle_nowheels,
        {
            "nonbg_iou": (0.90, None),
            "mean_abs_channel": (None, 6.0),
            "pct_pixels_diff_gt8": (None, 16.0),
            "nonbg_scene": (None, None),
            "nonbg_oracle": (None, None),
        },
        [{
            "id": "hidden_atomics_raw_vs_filtered",
            "summary": "librw raw fixture keeps hidden _dam/_vlo/_lo atomics and "
                       "derives camera bounds from the raw unfiltered clump; "
                       "#librw::scene applies corrected preprocessing (filters "
                       "the 6 hidden atomics) and derives camera bounds from the "
                       "filtered scene, so coverage/bbox/MAE differ as expected.",
        }, SHADING_DIFF],
    )
    meta_report = check_metadata(meta_path, oracle_json)

    renders = {
        "infernus_wheels_front34": wheels_entry,
        "infernus_nowheels_front34": nowheels_entry,
    }
    asset_metadata_checks = {}
    for sc in scenarios:
        name = sc["name"]
        scene_ppm = out_dir / f"scene_{name}.ppm"
        scene_meta = out_dir / f"scene_{name}_metadata.json"
        fixture_ppm = FIXTURES / sc["fixture"]
        fixture_meta = fixture_ppm.with_suffix(".json")
        meta_check = metadata_against_gl3(scene_meta, fixture_meta)
        asset_metadata_checks[name] = meta_check
        renders[name] = make_render_entry(
            scene_ppm, fixture_ppm, sc["expectations"], sc["known_diffs"],
            meta_report=meta_check,
        )

    failures = list(dict.fromkeys(task_failures))
    if not deterministic:
        failures.append("scene_render_nondeterministic")
    if not wheels_entry["ok"]:
        failures.append("scene_wheels_metrics_failed")
    if not nowheels_entry["ok"]:
        failures.append("scene_nowheels_metrics_failed")
    if not meta_report["ok"]:
        failures.append("scene_metadata_mismatch")
    asset_ok = True
    for sc in scenarios:
        name = sc["name"]
        if not renders[name]["ok"]:
            failures.append(f"scene_asset_{name}_failed")
            asset_ok = False
        if not asset_metadata_checks[name]["ok"]:
            failures.append(f"scene_asset_{name}_metadata_mismatch")
            asset_ok = False
    ok = not failures

    report = {
        "schema": "librw-scene-parity-report/2",
        "generated_by": "vine-city/testbench/librw/run_scene_parity.py",
        "vine_program": "vine-city/testbench/librw/scene_render.vi",
        "work_dir": str(out_dir),
        "corpus_dir": str(corpus_dir),
        "command": [str(c) for c in first_cmd] if first_cmd else [],
        "tasks": [t["id"] for t in tasks],
        "workers": max(1, args.workers),
        "runs": max(1, args.runs),
        "determinism_verified": determinism_verified,
        "deterministic": deterministic,
        "retried_tasks": retried_tasks,
        "run_hashes": run_hashes,
        "renders": renders,
        "metadata": meta_report,
        "asset_metadata_checks": {
            name: {
                "ok": m["ok"], "checks": m["checks"], "passed": m["passed"],
                "failed": m["failed"], "scene_counts": m["scene_counts"],
                "used_geometry_totals": m["used_geometry_totals"],
                "gl3_counts": m["gl3_counts"],
            }
            for name, m in asset_metadata_checks.items()
        },
        "summary": {
            "ok": ok,
            "failures": failures,
            "determinism_verified": determinism_verified,
            "deterministic": deterministic,
            "wheels_ok": wheels_entry["ok"],
            "nowheels_ok": nowheels_entry["ok"],
            "metadata_ok": meta_report["ok"],
            "metadata_checks": meta_report["checks"],
            "asset_renders": len(scenarios),
            "asset_renders_ok": sum(
                1 for sc in scenarios if renders[sc["name"]]["ok"]
                and asset_metadata_checks[sc["name"]]["ok"]),
            "assets_ok": asset_ok,
            "wheels_metrics": wheels_entry["metrics"],
            "nowheels_metrics": nowheels_entry["metrics"],
            "asset_metrics": {
                sc["name"]: renders[sc["name"]]["metrics"] for sc in scenarios
            },
            "asset_metadata_checks": {
                sc["name"]: asset_metadata_checks[sc["name"]]["checks"]
                for sc in scenarios
            },
            "known_diffs": [
                "gl3_vs_software_shading",
                "hidden_atomics_raw_vs_filtered",
                "skinning_per_vertex_differences",
                "missing_dummy_textures",
            ],
        },
    }
    out = Path(args.report)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(f"scene parity summary: ok={ok} deterministic={deterministic} "
          f"(runs={max(1, args.runs)}, workers={max(1, args.workers)}) "
          f"failures={failures} -> {out}")
    for name, e in renders.items():
        m = e["metrics"]
        extra = ""
        if "metadata_checks" in e:
            mc = e["metadata_checks"]
            extra = f" meta={mc['passed']}/{mc['checks']}"
        print(f"  {name}: nonbg_scene={m['nonbg_scene']} oracle={m['nonbg_oracle']} "
              f"IoU={m['nonbg_iou']} MAE={m['mean_abs_channel']} "
              f"pct>8={m['pct_pixels_diff_gt8']} max={m['max_channel_diff']} "
              f"ok={e['ok']}{extra}")
    print(f"  metadata: {meta_report['passed']}/{meta_report['checks']} checks "
          f"ok={meta_report['ok']}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
