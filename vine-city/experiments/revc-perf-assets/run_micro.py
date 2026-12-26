#!/usr/bin/env python3
"""Run isolated phase microbenchmarks, reporting --bench-raw normalize wall."""
from __future__ import annotations
import json, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HV = ROOT / "target/release/hivm"
SRC = HERE / "micro_phases.vi"

def run(mode: str, baseline: bool = False, provider: str = "std") -> tuple[float, str]:
    s = SRC.read_text()
    old = '''  let args = io.args() as Array[String];
  let mode = if args.len() > 0 { args.get(0).assume() } else { "all".to_string() };'''
    assert old in s
    s = s.replace(old, f'  let mode = "{mode}";')
    tmp = Path("/tmp/opencode/micro_run.vi")
    tmp.write_text(s)
    raw = Path(f"/tmp/opencode/micro_{mode}.json")
    if raw.exists(): raw.unlink()
    revc = f"{ROOT}/vine-city/revc"
    librw = f"{ROOT}/vine-city/librw"
    if baseline:
        base = "/tmp/opencode/assets_baseline/vine-city"
        revc = f"{base}/revc"
        librw = f"{base}/librw"
    prov = (
        "vine-city/experiments/revc-perf-assets/asset_source.vi"
        if provider == "fast"
        else "vine-city/experiments/librw-world/asset_source.vi"
    )
    cmd = [
        str(HV), str(tmp),
        "--lib", revc, "--lib", librw, "--lib", "hivm/hivm",
        "--lib", "vine-city/kernel", "--lib", f"provider={prov}",
        "--headless", "--bench-raw", str(raw),
    ]
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    log = (p.stdout or "") + (p.stderr or "")
    if p.returncode != 0:
        print(log[-3000:])
        raise SystemExit(p.returncode)
    out_lines = [l for l in p.stdout.splitlines() if l.startswith("mode=")]
    data = json.loads(raw.read_text())
    return data["normalize_wall_ms"], (out_lines[0] if out_lines else "")

if __name__ == "__main__":
    modes = sys.argv[1:] or ["read_text"]
    baseline = "--baseline" in modes
    modes = [m for m in modes if not m.startswith("--")]
    provider = "fast" if "--fast" in sys.argv else "std"
    for m in modes:
        ms, out = run(m, baseline, provider)
        print(f"{m:12s} {ms/1000:8.3f}s  {out}")
