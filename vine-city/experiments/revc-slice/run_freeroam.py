#!/usr/bin/env python3
"""Run the reVC free-roam suites + integrated free-roam scenario, then verify.

Runs all unit suites (core, script, vehicle, collision, weapon, ped, HUD,
camera, assets/IFP/TXD override, streaming) and the full-city streaming
free-roam scenario, writes
logs/PPMs/stats under out/, converts preview PNGs/contact sheet if ImageMagick
is available, and invokes verify_freeroam.py.
"""
from __future__ import annotations

import json
import shutil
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
    "--lib", "runtime_bridge=vine-city/experiments/revc-play/runtime_bridge.vi",
]

RUNS = [
    ("tests_core", "tests_core.vi", CORE_LIBS),
    ("tests_buffer", "tests_buffer.vi", CORE_LIBS),
    ("tests_script", "tests_script.vi", CORE_LIBS),
    ("tests_vehicle", "tests_vehicle.vi", CORE_LIBS),
    ("tests_collision", "tests_collision.vi", CORE_LIBS),
    ("tests_weapon", "tests_weapon.vi", CORE_LIBS),
    ("tests_ped", "tests_ped.vi", CORE_LIBS),
    ("tests_hud", "tests_hud.vi", CORE_LIBS),
    ("tests_camera", "tests_camera.vi", CORE_LIBS),
    ("tests_assets", "tests_assets.vi", SLICE_LIBS),
    ("tests_streaming", "tests_streaming.vi", SLICE_LIBS),
    ("tests_parity_modules", "tests_parity_modules.vi", CORE_LIBS),
    ("tests_parity_animation", "tests_parity_animation.vi", SLICE_LIBS),
    ("tests_runtime_integration", "tests_runtime_integration.vi", SLICE_LIBS),
    ("freeroam", "freeroam.vi", SLICE_LIBS),
]

FREEROAM_FRAMES = [
    ("freeroam_shoot", "tick 18 shoot"),
    ("freeroam_run", "tick 48 run"),
    ("freeroam_drive", "tick 120 drive/stream"),
    ("freeroam_exit", "tick 215 exit/stream"),
]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if not HV.exists():
        print(f"missing {HV}; run: cargo build -q --release --bin hivm", file=sys.stderr)
        return 2
    combined: list[str] = []
    timings: dict[str, float] = {}
    for name, script, libs in RUNS:
        cmd = [str(HV), f"vine-city/experiments/revc-slice/{script}", *libs]
        print("+", " ".join(cmd[1:]), flush=True)
        t0 = time.perf_counter()
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        elapsed = time.perf_counter() - t0
        timings[name] = round(elapsed, 3)
        log = proc.stdout + (proc.stderr or "")
        (OUT / f"{name}.log").write_text(log)
        combined.append(f"=== {name} ===\n{log}")
        tail = log.splitlines()[-8:]
        print("\n".join(tail), end="" if log.endswith("\n") else "\n")
        print(f"[{name}] elapsed={elapsed:.2f}s rc={proc.returncode}", flush=True)
        if proc.returncode != 0:
            (HERE / "freeroam_run.log").write_text("\n".join(combined))
            return proc.returncode
    (HERE / "freeroam_run.log").write_text("\n".join(combined))
    (OUT / "freeroam_timings.json").write_text(json.dumps(timings, indent=2) + "\n")

    magick = shutil.which("magick")
    if magick:
        pngs = []
        for stem, _label in FREEROAM_FRAMES:
            src, dst = OUT / f"{stem}.ppm", OUT / f"{stem}.png"
            if src.exists():
                subprocess.run([magick, str(src), str(dst)], check=True)
                pngs.append(dst)
        if pngs:
            cmd = [magick, "montage"]
            for (_stem, label), png in zip(FREEROAM_FRAMES, pngs):
                cmd += ["-label", label, str(png)]
            cmd += [
                "-tile", "2x2", "-geometry", "640x360+6+20",
                "-background", "#1a1d24", "-fill", "white", "-pointsize", "14",
                str(OUT / "freeroam_contact_sheet.png"),
            ]
            subprocess.run(cmd, check=True)
    return subprocess.run([sys.executable, str(HERE / "verify_freeroam.py")], cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
