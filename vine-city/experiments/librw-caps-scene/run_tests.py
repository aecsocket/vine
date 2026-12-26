#!/usr/bin/env python3
"""Run the RenderWare capability scene end-to-end experiment and verify it.

Checks:
  * kernel entry mints Asset/Display/Surface/Input/Clock/Promise and passes
    only capabilities to the scene consumer (no `&IO` / host asset paths in
    library-side code);
  * Asset cap -> Buffer adapter reads Infernus+wheels DFF/TXD; the real
    `#librw::scene` vehicle loader decodes all mip levels and MatFX metadata;
  * renderer renders 320x240 for 2 clock-gated frames; keyboard ring events
    change the yaw animation (with overrun/drop) and return for canonical view;
  * Display present path: screenshot PPM matches the reported surface checksum
    and the full-scene reference `librw-scene/out/infernus_wheels_front34.ppm`;
    oracle GL3 fixture IoU/MAE reported;
  * RGBA target/destination-alpha path: Device::with_rgba_target output matches
    RGB path, converts/exports, presents via Display cap, and synthetic
    destination-alpha test passes;
  * negative tests: missing/denied asset policy, unresolved clock wire,
    linear Asset fork rejection, stale asset host unit test;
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
NEG_MISSING = HERE / "negative_missing.vi"
FORK_CAP = HERE / "fork_cap.vi"
STALE_CAP = HERE / "stale_cap.vi"
UNRESOLVED_FRAME = HERE / "unresolved_frame.vi"
SCENE_REF = ROOT / "vine-city/experiments/librw-scene/out/infernus_wheels_front34.ppm"
ORACLE_REF = ROOT / "vine-city/testbench/librw/fixtures/librw_render_infernus_front34.ppm"
CLEAR = (27, 34, 44)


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


def compare_images(a, b, clear=CLEAR):
    w, h, pa = a
    _, _, pb = b
    n = w * h
    total_abs = 0
    max_diff = 0
    any_diff = 0
    gt8 = 0
    both = 0
    only_a = 0
    only_b = 0
    for i in range(n):
        ia = i * 3
        ca = (pa[ia], pa[ia + 1], pa[ia + 2])
        cb = (pb[ia], pb[ia + 1], pb[ia + 2])
        d = [abs(ca[k] - cb[k]) for k in range(3)]
        total_abs += sum(d)
        md = max(d)
        if md > max_diff:
            max_diff = md
        if md > 0:
            any_diff += 1
        if md > 8:
            gt8 += 1
        na = ca != clear
        nb = cb != clear
        if na and nb:
            both += 1
        elif na:
            only_a += 1
        elif nb:
            only_b += 1
    non_a = both + only_a
    non_b = both + only_b
    return {
        "width": w,
        "height": h,
        "mean_abs_channel": round(total_abs / (3.0 * n), 4),
        "max_channel_diff": max_diff,
        "pct_pixels_any_diff": round(100.0 * any_diff / n, 3),
        "pct_pixels_diff_gt8": round(100.0 * gt8 / n, 3),
        "nonbg_a": non_a,
        "nonbg_b": non_b,
        "nonbg_only_a": only_a,
        "nonbg_only_b": only_b,
        "nonbg_iou": round(both / max(1, non_a + non_b - both), 4),
    }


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

    # Static boundary checks: all librw library modules and the consumer have
    # no raw &IO or host file load; consumer has no host path/export.
    librw_files = sorted((ROOT / "vine-city/librw").rglob("*.vi"))
    lib_files = librw_files + [CONSUMER]
    bad_io = [
        str(p.relative_to(ROOT)) for p in lib_files
        if "&IO" in code_without_comments(p)
    ]
    bad_file = [
        str(p.relative_to(ROOT)) for p in lib_files
        if "from_file" in code_without_comments(p)
    ]
    consumer_src = code_without_comments(CONSUMER)
    bad_consumer_path = (
        "export_ppm" in consumer_src
        or "File::" in consumer_src
        or "vine-city/" in consumer_src
    )
    check("boundary.no_raw_io_in_library", not bad_io, f"files={bad_io}")
    check("boundary.no_host_from_file_in_library", not bad_file, f"files={bad_file}")
    check("boundary.no_host_path_or_export_in_consumer", not bad_consumer_path,
          f"files={[str(CONSUMER.relative_to(ROOT))] if bad_consumer_path else []}")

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
        and kv.get("asset_bytes") == "296171"
        and kv.get("ready_bytes") == "296171"
        and kv.get("asset_chunks") == "6"
        and kv.get("asset_words") == "74043"
        and kv.get("read_span_ok") == "true",
        f"asset_bytes={kv.get('asset_bytes')} ready_bytes={kv.get('ready_bytes')} "
        f"chunks={kv.get('asset_chunks')} words={kv.get('asset_words')} "
        f"read_span={kv.get('read_span_ok')} missing_err={kv.get('missing_err')}",
    )
    check(
        "scene.full_vehicle_load",
        kv.get("textures") == "16"
        and kv.get("texture_levels") == "49"
        and kv.get("geometries") == "13"
        and kv.get("atomics") == "10"
        and kv.get("base_atomics") == "6"
        and kv.get("wheel_atomics") == "4"
        and kv.get("hidden_atomics") == "6"
        and kv.get("matfx_mats") == "21"
        and kv.get("matfx_resolved") == "21"
        and kv.get("unresolved_tex_refs") == "0"
        and kv.get("verts") == "2542"
        and kv.get("tris") == "2025"
        and kv.get("mats") == "44"
        and kv.get("lights") == "2"
        and kv.get("default_lights") == "true",
        f"tex={kv.get('textures')} levels={kv.get('texture_levels')} "
        f"geoms={kv.get('geometries')} atomics={kv.get('atomics')} "
        f"base={kv.get('base_atomics')} wheels={kv.get('wheel_atomics')} "
        f"hidden={kv.get('hidden_atomics')} matfx={kv.get('matfx_mats')}/"
        f"{kv.get('matfx_resolved')} unresolved={kv.get('unresolved_tex_refs')} "
        f"verts={kv.get('verts')} tris={kv.get('tris')} mats={kv.get('mats')}",
    )
    check(
        "clock.frame_loop",
        kv.get("frames") == "2"
        and kv.get("renders") == "3"
        and kv.get("ticks") == "2"
        and kv.get("first_tick") == "1"
        and kv.get("last_tick") == "2",
        f"frames={kv.get('frames')} renders={kv.get('renders')} ticks={kv.get('ticks')} "
        f"{kv.get('first_tick')}->{kv.get('last_tick')}",
    )
    check(
        "input.ring_events_and_state",
        kv.get("input_events") == "2"
        and kv.get("input_turns") == "2"
        and kv.get("overruns") == "1"
        and kv.get("dropped") == "1"
        and kv.get("frame1_turns") == "1"
        and kv.get("frame2_turns") == "2",
        f"events={kv.get('input_events')} turns={kv.get('input_turns')} "
        f"overruns={kv.get('overruns')} dropped={kv.get('dropped')} "
        f"turns_by_frame={kv.get('frame1_turns')},{kv.get('frame2_turns')}",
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
    check(
        "rgba.path_matches_rgb",
        kv.get("rgba_match_rgb") == "true"
        and kv.get("rgba_export_ok") == "true"
        and kv.get("rgb_checksum") == kv.get("rgba_checksum")
        and kv.get("rgba_checksum") == kv.get("checksum")
        and kv.get("frame1_checksum") != kv.get("checksum"),
        f"match={kv.get('rgba_match_rgb')} export={kv.get('rgba_export_ok')} "
        f"rgb={kv.get('rgb_checksum')} rgba={kv.get('rgba_checksum')} "
        f"frame1={kv.get('frame1_checksum')} final={kv.get('checksum')}",
    )
    check(
        "rgba.dest_alpha_test",
        kv.get("dest_alpha_ok") == "true",
        f"dest_alpha_ok={kv.get('dest_alpha_ok')}",
    )

    shot_ok = shot.exists()
    check("display.screenshot_written", shot_ok, str(shot))
    stats = {}
    ref_cmp = {}
    oracle_cmp = {}
    if shot_ok:
        img = read_ppm(shot)
        w, h, pix = img
        cksum = surface_checksum(img)
        nonbg = 0
        colors = set()
        for i in range(w * h):
            c = (pix[i * 3], pix[i * 3 + 1], pix[i * 3 + 2])
            colors.add(c)
            if c != CLEAR:
                nonbg += 1
        stats = {
            "width": w,
            "height": h,
            "bytes": shot.stat().st_size,
            "checksum": cksum,
            "nonbg_pixels": nonbg,
            "unique_colors": len(colors),
        }
        check("display.dimensions_320x240", w == 320 and h == 240, f"{w}x{h}")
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
        if SCENE_REF.exists():
            ref = read_ppm(SCENE_REF)
            exact = (w, h, pix) == ref
            ref_cmp = {"exact": exact, "reference": str(SCENE_REF.relative_to(ROOT)),
                       "checksum": surface_checksum(ref),
                       "reference_checksum_matches": surface_checksum(ref) == cksum}
            check(
                "display.matches_scene_reference",
                exact,
                f"exact={exact} checksum={cksum} ref_checksum={surface_checksum(ref)}",
            )
        else:
            check("display.matches_scene_reference", False, f"missing {SCENE_REF}")
        if ORACLE_REF.exists():
            oracle = read_ppm(ORACLE_REF)
            oracle_cmp = compare_images(img, oracle)
            check(
                "oracle.iou_and_mae",
                oracle_cmp["nonbg_iou"] >= 0.90
                and oracle_cmp["mean_abs_channel"] <= 6.0,
                f"iou={oracle_cmp['nonbg_iou']} mae={oracle_cmp['mean_abs_channel']}",
            )
        else:
            check("oracle.iou_and_mae", False, f"missing {ORACLE_REF}")

    raw_ok = raw.exists()
    raw_data = json.loads(raw.read_text()) if raw_ok else {}
    check(
        "run.workers_used",
        raw_ok
        and raw_data.get("workers_used") == args.workers
        and raw_data.get("interactions_total", 0) > 0,
        f"workers_used={raw_data.get('workers_used')} "
        f"interactions={raw_data.get('interactions_total')}",
    )

    # Negative: unresolved clock wire must keep the continuation pending.
    unresolved = run(
        [
            str(hivm), str(UNRESOLVED_FRAME),
            "--lib", str(ROOT / "hivm/hivm"),
            "--lib", str(ROOT / "vine-city/librw"),
            "--lib", str(ROOT / "vine-city/kernel"),
            "--headless", "--width", "64", "--height", "48",
        ],
        env,
        log,
    )
    unresolved_msg = unresolved.stdout + unresolved.stderr
    check(
        "negative.clock_unresolved_wire",
        unresolved.returncode != 0
        and "unresolved-frame: continuation ran" not in unresolved_msg,
        f"returncode={unresolved.returncode}",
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

    # Negative: linear Asset is consumed by release; using it stale fails.
    stale_ok = False
    stale_detail = "skipped"
    if STALE_CAP.exists():
        stale = run(
            [
                str(hivm), str(STALE_CAP),
                "--lib", str(ROOT / "hivm/hivm"),
                "--lib", str(ROOT / "vine-city/librw"),
                "--lib", str(ROOT / "vine-city/kernel"),
                "--headless", "--width", "64", "--height", "48",
            ],
            env,
            log,
        )
        stale_msg = stale.stdout + stale.stderr
        stale_ok = (
            stale.returncode != 0
            and "stale-cap: ran" not in stale_msg
        )
        stale_detail = f"returncode={stale.returncode}"
    check("negative.stale_asset_use_rejected", stale_ok, stale_detail)

    # Host Rust tests: capability linear/stale/asset bounds/policy.
    if not args.skip_cargo_test:
        ct = run(["cargo", "test", "-q", "-p", "hivm", "-p", "ivm", "--release"], env, log)
        check("host.cargo_tests", ct.returncode == 0, f"returncode={ct.returncode}")
        st = run(
            ["cargo", "test", "-q", "-p", "hivm", "--release",
             "asset_policy_bounds_and_stale_rejection"],
            env,
            log,
        )
        check("negative.stale_asset_host_unit", st.returncode == 0,
              f"returncode={st.returncode}")

    OUT.joinpath("run.log").write_text("\n".join(log) + "\n")
    ok = all(c["ok"] for c in checks)
    result = {
        "ok": ok,
        "workers": args.workers,
        "report": kv,
        "ppm": stats,
        "scene_reference": ref_cmp,
        "oracle": oracle_cmp,
        "raw": {
            "workers_spawned": raw_data.get("workers_spawned"),
            "workers_used": raw_data.get("workers_used"),
            "interactions_total": raw_data.get("interactions_total"),
            "extrinsic_interactions": raw_data.get("extrinsic_interactions"),
            "heap_peak_bytes": raw_data.get("heap_peak_bytes"),
            "normalize_wall_ms": raw_data.get("normalize_wall_ms"),
        },
        "checks": checks,
        "log": str((OUT / "run.log").relative_to(ROOT)),
    }
    OUT.joinpath("verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print("VERIFICATION:", "OK" if ok else "FAIL", f"({sum(c['ok'] for c in checks)}/{len(checks)} checks)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
