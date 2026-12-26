#!/usr/bin/env python3
"""Render a native-backend drive demo: Littleha -> Little Haiti road loop.

Runs drive_demo.vi with the opt-in native software backend, captures frames,
encodes H.264 MP4 + GIF + contact sheet, and checks streaming sector changes
and route progress (Littleha -> Haiti, new sectors loaded/unloaded).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out" / "drive"
HV = ROOT / "target/release/hivm"
MP4 = OUT / "drive_littleha_haiti.mp4"
GIF = OUT / "drive_littleha_haiti.gif"
SHEET = OUT / "drive_littleha_haiti_contact_sheet.png"
REPORT = OUT / "drive_demo_report.json"
LOG = OUT / "drive_demo.log"

LIBS = [
    "--lib", "vine-city/revc",
    "--lib", "vine-city/librw",
    "--lib", "hivm/hivm",
    "--lib", "vine-city/kernel",
    "--lib", "provider=vine-city/experiments/librw-world/asset_source.vi",
    "--lib", "native_backend=vine-city/experiments/revc-render-backend/native_backend",
    "--lib", "backend_select=vine-city/experiments/revc-render-backend/select_native.vi",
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
    if log is not None and (proc.stdout or proc.stderr):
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


def read_ppm(path: Path):
    data = path.read_bytes()
    m = re.match(rb"P6\n(\d+) (\d+)\n255\n", data)
    if not m:
        raise ValueError(f"{path}: not P6 PPM")
    w, h = int(m.group(1)), int(m.group(2))
    pix = data[m.end():]
    if len(pix) != w * h * 3:
        raise ValueError(f"{path}: bad pixel count")
    return w, h, pix


def ppm_stats(path: Path) -> dict:
    w, h, p = read_ppm(path)
    non_bg = 0
    colors = set()
    for i in range(0, len(p), 3):
        c = (p[i], p[i + 1], p[i + 2])
        if c != (0x9F, 0xC5, 0xE8):
            non_bg += 1
        if len(colors) < 65536:
            colors.add(c)
    return {"width": w, "height": h, "non_bg": non_bg, "unique_colors": len(colors)}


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
            print(f"missing {HV}; run cargo build --release --bin hivm", file=sys.stderr)
            return 2
        for p in OUT.glob("frame_*.ppm"):
            p.unlink()
        t0 = time.perf_counter()
        proc = subprocess.run(
            [str(HV), "vine-city/experiments/revc-render-backend/drive_demo.vi", *LIBS],
            cwd=ROOT, capture_output=True, text=True,
        )
        elapsed = time.perf_counter() - t0
        log = proc.stdout + (proc.stderr or "")
        LOG.write_text(log)
        for line in log.splitlines():
            if line.startswith(("city ", "spawn_grounds", "drive_demo", "tick=", "capture frame=", "ALL_REVC")):
                if line.startswith("capture frame=") and not any(k in line for k in ("frame=0 ", "frame=1 ", "frame=20 ", "frame=60 ", "frame=100 ", "frame=140 ", "frame=180 ", "frame=220 ", "frame=260 ", "frame=300 ", "frame=340 ", "final=true")):
                    pass
                else:
                    print(line, flush=True)
        if proc.returncode != 0 or "ALL_REVC_DRIVE_DEMO ok=true" not in log:
            sys.stderr.write(log)
            return proc.returncode or 1
        print(f"render elapsed={elapsed:.2f}s log={LOG}", flush=True)
    else:
        elapsed = 0.0

    stats_path = OUT / "drive_demo_stats.json"
    if not stats_path.exists():
        print(f"missing {stats_path}", file=sys.stderr)
        return 1
    stats = json.loads(stats_path.read_text())
    frames = stats.get("frames", [])
    frame_files = [OUT / f["file"] for f in frames]
    if not frame_files or any(not p.exists() for p in frame_files):
        print("missing frame files", file=sys.stderr)
        return 1
    src_fps = 30.0 / float(stats.get("capture_every", 2))
    # ffmpeg image2 needs sequential frame_N.ppm from 0
    for i, p in enumerate(frame_files):
        expected = OUT / f"frame_{i}.ppm"
        if p != expected:
            print(f"unexpected frame numbering {p} != {expected}", file=sys.stderr)
            return 1

    # MP4: 2x nearest upscale + optional 30fps interpolation for smooth playback.
    vf = "scale=640:360:flags=neighbor"
    if src_fps < 29.0:
        vf += ",minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-framerate", f"{src_fps:g}", "-start_number", "0",
        "-i", str(OUT / "frame_%d.ppm"),
        "-vf", vf,
        "-c:v", "libx264", "-preset", "slow", "-crf", "18",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(MP4),
    ])
    # GIF: downsample to 10 fps / 480x270.
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-framerate", f"{src_fps:g}", "-start_number", "0",
        "-i", str(OUT / "frame_%d.ppm"),
        "-vf",
        "fps=10,scale=480:270:flags=neighbor,split[s0][s1];"
        "[s0]palettegen=max_colors=128:stats_mode=diff[p];"
        "[s1][p]paletteuse=dither=bayer:bayer_scale=3",
        "-loop", "0", str(GIF),
    ])
    # Contact sheet: 6 evenly spaced frames.
    magick = shutil.which("magick")
    if magick:
        n = len(frame_files)
        picks = sorted(set(int(round(i * (n - 1) / 5.0)) for i in range(6)))
        cmd = [magick, "montage"]
        for i in picks:
            fr = frames[i]
            pos = fr.get("pos", [0, 0, 0])
            area = "Little Haiti" if pos[1] > -319.0 else "Littleha"
            label = f'frame {fr["frame"]} · tick {fr["tick"]} · {area}'
            cmd += ["-label", label, str(frame_files[i])]
        cmd += [
            "-tile", "3x2", "-geometry", "640x360+6+22",
            "-background", "#1a1d24", "-fill", "white", "-pointsize", "14",
            str(SHEET),
        ]
        run(cmd)

    # Verification checks.
    start = stats.get("frames", [{}])[0].get("pos", [0, 0, 0])
    end = stats.get("vehicle_final_pos", [0, 0, 0])
    dist = math.dist(start, end)
    first_haiti = next(
        (fr for fr in frames if float(fr.get("pos", [0, 0, 0])[1]) > -319.0), None
    )
    # Waypoint indices in drive_demo.vi route_waypoints():
    # 0..11 are in Littleha (last one at y=-324.65); waypoint 12
    # (-1031.70,-314.60) is the first one inside Little Haiti (y > -319).
    # Reaching waypoint 12 (wi >= 13) plus final y > -319 proves crossing.
    boundary_wp = 12
    start_ids = set(stats.get("start_sector_ids", []))
    final_ids = set(stats.get("final_sector_ids", []))
    frame_hashes = [sha256(p) for p in frame_files]
    media = []
    for i, fr in enumerate(frames):
        st = ppm_stats(frame_files[i])
        media.append({"frame": fr["frame"], "tick": fr["tick"], "sha256": frame_hashes[i], **st})
    checks = {
        "marker_ok": True if args.reuse_frames else ("ALL_REVC_DRIVE_DEMO ok=true" in LOG.read_text()),
        # Map bounds: littleha.ipl y -1029..-312, haiti.ipl y -319..101.
        "route_crosses_into_little_haiti": (
            start[1] <= -319.0 and -319.0 < end[1] < 101.0 and end[1] > start[1] + 120.0
        ),
        "route_frames_show_boundary_crossing": (
            frames[0].get("pos", [0, 0, 0])[1] <= -319.0
            and first_haiti is not None
            and frames[-1].get("pos", [0, 0, 0])[1] > -319.0
        ),
        "route_progresses_past_boundary_waypoints": stats.get("waypoint_index", 0) >= boundary_wp + 1,
        "streaming_loaded_new_sectors": stats.get("streaming_sectors_loaded", 0) > stats.get("initial_sectors", 0),
        "streaming_unloaded_old_sectors": stats.get("streaming_sectors_unloaded", 0) > 0,
        "streaming_sector_set_changed": bool(final_ids) and start_ids != final_ids and not final_ids.issubset(start_ids),
        "streaming_collision_follows": stats.get("streaming_collision_added", 0) > stats.get("initial_sectors", 0)
            and stats.get("streaming_collision_removed", 0) > 0
            and stats.get("streaming_collision_active", -1) >= 0,
        "streaming_clean": stats.get("streaming_warnings", 1) == 0 and stats.get("streaming_missing_asset", 1) == 0 and stats.get("streaming_missing_collision", 1) == 0,
        "frames_many_distinct": len(frame_files) >= 40 and len(set(frame_hashes)) == len(frame_hashes),
        "frames_nonblank": all(m["non_bg"] > 1000 and m["unique_colors"] > 100 for m in media),
        "vehicle_on_ground": stats.get("vehicle_contacts", 0) >= 2 and stats.get("vehicle_health", 0) > 500.0,
    }
    mp = probe(MP4) if MP4.exists() else {}
    gp = probe(GIF) if GIF.exists() else {}
    checks.update({
        "mp4_h264": mp.get("codec") == "h264" and mp.get("pix_fmt") == "yuv420p",
        "mp4_640x360": mp.get("width") == 640 and mp.get("height") == 360,
        "mp4_nontrivial": mp.get("size_bytes", 0) > 100000,
        "gif_present": GIF.exists() and GIF.stat().st_size > 50000,
        "contact_sheet_present": SHEET.exists() and SHEET.stat().st_size > 10000,
    })
    ok = all(checks.values())
    report = {
        "ok": ok,
        "checks": checks,
        "backend": "native HIVM software rasterizer prototype (opt-in)",
        "render_elapsed_s": round(elapsed, 3),
        "frames": len(frame_files),
        "capture_every_ticks": stats.get("capture_every"),
        "source_fps": src_fps,
        "ticks": stats.get("ticks"),
        "route": {
            "start": start,
            "end": end,
            "distance": dist,
            "start_area": "Littleha" if start[1] <= -319 else "Little Haiti",
            "end_area": "Little Haiti" if end[1] > -319 else "Littleha",
            "waypoints": stats.get("waypoints"),
            "waypoint_index": stats.get("waypoint_index"),
            "boundary_waypoint_index": boundary_wp,
            "first_little_haiti_frame": first_haiti.get("frame") if first_haiti else None,
            "first_little_haiti_tick": first_haiti.get("tick") if first_haiti else None,
        },
        "streaming": {
            "initial_sectors": stats.get("initial_sectors"),
            "start_sector_ids": sorted(start_ids),
            "final_sector_ids": sorted(final_ids),
            "sectors_loaded": stats.get("streaming_sectors_loaded"),
            "sectors_unloaded": stats.get("streaming_sectors_unloaded"),
            "sectors_active": stats.get("streaming_sectors_active"),
            "models_loaded": stats.get("streaming_models_loaded"),
            "models_reused": stats.get("streaming_models_reused"),
            "models_evicted": stats.get("streaming_models_evicted"),
            "txds_loaded": stats.get("streaming_txds_loaded"),
            "collision_added": stats.get("streaming_collision_added"),
            "collision_removed": stats.get("streaming_collision_removed"),
            "collision_active": stats.get("streaming_collision_active"),
            "warnings": stats.get("streaming_warnings"),
        },
        "vehicle": {
            "final_pos": end,
            "health": stats.get("vehicle_health"),
            "contacts": stats.get("vehicle_contacts"),
        },
        "media": {"mp4": mp, "gif": gp, "mp4_sha256": sha256(MP4), "gif_sha256": sha256(GIF)},
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["checks"], indent=2))
    print(f"route {start} -> {end} dist={dist:.1f}m streaming loaded={stats.get('streaming_sectors_loaded')} unloaded={stats.get('streaming_sectors_unloaded')} sectors {sorted(start_ids)} -> {sorted(final_ids)}")
    print(f"wrote {REPORT} ok={ok}")
    if not args.keep_frames:
        for p in frame_files:
            p.unlink()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
