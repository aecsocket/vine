#!/usr/bin/env python3
"""Run librw-world experiment: synthetic unit tests, real VC data/IMG tests,
exterior scene render, then independent verification."""
from __future__ import annotations

import os
import subprocess
import sys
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
    ("render_scene", "vine-city/experiments/librw-world/render_scene.vi", COMMON),
]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if not HV.exists():
        print(f"missing {HV}; run: cargo build -q --release --bin hivm", file=sys.stderr)
        return 2
    combined: list[str] = []
    for name, script, libs in RUNS:
        cmd = [str(HV), script, *libs]
        print("+", " ".join(cmd[1:]), flush=True)
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        log = proc.stdout + (proc.stderr if proc.stderr else "")
        (OUT / f"{name}.log").write_text(log)
        combined.append(f"=== {name} ===\n{log}")
        # Show non-warning output lines.
        for line in log.splitlines():
            if line.startswith(("img_", "vc_dat", "default_dat", "ide_vc", "ipl_",
                                "world_query", "dictionary", "ALL_", "scene_render")):
                print(line)
        if proc.returncode != 0:
            print(f"run.py: {name} exited {proc.returncode}", file=sys.stderr)
            sys.stderr.write(log)
            (HERE / "run.log").write_text("\n".join(combined))
            return proc.returncode
    (HERE / "run.log").write_text("\n".join(combined))
    return subprocess.run(
        [sys.executable, str(HERE / "verify.py")], cwd=ROOT
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
