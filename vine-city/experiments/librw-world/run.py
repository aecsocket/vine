#!/usr/bin/env python3
"""Run librw-world experiment: synthetic unit tests, real VC data/IMG tests,
geometry-sharing benchmark, larger exterior sector render, then independent
verification.  Records host wall timings (read from stage markers on the
render script's stdout) into out/timings.json and out/scene_stats.json."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out"
HV = ROOT / "target/release/hivm"

COMMON = [
    "--lib", "vine-city/librw",
    "--lib", "hivm/hivm",
    "--lib", "vine-city/kernel",
    "--lib", "provider=vine-city/experiments/librw-world/asset_source.vi",
    "--headless",
]
RUNS = [
    ("tests", "vine-city/experiments/librw-world/tests.vi",
     ["--lib", "vine-city/librw", "--lib", "hivm/hivm", "--headless"]),
    ("parse_vc", "vine-city/experiments/librw-world/parse_vc.vi", COMMON),
    ("bench_world", "vine-city/experiments/librw-world/bench_world.vi", COMMON),
    ("render_scene", "vine-city/experiments/librw-world/render_scene.vi", COMMON),
]


def run_timed(name: str, script: str, libs: list[str]):
    cmd = [str(HV), script, *libs]
    print("+", " ".join(cmd[1:]), flush=True)
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1,
    )
    lines: list[str] = []
    marks: dict[str, float] = {}
    assert proc.stdout is not None
    for line in proc.stdout:
        now = time.perf_counter()
        lines.append(line)
        if line.startswith("stage_pre_render"):
            marks["pre_render"] = now - t0
        if line.startswith("stage_post_render"):
            marks["post_render"] = now - t0
    proc.wait()
    elapsed = time.perf_counter() - t0
    log = "".join(lines)
    timing = {"wall_seconds": round(elapsed, 3)}
    if "pre_render" in marks:
        timing["load_seconds"] = round(marks["pre_render"], 3)
    if "pre_render" in marks and "post_render" in marks:
        timing["render_seconds"] = round(marks["post_render"] - marks["pre_render"], 3)
    return proc.returncode, log, timing


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if not HV.exists():
        print(f"missing {HV}; run: cargo build -q --release --bin hivm", file=sys.stderr)
        return 2
    combined: list[str] = []
    timings: dict[str, dict[str, float]] = {}
    for name, script, libs in RUNS:
        rc, log, timing = run_timed(name, script, libs)
        (OUT / f"{name}.log").write_text(log)
        timings[name] = timing
        combined.append(f"=== {name} ===\n{log}")
        for line in log.splitlines():
            if line.startswith(("img_", "vc_dat", "default_dat", "ide_vc", "ipl_",
                                "world_query", "dictionary", "ALL_", "scene_render",
                                "stage_", "bench_", "world_cull")):
                print(line)
        if rc != 0:
            print(f"run.py: {name} exited {rc}", file=sys.stderr)
            sys.stderr.write(log)
            (HERE / "run.log").write_text("\n".join(combined))
            (OUT / "timings.json").write_text(json.dumps(timings, indent=2))
            return rc
    (OUT / "timings.json").write_text(json.dumps(timings, indent=2))
    (HERE / "run.log").write_text("\n".join(combined))
    # Attach host-measured timing to the Vine-produced scene stats JSON.
    stats_path = OUT / "scene_stats.json"
    if stats_path.exists() and "render_scene" in timings:
        stats = json.loads(stats_path.read_text())
        stats["timing"] = timings["render_scene"]
        stats_path.write_text(json.dumps(stats, separators=(",", ":")))
    return subprocess.run(
        [sys.executable, str(HERE / "verify.py")], cwd=ROOT
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
