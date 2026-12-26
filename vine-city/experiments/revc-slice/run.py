#!/usr/bin/env python3
"""Run the reVC V0 vertical-slice tests and slice scenario, then verify.

Runs core, script, vehicle unit suites, then the integrated Littleha drive
slice (real VC world + Infernus scene + deterministic tick + rendered frames),
writes logs under out/, and invokes verify.py.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out"
HV = ROOT / "target/release/hivm"

CORE_LIBS = [
    "--lib", "vine-city/revc",
    "--lib", "vine-city/librw",
    "--lib", "hivm/hivm",
    "--headless",
]
SLICE_LIBS = CORE_LIBS + [
    "--lib", "vine-city/kernel",
    "--lib", "provider=vine-city/experiments/librw-world/asset_source.vi",
    "--lib", "backend_select=vine-city/experiments/revc-render-backend/select_vine.vi",
]

RUNS = [
    ("tests_core", "vine-city/experiments/revc-slice/tests_core.vi", CORE_LIBS),
    ("tests_script", "vine-city/experiments/revc-slice/tests_script.vi", CORE_LIBS),
    ("tests_vehicle", "vine-city/experiments/revc-slice/tests_vehicle.vi", CORE_LIBS),
    ("slice", "vine-city/experiments/revc-slice/slice.vi", SLICE_LIBS),
]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if not HV.exists():
        print(f"missing {HV}; run: cargo build -q --release --bin hivm", file=sys.stderr)
        return 2
    combined: list[str] = []
    timings: dict[str, float] = {}
    for name, script, libs in RUNS:
        cmd = [str(HV), script, *libs]
        print("+", " ".join(cmd[1:]), flush=True)
        t0 = time.perf_counter()
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        elapsed = time.perf_counter() - t0
        timings[name] = round(elapsed, 3)
        log = proc.stdout + (proc.stderr or "")
        (OUT / f"{name}.log").write_text(log)
        combined.append(f"=== {name} ===\n{log}")
        print(log, end="" if log.endswith("\n") else "\n")
        print(f"[{name}] elapsed={elapsed:.2f}s rc={proc.returncode}", flush=True)
        if proc.returncode != 0:
            (HERE / "run.log").write_text("\n".join(combined))
            return proc.returncode
    (HERE / "run.log").write_text("\n".join(combined))
    import json
    (OUT / "timings.json").write_text(json.dumps(timings, indent=2) + "\n")
    # Optional preview images for humans (verification only needs PPMs).
    import shutil
    magick = shutil.which("magick")
    if magick:
        pngs = []
        for name in ("slice_tick_000", "slice_tick_060", "slice_tick_120"):
            src, dst = OUT / f"{name}.ppm", OUT / f"{name}.png"
            subprocess.run([magick, str(src), str(dst)], check=True)
            pngs.append(dst)
        labels = ["tick 0", "tick 60", "tick 120"]
        cmd = [magick, "montage"]
        for label, png in zip(labels, pngs):
            cmd += ["-label", label, str(png)]
        cmd += [
            "-tile", "3x1", "-geometry", "480x270+4+18",
            "-background", "#1a1d24", "-fill", "white", "-pointsize", "14",
            str(OUT / "slice_contact_sheet.png"),
        ]
        subprocess.run(cmd, check=True)
    return subprocess.run([sys.executable, str(HERE / "verify.py")], cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
