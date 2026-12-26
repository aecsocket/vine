#!/usr/bin/env python3
"""Reproduce the flat/no-tiling Infernus mesh benchmark.

Each resolution runs in a separate `hivm` process with the exact command
recorded in `summary.json`.  A separate `verify.vi` process at 320x240 renders
the same three views to PPMs and compares them pixel-for-pixel against the
verified `mesh-tiled` reference screenshots; verification output is not part of
the timed benchmark.

Usage (from the worktree root):
  python3 vine-city/experiments/mesh-bench-flat/run_bench.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RESULTS = HERE / "results"
HIVM = ROOT / "target/release/hivm"

REL_MAIN = "vine-city/experiments/mesh-bench-flat/main.vi"
REL_VERIFY = "vine-city/experiments/mesh-bench-flat/verify.vi"
REL_MESH_LIB = "vine-city/experiments/mesh-tiled/mesh_lib.vi"
REL_FLAT_LIB = "vine-city/experiments/mesh-bench-flat/flat_lib.vi"
REL_HIVM_LIB = "hivm/hivm"
REL_RESULTS = "vine-city/experiments/mesh-bench-flat/results"
REL_REF_SCREENSHOTS = "vine-city/experiments/mesh-tiled/screenshots"

RESOLUTIONS = [(320, 240), (480, 360), (960, 540)]
VIEW_NAMES = ["rear34", "top", "front34"]


def command_str(cmd: list[str]) -> str:
    return " ".join(shlex.quote(arg) for arg in cmd)


def ppm_pixels(path: Path) -> tuple[int, int, bytes]:
    data = path.read_bytes()
    pos = 0
    tokens: list[bytes] = []
    while len(tokens) < 4:
        while pos < len(data) and data[pos] in b" \t\r\n":
            pos += 1
        if pos < len(data) and data[pos : pos + 1] == b"#":
            while pos < len(data) and data[pos] not in b"\r\n":
                pos += 1
            continue
        start = pos
        while pos < len(data) and data[pos] not in b" \t\r\n":
            pos += 1
        if start == pos:
            raise ValueError(f"malformed PPM header: {path}")
        tokens.append(data[start:pos])
    if tokens[0] != b"P6":
        raise ValueError(f"not a binary PPM (P6): {path}")
    width = int(tokens[1])
    height = int(tokens[2])
    if int(tokens[3]) != 255:
        raise ValueError(f"unsupported PPM maxval in {path}")
    # Single whitespace separator after maxval.
    pos += 1
    pixels = data[pos:]
    expected = width * height * 3
    if len(pixels) != expected:
        raise ValueError(f"PPM pixel byte length {len(pixels)} != {expected}: {path}")
    return width, height, pixels


def run_command(cmd: list[str], log_path: Path, timeout: float | None) -> tuple[int | None, float, str | None]:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    try:
        with open(log_path, "w") as log:
            proc = subprocess.run(
                cmd,
                cwd=ROOT,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=timeout,
            )
        return proc.returncode, (time.monotonic() - start) * 1000.0, None
    except subprocess.TimeoutExpired:
        return None, (time.monotonic() - start) * 1000.0, f"timeout after {timeout}s"
    except Exception as exc:  # pragma: no cover - diagnostic path
        return None, (time.monotonic() - start) * 1000.0, repr(exc)


def read_view_lines(log_path: Path) -> list[str]:
    if not log_path.exists():
        return []
    return [
        line
        for line in log_path.read_text(errors="replace").splitlines()
        if line.startswith(("txd:", "dff:", "view "))
    ]


def run_verify(timeout: float | None) -> dict:
    RESULTS.mkdir(parents=True, exist_ok=True)
    cmd = [
        "./target/release/hivm",
        REL_VERIFY,
        "--lib",
        REL_MESH_LIB,
        "--lib",
        REL_FLAT_LIB,
        "--lib",
        REL_HIVM_LIB,
        "--headless",
        "--width",
        "320",
        "--height",
        "240",
    ]
    log_path = RESULTS / "verify.log"
    print("+", command_str(cmd), flush=True)
    rc, runner_ms, error = run_command(cmd, log_path, timeout)
    verification: dict = {
        "command": command_str(cmd),
        "cwd": str(ROOT),
        "log": str(log_path.relative_to(HERE)),
        "returncode": rc,
        "runner_wall_ms": runner_ms,
        "error": error,
        "views": {},
        "all_identical": False,
    }
    if error is not None or rc != 0:
        return verification

    all_identical = True
    for view in VIEW_NAMES:
        out_path = RESULTS / f"verify_{view}.ppm"
        ref_path = ROOT / REL_REF_SCREENSHOTS / f"{view}.ppm"
        entry: dict = {
            "output": str(out_path.relative_to(HERE)),
            "reference": str(ref_path.relative_to(ROOT)),
        }
        try:
            w_out, h_out, pix_out = ppm_pixels(out_path)
            w_ref, h_ref, pix_ref = ppm_pixels(ref_path)
            diffs = 0
            diff_pixels = 0
            if (w_out, h_out) == (w_ref, h_ref):
                for i in range(0, len(pix_out), 3):
                    if pix_out[i : i + 3] != pix_ref[i : i + 3]:
                        diff_pixels += 1
                        diffs += sum(
                            1 for a, b in zip(pix_out[i : i + 3], pix_ref[i : i + 3]) if a != b
                        )
            identical = (
                (w_out, h_out) == (w_ref, h_ref)
                and pix_out == pix_ref
            )
            entry.update(
                {
                    "width": w_out,
                    "height": h_out,
                    "output_sha256": hashlib.sha256(pix_out).hexdigest(),
                    "reference_sha256": hashlib.sha256(pix_ref).hexdigest(),
                    "differing_pixels": diff_pixels,
                    "differing_channels": diffs,
                    "identical": identical,
                }
            )
            all_identical = all_identical and identical
        except Exception as exc:
            entry["error"] = repr(exc)
            all_identical = False
        verification["views"][view] = entry
        # Verification PPMs are temporary; hashes and diff counts are recorded.
        if out_path.exists():
            out_path.unlink()

    verification["view_lines"] = read_view_lines(log_path)
    verification["all_identical"] = all_identical
    (RESULTS / "verification.json").write_text(json.dumps(verification, indent=2) + "\n")
    return verification


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-build",
        action="store_true",
        help="reuse existing target/release/hivm instead of running cargo build",
    )
    parser.add_argument(
        "--skip-verify",
        action="store_true",
        help="skip the separate 320x240 pixel-exact verification run",
    )
    parser.add_argument(
        "--res",
        action="append",
        metavar="WxH",
        help="override resolutions (repeatable), e.g. --res 320x240 --res 480x360",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=900.0,
        help="per-process timeout in seconds (default 900)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="number of IVM worker threads passed to hivm --workers (default 1)",
    )
    args = parser.parse_args()

    RESULTS.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    cargo_bin = str(Path.home() / ".cargo/bin")
    if cargo_bin not in env.get("PATH", "").split(os.pathsep):
        env["PATH"] = cargo_bin + os.pathsep + env.get("PATH", "")

    if not args.skip_build:
        build_cmd = ["cargo", "build", "-q", "--release", "--bin", "hivm"]
        print("+", command_str(build_cmd), flush=True)
        subprocess.run(build_cmd, cwd=ROOT, env=env, check=True)

    if not HIVM.exists():
        print(f"missing {HIVM}; build with: cargo build -q --release --bin hivm", file=sys.stderr)
        return 2

    if args.res:
        resolutions = []
        for spec in args.res:
            w_s, h_s = spec.lower().split("x")
            resolutions.append((int(w_s), int(h_s)))
    else:
        resolutions = RESOLUTIONS

    runs = []
    for width, height in resolutions:
        raw_rel = f"{REL_RESULTS}/{width}x{height}_bench_raw.json"
        raw_path = ROOT / raw_rel
        log_rel = f"{REL_RESULTS}/{width}x{height}.log"
        log_path = ROOT / log_rel
        if raw_path.exists():
            raw_path.unlink()
        cmd = [
            "./target/release/hivm",
            REL_MAIN,
            "--lib",
            REL_MESH_LIB,
            "--lib",
            REL_FLAT_LIB,
            "--lib",
            REL_HIVM_LIB,
            "--headless",
            "--workers",
            str(args.workers),
            "--width",
            str(width),
            "--height",
            str(height),
            "--bench-raw",
            raw_rel,
        ]
        print("+", command_str(cmd), flush=True)
        rc, runner_ms, error = run_command(cmd, log_path, args.timeout)
        entry: dict = {
            "resolution": f"{width}x{height}",
            "width": width,
            "height": height,
            "command": command_str(cmd),
            "cwd": str(ROOT),
            "raw_json": raw_rel,
            "log": log_rel,
            "returncode": rc,
            "runner_wall_ms": runner_ms,
            "error": error,
            "view_lines": read_view_lines(log_path),
        }
        if error is None and rc == 0 and raw_path.exists():
            raw = json.loads(raw_path.read_text())
            frame_ms = raw.get("frame_durations_ms", [])
            views_ms = {}
            for item in frame_ms:
                idx = item.get("frame")
                if isinstance(idx, int) and 0 <= idx < len(VIEW_NAMES):
                    views_ms[VIEW_NAMES[idx]] = item.get("render_ms")
            entry.update(
                {
                    "process_wall_ms": raw.get("process_wall_ms"),
                    "normalize_wall_ms": raw.get("normalize_wall_ms"),
                    "setup_or_compile_ms": raw.get("setup_or_compile_ms"),
                    "frame_durations_ms": frame_ms,
                    "views_ms": views_ms,
                    "interactions_total": raw.get("interactions_total"),
                    "extrinsic_interactions": raw.get("extrinsic_interactions"),
                    "interactions_breakdown": raw.get("interactions_breakdown"),
                    "heap_peak_bytes": raw.get("heap_peak_bytes"),
                    "heap_allocated_words": raw.get("heap_allocated_words"),
                    "heap_freed_words": raw.get("heap_freed_words"),
                }
            )
            print(
                f"  {width}x{height}: wall={entry['process_wall_ms']:.1f} ms "
                f"normalize={entry['normalize_wall_ms']:.1f} ms "
                f"interactions={entry['interactions_total']} "
                f"extrinsic={entry['extrinsic_interactions']} "
                f"heap_peak={entry['heap_peak_bytes']}",
                flush=True,
            )
        else:
            print(f"  {width}x{height}: FAILED rc={rc} error={error}", file=sys.stderr, flush=True)
        runs.append(entry)

    verification = None
    if not args.skip_verify:
        verification = run_verify(args.timeout)
        if verification.get("all_identical"):
            print("verify: all 3 views pixel-identical to mesh-tiled reference", flush=True)
        else:
            print(f"verify: FAILED {verification.get('error')}", file=sys.stderr, flush=True)

    summary = {
        "experiment": "mesh-bench-flat",
        "workers": args.workers,
        "workload": {
            "assets": [
                "vine-city/references/gtavc/extracted/infernus.dff",
                "vine-city/references/gtavc/extracted/infernus.txd",
                "vine-city/references/gtavc/models/generic/wheels.DFF",
                "vine-city/references/gtavc/models/generic/wheels.TXD",
            ],
            "preprocessing": (
                "merged 16 textures (5 Infernus + 11 wheels), hide _dam/_vlo/_lo "
                "atomics, attach wheel_rim_l0 scaled 0.74 to wheel dummy frames, "
                "decode all textures into one linear atlas Buffer + tex_offsets/"
                "tex_alpha_kinds, compute bounds"
            ),
            "views": ["rear34", "top", "front34"],
            "cameras": {
                "clear": "0x1b222c",
                "center": "bounds.center",
                "dist": "bounds.radius * 2.15",
                "eye_side": "dir_scaled(-0.95, -1.15, 0.48, dist)",
                "up_z": [0, 0, 1],
                "eye_top": "dir_scaled(0.0001, 0.0, 1.0, dist)",
                "up_y": [0, 1, 0],
                "eye_front": "dir_scaled(0.75, 1.25, 0.55, dist)",
            },
            "renderer": "mesh-tiled/mesh_lib.vi render_view_bands into flat color/depth Buffers",
            "excluded_during_timed_bench": [
                "texture preview PPM exports",
                "mesh/stats JSON",
                "extra scenes",
                "Surface/Display present",
                "PPM/TGA screenshot export",
            ],
        },
        "measurement_notes": (
            "Each resolution is a separate hivm --headless process with --bench-raw "
            "and no --screenshot. Primary metrics are host process_wall_ms, "
            "normalize_wall_ms, interactions_total, extrinsic_interactions, "
            "heap_peak_bytes, heap_allocated_words/heap_freed_words. Per-view "
            "frame_durations_ms are host Instant spans bracketed by "
            "hivm:bench:begin_dep/end with explicit data dependencies; view work "
            "is gated in order rear34 -> top -> front34. Verification is a separate "
            "320x240 process using verify.vi that exports PPMs, compares pixel-exact "
            "to the verified mesh-tiled reference screenshots, then removes the "
            "temporary PPMs."
        ),
        "resolutions": runs,
        "verification": verification,
    }
    (HERE / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"wrote {HERE / 'summary.json'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
