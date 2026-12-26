#!/usr/bin/env python3
"""Run arithmetic runtime / fusion benchmarks and write a small summary.

Quick suite (default):
  - fuse_bench.vi (fused chains vs unfused, per-phase ms/interactions/ext/heap)
  - micro_ops.vi (existing runtime microbenchmark)
  - op_probe.vi (per-iteration op probe)

Full suite (`--suite all`) adds:
  - tests_assets.vi, tests_hud.vi (deterministic outputs checked)
  - mesh-bench-flat 320x240 1 worker
  - mesh-vine-tiled (64x64) 320x240 1 worker

Variants:
  - `fused`:   target/release/hivm (fusion + direct builtin fast path enabled)
  - `unfused`: target/release/hivm --no-fuse-alu (direct builtin fast path only)
  - `baseline`: optional --baseline-bin path from commit 1d3f7daa (neither)

Example:
  cargo build --release --bin hivm
  python3 vine-city/experiments/revc-perf-arith/run_arith_bench.py \
    --reps 3 --suite all [--baseline-bin /path/to/hivm]
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RESULTS = HERE / "results"
HV = ROOT / "target/release/hivm"
RAWTMP = Path("/tmp/opencode")
RAWTMP.mkdir(parents=True, exist_ok=True)

QUICK = [
    (
        "fuse_bench",
        "vine-city/experiments/revc-perf-arith/fuse_bench.vi",
        ["--lib", "hivm/hivm"],
    ),
    (
        "micro_ops",
        "vine-city/experiments/revc-perf-runtime/micro_ops.vi",
        ["--lib", "hivm/hivm"],
    ),
    (
        "op_probe",
        "vine-city/experiments/revc-perf-runtime/op_probe.vi",
        ["--lib", "hivm/hivm"],
    ),
]

REAL = [
    (
        "tests_assets",
        "vine-city/experiments/revc-slice/tests_assets.vi",
        [
            "--lib",
            "vine-city/revc",
            "--lib",
            "vine-city/librw",
            "--lib",
            "hivm/hivm",
            "--lib",
            "vine-city/kernel",
            "--lib",
            "provider=vine-city/experiments/librw-world/asset_source.vi",
        ],
        [],
    ),
    (
        "tests_hud",
        "vine-city/experiments/revc-slice/tests_hud.vi",
        ["--lib", "vine-city/revc", "--lib", "vine-city/librw", "--lib", "hivm/hivm"],
        [],
    ),
    (
        "flat320_1w",
        "vine-city/experiments/mesh-bench-flat/main.vi",
        [
            "--lib",
            "vine-city/experiments/mesh-tiled/mesh_lib.vi",
            "--lib",
            "vine-city/experiments/mesh-bench-flat/flat_lib.vi",
            "--lib",
            "hivm/hivm",
        ],
        ["--width", "320", "--height", "240"],
    ),
    (
        "tiled320_1w",
        "vine-city/experiments/mesh-vine-tiled/main_ts64.vi",
        [
            "--lib",
            "vine-city/experiments/mesh-tiled/mesh_lib.vi",
            "--lib",
            "vine-city/experiments/mesh-vine-tiled/vine_tiled_lib.vi",
            "--lib",
            "hivm/hivm",
        ],
        ["--width", "320", "--height", "240"],
    ),
]


def run_one(name: str, script: str, libs: list[str], extra: list[str], variant: str,
            binpath: Path, flags: list[str], rep: int) -> dict:
    raw = RAWTMP / f"arith_{name}_{variant}_{rep}.json"
    log = RAWTMP / f"arith_{name}_{variant}_{rep}.log"
    cmd = [
        str(binpath), script, *libs, *extra, "--headless", "--workers", "1",
        *flags, "--bench-raw", str(raw),
    ]
    start = time.perf_counter()
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=600)
    wall = time.perf_counter() - start
    log.write_text((proc.stdout or "") + (proc.stderr or ""))
    if proc.returncode != 0:
        raise SystemExit(f"{name}/{variant} failed rc={proc.returncode}; see {log}")
    d = json.loads(raw.read_text())
    return {
        "cmd": " ".join(str(c) for c in cmd),
        "wall_s": wall,
        "log": str(log),
        "compile_ms": d.get("setup_or_compile_ms"),
        "normalize_wall_ms": d.get("normalize_wall_ms"),
        "process_wall_ms": d.get("process_wall_ms"),
        "interactions": d["interactions_total"],
        "extrinsic": d["extrinsic_interactions"],
        "heap_peak_bytes": d["heap_peak_bytes"],
        "heap_allocated_words": d["heap_allocated_words"],
        "frames": [
            {
                "frame": e["frame"],
                "render_ms": e["render_ms"],
                "interactions": e.get("interactions"),
                "extrinsic": e.get("extrinsic"),
            }
            for e in d["frame_durations_ms"]
        ],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--suite", choices=["quick", "all"], default="quick")
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--baseline-bin", type=Path)
    args = ap.parse_args()

    env = os.environ.copy()
    env["PATH"] = os.path.expanduser("~/.cargo/bin") + os.pathsep + env.get("PATH", "")
    if not args.skip_build:
        subprocess.run(["cargo", "build", "-q", "--release", "--bin", "hivm"], cwd=ROOT, env=env, check=True)
    if not HV.exists():
        print(f"missing {HV}", file=sys.stderr)
        return 2

    variants: dict[str, tuple[Path, list[str]]] = {
        "unfused": (HV, ["--no-fuse-alu"]),
        "fused": (HV, []),
    }
    if args.baseline_bin:
        variants = {"baseline": (args.baseline_bin, []), **variants}

    workloads = list(QUICK)
    if args.suite == "all":
        workloads += [(n, s, l, e) for (n, s, l, e) in REAL]

    summary: dict = {
        "host": os.uname().nodename,
        "reps": args.reps,
        "suite": args.suite,
        "nproc": os.cpu_count(),
        "runs": {},
    }
    for entry in workloads:
        if len(entry) == 3:
            name, script, libs = entry
            extra: list[str] = []
        else:
            name, script, libs, extra = entry
        summary["runs"][name] = {}
        for variant, (binpath, flags) in variants.items():
            records = [
                run_one(name, script, libs, extra, variant, binpath, flags, rep)
                for rep in range(args.reps)
            ]
            # Deterministic counters checked across reps; timings summarized as median.
            first = records[0]
            counters = {
                "interactions": first["interactions"],
                "extrinsic": first["extrinsic"],
                "heap_peak_bytes": first["heap_peak_bytes"],
                "heap_allocated_words": first["heap_allocated_words"],
            }
            for r in records[1:]:
                if any(r[k] != counters[k] for k in counters):
                    raise SystemExit(f"non-deterministic counters in {name}/{variant}")
            frame_ms = {}
            for fr in range(len(first["frames"])):
                vals = [r["frames"][fr]["render_ms"] for r in records]
                frame_ms[first["frames"][fr]["frame"]] = round(statistics.median(vals), 3)
            norm_ms = round(statistics.median([r["normalize_wall_ms"] for r in records]), 3)
            wall_s = round(statistics.median([r["wall_s"] for r in records]), 3)
            summary["runs"][name][variant] = {
                "cmd": first["cmd"],
                "median_normalize_wall_ms": norm_ms,
                "median_wall_s": wall_s,
                "frame_render_ms_median": frame_ms,
                "frames_meta": [
                    {
                        "frame": f["frame"],
                        "interactions": f["interactions"],
                        "extrinsic": f["extrinsic"],
                    }
                    for f in first["frames"]
                ],
                **counters,
            }
            print(f"{name:16} {variant:8} wall={wall_s:7.3f}s norm={norm_ms:9.2f}ms "
                  f"inter={counters['interactions']} ext={counters['extrinsic']} "
                  f"heap_peak={counters['heap_peak_bytes']} alloc={counters['heap_allocated_words']}")

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / "arith_summary.json"
    out.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
