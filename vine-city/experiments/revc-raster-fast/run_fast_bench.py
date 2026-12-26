#!/usr/bin/env python3
"""Benchmark/compare canonical vs opt-in fast software raster mode.

Runs the real Littleha world (+HUD) and quick cluster benchmark scripts in
separate release `hivm` processes per mode, records host --bench-raw frame
times/interactions and compares the rendered PPMs (diff pixels, mean abs
channel diff, PSNR, max channel diff).

Usage:
  python3 vine-city/experiments/revc-raster-fast/run_fast_bench.py \
      --tag canon --mode canon --only bench_scene
  python3 vine-city/experiments/revc-raster-fast/run_fast_bench.py \
      --tag fast --mode fast --only bench_scene --compare canon
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out"
HV = ROOT / "target/release/hivm"

LIBS = [
    "--lib", "vine-city/revc",
    "--lib", "vine-city/librw",
    "--lib", "hivm/hivm",
    "--lib", "vine-city/kernel",
    "--lib", "provider=vine-city/experiments/librw-world/asset_source.vi",
    "--headless",
]

SCRIPTS = {
    "bench_quick": {
        "canon": "vine-city/experiments/revc-raster-fast/bench_quick.vi",
        "fast": "vine-city/experiments/revc-raster-fast/bench_quick_fast.vi",
    },
    "bench_scene": {
        "canon": "vine-city/experiments/revc-raster-fast/bench_scene.vi",
        "fast": "vine-city/experiments/revc-raster-fast/bench_scene_fast.vi",
    },
}


def read_ppm(path: Path):
    data = path.read_bytes()
    if not data.startswith(b"P6"):
        raise ValueError(f"not a P6 PPM: {path}")
    idx = 2
    fields = []
    while len(fields) < 3:
        while data[idx:idx + 1].isspace():
            idx += 1
        if data[idx:idx + 1] == b"#":
            while data[idx:idx + 1] not in (b"\n", b""):
                idx += 1
            continue
        start = idx
        while not data[idx:idx + 1].isspace():
            idx += 1
        fields.append(int(data[start:idx]))
    idx += 1
    w, h, _maxval = fields
    return w, h, data[idx:idx + w * h * 3]


def compare_ppm_quality(a: Path, b: Path) -> dict:
    wa, ha, pa = read_ppm(a)
    wb, hb, pb = read_ppm(b)
    if (wa, ha) != (wb, hb):
        return {"same_dims": False, "dims_a": [wa, ha], "dims_b": [wb, hb]}
    n = wa * ha
    diff_pixels = 0
    diff_channels = 0
    max_diff = 0
    abs_sum = 0
    sq_sum = 0
    for i in range(0, len(pa), 3):
        if pa[i:i + 3] != pb[i:i + 3]:
            diff_pixels += 1
        for c in range(3):
            d = int(pa[i + c]) - int(pb[i + c])
            ad = abs(d)
            if ad:
                diff_channels += 1
                abs_sum += ad
                sq_sum += d * d
                if ad > max_diff:
                    max_diff = ad
    total_channels = n * 3
    mse = sq_sum / total_channels
    psnr = float("inf") if mse == 0.0 else 10.0 * math.log10(255.0 * 255.0 / mse)
    return {
        "same_dims": True,
        "width": wa,
        "height": ha,
        "diff_pixels": diff_pixels,
        "diff_pixels_pct": round(100.0 * diff_pixels / n, 3),
        "diff_channels": diff_channels,
        "mean_abs_diff_all_channels": round(abs_sum / total_channels, 3),
        "mean_abs_diff_differing": round(abs_sum / diff_channels, 3) if diff_channels else 0.0,
        "max_channel_diff": max_diff,
        "psnr_db": None if math.isinf(psnr) else round(psnr, 3),
        "identical": diff_pixels == 0,
    }


def run_one(name: str, mode: str, tag: str, width: int = 320, height: int = 180):
    script = SCRIPTS[name][mode]
    raw_path = OUT / f"{tag}_{name}_raw.json"
    log_path = OUT / f"{tag}_{name}.log"
    cmd = [
        str(HV), script, *LIBS,
        "--width", str(width), "--height", str(height),
        "--bench-raw", str(raw_path),
    ]
    print("+", " ".join(cmd[1:]), flush=True)
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True,
    )
    wall = time.perf_counter() - t0
    log_path.write_text(proc.stdout)
    for line in proc.stdout.splitlines():
        if line.startswith(("bench_setup", "bench_inventory", "bench_stats",
                            "quick_inventory", "quick_setup", "quick_stats",
                            "frame_done")):
            print("  " + line, flush=True)
    print(f"[{tag}/{name}] wall={wall:.3f}s rc={proc.returncode}", flush=True)
    if proc.returncode != 0:
        raise SystemExit(f"{name}/{mode} failed rc={proc.returncode}")
    raw = json.loads(raw_path.read_text()) if raw_path.exists() else {}
    durations = [round(float(e["render_ms"]), 3) for e in raw.get("frame_durations_ms", [])]
    ppm_src = OUT / f"{name}.ppm"
    dest_dir = OUT / tag
    dest_dir.mkdir(parents=True, exist_ok=True)
    ppm_dest = dest_dir / f"{name}.ppm"
    if ppm_src.exists():
        data = ppm_src.read_bytes()
        ppm_dest.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
    else:
        digest = None
    return {
        "mode": mode,
        "width": width,
        "height": height,
        "wall_s": round(wall, 3),
        "frame_durations_ms": durations,
        "median_frame_ms": sorted(durations)[len(durations) // 2] if durations else None,
        "mean_frame_ms": round(sum(durations) / len(durations), 3) if durations else None,
        "frame_sum_ms": round(sum(durations), 3),
        "interactions_total": raw.get("interactions_total"),
        "extrinsic_interactions": raw.get("extrinsic_interactions"),
        "heap_peak_bytes": raw.get("heap_peak_bytes"),
        "sha256": digest,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--mode", choices=["canon", "fast"], required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--compare", default="")
    ap.add_argument("--width", type=int, default=320)
    ap.add_argument("--height", type=int, default=180)
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    names = [n for n in SCRIPTS if (not args.only or n in args.only.split(","))]
    results = {"tag": args.tag, "mode": args.mode, "runs": {}}
    for name in names:
        res = run_one(name, args.mode, args.tag, args.width, args.height)
        if args.compare:
            cur = OUT / args.tag / f"{name}.ppm"
            base = OUT / args.compare / f"{name}.ppm"
            if cur.exists() and base.exists():
                res["vs_" + args.compare] = compare_ppm_quality(base, cur)
        results["runs"][name] = res
    (OUT / f"{args.tag}_summary.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
