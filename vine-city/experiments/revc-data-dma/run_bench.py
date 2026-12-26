#!/usr/bin/env python3
"""Run the REVC_DATA_DMA generic data-movement benchmarks and summarize.

Runs the Vine benchmark script with `--bench-raw` markers, checks all
correctness assertions, and writes `results/summary.json` + `results/bench.log`.
Canonical invocation from the worktree root:

  export PATH="$HOME/.cargo/bin:$PATH"
  cargo build --release --bin hivm
  python3 vine-city/experiments/revc-data-dma/run_bench.py
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RESULTS = HERE / "results"
HV = ROOT / "target/release/hivm"

PATHS = [
    "data/handling.cfg",
    "data/weapon.dat",
    "models/hud.txd",
    "models/fonts.txd",
    "anim/ped.ifp",
    "models/generic.txd",
    "models/generic/wheels.DFF",
    "models/generic/wheels.TXD",
]


def labels() -> dict[int, str]:
    out: dict[int, str] = {}
    frame = 100
    for p in PATHS:
        out[frame] = f"asset:{p}:legacy_list"
        out[frame + 1] = f"asset:{p}:direct_read_into_buffer"
        frame += 2
    out[frame] = "asset:img:Infernus.DFF:legacy_list"
    out[frame + 1] = "asset:img:Infernus.DFF:direct_image_source"
    frame += 2
    out[frame] = "cursor:store_u32"
    out[frame + 1] = "cursor:write_next"
    frame += 2
    out[frame] = "cursor:load_u32"
    out[frame + 1] = "cursor:read_next"
    frame += 2
    out[frame] = "cursor:bulk_write_u32s"
    out[frame + 1] = "cursor:bulk_read_u32s"
    frame += 2
    out[frame] = "cursor:seek_read"
    out[frame + 1] = "cursor:arithmetic_control"
    return out


def run_once(n: int, raw_path: Path, log_path: Path) -> tuple[dict, str]:
    cmd = [
        str(HV),
        "vine-city/experiments/revc-data-dma/bench_data_dma.vi",
        "--lib", "hivm/hivm",
        "--lib", "vine-city/librw",
        "--lib", "vine-city/kernel",
        "--lib", "provider=vine-city/experiments/librw-world/asset_source.vi",
        "--headless",
        "--bench-raw", str(raw_path),
    ]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    log = proc.stdout + (proc.stderr or "")
    log_path.write_text(log)
    if proc.returncode != 0:
        raise SystemExit(f"benchmark failed rc={proc.returncode}\n{log}")
    if "ALL_DATA_DMA_BENCH ok=true" not in log:
        raise SystemExit(f"benchmark correctness failure\n{log}")
    raw = json.loads(raw_path.read_text())
    return raw, log


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()
    RESULTS.mkdir(parents=True, exist_ok=True)
    if not HV.exists():
        print(f"missing {HV}; run cargo build --release --bin hivm", file=sys.stderr)
        return 2
    lab = labels()
    runs = []
    last_log = ""
    for i in range(max(1, args.runs)):
        if i == 0:
            raw_path = RESULTS / "bench_raw.json"
            log_path = RESULTS / "bench.log"
        else:
            tmp = Path("/tmp/opencode")
            tmp.mkdir(parents=True, exist_ok=True)
            raw_path = tmp / f"revc-data-dma-bench-run{i+1}.json"
            log_path = tmp / f"revc-data-dma-bench-run{i+1}.log"
        raw, log = run_once(i, raw_path, log_path)
        runs.append(raw)
        last_log = log

    phases: dict[int, dict] = {}
    for raw in runs:
        for rec in raw["frame_memory"]:
            fr = rec["frame"]
            b, e = rec["begin"], rec["end"]
            entry = phases.setdefault(fr, {"render_ms": [], "metrics": None})
            entry["render_ms"].append(rec["render_ms"])
            metrics = {
                "interactions": e["interactions"] - b["interactions"],
                "extrinsic": e["extrinsic"] - b["extrinsic"],
                "heap_alloc_words": e["heap_alloc_words"] - b["heap_alloc_words"],
                "heap_free_words": e["heap_free_words"] - b["heap_free_words"],
                "heap_peak_words_delta": e["heap_peak_words"] - b["heap_peak_words"],
                "buffer_ext_calls": e.get("buffer_ext_calls", 0) - b.get("buffer_ext_calls", 0),
            }
            if entry["metrics"] is None:
                entry["metrics"] = metrics
            else:
                # interaction/heap counts should be deterministic; keep first
                pass

    summary_phases = []
    for fr in sorted(phases):
        e = phases[fr]
        summary_phases.append({
            "frame": fr,
            "label": lab.get(fr, str(fr)),
            "wall_ms_median": round(statistics.median(e["render_ms"]), 4),
            "wall_ms_runs": [round(x, 4) for x in e["render_ms"]],
            **e["metrics"],
        })

    by_label = {p["label"]: p for p in summary_phases}

    def pair_delta(base: str, new: str) -> dict:
        b, n = by_label[base], by_label[new]
        return {
            "base": base,
            "new": new,
            "wall_ms_base": b["wall_ms_median"],
            "wall_ms_new": n["wall_ms_median"],
            "wall_speedup": round(b["wall_ms_median"] / max(n["wall_ms_median"], 1e-9), 2),
            "interactions_base": b["interactions"],
            "interactions_new": n["interactions"],
            "interactions_ratio": round(b["interactions"] / max(n["interactions"], 1), 4),
            "extrinsic_base": b["extrinsic"],
            "extrinsic_new": n["extrinsic"],
            "heap_alloc_words_base": b["heap_alloc_words"],
            "heap_alloc_words_new": n["heap_alloc_words"],
            "heap_alloc_ratio": round(b["heap_alloc_words"] / max(n["heap_alloc_words"], 1), 4),
        }

    comparisons = {
        "cursor_write_vs_store": pair_delta("cursor:store_u32", "cursor:write_next"),
        "cursor_read_vs_load": pair_delta("cursor:load_u32", "cursor:read_next"),
        "cursor_write_vs_bulk_write": pair_delta("cursor:bulk_write_u32s", "cursor:write_next"),
        "cursor_read_vs_bulk_read": pair_delta("cursor:bulk_read_u32s", "cursor:read_next"),
        "cursor_seek_read_vs_load": pair_delta("cursor:load_u32", "cursor:seek_read"),
    }
    asset_pairs = []
    for p in PATHS + ["img:Infernus.DFF"]:
        if p.startswith("img:"):
            base = f"asset:{p}:legacy_list"
            new = f"asset:{p}:direct_image_source"
        else:
            base = f"asset:{p}:legacy_list"
            new = f"asset:{p}:direct_read_into_buffer"
        d = pair_delta(base, new)
        d["path"] = p
        asset_pairs.append(d)

    agg = {
        "runs": len(runs),
        "normalize_wall_ms_median": round(statistics.median(r["normalize_wall_ms"] for r in runs), 3),
        "interactions_total": runs[0]["interactions_total"],
        "extrinsic_interactions_total": runs[0]["extrinsic_interactions"],
        "heap_peak_bytes": runs[0]["heap_peak_bytes"],
        "heap_allocated_words": runs[0]["heap_allocated_words"],
        "heap_freed_words": runs[0]["heap_freed_words"],
        "buffer_stats": runs[0].get("buffer_stats", {}),
        "rss_peak_bytes_median": round(statistics.median(r.get("rss_peak_bytes", 0) for r in runs)),
        "phases": summary_phases,
        "comparisons": comparisons,
        "asset_pairs": asset_pairs,
    }
    (RESULTS / "summary.json").write_text(json.dumps(agg, indent=2) + "\n")
    print("label".ljust(52), "wall_ms", "interactions".rjust(12), "extrinsic".rjust(12), "heap_alloc_w".rjust(12))
    for p in summary_phases:
        print(p["label"].ljust(52),
              f"{p['wall_ms_median']:.3f}".rjust(8),
              f"{p['interactions']}".rjust(12),
              f"{p['extrinsic']}".rjust(12),
              f"{p['heap_alloc_words']}".rjust(12))
    print(f"normalize_wall_ms_median={agg['normalize_wall_ms_median']} "
          f"total_interactions={agg['interactions_total']} heap_peak_bytes={agg['heap_peak_bytes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
