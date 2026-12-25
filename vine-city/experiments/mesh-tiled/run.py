#!/usr/bin/env python3
"""Reproduce the mesh-tiled experiment run, merge stats, and verify.

Usage: python3 vine-city/experiments/mesh-tiled/run.py
Builds nothing; expects ./target/release/hivm to exist
(cargo build -q --release --bin hivm).
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def main():
    (HERE / "screenshots").mkdir(exist_ok=True)
    (HERE / "textures").mkdir(exist_ok=True)
    hivm = ROOT / "target/release/hivm"
    if not hivm.exists():
        print(f"missing {hivm}; run: cargo build -q --release --bin hivm", file=sys.stderr)
        return 2
    views_path = HERE / "views_stats.json"
    host_metrics_path = HERE / "host_metrics.json"
    tiled_stats_path = HERE / "tiled_host_stats.json"
    cmd = [
        str(hivm),
        "vine-city/experiments/mesh-tiled/main.vi",
        "--lib", "vine-city/experiments/mesh-tiled/mesh_lib.vi",
        "--lib", "vine-city/experiments/mesh-tiled/tiled_lib.vi",
        "--lib", "hivm/hivm",
        "--headless",
        "--width", "320",
        "--height", "240",
        "--screenshot", "vine-city/experiments/mesh-tiled/screenshots/hero.tga",
        "--bench-raw", "vine-city/experiments/mesh-tiled/host_metrics.json",
        "--tiled-stats", "vine-city/experiments/mesh-tiled/tiled_host_stats.json",
    ]
    print("+", " ".join(cmd[1:]), flush=True)
    with open(HERE / "run.log", "w") as log:
        proc = subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    if proc.returncode != 0:
        print((HERE / "run.log").read_text(), file=sys.stderr)
        return proc.returncode
    lines = (HERE / "run.log").read_text().splitlines()
    for line in lines:
        if line.startswith(("view ", "present:", "tiled surface", "txd:", "dff:")):
            print(line)

    views = json.load(open(views_path))
    host_metrics = json.load(open(host_metrics_path))
    tiled_host = json.load(open(tiled_stats_path))
    stats = {
        "experiment": "mesh-tiled",
        "measurement_notes": (
            "Per-view render_ms from host Instant via hivm:bench:begin/end "
            "bracketing tile clear + vertex transform/prepare + binning + per-tile "
            "rasterization (excludes save/checksum/composite/present). "
            "host_metrics interactions/heap cover the whole hivm process "
            "(compile excluded; includes parse, DXT decode/previews, all 4 renders, "
            "composite/save, hero composite+Surface flush+Display present). "
            "tiled_host operations cover all host tile extrinsics for the run."
        ),
        "mesh": views["dff"],
        "render": views["render"],
        "textures": views["textures"],
        "views": views["views"],
        "host_metrics": host_metrics,
        "tiled_host": tiled_host,
    }
    with open(HERE / "stats.json", "w") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")
    return subprocess.run([sys.executable, str(HERE / "verify.py")], cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
