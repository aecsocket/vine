#!/usr/bin/env python3
"""Run the Vine librw world/camera/light/animation/plugin test suite.

Usage:
  python3 vine-city/experiments/librw-plugins/run.py
  python3 vine-city/experiments/librw-plugins/run.py --bin /path/to/hivm
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MAIN = HERE / "main.vi"


def resolve_bin(explicit: str | None) -> Path:
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    if os.environ.get("HIVM_BIN"):
        candidates.append(Path(os.environ["HIVM_BIN"]))
    candidates.append(ROOT / "target/release/hivm")
    for c in candidates:
        if c.exists():
            return c
    env = os.environ.copy()
    env["PATH"] = os.path.expanduser("~/.cargo/bin") + os.pathsep + env.get("PATH", "")
    subprocess.run(["cargo", "build", "-q", "--release", "--bin", "hivm"], cwd=ROOT, env=env, check=True)
    return ROOT / "target/release/hivm"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", help="path to hivm executable")
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args()
    hivm = resolve_bin(args.bin)
    cmd = [
        str(hivm),
        str(MAIN),
        "--lib", str(ROOT / "hivm/hivm"),
        "--lib", str(ROOT / "vine-city/librw"),
        "--headless",
        "--workers", str(args.workers),
    ]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    passes = len(re.findall(r"^PASS ", proc.stdout, re.M))
    fails = len(re.findall(r"^FAIL ", proc.stdout, re.M))
    ok = proc.returncode == 0 and fails == 0 and f"fails=0" in proc.stdout
    print(f"summary: {passes} passed, {fails} failed, returncode={proc.returncode}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
