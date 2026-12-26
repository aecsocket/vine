#!/usr/bin/env python3
"""Run the canonical Vine City benchmark and assemble bench/bench.json.

Only orchestration/report assembly lives here. Rendering, rasterization,
frame looping, host timing hooks, IVM stats, and PPM screenshot output are all
performed by the release `hivm` binary (Vine scene/rasterizer + host runner).
"""
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]  # worktree root
BENCH = HERE  # vine-city/experiments/surface-display/bench

WIDTH = 192
HEIGHT = 144
FRAMES = 5
WARMUP = 1
EXPECTED_TOTAL_FRAMES = FRAMES + WARMUP


def main():
    os.environ["PATH"] = os.path.expanduser("~/.cargo/bin") + os.pathsep + os.environ.get("PATH", "")

    build_cmd = ["cargo", "build", "-q", "--release", "--bin", "hivm"]
    subprocess.run(build_cmd, cwd=ROOT, check=True)

    out_ppm = BENCH / "out.ppm"
    preview_png = BENCH / "preview.png"
    bench_json = BENCH / "bench.json"
    raw_path = BENCH / "raw.json"
    rel_hivm = "./target/release/hivm"
    rel_scene = "vine-city/experiments/surface-display/bench/bench_scene.vi"
    rel_renderer = "vine-city/experiments/surface-display/renderer.vi"
    rel_out = "vine-city/experiments/surface-display/bench/out.ppm"
    hivm_cmd = [
        rel_hivm,
        rel_scene,
        "--lib", "hivm/hivm",
        "--lib", rel_renderer,
        "--headless",
        "--width", str(WIDTH),
        "--height", str(HEIGHT),
        "--screenshot", rel_out,
        "--bench-raw", "vine-city/experiments/surface-display/bench/raw.json",
    ]

    wall_start = time.perf_counter()
    proc = subprocess.run(hivm_cmd, cwd=ROOT, check=True, capture_output=True, text=True)
    total_wall_ms = (time.perf_counter() - wall_start) * 1000.0
    if proc.stdout:
        print(proc.stdout, end="")
    if proc.stderr:
        print(proc.stderr, end="", file=sys.stderr)

    raw = json.loads(raw_path.read_text())
    raw_path.unlink(missing_ok=True)

    durations = {int(entry["frame"]): float(entry["render_ms"]) for entry in raw["frame_durations_ms"]}
    if sorted(durations) != list(range(EXPECTED_TOTAL_FRAMES)):
        raise SystemExit(f"unexpected recorded frames: {sorted(durations)} (expected 0..{EXPECTED_TOTAL_FRAMES - 1})")
    per_frame = [round(durations[i], 3) for i in range(WARMUP, WARMUP + FRAMES)]
    median = round(statistics.median(per_frame), 3)
    mean = round(statistics.fmean(per_frame), 3)
    total_timed = round(sum(per_frame), 3)

    checker = subprocess.run(
        ["python3", str(ROOT / "vine-city/testbench/check_output.py"), str(out_ppm), "--json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    verification = json.loads(checker.stdout)
    if checker.returncode != 0 or not verification.get("ok"):
        print(checker.stdout)
        raise SystemExit(f"check_output failed with exit code {checker.returncode}")

    try:
        from PIL import Image
        Image.open(out_ppm).save(preview_png)
    except Exception as exc:  # preview optional
        print(f"note: could not write PNG preview: {exc}", file=sys.stderr)

    spans_per_frame = HEIGHT * ((WIDTH + 15) // 16)
    spans_total = spans_per_frame * EXPECTED_TOTAL_FRAMES
    pixels = WIDTH * HEIGHT

    report = {
        "implementation": "surface-display-vine-swrast",
        "resolution": [WIDTH, HEIGHT],
        "scene": "vine-city-bench-v1",
        "frames": FRAMES,
        "warmup_frames": WARMUP,
        "render_ms_per_frame": per_frame,
        "render_ms_median": median,
        "render_ms_mean": mean,
        "render_ms_total_timed": total_timed,
        "total_wall_ms": round(total_wall_ms, 3),
        "setup_or_compile_ms": round(raw["setup_or_compile_ms"], 3) if raw.get("setup_or_compile_ms") is not None else None,
        "interactions_total": raw["interactions_total"],
        "extrinsic_interactions": raw["extrinsic_interactions"],
        "heap_peak_bytes": raw["heap_peak_bytes"],
        "impl_stats": {
            "renderer": "Vine RenderWare-style object layer + software rasterizer (renderer.vi)",
            "surface_handles_created": 1,
            "surface_handles_released": 1,
            "surface_format": "RGB888 (0x00RRGGBB)",
            "surface_bulk_upload": "write_span(16 pixels/chunk)",
            "bulk_span_width": 16,
            "surface_spans_per_frame": spans_per_frame,
            "surface_spans_declared_all_frames": spans_total,
            "present_mode": "sync blit/copy to headless PPM screenshot via presenter worker",
            "present_count": 1,
            "frames_rendered_total": EXPECTED_TOTAL_FRAMES,
            "timed_frames": FRAMES,
            "rasterizer": "edge-function triangle fill; near-plane clip; depth test less + write; flat unlit exact RGB; backface cull off",
            "local_buffers": f"Array[N32] color {pixels} px + Array[F32] depth {pixels} px per frame",
            "clear_per_frame": "Surface::clear(RGB(16,16,24)) bulk clear + local color Array initialized to clear color, then full surface uploaded by bulk spans",
            "clear_color": [16, 16, 24],
            "triangles": 18,
            "warmup_render_ms": round(durations[0], 3),
            "interactions_breakdown": raw["interactions_breakdown"],
            "heap_allocated_words": raw["heap_allocated_words"],
            "heap_freed_words": raw["heap_freed_words"],
            "normalize_wall_ms": round(raw["normalize_wall_ms"], 3),
            "process_wall_ms": round(raw["process_wall_ms"], 3),
            "stats_source": "IVM Runtime Stats after full normalize; covers all 6 frames + final present/screenshot + epilogue (not compile)",
        },
        "verification": verification,
        "command": " ".join(hivm_cmd),
        "notes": (
            "Timed with 6 total Vine frames (1 warmup + 5 timed) into the same Surface; "
            "render_ms comes from host Instant via hivm:bench:begin/end extrinsics bracketing "
            "each frame's local clear/rasterize/flush (excludes Vine compilation, final present/"
            "screenshot, checker, and JSON assembly). total_wall_ms is wall time around the "
            "entire hivm subprocess including ~compile and final PPM write; setup_or_compile_ms "
            "is in-process Vine compilation+backend time. interactions_total/extrinsic_interactions/"
            "heap_peak_bytes are IVM Stats for the whole normalized run (all 6 frames, final present, "
            "epilogue; includes benchmark extrinsics), not timed frames only. heap_peak_bytes = "
            "stats.mem_heap * 8. Clear is performed by initializing the local full-frame colour "
            "buffer to clear_color and bulk-uploading the whole surface each frame (write_span "
            "16 pixels/call). Rendered through Surface capability and presented via Display. "
            "Canonical output matches golden.ppm with zero differing pixels. Driver: "
            "python3 vine-city/experiments/surface-display/bench/run_bench.py"
        ),
    }
    bench_json.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({
        "ok": verification["ok"],
        "render_ms_per_frame": per_frame,
        "render_ms_median": median,
        "render_ms_mean": mean,
        "total_wall_ms": round(total_wall_ms, 3),
        "interactions_total": raw["interactions_total"],
        "extrinsic_interactions": raw["extrinsic_interactions"],
        "heap_peak_bytes": raw["heap_peak_bytes"],
    }, indent=2))


if __name__ == "__main__":
    main()
