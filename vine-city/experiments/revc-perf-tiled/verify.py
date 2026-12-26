#!/usr/bin/env python3
"""Pixel-parity verification for revc-perf-tiled.

Runs the flat immediate renderer and the Vine-native tiled renderer on the
same Littleha/Infernus 3-frame sequence, exports PPMs, and compares them
byte-for-byte.  Writes results/verification.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HV = ROOT / "target/release/hivm"
RES = HERE / "results"
LIBS = [
    "--lib", "vine-city/revc",
    "--lib", "vine-city/librw",
    "--lib", "hivm/hivm",
    "--lib", "vine-city/kernel",
    "--lib", "provider=vine-city/experiments/librw-world/asset_source.vi",
    "--lib", "bench_lib=vine-city/experiments/revc-perf-tiled/bench_lib.vi",
    "--headless",
]


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(script: str, workers: int, width: int, height: int) -> str:
    cmd = [
        str(HV), f"vine-city/experiments/revc-perf-tiled/{script}",
        *LIBS, "--width", str(width), "--height", str(height),
        "--workers", str(workers),
    ]
    print("+", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr)
        raise SystemExit(f"{script} failed rc={proc.returncode}")
    return proc.stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=320)
    ap.add_argument("--height", type=int, default=180)
    ap.add_argument("--flat-workers", type=int, default=1)
    ap.add_argument("--tiled-workers", type=int, default=16)
    ap.add_argument("--tile-size", type=int, default=64)
    ap.add_argument("--tiled-script", default="verify_tiled.vi",
                    help="tiled verify script (verify_tiled.vi or verify_tiled_fast.vi)")
    ap.add_argument("--remove-ppm", action="store_true")
    args = ap.parse_args()
    RES.mkdir(parents=True, exist_ok=True)

    flat_out = run("verify_flat.vi", args.flat_workers, args.width, args.height)
    tiled_out = run(args.tiled_script, args.tiled_workers, args.width, args.height)

    views = []
    all_ok = True
    for tick in (0, 60, 120):
        f = RES / f"verify_flat_tick{tick}.ppm"
        tprefix = "verify_tiled_fast" if "fast" in args.tiled_script else "verify_tiled"
        t = RES / f"{tprefix}_tick{tick}.ppm"
        fb, tb = f.read_bytes(), t.read_bytes()
        identical = fb == tb
        all_ok = all_ok and identical
        diff_bytes = sum(1 for a, b in zip(fb, tb) if a != b) + abs(len(fb) - len(tb))
        entry = {
            "tick": tick,
            "flat_sha256": sha256(f),
            "tiled_sha256": sha256(t),
            "bytes": len(fb),
            "identical": identical,
            "differing_bytes": diff_bytes,
        }
        if args.remove_ppm:
            f.unlink(missing_ok=True)
            t.unlink(missing_ok=True)
        views.append(entry)

    key = f"{args.width}x{args.height}"
    if args.tiled_script != "verify_tiled.vi":
        key = key + ":" + args.tiled_script.removesuffix(".vi")
    res_path = RES / "verification.json"
    data = json.loads(res_path.read_text()) if res_path.exists() else {"resolutions": {}}
    data["resolutions"][key] = {
        "width": args.width,
        "height": args.height,
        "flat_workers": args.flat_workers,
        "tiled_workers": args.tiled_workers,
        "tile_size": args.tile_size,
        "tiled_script": args.tiled_script,
        "flat_log": flat_out.strip().splitlines(),
        "tiled_log": tiled_out.strip().splitlines(),
        "views": views,
        "ok": all_ok,
    }
    data["ok"] = all(v["ok"] for v in data["resolutions"].values())
    res_path.write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps(data["resolutions"][key]["views"], indent=2))
    print("VERIFICATION", "OK" if all_ok else "FAILED")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
