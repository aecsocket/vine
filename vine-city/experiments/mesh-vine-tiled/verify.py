#!/usr/bin/env python3
"""Pixel-exact verification: Vine-native tiled vs flat renderer at 320x240, 480x360, 960x540."""
from __future__ import annotations
import argparse, hashlib, json, subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TILED_OUT = HERE / "results"
FLAT_OUT = ROOT / "vine-city/experiments/mesh-bench-flat/results"
VIEWS = ["rear34", "top", "front34"]

FLAT_CMD = [
    "./target/release/hivm", "vine-city/experiments/mesh-bench-flat/verify.vi",
    "--lib", "vine-city/experiments/mesh-tiled/mesh_lib.vi",
    "--lib", "vine-city/experiments/mesh-bench-flat/flat_lib.vi",
    "--lib", "hivm/hivm",
]
TILED_CMD = [
    "./target/release/hivm", "vine-city/experiments/mesh-vine-tiled/verify.vi",
    "--lib", "vine-city/experiments/mesh-tiled/mesh_lib.vi",
    "--lib", "vine-city/experiments/mesh-vine-tiled/vine_tiled_lib.vi",
    "--lib", "hivm/hivm",
]

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--res", action="append")
    args = ap.parse_args()
    resolutions = [(320, 240), (480, 360), (960, 540)]
    if args.res:
        resolutions = [tuple(int(x) for x in s.lower().split("x")) for s in args.res]
    checks = {}
    for w, h in resolutions:
        tag = f"{w}x{h}"
        for kind, cmd, out in [("flat", FLAT_CMD, FLAT_OUT), ("tiled", TILED_CMD, TILED_OUT)]:
            p = subprocess.run(cmd + ["--headless", "--workers", str(args.workers), "--width", str(w), "--height", str(h)],
                               cwd=ROOT, capture_output=True, text=True)
            if p.returncode != 0:
                print(kind, tag, "FAILED", p.stdout[-2000:], p.stderr[-2000:])
                return 1
        views = {}
        all_ok = True
        for v in VIEWS:
            a = (TILED_OUT / f"verify_{v}.ppm").read_bytes()
            b = (FLAT_OUT / f"verify_{v}.ppm").read_bytes()
            ok = a == b
            all_ok &= ok
            views[v] = {
                "identical": ok,
                "tiled_sha256": hashlib.sha256(a).hexdigest(),
                "flat_sha256": hashlib.sha256(b).hexdigest(),
                "bytes": len(a),
            }
            for p in [TILED_OUT / f"verify_{v}.ppm", FLAT_OUT / f"verify_{v}.ppm"]:
                if p.exists(): p.unlink()
        checks[tag] = {"workers": args.workers, "all_identical": all_ok, "views": views}
        print(tag, "OK" if all_ok else "DIFF")
    report = {"ok": all(c["all_identical"] for c in checks.values()), "resolutions": checks}
    (HERE / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print("verification ok:", report["ok"])
    return 0 if report["ok"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
