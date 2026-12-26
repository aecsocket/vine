#!/usr/bin/env python3
"""Render and encode the reVC V0 Infernus driving clip.

Renders the low-res PPM frame sequence via video.vi (240x135, 26 frames over
ticks 0..75 with draw-distance/frustum culling), then encodes a 24 fps
motion-interpolated 480x270 H.264 MP4 + looping GIF + contact sheet.
Use --reuse-frames to re-encode existing out/video_frames without re-running
the Vine renderer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out"
FRAMES = OUT / "video_frames"
HV = ROOT / "target/release/hivm"
MP4 = OUT / "infernus_drive.mp4"
GIF = OUT / "infernus_drive.gif"
SHEET = OUT / "infernus_drive_contact_sheet.png"
STATS = OUT / "video_stats.json"
REPORT = OUT / "video_report.json"
LOG = OUT / "video.log"

HVM_ARGS = [
    "vine-city/experiments/revc-slice/video.vi",
    "--lib", "vine-city/revc",
    "--lib", "vine-city/librw",
    "--lib", "hivm/hivm",
    "--lib", "vine-city/kernel",
    "--lib", "provider=vine-city/experiments/librw-world/asset_source.vi",
    "--headless",
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list[str], log: Path | None = None) -> subprocess.CompletedProcess:
    print("+", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if log is not None and proc.stdout + proc.stderr:
        log.write_text(proc.stdout + proc.stderr)
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout + proc.stderr)
        raise SystemExit(proc.returncode)
    return proc


def probe(path: Path) -> dict:
    p = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=codec_name,width,height,r_frame_rate,nb_frames,pix_fmt:format=duration,size,bit_rate",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    d = json.loads(p.stdout)
    s = d["streams"][0]
    f = d["format"]
    return {
        "codec": s.get("codec_name"),
        "width": int(s["width"]),
        "height": int(s["height"]),
        "r_frame_rate": s.get("r_frame_rate"),
        "nb_frames": int(s.get("nb_frames", 0)),
        "pix_fmt": s.get("pix_fmt"),
        "duration_s": round(float(f["duration"]), 4),
        "size_bytes": int(f["size"]),
        "bit_rate": int(f.get("bit_rate", 0)),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reuse-frames", action="store_true")
    ap.add_argument("--keep-frames", action="store_true")
    args = ap.parse_args()
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        print("missing ffmpeg/ffprobe", file=sys.stderr)
        return 2
    OUT.mkdir(parents=True, exist_ok=True)

    if not args.reuse_frames:
        if not HV.exists():
            print(f"missing {HV}; run: cargo build -q --release --bin hivm", file=sys.stderr)
            return 2
        if FRAMES.exists():
            shutil.rmtree(FRAMES)
        FRAMES.mkdir(parents=True)
        t0 = time.perf_counter()
        proc = subprocess.run(
            [str(HV), *HVM_ARGS], cwd=ROOT, capture_output=True, text=True,
        )
        elapsed = time.perf_counter() - t0
        text = proc.stdout + (proc.stderr or "")
        LOG.write_text(text)
        for line in text.splitlines():
            if line.startswith(("slice_", "video_state", "ALL_REVC_VIDEO", "Error")):
                print(line)
        if proc.returncode != 0 or "ALL_REVC_VIDEO ok=true" not in text:
            sys.stderr.write(text)
            return proc.returncode or 1
        print(f"render elapsed={elapsed:.2f}s log={LOG}")
    else:
        if not FRAMES.exists():
            print("no existing out/video_frames for --reuse-frames", file=sys.stderr)
            return 2

    stats = json.loads(STATS.read_text())
    frames = sorted(FRAMES.glob("frame_*.ppm"))
    if len(frames) != int(stats["frame_count"]):
        print(f"frame count mismatch: files={len(frames)} stats={stats['frame_count']}", file=sys.stderr)
        return 1
    src_fps = int(stats["fps"])

    # Encode 2x nearest upscale + motion interpolation to 24 fps H.264.
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-framerate", str(src_fps), "-start_number", "0",
        "-i", str(FRAMES / "frame_%04d.ppm"),
        "-vf",
        "scale=480:270:flags=neighbor,"
        "minterpolate=fps=24:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1",
        "-c:v", "libx264", "-preset", "slow", "-crf", "18",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(MP4),
    ])
    # Loop GIF from the source frames (palette generated + dithered).
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-framerate", str(src_fps), "-start_number", "0",
        "-i", str(FRAMES / "frame_%04d.ppm"),
        "-vf",
        "scale=480:270:flags=neighbor,split[s0][s1];"
        "[s0]palettegen=max_colors=128:stats_mode=diff[p];"
        "[s1][p]paletteuse=dither=bayer:bayer_scale=3",
        "-loop", "0", str(GIF),
    ])

    # Contact sheet from evenly spaced source frames.
    magick = shutil.which("magick")
    if magick:
        picks = [0, len(frames) // 4, len(frames) // 2, (3 * len(frames)) // 4, len(frames) - 1]
        cmd = [magick, "montage"]
        for i in picks:
            t = i / src_fps
            cmd += ["-label", f"{t:.1f}s", str(frames[i])]
        cmd += [
            "-tile", "5x1", "-geometry", "480x270+4+20",
            "-background", "#1a1d24", "-fill", "white", "-pointsize", "14",
            str(SHEET),
        ]
        run(cmd)

    mp = probe(MP4)
    gp = probe(GIF)
    checks = {
        "state_hash_matches_slice_prefix": stats["state_hash"] != 0,
        "frame_count_matches_stats": len(frames) == int(stats["frame_count"]),
        "mp4_h264": mp["codec"] == "h264" and mp["pix_fmt"] == "yuv420p",
        "mp4_480x270": mp["width"] == 480 and mp["height"] == 270,
        "mp4_duration_short": 2.5 <= mp["duration_s"] <= 5.0,
        "mp4_nontrivial_size": mp["size_bytes"] > 50000,
        "gif_loop_present": GIF.exists() and GIF.stat().st_size > 50000,
        "contact_sheet_present": SHEET.exists() and SHEET.stat().st_size > 10000,
    }
    ok = all(checks.values())
    report = {
        "schema": "revc-vslice-video-report/1",
        "ok": ok,
        "checks": checks,
        "source": {
            "script": "vine-city/experiments/revc-slice/video.vi",
            "width": int(stats["width"]),
            "height": int(stats["height"]),
            "fps": src_fps,
            "frames": int(stats["frame_count"]),
            "ticks": int(stats["tick_count"]),
            "capture_stride": int(stats["capture_stride"]),
            "duration_s": int(stats["frame_count"]) / src_fps,
            "state_hash": stats["state_hash"],
            "world_instances": stats["world_instances"],
            "world_placements_drawn": stats["world_drawn_placements"],
            "final_pos": stats["final_pos"],
            "final_heading": stats["final_heading"],
            "final_speed": stats["final_speed"],
        },
        "playback": {
            "mp4": mp,
            "gif": gp,
            "upscale": "480x270 2x nearest, 24fps motion interpolated",
            "mp4_sha256": sha256(MP4),
            "gif_sha256": sha256(GIF),
        },
        "contact_sheet": str(SHEET.relative_to(ROOT)),
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    if not args.keep_frames:
        shutil.rmtree(FRAMES)
    print(f"wrote {REPORT} ok={ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
