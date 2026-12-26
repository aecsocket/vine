#!/usr/bin/env python3
"""Run the canonical 192x144 Vine City benchmark through the Vine RenderWare
Device and write bench/bench.json + bench/out.ppm (verified by check_output.py)."""
from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BENCH = HERE / "bench"
OUT = BENCH / "out.ppm"
RAW = BENCH / "raw.json"


def find_testbench_file(name: str) -> Path | None:
    env = os.environ.get("VINE_CITY_TESTBENCH")
    candidates = []
    if env:
        candidates.append(Path(env) / name)
    candidates += [
        ROOT / "vine-city/testbench" / name,
        ROOT.parent / "vine-city/testbench" / name,
        ROOT / "vendor/vine-city/testbench" / name,
        Path("/var/home/boris/Projects/vine/vine-city/testbench") / name,
    ]
    # Also look for sibling worktrees of the same repo.
    try:
        base = ROOT.parent
        if base.is_dir():
            for p in base.glob("*/vine-city/testbench/" + name):
                candidates.append(p)
    except Exception:
        pass
    for p in candidates:
        if p.exists():
            return p
    return None


def main() -> int:
    BENCH.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PATH"] = os.path.expanduser("~/.cargo/bin") + os.pathsep + env.get("PATH", "")
    workers = os.environ.get("WORKERS", "16")
    cmd = [
        "./target/release/hivm",
        "vine-city/experiments/librw-render/main.vi",
        "--lib", "vine-city/librw",
        "--lib", "scene=vine-city/experiments/librw-render/scene.vi",
        "--lib", "hivm/hivm",
        "--headless",
        "--width", "192",
        "--height", "144",
        "--workers", workers,
        "--bench-raw", "vine-city/experiments/librw-render/bench/raw.json",
    ]
    start = time.perf_counter()
    proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    wall_ms = (time.perf_counter() - start) * 1000.0
    sys.stdout.write(proc.stdout)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        print("benchmark failed", file=sys.stderr)
        return 1
    raw = json.loads(RAW.read_text())
    durations = [float(e["render_ms"]) for e in raw["frame_durations_ms"]]
    if len(durations) != 5:
        print(f"expected 5 timed frames, got {len(durations)}", file=sys.stderr)
        return 1
    checker = find_testbench_file("check_output.py")
    golden = find_testbench_file("golden.ppm")
    verification = {"available": False}
    ok = True
    if checker and golden:
        chk = subprocess.run(
            [sys.executable, str(checker), str(OUT), "--golden", str(golden), "--json"],
            cwd=ROOT, capture_output=True, text=True,
        )
        try:
            verification = json.loads(chk.stdout)
        except json.JSONDecodeError:
            verification = {"available": True, "raw_stdout": chk.stdout, "raw_stderr": chk.stderr}
        verification["available"] = True
        verification["checker"] = str(checker)
        verification["ok"] = chk.returncode == 0 and bool(verification.get("ok", False))
        ok = verification["ok"]
    else:
        verification = {
            "available": False,
            "note": "vine-city/testbench/check_output.py + golden.ppm not found; "
                    "set VINE_CITY_TESTBENCH or run on a branch with testbench.",
        }
    stats_line = [l for l in proc.stdout.splitlines() if l.startswith("canonical:")][-1]
    bench = {
        "implementation": "librw-render (Vine RenderWare Device/software backend)",
        "resolution": [192, 144],
        "scene": "vine-city-bench-v1",
        "frames": 5,
        "warmup_frames": 1,
        "workers": int(workers),
        "render_ms_per_frame": [round(x, 4) for x in durations],
        "render_ms_median": round(statistics.median(durations), 4),
        "render_ms_mean": round(statistics.mean(durations), 4),
        "render_ms_total_timed": round(sum(durations), 4),
        "total_wall_ms": round(wall_ms, 3),
        "setup_or_compile_ms": round(raw.get("setup_or_compile_ms") or 0.0, 3),
        "interactions_total": raw.get("interactions_total"),
        "extrinsic_interactions": raw.get("extrinsic_interactions"),
        "heap_peak_bytes": raw.get("heap_peak_bytes"),
        "impl_stats": {
            "stats_line": stats_line,
            "tris_per_frame": 18,
            "stats_are_6_frames": True,
            "workers_spawned": raw.get("workers_spawned"),
            "workers_used": raw.get("workers_used"),
            "heap_allocated_words": raw.get("heap_allocated_words"),
            "heap_freed_words": raw.get("heap_freed_words"),
            "normalize_wall_ms": round(raw.get("normalize_wall_ms") or 0.0, 3),
            "interactions_note": "interactions_total/extrinsic_interactions cover all 6 frames (warm-up + 5 timed)",
        },
        "verification": verification,
        "command": " ".join(cmd),
        "notes": "Canonical scene rendered in Vine by librw/render Device; 1 warm-up + 5 timed frames, "
                 "render_ms excludes final PPM export; total_wall_ms is the full hivm process wall time. "
                 "stats_line accumulates over all 6 frames. Run with --workers 16.",
    }
    (BENCH / "bench.json").write_text(json.dumps(bench, indent=2) + "\n")
    print(f"bench median={bench['render_ms_median']} ms/frame total_timed={bench['render_ms_total_timed']} ms "
          f"interactions={bench['interactions_total']} heap={bench['heap_peak_bytes']} bytes "
          f"verification={verification.get('ok')}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
