#!/usr/bin/env python3
"""Run the `#librw::scene` render parity check against librw GL3 fixtures.

Generates a tiny temporary Vine entrypoint (under the external build dir)
that calls `scene_render.vi::render_scene_pair`, then compares the two scene
renders (Infernus+wheels, Infernus no-wheels) with the committed oracle GL3
fixtures using tolerance metrics (non-background coverage, IoU, MAE, pct>8)
and known-difference expectations.  Also compares the scene metadata against
the oracle NULL dump fixtures (textures/all mip levels, counts, atomics).

Writes `vine-city/experiments/librw-oracle/results/scene_parity_report.json`
by default.  Output PPMs/metadata live under a temp work dir (default
`/tmp/opencode/librw-oracle-parity/scene`).  Fast: no VC corpus needed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIXTURES = HERE / "fixtures"
BUILD = Path(os.environ.get("LIBRW_ORACLE_BUILD", "/tmp/opencode/librw-oracle-build"))
ASSETS = ROOT / "vine-city/references/gtavc"
REPORT_DEFAULT = ROOT / "vine-city/experiments/librw-oracle/results/scene_parity_report.json"
DEFAULT_OUT = Path(os.environ.get("LIBRW_SCENE_PARITY_WORK", "/tmp/opencode/librw-oracle-parity/scene"))

sys.path.insert(0, str(HERE))
import run_vine_librw_dump as vd  # noqa: E402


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


def build_main(out_dir: Path, asset_root: Path) -> Path:
    vdir = BUILD / "vine"
    vdir.mkdir(parents=True, exist_ok=True)
    main = vdir / "scene_render_main.vi"
    dff = asset_root / "extracted/infernus.dff"
    txd = asset_root / "extracted/infernus.txd"
    wdff = asset_root / "models/generic/wheels.DFF"
    wtxd = asset_root / "models/generic/wheels.TXD"
    lines = [
        "use #scene_render::{render_scene_pair};",
        "",
        "pub fn main(&io: &IO) {",
        f"  let ok = render_scene_pair(&io, {vq(str(out_dir))},",
        f"    {vq(str(dff))}, {vq(str(txd))},",
        f"    {vq(str(wdff))}, {vq(str(wtxd))});",
        '  io.println("scene_render ok={ok}");',
        "}",
    ]
    main.write_text("\n".join(lines) + "\n")
    return main


def run_scene(out_dir: Path, asset_root: Path):
    hivm = vd.ensure_hivm()
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in ("scene_infernus_wheels_front34.ppm",
                 "scene_infernus_nowheels_front34.ppm",
                 "scene_infernus_wheels_metadata.json"):
        p = out_dir / name
        if p.exists():
            p.unlink()
    main = build_main(out_dir, asset_root)
    cmd = [
        str(hivm), str(main),
        "--lib", "vine-city/librw",
        "--lib", "vine-city/testbench/librw/scene_render.vi",
        "--lib", "hivm/hivm",
        "--headless",
    ]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=300)
    return proc, cmd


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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--report", default=str(REPORT_DEFAULT))
    ap.add_argument("--asset-root", default=os.environ.get("GTAVC_ASSET_DIR", str(ASSETS)))
    ap.add_argument("--runs", type=int, default=1,
                    help="renderer runs; >1 also verifies determinism (default 1)")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    asset_root = Path(args.asset_root)
    oracle_wheels = FIXTURES / "librw_render_infernus_wheels_front34.ppm"
    oracle_nowheels = FIXTURES / "librw_render_infernus_front34.ppm"
    oracle_json = FIXTURES / "librw_oracle_infernus_wheels.json"
    for p in (oracle_wheels, oracle_nowheels, oracle_json):
        if not p.exists():
            print(f"missing fixture {p}", file=sys.stderr)
            return 2

    run_hashes = []
    stdout = ""
    cmd_used = []
    for run_i in range(max(1, args.runs)):
        proc, cmd = run_scene(out_dir, asset_root)
        cmd_used = cmd
        if run_i == 0:
            stdout = proc.stdout + proc.stderr
            print("+", " ".join(str(c) for c in cmd))
            if stdout.strip():
                print(stdout.rstrip())
        if proc.returncode != 0:
            print(f"scene parity vine run{run_i + 1} failed rc={proc.returncode}",
                  file=sys.stderr)
            sys.stderr.write(proc.stdout + proc.stderr)
            return 1
        wheels = out_dir / "scene_infernus_wheels_front34.ppm"
        nowheels = out_dir / "scene_infernus_nowheels_front34.ppm"
        meta_path = out_dir / "scene_infernus_wheels_metadata.json"
        if not all(x.exists() for x in (wheels, nowheels, meta_path)):
            print("missing scene parity outputs", file=sys.stderr)
            return 1
        run_hashes.append({
            "wheels_sha256": sha256(wheels),
            "nowheels_sha256": sha256(nowheels),
            "metadata_sha256": sha256(meta_path),
        })
    determinism_verified = len(run_hashes) > 1
    deterministic = all(h == run_hashes[0] for h in run_hashes)
    wheels = out_dir / "scene_infernus_wheels_front34.ppm"
    nowheels = out_dir / "scene_infernus_nowheels_front34.ppm"
    meta_path = out_dir / "scene_infernus_wheels_metadata.json"

    def render_entry(scene_ppm: Path, oracle_ppm: Path, expectations: dict,
                     known_diffs: list[dict]):
        scene_info = ppm_info(scene_ppm)
        oracle_info = ppm_info(oracle_ppm)
        metrics = compare_ppm(oracle_ppm, scene_ppm)
        checks = {}
        for k, (lo, hi) in expectations.items():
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
        return {
            "scene": {"path": str(scene_ppm), **scene_info},
            "oracle": {"fixture": str(oracle_ppm.relative_to(ROOT)), **oracle_info},
            "metrics": metrics,
            "expectations": {
                k: {"min": lo, "max": hi} for k, (lo, hi) in expectations.items()
            },
            "checks": checks,
            "ok": all(checks.values()),
            "known_diffs": known_diffs,
        }

    wheels_entry = render_entry(
        wheels, oracle_wheels,
        {
            "nonbg_iou": (0.99, None),
            "mean_abs_channel": (None, 2.0),
            "pct_pixels_diff_gt8": (None, 8.0),
            "nonbg_scene": (None, None),
            "nonbg_oracle": (None, None),
        },
        [{
            "id": "gl3_vs_software_shading",
            "summary": "librw GL3 (Mesa llvmpipe) vs Vine #librw::render software "
                       "rasterizer differ per pixel in filtering/mip/lighting/blend; "
                       "geometry coverage and camera framing match (IoU 1.0).",
        }],
    )
    nowheels_entry = render_entry(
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
        }, {
            "id": "gl3_vs_software_shading",
            "summary": "GL3 vs Vine software shading/filtering differences add to "
                       "the raw-vs-filtered coverage delta.",
        }],
    )

    meta_report = check_metadata(meta_path, oracle_json)
    failures = []
    if not deterministic:
        failures.append("scene_render_nondeterministic")
    if not wheels_entry["ok"]:
        failures.append("scene_wheels_metrics_failed")
    if not nowheels_entry["ok"]:
        failures.append("scene_nowheels_metrics_failed")
    if not meta_report["ok"]:
        failures.append("scene_metadata_mismatch")
    ok = not failures
    report = {
        "schema": "librw-scene-parity-report/1",
        "generated_by": "vine-city/testbench/librw/run_scene_parity.py",
        "vine_program": "vine-city/testbench/librw/scene_render.vi",
        "work_dir": str(out_dir),
        "command": [str(c) for c in cmd_used],
        "runs": max(1, args.runs),
        "determinism_verified": determinism_verified,
        "deterministic": deterministic,
        "run_hashes": run_hashes,
        "renders": {
            "infernus_wheels_front34": wheels_entry,
            "infernus_nowheels_front34": nowheels_entry,
        },
        "metadata": meta_report,
        "summary": {
            "ok": ok,
            "failures": failures,
            "determinism_verified": determinism_verified,
            "deterministic": deterministic,
            "wheels_ok": wheels_entry["ok"],
            "nowheels_ok": nowheels_entry["ok"],
            "metadata_ok": meta_report["ok"],
            "metadata_checks": meta_report["checks"],
            "wheels_metrics": wheels_entry["metrics"],
            "nowheels_metrics": nowheels_entry["metrics"],
            "known_diffs": [
                "gl3_vs_software_shading",
                "hidden_atomics_raw_vs_filtered",
            ],
        },
    }
    out = Path(args.report)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(f"scene parity summary: ok={ok} deterministic={deterministic} "
          f"(runs={max(1, args.runs)}) failures={failures} -> {out}")
    for name, e in report["renders"].items():
        m = e["metrics"]
        print(f"  {name}: nonbg_scene={m['nonbg_scene']} oracle={m['nonbg_oracle']} "
              f"IoU={m['nonbg_iou']} MAE={m['mean_abs_channel']} "
              f"pct>8={m['pct_pixels_diff_gt8']} max={m['max_channel_diff']} "
              f"ok={e['ok']}")
    print(f"  metadata: {meta_report['passed']}/{meta_report['checks']} checks ok={meta_report['ok']}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
