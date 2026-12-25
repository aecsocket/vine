#!/usr/bin/env python3
"""Benchmark tile sizes at a fixed resolution (default 960x540, 16 workers)."""
from __future__ import annotations
import argparse, json, os, re, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TIME_RE = re.compile(r"TIME elapsed=([\d.]+) user=([\d.]+) sys=([\d.]+) maxrss_kb=(\d+)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="256,128,64,32,16,8,4,2,1")
    ap.add_argument("--width", type=int, default=960)
    ap.add_argument("--height", type=int, default=540)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--skip-existing", action="store_true")
    args = ap.parse_args()
    outdir = HERE / "results" / f"tiles_w{args.workers}" / f"{args.width}x{args.height}"
    outdir.mkdir(parents=True, exist_ok=True)
    rows = []
    for ts_s in args.sizes.split(","):
        ts = int(ts_s.strip())
        raw_path = outdir / f"ts{ts}_bench_raw.json"
        log_path = outdir / f"ts{ts}.log"
        abs_raw = raw_path.relative_to(ROOT)
        cmd = [
            "/usr/bin/time", "-f", "TIME elapsed=%e user=%U sys=%S maxrss_kb=%M",
            "./target/release/hivm", f"vine-city/experiments/mesh-vine-tiled/main_ts{ts}.vi",
            "--lib", "vine-city/experiments/mesh-tiled/mesh_lib.vi",
            "--lib", "vine-city/experiments/mesh-vine-tiled/vine_tiled_lib.vi",
            "--lib", "hivm/hivm", "--headless", "--workers", str(args.workers),
            "--width", str(args.width), "--height", str(args.height),
            "--bench-raw", str(abs_raw),
        ]
        entry = {"tile_size": ts, "resolution": f"{args.width}x{args.height}", "workers": args.workers,
                 "command": " ".join(cmd), "raw_json": f"results/tiles_w{args.workers}/{args.width}x{args.height}/ts{ts}_bench_raw.json",
                 "log": f"results/tiles_w{args.workers}/{args.width}x{args.height}/ts{ts}.log"}
        if args.skip_existing and raw_path.exists() and log_path.exists():
            rc = 0
        else:
            try:
                with open(log_path, "w") as logf:
                    p = subprocess.run(cmd, cwd=ROOT, stdout=logf, stderr=subprocess.STDOUT, timeout=args.timeout)
                rc = p.returncode
            except subprocess.TimeoutExpired:
                rc = 124
                with open(log_path, "a") as logf:
                    logf.write(f"\nTIMEOUT after {args.timeout}s\n")
        entry["returncode"] = rc
        text = log_path.read_text(errors="replace") if log_path.exists() else ""
        if rc == 0 and raw_path.exists():
            raw = json.loads(raw_path.read_text())
            m = TIME_RE.search(text)
            if m:
                entry.update(elapsed_s=float(m.group(1)), user_s=float(m.group(2)), sys_s=float(m.group(3)), maxrss_kb=int(m.group(4)))
            durations = {int(e["frame"]): round(float(e["render_ms"]), 1) for e in raw["frame_durations_ms"]}
            entry.update(
                process_wall_ms=round(raw["process_wall_ms"], 1),
                normalize_wall_ms=round(raw["normalize_wall_ms"], 1),
                render_ms=durations,
                render_ms_total=round(sum(durations.values()), 1),
                interactions_total=raw["interactions_total"],
                extrinsic_interactions=raw["extrinsic_interactions"],
                heap_peak_bytes=raw["heap_peak_bytes"],
                workers_spawned=raw.get("workers_spawned"),
                workers_used=raw.get("workers_used"),
                worker_min=raw.get("worker_min"), worker_avg=raw.get("worker_avg"), worker_max=raw.get("worker_max"),
                work_move=raw.get("work_move"),
                avg_active=round(raw["time_total_ms"] / raw["normalize_wall_ms"], 2) if raw.get("time_total_ms") and raw.get("normalize_wall_ms") else None,
            )
            print(f"ts={ts:3d} rc=0 wall={entry.get('elapsed_s','?')}s heap={entry['heap_peak_bytes']/1048576:.1f}MiB rss={entry.get('maxrss_kb',0)/1024:.1f}MiB render={entry['render_ms_total']}ms active={entry.get('avg_active')}")
        else:
            tail = text[-800:].replace("\n", " | ")
            entry["error_tail"] = tail
            print(f"ts={ts:3d} rc={rc} FAILED: {tail[:300]}")
        rows.append(entry)
    summary_path = outdir / "summary.json"
    merged = {}
    if summary_path.exists():
        try:
            old = json.loads(summary_path.read_text())
            merged = {int(r["tile_size"]): r for r in old.get("rows", []) if "tile_size" in r}
        except Exception:
            merged = {}
    for r in rows:
        merged[int(r["tile_size"])] = r
    summary = {"width": args.width, "height": args.height, "workers": args.workers,
               "rows": [merged[k] for k in sorted(merged, reverse=True)]}
    summary_path.write_text(json.dumps(summary, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
