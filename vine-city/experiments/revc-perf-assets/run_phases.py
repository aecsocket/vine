#!/usr/bin/env python3
"""Phase timing benchmark runner for full-city load/stream/scene setup.

Runs a Vine benchmark emitting PHASE markers and attributes wall time between
consecutive markers (captured line-by-line from the child process).
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HV = ROOT / "target/release/hivm"

DEFAULT_LIBS = [
    "--lib", "vine-city/revc",
    "--lib", "vine-city/librw",
    "--lib", "hivm/hivm",
    "--lib", "vine-city/kernel",
    "--lib", "provider=vine-city/experiments/revc-perf-assets/asset_source.vi",
    "--headless",
]


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = [a for a in sys.argv[1:] if a.startswith("--")]
    script = args[0] if args else str(HERE / "bench_phases.vi")
    use_std = "--std-provider" in flags
    use_baseline = "--baseline-libs" in flags
    libs = list(DEFAULT_LIBS)
    if use_std:
        libs = [
            "--lib", "vine-city/revc",
            "--lib", "vine-city/librw",
            "--lib", "hivm/hivm",
            "--lib", "vine-city/kernel",
            "--lib", "provider=vine-city/experiments/librw-world/asset_source.vi",
            "--headless",
        ]
    if use_baseline:
        base = "/tmp/opencode/assets_baseline"
        libs = [
            "--lib", f"{base}/vine-city/revc",
            "--lib", f"{base}/vine-city/librw",
            "--lib", "hivm/hivm",
            "--lib", "vine-city/kernel",
            "--lib", "provider=vine-city/experiments/librw-world/asset_source.vi",
            "--headless",
        ]
    cmd = [str(HV), script, *libs]
    print("+ " + " ".join(cmd[1:]), flush=True)
    proc = subprocess.Popen(
        cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1,
    )
    sums: dict[str, float] = defaultdict(float)
    counts: dict[str, int] = defaultdict(int)
    prev = time.perf_counter()
    start = prev
    marker = "start"
    log_lines: list[str] = []
    assert proc.stdout is not None
    for line in proc.stdout:
        s = line.strip()
        if s.startswith("PHASE "):
            now = time.perf_counter()
            dt = now - prev
            prev = now
            name = s.split()[1]
            sums[name] += dt
            counts[name] += 1
            marker = name
            log_lines.append("PHASE " + name)
        else:
            log_lines.append(s)
            if s:
                print(s)
    now = time.perf_counter()
    sums[marker] += now - prev
    counts["after_last_marker"] += 1
    rc = proc.wait()
    total = now - start
    print("\n--- phase breakdown (wall seconds between markers) ---")
    for k, v in sums.items():
        print(f"{k:24s} {v:9.3f}s  n={counts[k]}")
    print(f"{'TOTAL':24s} {total:9.3f}s")
    out = HERE / "out"
    out.mkdir(exist_ok=True)
    (out / "phases_last.json").write_text(json.dumps({
        "script": script,
        "cmd": cmd,
        "rc": rc,
        "total": round(total, 3),
        "phases": {k: round(v, 3) for k, v in sums.items()},
        "counts": dict(counts),
        "log": log_lines,
    }, indent=2) + "\n")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
