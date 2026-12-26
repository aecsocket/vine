#!/usr/bin/env python3
"""Run the rasterizer fast-path benchmark/parity harness.

Renders representative free-roam-like frames (real Littleha exterior world +
real HUD sprites/fonts) and a HUD/immediate-only workload through the same
release `hivm` binary, capturing host `--bench-raw` per-frame timings,
interaction counts, PPM SHA-256 hashes and pixel diffs against a prior tag.

Usage:
  python3 vine-city/experiments/revc-perf-raster/run_bench.py --tag baseline
  python3 vine-city/experiments/revc-perf-raster/run_bench.py --tag current
  python3 vine-city/experiments/revc-perf-raster/run_bench.py --tag current --parity
"""
from __future__ import annotations

import argparse
import hashlib
import json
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

RUNS = {
    "bench_quick": "vine-city/experiments/revc-perf-raster/bench_quick.vi",
    "bench_actors": "vine-city/experiments/revc-perf-raster/bench_actors.vi",
    "bench_scene": "vine-city/experiments/revc-perf-raster/bench_scene.vi",
    "bench_hud": "vine-city/experiments/revc-perf-raster/bench_hud.vi",
    "parity_littleha": "vine-city/experiments/revc-perf-raster/parity_littleha.vi",
}


def read_ppm(path: Path):
    data = path.read_bytes()
    if not data.startswith(b"P6"):
        raise ValueError(f"not a P6 PPM: {path}")
    # Header: P6 <ws> W <ws> H <ws> maxval <single ws> pixels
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


def compare_ppm(a: Path, b: Path) -> dict:
    wa, ha, pa = read_ppm(a)
    wb, hb, pb = read_ppm(b)
    if (wa, ha) != (wb, hb):
        return {"same_dims": False, "dims_a": [wa, ha], "dims_b": [wb, hb]}
    diff_pixels = 0
    diff_channels = 0
    max_diff = 0
    for i in range(0, len(pa), 3):
        if pa[i:i + 3] != pb[i:i + 3]:
            diff_pixels += 1
            for c in range(3):
                d = abs(pa[i + c] - pb[i + c])
                diff_channels += 1 if d else 0
                max_diff = max(max_diff, d)
    return {
        "same_dims": True,
        "width": wa,
        "height": ha,
        "diff_pixels": diff_pixels,
        "diff_channels": diff_channels,
        "max_channel_diff": max_diff,
        "identical": diff_pixels == 0,
    }


def run_one(name: str, script: str, tag: str):
    raw_path = OUT / f"{tag}_{name}_raw.json"
    cmd = [
        str(HV), script, *LIBS,
        "--width", "320", "--height", "180",
        "--bench-raw", str(raw_path),
    ]
    print("+", " ".join(cmd[1:]), flush=True)
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1,
    )
    lines = []
    line_marks = {}
    assert proc.stdout is not None
    for line in proc.stdout:
        now = time.perf_counter() - t0
        text = line.rstrip("\n")
        lines.append(line)
        if text.startswith(("stage_warmup_done", "frame_done", "quick_warmup",
                            "bench_setup", "bench_stats", "stage_export_done")):
            line_marks[text.split()[0]] = line_marks.get(text.split()[0], []) + [now]
            print(f"[{now:7.2f}s] {line}", end="", flush=True)
        else:
            print(f"[{now:7.2f}s] {line}", end="", flush=True)
    proc.wait()
    wall = time.perf_counter() - t0
    log = "".join(lines)
    (OUT / f"{tag}_{name}.log").write_text(log)
    frame_marks = line_marks.get("frame_done", [])
    warm_marks = line_marks.get("stage_warmup_done", line_marks.get("quick_warmup", []))
    wall_frames = []
    if frame_marks:
        prev = warm_marks[-1] if warm_marks else None
        for m in frame_marks:
            if prev is not None:
                wall_frames.append(round((m - prev) * 1000.0, 3))
            prev = m
    print(f"[{name}] wall={wall:.3f}s rc={proc.returncode}", flush=True)
    if proc.returncode != 0:
        raise SystemExit(f"{name} failed rc={proc.returncode}")
    raw = json.loads(raw_path.read_text()) if raw_path.exists() else {}
    durations = [round(float(e["render_ms"]), 3) for e in raw.get("frame_durations_ms", [])]
    ppm_out = OUT / (f"{name}.ppm")
    dest_dir = OUT / tag
    dest_dir.mkdir(parents=True, exist_ok=True)
    ppm_dest = dest_dir / f"{name}.ppm"
    if ppm_out.exists():
        ppm_dest.write_bytes(ppm_out.read_bytes())
        digest = hashlib.sha256(ppm_dest.read_bytes()).hexdigest()
    else:
        digest = None
    result = {
        "wall_s": round(wall, 3),
        "wall_frame_ms": wall_frames,
        "frame_durations_ms": durations,
        "median_frame_ms": sorted(durations)[len(durations) // 2] if durations else None,
        "frame_sum_ms": round(sum(durations), 3),
        "interactions_total": raw.get("interactions_total"),
        "extrinsic_interactions": raw.get("extrinsic_interactions"),
        "heap_peak_bytes": raw.get("heap_peak_bytes"),
        "sha256": digest,
    }
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="current")
    ap.add_argument("--parity", action="store_true",
                    help="also render the 640x360 Littleha parity scene")
    ap.add_argument("--only", default="", help="comma-separated runs")
    ap.add_argument("--compare", default="baseline")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    names = [n for n in RUNS if (not args.only or n in args.only.split(","))]
    if args.parity and "parity_littleha" not in names:
        names.append("parity_littleha")
    if "parity_littleha" in names and not args.parity:
        names.remove("parity_littleha")

    results = {"tag": args.tag, "runs": {}}
    for name in names:
        results["runs"][name] = run_one(name, RUNS[name], args.tag)

    # Compare PPMs against prior tag.
    base_dir = OUT / args.compare
    for name, res in results["runs"].items():
        cur = OUT / args.tag / f"{name}.ppm"
        base = base_dir / f"{name}.ppm"
        if cur.exists() and base.exists():
            res["vs_" + args.compare] = compare_ppm(base, cur)
        if name == "parity_littleha":
            ref = ROOT / "vine-city/experiments/librw-world/out/scene_littleha.ppm"
            if cur.exists() and ref.exists():
                res["vs_librw_world_reference"] = compare_ppm(ref, cur)
                res["vs_librw_world_reference"]["reference_sha256"] = hashlib.sha256(ref.read_bytes()).hexdigest()
    (OUT / f"{args.tag}_summary.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
