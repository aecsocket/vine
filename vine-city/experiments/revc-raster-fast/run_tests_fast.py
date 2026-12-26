#!/usr/bin/env python3
"""Run focused fast-raster-mode semantics tests (synthetic, no assets)."""
from __future__ import annotations
import subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
cmd = [
    str(ROOT / "target/release/hivm"),
    "vine-city/experiments/revc-raster-fast/tests_fast.vi",
    "--lib", "vine-city/librw",
    "--lib", "hivm/hivm",
    "--headless",
]
proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
print(proc.stdout, end="")
if proc.returncode != 0:
    print(proc.stderr, file=sys.stderr)
    print("tests_fast.vi failed")
    sys.exit(1)
if "ALL_FAST_RASTER_TESTS ok=true" not in proc.stdout:
    print("FAST RASTER TESTS FAILED")
    sys.exit(1)
print("FAST RASTER TESTS OK")
