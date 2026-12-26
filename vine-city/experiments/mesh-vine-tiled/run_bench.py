#!/usr/bin/env python3
"""Benchmark flat/no-tiling vs Vine-native tiled renderer on identical workload.

Both sides use the same corrected Infernus + wheels setup and three views
(rear34/top/front34) at 320x240, 480x360, 960x540, fresh hivm process per run.
The flat side reuses mesh-bench-flat/flat_lib.vi; the tiled side is
vine_tiled_lib.vi over generic linear Buffer/Blob host memory.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RESULTS = HERE / "results"
RESOLUTIONS = [(320, 240), (480, 360), (960, 540)]
VIEWS = ["rear34", "top", "front34"]

CMDS = {
    "flat": [
        "./target/release/hivm",
        "vine-city/experiments/mesh-bench-flat/main.vi",
        "--lib", "vine-city/experiments/mesh-tiled/mesh_lib.vi",
        "--lib", "vine-city/experiments/mesh-bench-flat/flat_lib.vi",
        "--lib", "hivm/hivm",
    ],
    "tiled": [
        "./target/release/hivm",
        "vine-city/experiments/mesh-vine-tiled/main.vi",
        "--lib", "vine-city/experiments/mesh-tiled/mesh_lib.vi",
        "--lib", "vine-city/experiments/mesh-vine-tiled/vine_tiled_lib.vi",
        "--lib", "hivm/hivm",
    ],
}

TIME_RE = re.compile(r"TIME elapsed=([\d.]+) user=([\d.]+) sys=([\d.]+) maxrss_kb=(\d+)")
VIEW_RE = re.compile(r"^view (\w+):.*tested=(\d+).*passed=(\d+).*rejected=(\d+).*blend=(\d+)/(\d+).*cutout=(\d+)", re.M)


def build(env: dict[str, str]) -> None:
    subprocess.run(["cargo", "build", "-q", "--release", "--bin", "hivm"], cwd=ROOT, env=env, check=True)


def run_one(kind: str, width: int, height: int, workers: int, skip_existing: bool) -> dict:
    outdir = RESULTS / f"{kind}_w{workers}"
    outdir.mkdir(parents=True, exist_ok=True)
    res = f"{width}x{height}"
    raw_path = outdir / f"{res}_bench_raw.json"
    log_path = outdir / f"{res}.log"
    cmd = CMDS[kind] + [
        "--headless", "--workers", str(workers), "--width", str(width), "--height", str(height),
        "--bench-raw", f"vine-city/experiments/mesh-vine-tiled/results/{kind}_w{workers}/{res}_bench_raw.json",
    ]
    entry = {
        "implementation": kind, "resolution": res, "width": width, "height": height,
        "workers": workers, "command": " ".join(cmd),
        "raw_json": f"results/{kind}_w{workers}/{res}_bench_raw.json",
        "log": f"results/{kind}_w{workers}/{res}.log",
    }
    if not (skip_existing and raw_path.exists() and log_path.exists()):
        tcmd = ["/usr/bin/time", "-f", "TIME elapsed=%e user=%U sys=%S maxrss_kb=%M", *cmd]
        start = time.perf_counter()
        with open(log_path, "w") as log:
            proc = subprocess.run(tcmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        entry["returncode"] = proc.returncode
        entry["runner_wall_ms"] = (time.perf_counter() - start) * 1000.0
        if proc.returncode != 0:
            entry["error"] = log_path.read_text()[-2000:]
            return entry
    else:
        entry["returncode"] = 0
    text = log_path.read_text()
    raw = json.loads(raw_path.read_text())
    m = TIME_RE.search(text)
    if m:
        entry.update({
            "elapsed_s": float(m.group(1)), "user_s": float(m.group(2)),
            "sys_s": float(m.group(3)), "maxrss_kb": int(m.group(4)),
        })
    durations = {int(e["frame"]): round(float(e["render_ms"]), 3) for e in raw["frame_durations_ms"]}
    entry.update({
        "process_wall_ms": round(raw["process_wall_ms"], 3),
        "normalize_wall_ms": round(raw["normalize_wall_ms"], 3),
        "setup_or_compile_ms": round(raw["setup_or_compile_ms"], 3),
        "render_ms": {VIEWS[i]: durations[i] for i in range(3) if i in durations},
        "render_ms_total": round(sum(durations.values()), 3),
        "interactions_total": raw["interactions_total"],
        "extrinsic_interactions": raw["extrinsic_interactions"],
        "heap_peak_bytes": raw["heap_peak_bytes"],
        "heap_allocated_words": raw["heap_allocated_words"],
        "heap_freed_words": raw["heap_freed_words"],
        "view_lines": [l for l in text.splitlines() if l.startswith("view ")],
    })
    return entry


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--skip-existing", action="store_true")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--res", action="append", help="WxH, repeatable")
    args = ap.parse_args()
    env = os.environ.copy()
    env["PATH"] = os.path.expanduser("~/.cargo/bin") + os.pathsep + env.get("PATH", "")
    if not args.skip_build:
        build(env)
    resolutions = RESOLUTIONS
    if args.res:
        resolutions = [tuple(int(x) for x in spec.lower().split("x")) for spec in args.res]
    entries = []
    for kind in ["flat", "tiled"]:
        for w, h in resolutions:
            e = run_one(kind, w, h, args.workers, args.skip_existing)
            entries.append(e)
            if e.get("error"):
                print(kind, f"{w}x{h}", "FAILED", e["error"], file=sys.stderr)
            else:
                print(f"{kind} {w}x{h} w{args.workers}: wall={e.get('elapsed_s')}s heap={e['heap_peak_bytes']/1048576:.1f}MiB rss={e.get('maxrss_kb',0)/1024:.1f}MiB")

    summary = {
        "experiment": "mesh-vine-tiled",
        "workers": args.workers,
        "workload": {
            "assets": ["infernus.dff", "infernus.txd", "wheels.DFF", "wheels.TXD"],
            "preprocessing": "corrected _dam/_vlo/_lo filtering + wheel_rim_l0 scale 0.74 attach; merged 16-texture atlas",
            "views": VIEWS,
            "timed": "asset parse/decode outside view marks; each view includes prep/bin/raster (+ final row-major composite for tiled)",
            "excluded": "texture preview exports, mesh/stats JSON, extra multi3 scene, Surface/Display present",
        },
        "host_memory": "hivm BufferRuntime: linear mutable Buffers (no Arc/Mutex hot path; disjoint slots), immutable Blob table via OnceLock; no TiledRuntime",
        "implementations": {
            "flat": "mesh-bench-flat/flat_lib.vi render_view_bands (32-row bands into flat color/depth Buffers)",
            "tiled": "mesh-vine-tiled/vine_tiled_lib.vi: Vine triangle prep/bins into Blob, per-tile linear Buffers, Array::map_unordered parallel tile raster, Vine depth/blend, composite to flat Buffer",
        },
        "results": entries,
    }
    (HERE / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"wrote {HERE / 'summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
