#!/usr/bin/env python3
"""Run the librw-scene experiment: scene/mip tests, multi-asset smoke,
Infernus+wheels 320x240 renders, then independent verification."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out"
HV = ROOT / "target/release/hivm"

RUNS = [
    ("tests", "vine-city/experiments/librw-scene/tests.vi"),
    ("infernus", "vine-city/experiments/librw-scene/infernus.vi"),
    ("smoke", "vine-city/experiments/librw-scene/smoke.vi"),
    ("per_material", "vine-city/experiments/librw-scene/per_material.vi"),
    ("plugins_synth", "vine-city/experiments/librw-scene/plugins_synth.vi"),
    ("skin", "vine-city/experiments/librw-scene/skin.vi"),
]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if not HV.exists():
        print(f"missing {HV}; run: cargo build -q --release --bin hivm", file=sys.stderr)
        return 2
    combined = []
    for name, script in RUNS:
        cmd = [
            str(HV), script,
            "--lib", "vine-city/librw",
            "--lib", "hivm/hivm",
            "--headless",
        ]
        print("+", " ".join(cmd[1:]), flush=True)
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        log = proc.stdout + (proc.stderr if proc.stderr else "")
        (OUT / f"{name}.log").write_text(log)
        combined.append(f"=== {name} ===\n{log}")
        sys.stdout.write(log)
        if proc.returncode != 0:
            print(f"run.py: {name} exited {proc.returncode}", file=sys.stderr)
            (HERE / "run.log").write_text("\n".join(combined))
            return proc.returncode
    (HERE / "run.log").write_text("\n".join(combined))
    return subprocess.run(
        [sys.executable, str(HERE / "verify.py")], cwd=ROOT
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
