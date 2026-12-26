#!/usr/bin/env python3
"""Run the librw core2 parity experiment + independent verification.

Builds a small reference oracle against the read-only librw clone (using the
existing NULL oracle build if present), runs the Vine program, and verifies.
"""
from __future__ import annotations
import argparse, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = Path("/tmp/opencode/librw-core2")

def resolve_bin(explicit):
    cands = [Path(explicit)] if explicit else []
    for c in cands:
        if c.exists(): return c
    c = ROOT / "target/release/hivm"
    if c.exists(): return c
    import os
    env = os.environ.copy()
    env["PATH"] = str(Path.home() / ".cargo/bin") + ":" + env.get("PATH", "")
    subprocess.run(["cargo", "build", "-q", "--release", "--bin", "hivm"], cwd=ROOT, env=env, check=True)
    return c

def find_ref():
    for d in [ROOT / "vine-city/references/librw",
              Path("/var/home/boris/Projects/vine/vine-city/references/librw")]:
        if (d / "src/rwbase.h").exists():
            return d
    return None

def build_oracle() -> bool:
    ref = find_ref()
    if ref is None:
        print("oracle: librw reference clone not found; skipping oracle compare")
        return False
    lib = Path("/tmp/opencode/librw-oracle-build/null/librw_null.a")
    if not lib.exists():
        build_py = ROOT / "vine-city/testbench/librw/build.sh"
        if build_py.exists():
            subprocess.run(["bash", str(build_py), "dump"], cwd=ROOT, check=True)
        if not lib.exists():
            print("oracle: librw_null.a unavailable; skipping oracle compare")
            return False
    binp = Path("/tmp/opencode/librw-oracle-build/bin/tristrip_oracle")
    cmd = [
        "g++", "-std=c++11", "-O2", "-Wall", "-Wextra",
        "-Wno-unused-parameter", "-Wno-misleading-indentation",
        "-DRW_NULL", "-DLODEPNG_NO_COMPILE_CPP",
        "-I" + str(ref), "-I" + str(ref / "src"),
        str(HERE / "oracle/tristrip_oracle.cpp"), str(lib), "-lm", "-o", str(binp),
    ]
    subprocess.run(cmd, check=True)
    return True

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin")
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args()
    sys.path.insert(0, str(HERE))
    import fixtures
    fixtures.write_all()
    hivm = resolve_bin(args.bin)
    if build_oracle():
        with open(OUT / "oracle_expected.txt", "w") as f:
            subprocess.run([
                "/tmp/opencode/librw-oracle-build/bin/tristrip_oracle",
                str(OUT / "cases.bin"), str(OUT / "real.bin"),
            ], cwd=ROOT, stdout=f, check=True)
    cmd = [
        str(hivm), str(HERE / "main.vi"),
        "--lib", str(ROOT / "hivm/hivm"),
        "--lib", str(ROOT / "vine-city/librw"),
        "--headless", "--workers", str(args.workers),
    ]
    with open(OUT / "main_run.log", "w") as log:
        proc = subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    logtext = (OUT / "main_run.log").read_text()
    (HERE / "run.log").write_text(logtext)
    if proc.returncode != 0:
        print(logtext[-4000:], file=sys.stderr)
        return proc.returncode
    for line in logtext.splitlines():
        if line.startswith(("TRI_EXTRA", "SELF", "MATLIST", "LC ", "NATIVEGEO", "STREAM", "fails=")):
            print(line)
    return subprocess.run([sys.executable, str(HERE / "verify.py")], cwd=ROOT).returncode

if __name__ == "__main__":
    raise SystemExit(main())
