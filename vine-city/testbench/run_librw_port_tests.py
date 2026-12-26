#!/usr/bin/env python3
"""Run all Vine librw-port subsystem test/verification entrypoints.

This is the integration regression gate for the port.  It invokes each
subsystem's own runner, captures exit codes and summaries, and writes
`librw_port_test_report.json` next to this script.
"""
from __future__ import annotations
import json, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / "librw_port_test_report.json"

TESTS = [
    ("core", ["python3", "vine-city/experiments/librw-port/run.py"]),
    ("core2", ["python3", "vine-city/experiments/librw-core2/run.py"]),
    ("core3", ["python3", "vine-city/experiments/librw-core3/run.py"]),
    ("wire", ["python3", "vine-city/experiments/librw-wire/run.py"]),
    ("scene", ["python3", "vine-city/experiments/librw-scene/run.py"]),
    ("render", ["python3", "vine-city/experiments/librw-render/run_tests.py"]),
    ("render2", ["python3", "vine-city/experiments/librw-render2/run_tests.py"]),
    ("plugins", ["python3", "vine-city/experiments/librw-plugins/run.py"]),
    ("caps", ["bash", "vine-city/experiments/librw-caps/run_tests.sh"]),
    ("caps_scene", ["python3", "vine-city/experiments/librw-caps-scene/run_tests.py", "--workers", "16"]),
    ("engine", ["python3", "vine-city/experiments/librw-engine/run_tests.py"]),
    ("world", ["python3", "vine-city/experiments/librw-world/run.py"]),
    ("oracle_data", ["python3", "vine-city/testbench/librw/run_parity.py", "--skip-build", "--skip-corpus", "--skip-render", "--report", "/tmp/opencode/librw-port-gate-oracle-data.json"]),
    ("oracle_scene", ["python3", "vine-city/testbench/librw/run_scene_parity.py", "--runs", "2", "--report", "/tmp/opencode/librw-port-gate-scene.json", "--out-dir", "/tmp/opencode/librw-port-gate-scene-out"]),
    ("canonical_bench", ["python3", "vine-city/experiments/librw-render/run_bench.py"]),
]


def main() -> int:
    rows = []
    ok = True
    for name, cmd in TESTS:
        start = time.monotonic()
        p = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
        elapsed = time.monotonic() - start
        tail = "\n".join((p.stdout + p.stderr).splitlines()[-12:])
        passed = p.returncode == 0
        ok &= passed
        rows.append({
            "name": name,
            "command": " ".join(cmd),
            "returncode": p.returncode,
            "passed": passed,
            "elapsed_s": round(elapsed, 2),
            "tail": tail,
        })
        print(f"{'PASS' if passed else 'FAIL'} {name} ({elapsed:.2f}s) rc={p.returncode}")
        if not passed:
            print(tail)
    report = {"ok": ok, "tests": rows}
    OUT.write_text(json.dumps(report, indent=2) + "\n")
    print(f"wrote {OUT} ok={ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
