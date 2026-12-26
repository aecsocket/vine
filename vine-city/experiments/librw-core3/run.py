#!/usr/bin/env python3
"""Run the librw core3 parity experiment + C++ librw oracle + verification."""
from __future__ import annotations
import json, os, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = Path("/tmp/opencode/librw-core3")
FIX = OUT / "fixtures"

def resolve_bin(explicit):
    if explicit and Path(explicit).exists():
        return Path(explicit)
    c = ROOT / "target/release/hivm"
    if c.exists():
        return c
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

def build_oracle() -> Path | None:
    ref = find_ref()
    if ref is None:
        print("oracle: librw reference clone not found; skipping oracle compare")
        return None
    lib = Path("/tmp/opencode/librw-oracle-build/null/librw_null.a")
    if not lib.exists():
        build_sh = ROOT / "vine-city/testbench/librw/build.sh"
        if build_sh.exists():
            subprocess.run(["bash", str(build_sh), "dump"], cwd=ROOT, check=True)
        if not lib.exists():
            print("oracle: librw_null.a unavailable; skipping oracle compare")
            return None
    binp = OUT / "format_oracle"
    cmd = [
        "g++", "-std=c++11", "-O2", "-Wall", "-Wextra",
        "-Wno-unused-parameter", "-Wno-misleading-indentation",
        "-DRW_NULL", "-DLODEPNG_NO_COMPILE_CPP",
        "-I" + str(ref), "-I" + str(ref / "src"),
        str(HERE / "oracle/format_oracle.cpp"), str(lib), "-lm", "-o", str(binp),
    ]
    subprocess.run(cmd, check=True)
    return binp

def oracle_run(binp: Path, args: list[str], outfile: Path | None = None, timeout=5):
    try:
        p = subprocess.run([str(binp)] + args, cwd=ROOT,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout)
        txt = p.stdout.decode("utf-8", "replace")
        rc = p.returncode
    except subprocess.TimeoutExpired as e:
        txt = (e.stdout or b"").decode("utf-8", "replace") + "\nTIMEOUT\n"
        rc = 124
    if outfile is not None:
        outfile.write_text(txt)
    return rc, txt

def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "vine_out").mkdir(exist_ok=True)
    (OUT / "oracle_out").mkdir(exist_ok=True)
    sys.path.insert(0, str(HERE))
    import fixtures
    meta = fixtures.write_all()

    hivm = resolve_bin(None)
    oracle = build_oracle()

    if oracle is not None:
        # Core3 TXD fixtures: oracle parse/decode + writer bytes comparison.
        safe_c3 = [
            "ps2_multi_new", "ps2_multi_pal8", "ps2_pal8_v1", "ps2_pal4_v0",
            "ps2_pal8_c1555", "ps2_multi_old", "xbox_dxt3", "xbox_c555",
            "xbox_c888", "xbox_pal4", "xbox_custom_bad", "d3d9_depth_d32",
            "d3d9_custom_unknown",
        ]
        crash_c3 = ["ps2_c555", "ps2_depth_d16", "d3d9_cube_flags", "gl3_pal8"]
        for n in safe_c3:
            rc, txt = oracle_run(oracle, ["--txd", str(FIX / f"{n}.txd"),
                                          "--write", str(OUT / "oracle_out" / f"{n}.txd")],
                                 outfile=OUT / "oracle_out" / f"{n}.txt")
            if rc != 0:
                print(f"oracle txd {n} failed rc={rc}")
            # parse oracle-written copy to verify readback
            oracle_run(oracle, ["--txd", str(OUT / "oracle_out" / f"{n}.txd")],
                       outfile=OUT / "oracle_out" / f"{n}.readback.txt")
        crash_info = {}
        for n in crash_c3:
            rc, _ = oracle_run(oracle, ["--txd", str(FIX / f"{n}.txd")],
                               outfile=OUT / "oracle_out" / f"{n}.crash.txt", timeout=3)
            crash_info[n] = rc
        # Selected core2 fixtures: oracle parse + writer bytes comparison.
        safe_c2 = [
            "ps2_ct32_new", "ps2_ct32_old", "ps2_ct24", "ps2_c1555",
            "ps2_pal8_new", "ps2_pal8_old", "ps2_pal4_new",
            "xbox_dxt1_noalpha", "xbox_dxt1_alpha", "xbox_dxt5",
            "xbox_c8888", "xbox_c1555", "xbox_p8", "xbox_c565_reject",
            "d3d9_depth_reject", "d3d9_float_reject", "d3d9_p8",
            "d3d9_g16r16", "d3d9_a16b16g16r16", "d3d9_l16",
        ]
        for n in safe_c2:
            path = Path("/tmp/opencode/librw-core2/fixtures") / f"{n}.txd"
            rc, _ = oracle_run(oracle, ["--txd", str(path),
                                        "--write", str(OUT / "oracle_out" / f"{n}.txd")],
                               outfile=OUT / "oracle_out" / f"{n}.txt")
            if rc != 0:
                print(f"oracle c2 txd {n} failed rc={rc}")
        # Native geometry oracle.
        oracle_run(oracle, ["--native", str(OUT / "native_geo.bin")],
                   outfile=OUT / "oracle_out" / "native.txt")
        # PNG oracle for core2 + core3 PNGs.
        png_names = [
            "adam7_rgba.png", "adam7_rgb.png", "adam7_gray4.png", "adam7_gray1.png",
            "adam7_la.png", "adam7_pal.png", "adam7_pal4.png", "adam7_rgb16.png",
            "apng.png", "gray8.png", "gray8_trns.png", "la8.png", "pal8_20.png",
            "pal8_8_trns.png", "pal4_8.png", "gray16.png", "rgba16.png", "gray4.png", "gray1.png",
        ]
        for n in png_names:
            path = (FIX / n) if (FIX / n).exists() else (Path("/tmp/opencode/librw-core2/fixtures") / n)
            oracle_run(oracle, ["--png", str(path)],
                       outfile=OUT / "oracle_out" / f"png_{n}.txt")
        (OUT / "oracle_crash.json").write_text(json.dumps(crash_info, indent=2) + "\n")

    cmd = [
        str(hivm), str(HERE / "main.vi"),
        "--lib", str(ROOT / "hivm/hivm"),
        "--lib", str(ROOT / "vine-city/librw"),
        "--headless", "--workers", "1",
    ]
    with open(OUT / "main_run.log", "w") as log:
        proc = subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    logtext = (OUT / "main_run.log").read_text()
    (HERE / "run.log").write_text(logtext)
    if proc.returncode != 0:
        print(logtext[-4000:], file=sys.stderr)
        return proc.returncode
    for line in logtext.splitlines():
        if line.startswith(("PS2SUP", "XBOXSUP", "fails=")):
            print(line)
    return subprocess.run([sys.executable, str(HERE / "verify.py")], cwd=ROOT).returncode

if __name__ == "__main__":
    raise SystemExit(main())
