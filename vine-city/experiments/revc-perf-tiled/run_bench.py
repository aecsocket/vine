#!/usr/bin/env python3
"""Run the revc-perf-tiled benchmark matrix and collect raw host metrics.

Each process loads the real Littleha/Infernus scene (same assets as the revC V0
slice), runs the deterministic vehicle timeline and renders 3 frames at ticks
0/60/120.  Timed spans come from hivm:bench:begin_dep/end; load + 120 ticks are
outside the frame spans and are reported as normalize_wall - sum(frames).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HV = ROOT / "target/release/hivm"
RAW = HERE / "results/raw"
LIBS = [
    "--lib", "vine-city/revc",
    "--lib", "vine-city/librw",
    "--lib", "hivm/hivm",
    "--lib", "vine-city/kernel",
    "--lib", "provider=vine-city/experiments/librw-world/asset_source.vi",
    "--lib", "bench_lib=vine-city/experiments/revc-perf-tiled/bench_lib.vi",
    "--headless",
]

CONFIGS = [
    # (name, script, width, height, workers)
    ("flat_w1", "flat.vi", 320, 180, 1),
    ("flat_w16", "flat.vi", 320, 180, 16),
    ("tiled_w1_ts64", "tiled.vi", 320, 180, 1),
    ("tiled_w16_ts32", "tiled_ts32.vi", 320, 180, 16),
    ("tiled_w16_ts48", "tiled_ts48.vi", 320, 180, 16),
    ("tiled_w16_ts64", "tiled.vi", 320, 180, 16),
    ("tiled_w16_ts128", "tiled_ts128.vi", 320, 180, 16),
    ("tiled_fast_serial_w16_ts64", "tiled_fast_serial.vi", 320, 180, 16),
    ("tiled_fast_nocache_w16_ts64", "tiled_fast_nocache.vi", 320, 180, 16),
    ("tiled_fast_comp_w16_ts64", "tiled_fast_comp.vi", 320, 180, 16),
    ("tiled_fast_w16_ts64", "tiled_fast.vi", 320, 180, 16),
    ("flat_w16_480", "flat.vi", 480, 270, 16),
    ("tiled_w16_ts64_480", "tiled.vi", 480, 270, 16),
    ("tiled_fast_w16_ts64_480", "tiled_fast.vi", 480, 270, 16),
]

ONLY = sys.argv[1:] or None


def run_one(name: str, script: str, w: int, h: int, workers: int) -> dict:
    RAW.mkdir(parents=True, exist_ok=True)
    raw_path = RAW / f"{name}.json"
    log_path = RAW / f"{name}.log"
    time_path = RAW / f"{name}.time"
    cmd = [
        str(HV), f"vine-city/experiments/revc-perf-tiled/{script}",
        *LIBS, "--width", str(w), "--height", str(h),
        "--workers", str(workers), "--bench-raw", str(raw_path),
    ]
    print("+", " ".join(cmd), flush=True)
    with log_path.open("w") as logf:
        proc = subprocess.run(
            ["/usr/bin/time", "-f", "%e %M", "-o", str(time_path), *cmd],
            cwd=ROOT, stdout=logf, stderr=subprocess.STDOUT,
        )
    if proc.returncode != 0:
        raise SystemExit(f"{name} failed rc={proc.returncode}; see {log_path}")
    raw = json.loads(raw_path.read_text())
    frames = sorted(
        [f for f in raw["frame_durations_ms"] if f["frame"] < 100],
        key=lambda f: f["frame"],
    )
    prep = sorted(
        [f for f in raw["frame_durations_ms"] if f["frame"] >= 100],
        key=lambda f: f["frame"],
    )
    frame_sum = sum(f["render_ms"] for f in frames)
    prep_sum = sum(f["render_ms"] for f in prep)
    t = time_path.read_text().split()
    wall_s, maxrss_kb = float(t[0]), int(t[1])
    log = log_path.read_text()
    bench_line = next((l for l in log.splitlines() if l.startswith("BENCH res=")), "")
    m = re.search(r"instances=(\d+) models=(\d+) txds=(\d+)", bench_line)
    frame_lines = [l for l in log.splitlines() if l.startswith("FRAME ")]
    return {
        "name": name,
        "script": script,
        "width": w,
        "height": h,
        "workers": workers,
        "instances": int(m.group(1)) if m else None,
        "models": int(m.group(2)) if m else None,
        "txds": int(m.group(3)) if m else None,
        "frame_ms": [round(f["render_ms"], 3) for f in frames],
        "render_total_ms": round(frame_sum, 3),
        "prep_ms": round(prep_sum, 3) if prep else None,
        "normalize_wall_ms": round(raw["normalize_wall_ms"], 3),
        "process_wall_ms": round(raw["process_wall_ms"], 3),
        "utime_wall_s": wall_s,
        "maxrss_kb": maxrss_kb,
        "heap_peak_bytes": raw["heap_peak_bytes"],
        "interactions_total": raw["interactions_total"],
        "extrinsic_interactions": raw["extrinsic_interactions"],
        "workers_used": raw["workers_used"],
        "worker_avg": raw["worker_avg"],
        "worker_max": raw["worker_max"],
        "work_move": raw["work_move"],
        "frames": frame_lines,
        "raw_json": str(raw_path.relative_to(HERE)),
    }


def main() -> int:
    results = []
    for cfg in CONFIGS:
        if ONLY and cfg[0] not in ONLY:
            continue
        r = run_one(*cfg)
        results.append(r)
        print(
            f"  {r['name']}: render {r['render_total_ms']:.1f} ms "
            f"(prep {r['prep_ms']}) norm {r['normalize_wall_ms']:.1f} ms "
            f"wall {r['process_wall_ms']:.1f} ms maxrss {r['maxrss_kb']/1024:.1f} MiB "
            f"heap {r['heap_peak_bytes']/1048576:.1f} MiB",
            flush=True,
        )
    out = HERE / "results/summary.json"
    if ONLY and out.exists():
        prev = json.loads(out.read_text())
        by_name = {r["name"]: r for r in prev.get("runs", [])}
        for r in results:
            by_name[r["name"]] = r
        results = list(by_name.values())
    out.write_text(json.dumps({"runs": results}, indent=2) + "\n")
    print("wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
