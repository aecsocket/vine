#!/usr/bin/env python3
"""Same-process alternating canonical/fast timed frames.

Avoids cross-process host-load drift when comparing opt-in fast raster mode
against the canonical rasterizer on the same loaded world/scene.  Even frame
ids are canonical mode, odd frame ids are fast mode (set with
Device::set_fast_raster before each frame).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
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
    "bench_quick": "vine-city/experiments/revc-raster-fast/bench_quick_toggle.vi",
    "bench_scene": "vine-city/experiments/revc-raster-fast/bench_scene_toggle.vi",
}


def median(xs):
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--tag", default="toggle")
    ap.add_argument("--width", type=int, default=320)
    ap.add_argument("--height", type=int, default=180)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    names = [n for n in SCRIPTS if not args.only or n in args.only.split(",")]
    all_res = {"tag": args.tag, "runs": {}}
    for name in names:
        raw_path = OUT / f"{args.tag}_{name}_raw.json"
        cmd = [
            str(HV), SCRIPTS[name], *LIBS,
            "--width", str(args.width), "--height", str(args.height),
            "--bench-raw", str(raw_path),
        ]
        print("+", " ".join(cmd[1:]), flush=True)
        t0 = time.perf_counter()
        proc = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
        wall = time.perf_counter() - t0
        (OUT / f"{args.tag}_{name}.log").write_text(proc.stdout)
        for line in proc.stdout.splitlines():
            if line.startswith(("bench_stats", "quick_stats", "frame_done")):
                print("  " + line, flush=True)
        print(f"[{args.tag}/{name}] wall={wall:.3f}s rc={proc.returncode}", flush=True)
        if proc.returncode != 0:
            raise SystemExit(f"{name} failed rc={proc.returncode}")
        raw = json.loads(raw_path.read_text())
        durs = [float(e["render_ms"]) for e in raw["frame_durations_ms"]]
        canon = [round(d, 3) for i, d in enumerate(durs) if i % 2 == 0]
        fast = [round(d, 3) for i, d in enumerate(durs) if i % 2 == 1]
        cmed, fmed = median(canon), median(fast)
        ppm = OUT / f"{name}.ppm"
        digest = hashlib.sha256(ppm.read_bytes()).hexdigest() if ppm.exists() else None
        res = {
            "canon_frames_ms": canon,
            "fast_frames_ms": fast,
            "canon_median_ms": round(cmed, 3),
            "fast_median_ms": round(fmed, 3),
            "speedup_median": round(cmed / fmed, 3) if fmed else None,
            "canon_mean_ms": round(sum(canon) / len(canon), 3),
            "fast_mean_ms": round(sum(fast) / len(fast), 3),
            "speedup_mean": round((sum(canon) / len(canon)) / (sum(fast) / len(fast)), 3),
            "interactions_total": raw.get("interactions_total"),
            "extrinsic_interactions": raw.get("extrinsic_interactions"),
            "wall_s": round(wall, 3),
            "final_ppm_sha256": digest,
        }
        all_res["runs"][name] = res
    (OUT / f"{args.tag}_summary.json").write_text(json.dumps(all_res, indent=2) + "\n")
    print(json.dumps(all_res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
