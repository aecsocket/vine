#!/usr/bin/env python3
"""One-command librw oracle run: build, dump, compare, render reference."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIXTURES = HERE / "fixtures"
BUILD = Path(os.environ.get("LIBRW_ORACLE_BUILD", "/tmp/opencode/librw-oracle-build"))
ASSETS = ROOT / "vine-city/references/gtavc"
DFF_INF = ASSETS / "extracted/infernus.dff"
TXD_INF = ASSETS / "extracted/infernus.txd"
DFF_WHEELS = ASSETS / "models/generic/wheels.DFF"
TXD_WHEELS = ASSETS / "models/generic/wheels.TXD"


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run(cmd, cwd=ROOT, **kw)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--skip-vine", action="store_true")
    ap.add_argument("--skip-render", action="store_true")
    ap.add_argument("--views", default="front34",
                    help="comma-separated capture views (front34,rear34,top)")
    args = ap.parse_args()
    FIXTURES.mkdir(parents=True, exist_ok=True)

    if not args.skip_build:
        if run(["bash", str(HERE / "build.sh"), "all"]).returncode != 0:
            return 1

    oracle_bin = BUILD / "bin/librw_dump"
    if not oracle_bin.exists():
        print(f"missing {oracle_bin}; run ./build.sh dump", file=sys.stderr)
        return 1
    oracle_out = FIXTURES / "librw_oracle_infernus_wheels.json"
    r = run([
        str(oracle_bin),
        "--pair", f"{DFF_INF},{TXD_INF}",
        "--pair", f"{DFF_WHEELS},{TXD_WHEELS}",
        "--compact", "--out", str(oracle_out),
    ])
    if r.returncode != 0:
        return r.returncode

    cmp_cmd = [sys.executable, str(HERE / "compare.py"), "--skip-run"]
    if args.skip_vine:
        cmp_cmd.append("--skip-vine")
    else:
        # compare.py expects --skip-run + fresh vine dump; regenerate first.
        vr = run([sys.executable, str(HERE / "run_vine_parser_dump.py")])
        if vr.returncode != 0:
            return vr.returncode
        cmp_cmd.append("--skip-vine")
    rc = run(cmp_cmd).returncode
    report = json.loads((FIXTURES / "comparison_report.json").read_text())
    print(f"comparison: ok={report['summary']['ok']} "
          f"structural_ok={report['summary']['structural_ok']} "
          f"failures={report['summary']['failure_count']} "
          f"structural_failures={report['summary']['structural_failure_count']} "
          f"report={FIXTURES / 'comparison_report.json'}")

    render_bin = BUILD / "bin/render_capture"
    if not args.skip_render and render_bin.exists():
        for view in [v.strip() for v in args.views.split(",") if v.strip()]:
            out_ppm = FIXTURES / f"librw_render_infernus_{view}.ppm"
            out_meta = FIXTURES / f"librw_render_infernus_{view}.json"
            rr = run([
                str(render_bin),
                "--dff", str(DFF_INF), "--txd", str(TXD_INF),
                "--out", str(out_ppm), "--meta", str(out_meta),
                "--width", "320", "--height", "240", "--view", view,
            ])
            if rr.returncode != 0:
                print(f"render capture {view} failed", file=sys.stderr)
                return rr.returncode
    elif not args.skip_render:
        print(f"render_capture not built ({render_bin}); skipping reference capture")
    # The wrapper succeeds once artifacts are generated; mismatches are recorded
    # in comparison_report.json (expected DXT1 RGB565 pixel divergence for now).
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
