#!/usr/bin/env python3
"""Launch the interactive reVC play scenario with the native HIVM backend.

Opens a real minifb window (default 320x180 internal framebuffer scaled 2x), polls
real keyboard/mouse events into the HIVM Input capabilities, and runs the
full-city free-roam slice (player on foot + Infernus, collision, streaming,
chase/aim camera, HUD).

Controls:
  W/A/S/D or arrows + mouse  move / steer / look
  F or Enter                 enter / exit the Infernus (when near it)
  Left mouse                 fire (on foot)
  Right mouse                aim (on foot)
  Shift                      run
  Space                      handbrake (vehicle) / jump (on foot)
  Q / E                      previous / next weapon
  R                          reload
  Escape                     close window / quit
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HV = ROOT / "target/release/hivm"

BASE_ARGS = [
    "vine-city/experiments/revc-play/play.vi",
    "--lib", "vine-city/revc",
    "--lib", "vine-city/librw",
    "--lib", "hivm/hivm",
    "--lib", "vine-city/kernel",
    "--lib", "provider=vine-city/experiments/librw-world/asset_source.vi",
    "--lib", "native_backend=vine-city/experiments/revc-render-backend/native_backend",
    "--lib", "backend_select=vine-city/experiments/revc-render-backend/select_native.vi",
    "--lib", "play_input=vine-city/experiments/revc-play/play_input.vi",
    "--lib", "spawn_presets=vine-city/experiments/revc-play/spawn_presets.vi",
    "--lib", "runtime_bridge=vine-city/experiments/revc-play/runtime_bridge.vi",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--headless", action="store_true", help="run without a window (smoke test)")
    ap.add_argument("--max-presents", type=int, default=0, help="stop after N frames (0 = unlimited)")
    ap.add_argument("--width", type=int, default=320, help="framebuffer/game resolution width")
    ap.add_argument("--height", type=int, default=180, help="framebuffer/game resolution height")
    ap.add_argument("--scale", type=int, default=2, help="window scale for framebuffer")
    ap.add_argument("--borderless", action="store_true", help="use a borderless window")
    ap.add_argument("--title", default="Vine City", help="window title")
    ap.add_argument("--screenshot", help="optional frame screenshot prefix/path for headless runs")
    ap.add_argument("--no-loading-screen", action="store_true", help="disable the host loading screen before first frame")
    ap.add_argument("--loading-message", help="custom message shown on the loading screen")
    ap.add_argument(
        "--spawn", choices=["ocean-beach", "littleha"], default=None,
        help="spawn preset (default: ocean-beach)",
    )
    ap.add_argument(
        "--quick-launch", nargs="?", const="ocean-beach",
        choices=["ocean-beach", "littleha"], default=None,
        help="quick-launch preset bypassing menus (default: ocean-beach)",
    )
    args, extra = ap.parse_known_args()
    if not HV.exists():
        print(f"missing {HV}; run: cargo build --release --bin hivm", file=sys.stderr)
        return 2
    if args.spawn is not None and args.quick_launch is not None and args.spawn != args.quick_launch:
        ap.error("--spawn and --quick-launch disagree")
    spawn = args.quick_launch if args.quick_launch is not None else args.spawn
    if spawn is None:
        spawn = "ocean-beach"
    cmd = [
        str(HV), *BASE_ARGS,
        "--width", str(args.width), "--height", str(args.height),
        "--title", args.title,
    ]
    if args.headless:
        cmd += ["--headless"]
        if args.screenshot:
            cmd += ["--screenshot", args.screenshot]
    else:
        cmd += ["--scale", str(args.scale)]
        if not args.borderless:
            cmd += ["--windowed"]
        if args.no_loading_screen:
            cmd += ["--no-loading-screen"]
        if args.loading_message:
            cmd += ["--loading-message", args.loading_message]
    if args.max_presents > 0:
        cmd += ["--max-presents", str(args.max_presents)]
    cmd += ["--", "--spawn", spawn, *extra]
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
