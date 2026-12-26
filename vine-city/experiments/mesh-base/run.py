#!/usr/bin/env python3
"""Reproduce the mesh-base run and verification.

Usage: python3 vine-city/experiments/mesh-base/run.py
Builds nothing; expects ./target/release/hivm to exist (cargo build -q --release --bin hivm).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def main():
    (HERE / "screenshots").mkdir(exist_ok=True)
    (HERE / "textures").mkdir(exist_ok=True)
    hivm = ROOT / "target/release/hivm"
    if not hivm.exists():
        print(f"missing {hivm}; run: cargo build -q --release --bin hivm", file=sys.stderr)
        return 2
    cmd = [
        str(hivm),
        "vine-city/experiments/mesh-base/main.vi",
        "--lib", "vine-city/experiments/mesh-base/mesh_lib.vi",
        "--lib", "hivm/hivm",
        "--headless",
        "--width", "320",
        "--height", "240",
        "--screenshot", "vine-city/experiments/mesh-base/screenshots/hero.tga",
    ]
    print("+", " ".join(cmd[1:]), flush=True)
    with open(HERE / "run.log", "w") as log:
        proc = subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    if proc.returncode != 0:
        print((HERE / "run.log").read_text(), file=sys.stderr)
        return proc.returncode
    lines = (HERE / "run.log").read_text().splitlines()
    for line in lines:
        if line.startswith(("view ", "present:", "txd:", "dff:")):
            print(line)
    return subprocess.run([sys.executable, str(HERE / "verify.py")], cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
