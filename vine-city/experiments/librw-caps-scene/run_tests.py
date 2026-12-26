#!/usr/bin/env python3
"""Run the RenderWare capability scene end-to-end experiment and verify it.

Checks:
  * kernel entry mints Asset/Display/Surface/Input/Clock/Promise and passes
    only capabilities to the scene consumer (no `&IO` / host asset paths in
    library-side code);
  * Asset cap -> Buffer adapter reads Infernus DFF/TXD; core parser decodes
    textures/geometries; renderer renders 320x240 for 2 clock-ticked frames;
    keyboard ring events change the camera animation (with overrun/drop);
  * Display present path: screenshot PPM matches the reported surface checksum;
  * negative tests: missing/denied asset policy, linear Asset fork rejection;
  * host Rust unit tests cover asset bounds/policy/stale generation.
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
CONSUMER = HERE / "consumer.vi"
CORE_SCENE = HERE / "core_scene.vi"
NEG_MISSING = HERE / "negative_missing.vi"
FORK_CAP = HERE / "fork_cap.vi"


def run(cmd: list[str], env: dict[str, str], log: list[str]) -> subprocess.CompletedProcess:
    log.append("$ " + " ".join(cmd))
    proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    if proc.stdout:
        log.append(proc.stdout.rstrip("\n"))
    if proc.stderr:
        log.append(proc.stderr.rstrip("\n"))
    return proc


def code_without_comments(path: Path) -> str:
    lines = []
    for line in path.read_text().splitlines():
        cut = line.find("//")
        if cut >= 0:
            line = line[:cut]
        lines.append(line)
    return "\n".join(lines)


def parse_kv(line: str) -> dict[str, str]:
    prefix = "librw-caps-scene:"
    idx = line.find(prefix)
    if idx < 0:
        return {}
    rest = line[idx + len(prefix):].strip()
    out: dict[str, str] = {}
    for tok in rest.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def read_ppm(path: Path):
    data = path.read_bytes()
    m = re.match(rb"P6\n(\d+) (\d+)\n255\n", data)
    if not m:
        raise ValueError(f"{path}: not a P6 PPM")
    w, h = int(m.group(1)), int(m.group(2))
    pix = data[m.end():]
    if len(pix) != w * h * 3:
        raise ValueError(f"{path}: bad pixel count {len(pix)} for {w}x{h}")
    return w, h, pix


def surface_checksum(img) -> int:
    w, h, pix = img
    hsh = 2166136261
    for i in range(w * h):
        r, g, b = pix[i * 3], pix[i * 3 + 1], pix[i * 3 + 2]
        word = (r << 16) | (g << 8) | b
        hsh = ((hsh ^ word) * 16777619) & 0xFFFFFFFF
    return hsh


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--skip-cargo-test", action="store_true")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PATH"] = os.path.expanduser("~/.cargo/bin") + os.pathsep + env.get("PATH", "")
    checks: list[dict] = []
    log: list[str] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": bool(cond), "detail": detail})
        print(("PASS " if cond else "FAIL ") + name + ((" :: " + detail) if detail else ""))

    if not args.skip_build:
        p = run(["cargo", "build", "-q", "--release", "--bin", "hivm"], env, log)
        check("build.hivm", p.returncode == 0, f"returncode={p.returncode}")
        if p.returncode != 0:
            print(p.stderr, file=sys.stderr)
            return 1
    hivm = ROOT / "target/release/hivm"

    # Static boundary checks: library-side code has no raw &IO or host file load.
    lib_files = [
        ROOT / "vine-city/librw/caps/caps.vi",
        ROOT / "vine-city/librw/caps/asset.vi",
        ROOT / "vine-city/librw/caps/present.vi",
        ROOT / "vine-city/librw/caps/frame.vi",
        ROOT / "vine-city/librw/caps/input.vi",
        CONSUMER,
        CORE_SCENE,
    ]
    bad_io = [str(p.relative_to(ROOT)) for p in lib_files if "&IO" in code_without_comments(p)]
    bad_file = [
        str(p.relative_to(ROOT)) for p in lib_files
        if "from_file" in code_without_comments(p)
    ]
    check("boundary.no_raw_io_in_library", not bad_io, f"files={bad_io}")
    check("boundary.no_host_from_file_in_library", not bad_file, f"files={bad_file}")

    # Positive end-to-end run (workers=16, 320x240, headless screenshot via Display).
    shot = OUT / "frame.ppm"
    raw = OUT / "raw.json"
    if shot.exists():
        shot.unlink()
    cmd = [
        str(hivm), str(MAIN),
        "--lib", str(ROOT / "hivm/hivm"),
        "--lib", str(ROOT / "vine-city/librw"),
        "--lib", str(ROOT / "vine-city/kernel"),
        "--lib", f"consumer={CONSUMER}",
        "--lib", f"scene_core={CORE_SCENE}",
        "--headless", "--width", "320", "--height", "240",
        "--workers", str(args.workers),
        "--screenshot", str(shot),
        "--bench-raw", str(raw),
    ]
    proc = run(cmd, env, log)
    sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    OUT.joinpath("run.log").write_text("\n".join(log) + "\n")
    check("run.exit_zero", proc.returncode == 0, f"returncode={proc.returncode}")

    line = next((l for l in proc.stdout.splitlines() if "librw-caps-scene:" in l), "")
    kv = parse_kv(line)
    check("run.report_ok", kv.get("ok") == "true", line.strip())
    check(
        "asset.policy_checks",
        kv.get("parent_denied") == "true"
        and kv.get("abs_denied") == "true"
        and kv.get("missing_err") == "4"
        and kv.get("asset_bytes") == "176128"
        and kv.get("ready_bytes") == "176128",
        f"asset_bytes={kv.get('asset_bytes')} ready_bytes={kv.get('ready_bytes')} "
        f"missing_err={kv.get('missing_err')}",
    )
    check(
        "core.parsed_infernus",
        kv.get("textures") == "5"
        and kv.get("geometries") == "12"
        and kv.get("atomics") == "6"
        and kv.get("mats") == "41"
        and int(kv.get("verts", "0")) > 0
        and int(kv.get("tris", "0")) > 0,
        f"textures={kv.get('textures')} geoms={kv.get('geometries')} "
        f"atomics={kv.get('atomics')} tris={kv.get('tris')}",
    )
    check(
        "clock.frame_loop",
        kv.get("frames") == "2"
        and kv.get("ticks") == "2"
        and kv.get("first_tick") == "1"
        and kv.get("last_tick") == "2",
        f"frames={kv.get('frames')} ticks={kv.get('ticks')} "
        f"{kv.get('first_tick')}->{kv.get('last_tick')}",
    )
    check(
        "input.ring_events_and_state",
        kv.get("input_events") == "2"
        and kv.get("input_turns") == "2"
        and kv.get("overruns") == "1"
        and kv.get("dropped") == "1",
        f"events={kv.get('input_events')} turns={kv.get('input_turns')} "
        f"overruns={kv.get('overruns')} dropped={kv.get('dropped')}",
    )
    check(
        "render.draw_and_present",
        kv.get("display") == "320x240"
        and kv.get("present_ok") == "true"
        and int(kv.get("render_tris", "0")) > 0
        and int(kv.get("render_pixels", "0")) > 0,
        f"render_tris={kv.get('render_tris')} render_pixels={kv.get('render_pixels')} "
        f"present_ok={kv.get('present_ok')}",
    )

    shot_ok = shot.exists()
    check("display.screenshot_written", shot_ok, str(shot))
    stats = {}
    if shot_ok:
        img = read_ppm(shot)
        w, h, pix = img
        cksum = surface_checksum(img)
        nonbg = 0
        colors = set()
        clear = (27, 34, 44)
        for i in range(w * h):
            c = (pix[i * 3], pix[i * 3 + 1], pix[i * 3 + 2])
            colors.add(c)
            if c != clear:
                nonbg += 1
        stats = {
            "width": w,
            "height": h,
            "bytes": shot.stat().st_size,
            "checksum": cksum,
            "nonbg_pixels": nonbg,
            "unique_colors": len(colors),
        }
        check(
            "display.dimensions_320x240",
            w == 320 and h == 240,
            f"{w}x{h}",
        )
        check(
            "display.checksum_matches_surface",
            str(cksum) == kv.get("checksum"),
            f"ppm_checksum={cksum} report_checksum={kv.get('checksum')}",
        )
        check(
            "display.nonempty_render",
            nonbg > 5000 and len(colors) > 32,
            f"nonbg={nonbg} unique_colors={len(colors)}",
        )

    # Negative: missing / denied asset via kernel policy.
    neg_cmd = [
        str(hivm), str(NEG_MISSING),
        "--lib", str(ROOT / "hivm/hivm"),
        "--lib", str(ROOT / "vine-city/librw"),
        "--lib", str(ROOT / "vine-city/kernel"),
        "--headless", "--width", "320", "--height", "240",
    ]
    neg = run(neg_cmd, env, log)
    check(
        "negative.missing_and_policy",
        neg.returncode == 0
        and "missing=4 parent=8 absolute=8" in neg.stdout,
        neg.stdout.strip(),
    )

    # Negative: linear Asset cannot be forked (compile error).
    fork = run(
        [
            str(hivm), str(FORK_CAP),
            "--lib", str(ROOT / "hivm/hivm"),
            "--lib", str(ROOT / "vine-city/librw"),
            "--lib", str(ROOT / "vine-city/kernel"),
            "--headless", "--width", "64", "--height", "48",
        ],
        env,
        log,
    )
    fork_msg = fork.stdout + fork.stderr
    check(
        "negative.linear_asset_cannot_fork",
        fork.returncode != 0
        and "cannot find impl of trait `Fork[Asset]`" in fork_msg,
        f"returncode={fork.returncode}",
    )

    # Host Rust tests: capability linear/stale/asset bounds/policy.
    if not args.skip_cargo_test:
        ct = run(["cargo", "test", "-q", "-p", "hivm", "-p", "ivm", "--release"], env, log)
        check("host.cargo_tests", ct.returncode == 0, f"returncode={ct.returncode}")

    OUT.joinpath("run.log").write_text("\n".join(log) + "\n")
    ok = all(c["ok"] for c in checks)
    result = {
        "ok": ok,
        "workers": args.workers,
        "report": kv,
        "ppm": stats,
        "checks": checks,
        "log": str((OUT / "run.log").relative_to(ROOT)),
    }
    OUT.joinpath("verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print("VERIFICATION:", "OK" if ok else "FAIL", f"({sum(c['ok'] for c in checks)}/{len(checks)} checks)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
