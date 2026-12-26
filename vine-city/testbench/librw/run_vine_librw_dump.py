#!/usr/bin/env python3
"""Run the generic Vine librw-core data dumper (`vine_librw_dump.vi`).

The Vine program takes no command-line arguments, so this runner generates a
small temporary entrypoint under the external build directory with the asset
jobs baked in, then runs `hivm` with the committed dumper module as a `--lib`.
No game paths/assets are committed.

CLI mirrors the relevant subset of `librw_dump`:
  run_vine_librw_dump.py [--txd FILE] [--dff FILE] [--pair DFF,TXD] ...
                         [--out FILE] [--skip-run]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILD = Path(os.environ.get("LIBRW_ORACLE_BUILD", "/tmp/opencode/librw-oracle-build"))
DUMPER = HERE / "vine_librw_dump.vi"


def vq(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def ensure_hivm() -> Path:
    hivm = ROOT / "target/release/hivm"
    if not hivm.exists():
        env = os.environ.copy()
        env["PATH"] = str(Path.home() / ".cargo/bin") + ":" + env.get("PATH", "")
        subprocess.run(["cargo", "build", "-q", "--release", "--bin", "hivm"],
                       cwd=ROOT, env=env, check=True)
    return hivm


def build_main(out_json: Path, txd_jobs: list[tuple[str, str]],
               clump_jobs: list[tuple[str, str, str, int]]) -> Path:
    vdir = BUILD / "vine"
    vdir.mkdir(parents=True, exist_ok=True)
    main = vdir / "vine_librw_dump_main.vi"
    lines = [
        "use #root::data::Array;",
        "use #vine_librw_dump::{dump_txd, dump_clump, write_dump};",
        "",
        "pub fn main(&io: &IO) {",
        "  let txds: Array[String] = Array::empty;",
    ]
    for label, path in txd_jobs:
        lines.append(f"  txds.push_back(dump_txd({vq(label)}, {vq(str(path))}));")
    lines.append("  let clumps: Array[String] = Array::empty;")
    for label, dff, txd, paired in clump_jobs:
        lines.append(
            f"  clumps.push_back(dump_clump({vq(label)}, {vq(str(dff))}, {vq(str(txd))}, {('+' + str(paired)) if paired >= 0 else '-1'}));"
        )
    lines.append(f"  write_dump(&io, {vq(str(out_json))}, &txds, &clumps);")
    lines.append("}")
    main.write_text("\n".join(lines) + "\n")
    return main


def run_dumper(txd_jobs, clump_jobs, out_json: Path, timeout: int | None = None) -> subprocess.CompletedProcess:
    hivm = ensure_hivm()
    main = build_main(out_json, txd_jobs, clump_jobs)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    if out_json.exists():
        out_json.unlink()
    rel_dumper = str(DUMPER.relative_to(ROOT))
    rel_main = str(main.relative_to(ROOT)) if main.is_relative_to(ROOT) else str(main)
    cmd = [
        str(hivm), rel_main,
        "--lib", "vine-city/librw",
        "--lib", rel_dumper,
        "--lib", "hivm/hivm",
        "--headless",
    ]
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--txd", action="append", default=[])
    ap.add_argument("--dff", action="append", default=[])
    ap.add_argument("--pair", action="append", default=[],
                    help="DFF,TXD pair (comma separated)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=None)
    args = ap.parse_args()

    # Preserve command-line ordering for txds/clumps as much as argparse lets us
    # by accepting the common --pair / --txd / --dff call shapes.  For mixed
    # ordering the manifest runner uses the Python helper directly.
    txd_jobs: list[tuple[str, str]] = []
    clump_jobs: list[tuple[str, str, str, int]] = []
    # argparse stores each option separately; reconstruct typical job orders:
    # txds first, then dff/pair clumps, preserving their relative invocation
    # order only when each is passed in the expected sequence.
    for p in args.txd:
        path = Path(p).resolve()
        txd_jobs.append((path.name, str(path)))
    # We cannot recover interleaved order from argparse lists; allow pairs to
    # carry their own txd so this matches all oracle corpus invocations.
    for pair in args.pair:
        dff_s, txd_s = pair.split(",", 1)
        dff = Path(dff_s).resolve()
        txd = Path(txd_s).resolve()
        txds_idx = len(txd_jobs)
        txd_jobs.append((txd.name, str(txd)))
        clump_jobs.append((dff.name, str(dff), str(txd), txds_idx))
    for d in args.dff:
        dff = Path(d).resolve()
        clump_jobs.append((dff.name, str(dff), "", -1))

    out = Path(args.out).resolve()
    proc = run_dumper(txd_jobs, clump_jobs, out, timeout=args.timeout)
    ok = False
    try:
        json.loads(out.read_text())
        ok = True
    except Exception:
        ok = False
    if not ok:
        sys.stderr.write(proc.stdout + proc.stderr)
        return proc.returncode or 1
    if proc.returncode != 0:
        sys.stderr.write(f"[vine dumper] hivm exit {proc.returncode} after valid JSON\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
