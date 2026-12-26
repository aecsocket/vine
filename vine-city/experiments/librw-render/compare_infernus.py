#!/usr/bin/env python3
"""Render corrected Infernus + wheels with the Vine RenderWare library and
compare against the existing Vine corrected screenshot and the librw GL3
oracle fixture (infernus only, no wheels)."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out"
CLEAR = (27, 34, 44)

CMD = [
    "./target/release/hivm",
    "vine-city/experiments/librw-render/infernus.vi",
    "--lib", "vine-city/experiments/mesh-tiled/mesh_lib.vi",
    "--lib", "vine-city/librw",
    "--lib", "hivm/hivm",
    "--headless",
]


def read_ppm(path: Path):
    d = path.read_bytes()
    m = re.match(rb"P6\n(\d+) (\d+)\n255\n", d)
    if not m:
        raise ValueError(f"{path}: bad PPM")
    w, h = int(m.group(1)), int(m.group(2))
    pix = d[m.end():]
    if len(pix) != w * h * 3:
        raise ValueError(f"{path}: bad pixel count")
    return w, h, pix


def stats(img):
    w, h, p = img
    non = 0
    cols = set()
    bbox = [w, h, 0, 0]
    for y in range(h):
        for x in range(w):
            c = (p[(y * w + x) * 3], p[(y * w + x) * 3 + 1], p[(y * w + x) * 3 + 2])
            cols.add(c)
            if c != CLEAR:
                non += 1
                bbox[0] = min(bbox[0], x); bbox[1] = min(bbox[1], y)
                bbox[2] = max(bbox[2], x); bbox[3] = max(bbox[3], y)
    return {"nonbg_pixels": non, "unique_colors": len(cols), "bbox": bbox}


def compare(a, b):
    w, h, pa = a
    _, _, pb = b
    n = w * h
    total_abs = 0
    max_diff = 0
    any_diff = 0
    gt8 = 0
    both_nonbg = 0
    nonbg_a = 0
    nonbg_b = 0
    for i in range(n):
        ia, ib = i * 3, i * 3
        ca = (pa[ia], pa[ia + 1], pa[ia + 2])
        cb = (pb[ib], pb[ib + 1], pb[ib + 2])
        d = [abs(ca[k] - cb[k]) for k in range(3)]
        total_abs += sum(d)
        max_diff = max(max_diff, max(d))
        if max(d) > 0:
            any_diff += 1
        if max(d) > 8:
            gt8 += 1
        na = ca != CLEAR
        nb = cb != CLEAR
        nonbg_a += int(na); nonbg_b += int(nb)
        both_nonbg += int(na and nb)
    return {
        "width": w, "height": h,
        "mean_abs_channel": round(total_abs / (3.0 * n), 4),
        "max_channel_diff": max_diff,
        "pct_pixels_any_diff": round(100.0 * any_diff / n, 3),
        "pct_pixels_diff_gt8": round(100.0 * gt8 / n, 3),
        "nonbg_a": nonbg_a, "nonbg_b": nonbg_b,
        "nonbg_iou": round(both_nonbg / max(1, nonbg_a + nonbg_b - both_nonbg), 4),
    }


def find_oracle_fixture() -> Path | None:
    env = os.environ.get("LIBRW_ORACLE_FIXTURE")
    cands = []
    if env:
        cands.append(Path(env))
    cands += [
        ROOT / "vine-city/testbench/librw/fixtures/librw_render_infernus_front34.ppm",
        ROOT.parent / "vine-city/testbench/librw/fixtures/librw_render_infernus_front34.ppm",
    ]
    try:
        base = ROOT.parent
        if base.is_dir():
            for p in base.glob("*/vine-city/testbench/librw/fixtures/librw_render_infernus_front34.ppm"):
                cands.append(p)
    except Exception:
        pass
    for p in cands:
        if p.exists():
            return p
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-run", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    stdout = ""
    if not args.skip_run:
        env = os.environ.copy()
        env["PATH"] = os.path.expanduser("~/.cargo/bin") + os.pathsep + env.get("PATH", "")
        proc = subprocess.run(CMD, cwd=ROOT, env=env, capture_output=True, text=True)
        sys.stdout.write(proc.stdout)
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr)
            return 1
        stdout = proc.stdout
    wheels = read_ppm(OUT / "infernus_front34.ppm")
    nowheels = read_ppm(OUT / "infernus_nowheels_front34.ppm")
    report = {
        "implementation": "librw-render (Vine RenderWare Device/software backend)",
        "outputs": {
            "wheels": "out/infernus_front34.ppm",
            "nowheels": "out/infernus_nowheels_front34.ppm",
        },
        "stats": {
            "wheels": stats(wheels),
            "nowheels": stats(nowheels),
            "stdout_lines": [l for l in stdout.splitlines() if l.startswith(("infernus:", "camera ", "wheels render:", "nowheels render:"))],
        },
        "comparisons": {},
    }
    existing = ROOT / "vine-city/experiments/mesh-tiled/screenshots/front34.ppm"
    if existing.exists():
        ex = read_ppm(existing)
        report["comparisons"]["wheels_vs_existing_mesh_tiled_screenshot"] = {
            "reference": "vine-city/experiments/mesh-tiled/screenshots/front34.ppm",
            "reference_stats": stats(ex),
            "diff": compare(wheels, ex),
            "note": "mesh-tiled uses the legacy parser material color channel order (R/B swapped); "
                    "this port uses RenderWare RGBA byte order, so color differences are expected.",
        }
    oracle = find_oracle_fixture()
    if oracle:
        orc = read_ppm(oracle)
        report["comparisons"]["nowheels_vs_librw_oracle_fixture"] = {
            "reference": str(oracle),
            "reference_stats": stats(orc),
            "diff": compare(nowheels, orc),
            "note": "oracle fixture is librw GL3 (no wheels, all raw atomics, GL3 filtering/lighting); "
                    "Vine side is corrected no-wheels clump (hidden _dam/_vlo/_lo filtered), "
                    "generated mip chain, same camera/lights; coverage differs slightly due filtered atomics.",
        }
    else:
        report["comparisons"]["nowheels_vs_librw_oracle_fixture"] = {
            "available": False,
            "note": "oracle fixture not found; set LIBRW_ORACLE_FIXTURE=/path/to/librw_render_infernus_front34.ppm",
        }
    (OUT / "infernus_comparison.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["comparisons"], indent=2)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
