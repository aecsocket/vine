#!/usr/bin/env python3
"""Run and verify the Vine librw Engine/Driver/Device facade experiment.

Checks:
  * Engine lifecycle/state-machine errors, NULL backend queries/no-op hooks;
  * Vine software Driver/DeviceSystem, driver plugin/raster hooks, pipelines,
    plugin lifecycle/stream/rights/always callbacks, memory/file callbacks;
  * Asset capability file read and Display/Surface showRaster present;
  * canonical 192x144 render through `#librw::engine` -> out/canonical.ppm is
    byte-identical to the testbench golden.ppm;
  * `#librw::scene` Infernus load/render 192x144 through the facade matches the
    existing direct scene renderer byte-for-byte;
  * boundary lint: engine library code has no raw `&IO`, host `from_file`,
    `Arc<Mutex>` or thread assumptions.

Golden lookup mirrors `experiments/librw-render/run_bench.py` (golden.ppm may
live in the main checkout / a sibling worktree in this workspace setup).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out"
MAIN = HERE / "main.vi"
CANONICAL = HERE / "canonical.vi"
LIB_FILES = sorted((ROOT / "vine-city/librw/engine").glob("*.vi"))


def resolve_bin(explicit: str | None) -> Path:
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    if os.environ.get("HIVM_BIN"):
        candidates.append(Path(os.environ["HIVM_BIN"]))
    candidates.append(ROOT / "target/release/hivm")
    for c in candidates:
        if c.exists():
            return c
    env = os.environ.copy()
    env["PATH"] = os.path.expanduser("~/.cargo/bin") + os.pathsep + env.get("PATH", "")
    subprocess.run(
        ["cargo", "build", "-q", "--release", "--bin", "hivm"],
        cwd=ROOT, env=env, check=True,
    )
    return ROOT / "target/release/hivm"


def find_golden() -> Path | None:
    env = os.environ.get("VINE_CITY_TESTBENCH")
    candidates: list[Path] = []
    if env:
        candidates.append(Path(env) / "golden.ppm")
    candidates += [
        ROOT / "vine-city/testbench/golden.ppm",
        ROOT.parent / "vine-city/testbench/golden.ppm",
        Path("/var/home/boris/Projects/vine/vine-city/testbench/golden.ppm"),
    ]
    if ROOT.parent.is_dir():
        try:
            for p in ROOT.parent.glob("*/vine-city/testbench/golden.ppm"):
                candidates.append(p)
        except OSError:
            pass
    for p in candidates:
        if p.exists():
            return p
    return None


def read_ppm(path: Path) -> tuple[int, int, bytes]:
    data = path.read_bytes()
    m = re.match(rb"P6\n(\d+) (\d+)\n255\n", data)
    if not m:
        raise ValueError(f"{path}: not a P6 PPM")
    w, h = int(m.group(1)), int(m.group(2))
    pix = data[m.end():]
    if len(pix) != w * h * 3:
        raise ValueError(f"{path}: pixel count {len(pix)} != {w*h*3}")
    return w, h, pix


def surface_checksum(path: Path) -> int:
    w, h, pix = read_ppm(path)
    hsh = 2166136261
    for i in range(w * h):
        r, g, b = pix[i * 3], pix[i * 3 + 1], pix[i * 3 + 2]
        word = (r << 16) | (g << 8) | b
        hsh = ((hsh ^ word) * 16777619) & 0xFFFFFFFF
    return hsh


def strip_comments(src: str) -> str:
    return "\n".join(line.split("//", 1)[0] for line in src.splitlines())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", help="path to hivm executable")
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    hivm = resolve_bin(args.bin)

    checks: list[dict] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": bool(cond), "detail": detail})
        print(("PASS " if cond else "FAIL ") + name + ((" :: " + detail) if detail else ""))

    # Static boundary lint on owned engine library files.
    bad_io: list[str] = []
    bad_from_file: list[str] = []
    bad_atomic: list[str] = []
    for p in LIB_FILES:
        code = strip_comments(p.read_text())
        rel = str(p.relative_to(ROOT))
        if "&IO" in code or "#root::IO" in code or "#root::IO::File" in code:
            bad_io.append(rel)
        if "from_file" in code:
            bad_from_file.append(rel)
        if "Arc<Mutex" in code or "std::thread" in code or "Mutex<" in code:
            bad_atomic.append(rel)
    check("boundary.no_raw_io_in_engine_library", not bad_io, f"files={bad_io}")
    check("boundary.no_host_from_file_in_engine_library", not bad_from_file, f"files={bad_from_file}")
    check("boundary.no_shared_mutex_or_threads", not bad_atomic, f"files={bad_atomic}")

    for name in ("canonical.ppm", "infernus_direct.ppm", "infernus_engine.ppm"):
        p = OUT / name
        if p.exists():
            p.unlink()

    cmd = [
        str(hivm), str(MAIN.relative_to(ROOT)),
        "--lib", "vine-city/librw",
        "--lib", "hivm/hivm",
        "--lib", "vine-city/kernel",
        "--lib", f"canonical={CANONICAL.relative_to(ROOT)}",
        "--headless", "--width", "192", "--height", "144",
        "--workers", str(args.workers),
    ]
    env = os.environ.copy()
    proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    log = proc.stdout + (proc.stderr or "")
    (OUT / "run.log").write_text(log)
    sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)

    passes = len(re.findall(r"^PASS ", proc.stdout, re.M))
    fails = len(re.findall(r"^FAIL ", proc.stdout, re.M))
    check("run.exit_zero", proc.returncode == 0, f"returncode={proc.returncode}")
    check("run.no_failed_checks", fails == 0 and passes >= 40, f"passes={passes} fails={fails}")
    summary_ok = "librw-engine: ok=true" in proc.stdout
    check("run.summary_ok", summary_ok, "")

    canonical_line = next((l for l in proc.stdout.splitlines() if l.startswith("canonical:")), "")
    scene_line = next((l for l in proc.stdout.splitlines() if l.startswith("scene:")), "")
    check("run.canonical_line", bool(canonical_line), canonical_line)
    check("run.scene_line", bool(scene_line), scene_line)

    golden = find_golden()
    check("golden.available", golden is not None, str(golden or "missing"))
    canonical_path = OUT / "canonical.ppm"
    canonical_exists = canonical_path.exists()
    check("canonical.ppm_exists", canonical_exists)
    if golden is not None and canonical_exists:
        got = canonical_path.read_bytes()
        exp = golden.read_bytes()
        check("canonical.byte_identical_golden", got == exp,
              f"golden={golden} got_bytes={len(got)} golden_bytes={len(exp)}")
        w, h, _ = read_ppm(canonical_path)
        check("canonical.dimensions_192x144", (w, h) == (192, 144), f"{w}x{h}")
        expected_sum = surface_checksum(canonical_path)
        m = re.search(r"surface_checksum=(\d+)", canonical_line)
        got_sum = int(m.group(1)) if m else -1
        check("canonical.surface_checksum_matches_display_present",
              got_sum == expected_sum, f"reported={got_sum} computed={expected_sum}")

    direct = OUT / "infernus_direct.ppm"
    engine_ppm = OUT / "infernus_engine.ppm"
    check("scene.infernus_outputs_exist", direct.exists() and engine_ppm.exists())
    if direct.exists() and engine_ppm.exists():
        check("scene.infernus_engine_matches_direct", direct.read_bytes() == engine_ppm.read_bytes(),
              f"direct={direct.stat().st_size} engine={engine_ppm.stat().st_size}")
        w, h, pix = read_ppm(engine_ppm)
        nonbg = sum(
            1 for i in range(w * h)
            if (pix[i * 3], pix[i * 3 + 1], pix[i * 3 + 2]) != (27, 34, 44)
        )
        check("scene.infernus_nonblank", nonbg > 1000, f"non_background_pixels={nonbg}")

    ok = all(c["ok"] for c in checks)
    report = {
        "ok": ok,
        "passes": passes,
        "fails": fails,
        "checks": checks,
        "commands": [" ".join(cmd)],
        "canonical_line": canonical_line,
        "scene_line": scene_line,
    }
    (OUT / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"wrote {OUT / 'verification.json'} ok={ok} passes={passes} fails={fails}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
