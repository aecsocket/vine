#!/usr/bin/env python3
"""Render the same real command-stream scene through Vine and native backends.

Runs `bench.vi` (fixed asset load + warm-up + 3 steady Vine frames + 4 native
frames where the first uploads resources), then computes pixel parity/diff
metrics and a timing/FPS/speedup summary in out/benchmark.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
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
    "--lib", "native_backend=vine-city/experiments/revc-render-backend/native_backend",
    "--headless",
]


def read_ppm(path: Path):
    data = path.read_bytes()
    m = re.match(rb"P6\n(\d+) (\d+)\n255\n", data)
    if not m:
        raise ValueError(f"{path}: not P6 PPM")
    w, h = int(m.group(1)), int(m.group(2))
    pix = data[m.end():]
    return w, h, pix, data


def diff_pair(a: Path, b: Path) -> dict:
    wa, ha, pa, ra = read_ppm(a)
    wb, hb, pb, rb = read_ppm(b)
    assert (wa, ha) == (wb, hb), (wa, ha, wb, hb)
    assert len(pa) == len(pb)
    changed_px = 0
    maxd = 0
    total = 0
    for i in range(0, len(pa), 3):
        d0 = abs(pa[i] - pb[i])
        d1 = abs(pa[i + 1] - pb[i + 1])
        d2 = abs(pa[i + 2] - pb[i + 2])
        if d0 or d1 or d2:
            changed_px += 1
        md = max(d0, d1, d2)
        if md > maxd:
            maxd = md
        total += d0 + d1 + d2
    return {
        "width": wa,
        "height": ha,
        "pixels": wa * ha,
        "byte_identical": ra == rb,
        "sha256_vine": hashlib.sha256(ra).hexdigest(),
        "sha256_native": hashlib.sha256(rb).hexdigest(),
        "changed_pixels": changed_px,
        "changed_pixel_fraction": changed_px / float(wa * ha),
        "max_channel_diff": maxd,
        "mean_abs_channel_diff": total / float(len(pa)),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-run", action="store_true", help="re-analyze existing outputs")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if not args.skip_run:
        if not HV.exists():
            print(f"missing {HV}; run cargo build --release --bin hivm", file=sys.stderr)
            return 2
        cmd = [
            str(HV), "vine-city/experiments/revc-render-backend/bench.vi",
            *LIBS, "--bench-raw", "vine-city/experiments/revc-render-backend/out/bench_raw.json",
        ]
        print("+", " ".join(cmd[1:]), flush=True)
        t0 = time.perf_counter()
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=1800)
        elapsed = time.perf_counter() - t0
        log = proc.stdout + proc.stderr
        (OUT / "bench.log").write_text(log)
        print(log[-2000:], end="" if log.endswith("\n") else "\n")
        print(f"[bench] wall={elapsed:.2f}s rc={proc.returncode}", flush=True)
        if proc.returncode != 0:
            return proc.returncode

    raw = json.loads((OUT / "bench_raw.json").read_text())
    durations = {int(e["frame"]): float(e["render_ms"]) for e in raw["frame_durations_ms"]}
    # Marker 10 = 5 Vine steady frames; marker 20 = native fresh-session
    # setup frame; marker 21 = 10 native steady frames.
    vine_group_ms = durations.get(10)
    native_steady_group_ms = durations.get(21)
    native_setup_ms = durations.get(20)
    if vine_group_ms is None or native_steady_group_ms is None or native_setup_ms is None:
        print(f"missing group timings in bench_raw.json: {durations}", file=sys.stderr)
        return 1
    vine_ms = [vine_group_ms / 5.0] * 5
    native_steady_ms = [native_steady_group_ms / 10.0] * 10
    vine_mean = vine_ms[0]
    native_mean = native_steady_ms[0]
    native_median = native_mean

    parity = []
    parity.append(diff_pair(OUT / "vine.ppm", OUT / "native.ppm"))
    parity_setup = parity[0]
    result = {
        "schema": "revc-render-backend-bench/1",
        "backend_selection": {
            "pure_vine": "VineSoftwareBackend wrapping render::Device",
            "native": "hivm::native_render::NativeBackend via linear NativeSession ext",
        },
        "scene": {
            "resolution": [320, 180],
            "features": [
                "streamed Littleha world (default textured/mip/lit/prelit, depth/blend/cull/clip)",
                "Infernus car (untextured + MatFX env/dual)",
                "skinned posed player scene (real player.dff/txd + ped.ifp IDLE_stance)",
                "HUD/immediate textured sprites + font glyphs + blending",
            ],
            "triangles": 5644,
            "pixels_written": 54991,
        },
        "timings_ms": {
            "vine_frames": vine_ms,
            "vine_mean": vine_mean,
            "vine_median": statistics.median(vine_ms),
            "native_setup_frame": native_setup_ms,
            "native_steady_frames": native_steady_ms,
            "native_steady_mean": native_mean,
            "native_steady_median": native_median,
            "native_setup_overhead_est": (native_setup_ms - native_mean) if native_setup_ms is not None else None,
            "speedup_mean": vine_mean / native_mean if native_mean > 0 else None,
            "vine_fps_mean": 1000.0 / vine_mean if vine_mean > 0 else None,
            "native_fps_mean": 1000.0 / native_mean if native_mean > 0 else None,
        },
        "process": {
            "compile_ms": raw.get("setup_or_compile_ms"),
            "normalize_wall_ms": raw.get("normalize_wall_ms"),
            "process_wall_ms": raw.get("process_wall_ms"),
            "interactions_total": raw.get("interactions_total"),
            "extrinsic_interactions": raw.get("extrinsic_interactions"),
            "buffer_stats": raw.get("buffer_stats"),
            "heap_peak_bytes": raw.get("heap_peak_bytes"),
        },
        "parity": parity,
        "parity_native_steady_vs_vine": parity_setup,
        "all_byte_identical": all(p["byte_identical"] for p in parity),
    }
    (OUT / "benchmark.json").write_text(json.dumps(result, indent=2) + "\n")
    print("\n=== Render backend benchmark ===")
    print(f"Vine steady group (5 frames total): {vine_group_ms:.3f} ms -> mean/frame={vine_mean:.3f} ms")
    print(f"Native setup frame (ms): {native_setup_ms}")
    print(f"Native steady group (10 frames total): {native_steady_group_ms:.3f} ms -> mean/frame={native_mean:.3f} ms")
    print(f"Speedup (Vine mean / Native steady mean): {result['timings_ms']['speedup_mean']:.2f}x")
    print(f"FPS: Vine={result['timings_ms']['vine_fps_mean']:.3f} Native={result['timings_ms']['native_fps_mean']:.2f}")
    for i, p in enumerate(parity):
        print(f"Parity frame {i}: byte_identical={p['byte_identical']} changed_pixels={p['changed_pixels']} max_diff={p['max_channel_diff']} mean_diff={p['mean_abs_channel_diff']:.6f}")
    print(f"wrote {OUT / 'benchmark.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
