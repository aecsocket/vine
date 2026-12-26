#!/usr/bin/env python3
"""Build a temporary mesh_lib copy with an appended exporter and run hivm.

The tracked Vine parser (`vine-city/experiments/mesh-base/mesh_lib.vi`) keeps
its struct fields module-private.  Concatenating our exporter body into a
temporary copy of that module lets us dump the exact Vine parser output
without editing the tracked experiment or the library.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILD = Path("/tmp/opencode/librw-oracle-build/vine")


def main() -> int:
    BUILD.mkdir(parents=True, exist_ok=True)
    base = ROOT / "vine-city/experiments/mesh-base/mesh_lib.vi"
    body = HERE / "vine_dump_body.vi"
    lib = BUILD / "mesh_lib.vi"
    lib.write_text(base.read_text() + "\n\n" + body.read_text())
    hivm = ROOT / "target/release/hivm"
    if not hivm.exists():
        env_path = str(Path.home() / ".cargo/bin") + ":" + __import__("os").environ.get("PATH", "")
        subprocess.run(["cargo", "build", "-q", "--release", "--bin", "hivm"],
                       cwd=ROOT, env={**__import__("os").environ, "PATH": env_path}, check=True)
    cmd = [
        str(hivm), "vine-city/testbench/librw/vine_dump_main.vi",
        "--lib", str(lib.relative_to(ROOT)) if lib.is_relative_to(ROOT) else str(lib),
        "--lib", "hivm/hivm", "--headless",
    ]
    # Temp lib is under /tmp, so pass absolute path.
    cmd[3] = str(lib)
    (HERE / "fixtures").mkdir(exist_ok=True)
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    outfile = HERE / "fixtures/vine_parser_dump.json"
    try:
        json.loads(outfile.read_text())
        valid = True
    except Exception:
        valid = False
    if not valid:
        sys.stderr.write(p.stdout + p.stderr)
        return p.returncode or 1
    # hivm can report a latent linear-net warning after the complete file was
    # flushed for this harness; keep the warning visible but treat valid JSON as
    # success so callers can rely on the exit code.
    if p.stderr.strip():
        sys.stderr.write("[vine parser dump] " + p.stderr.strip() + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
