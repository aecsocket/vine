#!/usr/bin/env python3
"""Reproducible runtime microbenchmarks for the Vine City HIVM/IVM runtime.

Quick suite (default):
  - tests_runtime.vi: Buffer raw scalar + Blob semantics
  - op_probe.vi: per-iteration cost of representative VM operations
  - micro_ops.vi: arithmetic/sqrt/Buffer/Blob/pixel-kernel/bulk phases with
    per-frame wall ms + interaction/extrinsic deltas (host bench JSON)
  - native_ceiling.c: host-C reference for the same pixel kernels (measurement
    ceiling only; not part of the runtime or renderer)

Full suite (`--suite full`) additionally runs:
  - revc-slice tests_assets / tests_hud
  - mesh-bench-flat 320x240 1 worker
  - mesh-vine-tiled (64x64) 320x240 1 and 16 workers

Usage (from worktree root):
  python3 vine-city/experiments/revc-perf-runtime/run_bench.py
  python3 vine-city/experiments/revc-perf-runtime/run_bench.py --suite full
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RESULTS = HERE / "results"
HV = ROOT / "target/release/hivm"

HIVM_LIB = "hivm/hivm"
REVC_LIBS = [
    "--lib", "vine-city/revc",
    "--lib", "vine-city/librw",
    "--lib", HIVM_LIB,
]
SLICE_LIBS = REVC_LIBS + [
    "--lib", "vine-city/kernel",
    "--lib", "provider=vine-city/experiments/librw-world/asset_source.vi",
]

def sh(cmd: list[str], log: Path, timeout: float | None = None) -> dict:
    start = time.perf_counter()
    try:
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        wall = time.perf_counter() - start
        log.write_text((proc.stdout or "") + (proc.stderr or ""))
        return {"cmd": cmd, "rc": proc.returncode, "wall_s": round(wall, 3), "log": str(log.relative_to(ROOT))}
    except subprocess.TimeoutExpired as exc:
        wall = time.perf_counter() - start
        log.write_text((exc.stdout or "") + (exc.stderr or ""))
        return {"cmd": cmd, "rc": "timeout", "wall_s": round(wall, 3), "log": str(log.relative_to(ROOT))}

def frame_metrics(raw_path: Path) -> list[dict]:
    raw = json.loads(raw_path.read_text())
    return [
        {
            "frame": e["frame"],
            "render_ms": round(e["render_ms"], 4),
            "interactions": e.get("interactions"),
            "extrinsic": e.get("extrinsic"),
        }
        for e in raw["frame_durations_ms"]
    ]

def summary_metrics(raw_path: Path) -> dict:
    raw = json.loads(raw_path.read_text())
    return {
        k: raw[k]
        for k in (
            "setup_or_compile_ms",
            "normalize_wall_ms",
            "process_wall_ms",
            "interactions_total",
            "extrinsic_interactions",
            "workers_spawned",
            "workers_used",
            "worker_min",
            "worker_avg",
            "worker_max",
            "work_move",
            "heap_peak_bytes",
            "heap_allocated_words",
            "heap_freed_words",
        )
        if k in raw
    }

def run_vine_script(outdir: Path, name: str, script: str, libs: list[str], extra: list[str] | None = None,
                    timeout: float | None = None, workers: int = 1) -> dict:
    raw_path = outdir / f"{name}_raw.json"
    log_path = outdir / f"{name}.log"
    cmd = [
        str(HV), script, *libs, "--headless", "--workers", str(workers),
        "--bench-raw", str(raw_path),
    ] + (extra or [])
    res = sh(cmd, log_path, timeout=timeout)
    res["raw"] = str(raw_path.relative_to(ROOT)) if raw_path.exists() else None
    if raw_path.exists():
        res["metrics"] = summary_metrics(raw_path)
        res["frames"] = frame_metrics(raw_path)
    return res

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--suite", choices=["quick", "full"], default="quick")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=600.0)
    args = ap.parse_args()

    env = os.environ.copy()
    env["PATH"] = os.path.expanduser("~/.cargo/bin") + os.pathsep + env.get("PATH", "")
    if not args.skip_build:
        subprocess.run(["cargo", "build", "-q", "--release", "--bin", "hivm"], cwd=ROOT, env=env, check=True)
    if not HV.exists():
        print(f"missing {HV}", file=sys.stderr)
        return 2

    outdir = RESULTS
    outdir.mkdir(parents=True, exist_ok=True)
    summary: dict = {
        "host": os.uname().nodename,
        "workers": args.workers,
        "suite": args.suite,
        "runs": {},
    }

    # Quick: semantics test (requires no assets)
    summary["runs"]["tests_runtime"] = run_vine_script(
        outdir, "tests_runtime", "vine-city/experiments/revc-perf-runtime/tests_runtime.vi",
        ["--lib", HIVM_LIB], timeout=args.timeout,
    )

    # Quick: op probe
    summary["runs"]["op_probe"] = run_vine_script(
        outdir, "op_probe", "vine-city/experiments/revc-perf-runtime/op_probe.vi",
        ["--lib", HIVM_LIB], timeout=args.timeout, workers=args.workers,
    )

    # Quick: micro phases
    summary["runs"]["micro_ops"] = run_vine_script(
        outdir, "micro_ops", "vine-city/experiments/revc-perf-runtime/micro_ops.vi",
        ["--lib", HIVM_LIB], timeout=args.timeout, workers=args.workers,
    )

    # Quick: native ceiling reference
    if shutil.which("cc"):
        c_bin = outdir / "native_ceiling"
        log = outdir / "native_ceiling_build.log"
        build = sh(["cc", "-O3", "-o", str(c_bin), str(HERE / "native_ceiling.c")], log, timeout=60)
        if build["rc"] == 0:
            run_log = outdir / "native_ceiling.log"
            p = subprocess.run([str(c_bin), "6"], cwd=ROOT, capture_output=True, text=True)
            run_log.write_text((p.stdout or "") + (p.stderr or ""))
            try:
                summary["runs"]["native_ceiling"] = json.loads(p.stdout)
            except Exception:
                summary["runs"]["native_ceiling"] = {"rc": p.returncode, "log": str(run_log.relative_to(ROOT))}
        else:
            summary["runs"]["native_ceiling_build"] = build

    if args.suite == "full":
        summary["runs"]["tests_assets"] = run_vine_script(
            outdir, "tests_assets", "vine-city/experiments/revc-slice/tests_assets.vi",
            SLICE_LIBS, timeout=args.timeout, workers=args.workers,
        )
        summary["runs"]["tests_hud"] = run_vine_script(
            outdir, "tests_hud", "vine-city/experiments/revc-slice/tests_hud.vi",
            REVC_LIBS, timeout=args.timeout, workers=args.workers,
        )
        summary["runs"]["flat320_1w"] = run_vine_script(
            outdir, "flat320_1w", "vine-city/experiments/mesh-bench-flat/main.vi",
            [
                "--lib", "vine-city/experiments/mesh-tiled/mesh_lib.vi",
                "--lib", "vine-city/experiments/mesh-bench-flat/flat_lib.vi",
                "--lib", HIVM_LIB,
            ],
            extra=["--width", "320", "--height", "240"],
            timeout=args.timeout, workers=1,
        )
        summary["runs"]["tiled320_1w"] = run_vine_script(
            outdir, "tiled320_1w", "vine-city/experiments/mesh-vine-tiled/main_ts64.vi",
            [
                "--lib", "vine-city/experiments/mesh-tiled/mesh_lib.vi",
                "--lib", "vine-city/experiments/mesh-vine-tiled/vine_tiled_lib.vi",
                "--lib", HIVM_LIB,
            ],
            extra=["--width", "320", "--height", "240"],
            timeout=args.timeout, workers=1,
        )
        summary["runs"]["tiled320_16w"] = run_vine_script(
            outdir, "tiled320_16w", "vine-city/experiments/mesh-vine-tiled/main_ts64.vi",
            [
                "--lib", "vine-city/experiments/mesh-tiled/mesh_lib.vi",
                "--lib", "vine-city/experiments/mesh-vine-tiled/vine_tiled_lib.vi",
                "--lib", HIVM_LIB,
            ],
            extra=["--width", "320", "--height", "240"],
            timeout=args.timeout, workers=16,
        )

    (outdir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
