#!/usr/bin/env python3
"""Run the Vine librw core/data test + independent verification."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import fixtures  # noqa: E402


def main():
    fixtures.write_all_with_txd()
    hivm = ROOT / "target/release/hivm"
    if not hivm.exists():
        print(f"missing {hivm}; run: cargo build -q --release --bin hivm", file=sys.stderr)
        return 2
    cmd = [
        str(hivm),
        "vine-city/experiments/librw-port/main.vi",
        "--lib", "librw=vine-city/librw",
        "--lib", "hivm/hivm",
        "--headless", "--width", "16", "--height", "16",
    ]
    print("+", " ".join(cmd[1:]), flush=True)
    with open(HERE / "run.log", "w") as log:
        proc = subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    if proc.returncode != 0:
        print((HERE / "run.log").read_text(), file=sys.stderr)
        return proc.returncode
    for line in (HERE / "run.log").read_text().splitlines():
        if line.startswith(("preprocessed:", "bounds:", "materials:", "plugins:", "txd:", "dff:")):
            print(line)
    return subprocess.run([sys.executable, str(HERE / "verify.py")], cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
