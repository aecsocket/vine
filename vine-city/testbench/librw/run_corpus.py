#!/usr/bin/env python3
"""Extract/prepare the stable VC oracle corpus and run both data dumpers.

Uses `corpus_manifest.json` (relative install sources/archive entry names only;
no game bytes committed).  Archive entries are extracted under a temp/work dir
(default `/tmp/opencode/librw-oracle-corpus`, override with
`--work-dir`/`LIBRW_CORPUS_DIR`).  Runs `librw_dump` and the Vine librw-core
dumper on the identical job order, then `compare_librw_core.py`.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import run_vine_librw_dump as vd  # noqa: E402


def read_img_dir(dir_path: Path):
    raw = dir_path.read_bytes()
    entries = {}
    for i in range(0, len(raw) - 31, 32):
        off, size, name = struct.unpack_from("<II24s", raw, i)
        name = name.split(b"\0", 1)[0].decode("ascii", "replace")
        if name:
            entries.setdefault(name.lower(), (name, off, size))
    return entries


def resolve_asset(spec: dict, asset_root: Path, work_dir: Path, cache: dict) -> Path:
    if "source" in spec:
        p = asset_root / spec["source"]
        if not p.exists():
            raise FileNotFoundError(f"missing asset {p}")
        return p
    archive = spec["archive"]
    entry = spec["entry"]
    out_dir = work_dir / "extracted"
    key = (archive.lower(), entry.lower())
    if key in cache:
        return cache[key]
    dir_path = asset_root / archive
    img_path = dir_path.with_suffix(".img")
    entries = cache.get(("__dir__", str(dir_path)))
    if entries is None:
        entries = read_img_dir(dir_path)
        cache[("__dir__", str(dir_path))] = entries
    found = entries.get(entry.lower())
    if not found:
        raise FileNotFoundError(f"missing archive entry {entry} in {dir_path}")
    real_name, off, size = found
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / real_name
    # Reuse extraction if present and size matches sector payload.
    expected = size * 2048
    if not out.exists() or out.stat().st_size < expected or out.stat().st_size > expected:
        with open(img_path, "rb") as f:
            f.seek(off * 2048)
            data = f.read(expected)
        out.write_bytes(data)
    cache[key] = out
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(HERE / "corpus_manifest.json"))
    ap.add_argument("--asset-root", default=os.environ.get("GTAVC_ASSET_DIR"))
    ap.add_argument("--work-dir", default=os.environ.get(
        "LIBRW_CORPUS_DIR", "/tmp/opencode/librw-oracle-corpus"))
    ap.add_argument("--oracle-bin", default=None)
    ap.add_argument("--comparison-out", default=None)
    ap.add_argument("--summary-out", default=None)
    ap.add_argument("--skip-dump", action="store_true",
                    help="reuse existing oracle/vine JSON in work dir")
    args = ap.parse_args()

    manifest = json.loads(Path(args.manifest).read_text())
    asset_root = Path(args.asset_root or ROOT / manifest["install_root_default"])
    if not asset_root.exists():
        print(f"missing VC install root {asset_root} (set GTAVC_ASSET_DIR)", file=sys.stderr)
        return 2
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    cache: dict = {}
    oracle_args = []
    txd_jobs: list[tuple[str, str]] = []
    clump_jobs: list[tuple[str, str, str, int]] = []
    asset_paths = {}
    for asset in manifest["assets"]:
        aid = asset["id"]
        paths = {}
        if "dff" in asset:
            paths["dff"] = resolve_asset(asset["dff"], asset_root, work_dir, cache)
        if "txd" in asset:
            paths["txd"] = resolve_asset(asset["txd"], asset_root, work_dir, cache)
        asset_paths[aid] = paths
        if "dff" in paths and "txd" in paths and asset.get("pair", True):
            oracle_args += ["--pair", f"{paths['dff']},{paths['txd']}"]
            idx = len(txd_jobs)
            txd_jobs.append((paths["txd"].name, str(paths["txd"])))
            clump_jobs.append((paths["dff"].name, str(paths["dff"]), str(paths["txd"]), idx))
        else:
            if "txd" in paths:
                oracle_args += ["--txd", str(paths["txd"])]
                txd_jobs.append((paths["txd"].name, str(paths["txd"])))
            if "dff" in paths:
                oracle_args += ["--dff", str(paths["dff"])]
                clump_jobs.append((paths["dff"].name, str(paths["dff"]), "", -1))

    print(f"corpus: {len(manifest['assets'])} assets, {len(txd_jobs)} txds, "
          f"{len(clump_jobs)} clumps; work_dir={work_dir}")
    oracle_json = work_dir / "librw_oracle_corpus.json"
    vine_json = work_dir / "vine_librw_corpus.json"
    if not args.skip_dump:
        oracle_bin = Path(args.oracle_bin) if args.oracle_bin else (
            Path(os.environ.get("LIBRW_ORACLE_BUILD", "/tmp/opencode/librw-oracle-build"))
            / "bin/librw_dump")
        if not oracle_bin.exists():
            subprocess.run(["bash", str(HERE / "build.sh"), "dump"], cwd=ROOT, check=True)
        if not oracle_bin.exists():
            print(f"missing oracle binary {oracle_bin}", file=sys.stderr)
            return 1
        cmd = [str(oracle_bin)] + oracle_args + ["--compact", "--out", str(oracle_json)]
        print("+ oracle dump ->", oracle_json)
        r = subprocess.run(cmd, cwd=ROOT)
        if r.returncode != 0:
            return r.returncode
        print(f"+ vine librw-core dump ({len(clump_jobs)} clumps, {len(txd_jobs)} txds)")
        proc = vd.run_dumper(txd_jobs, clump_jobs, vine_json)
        try:
            json.loads(vine_json.read_text())
        except Exception:
            sys.stderr.write(proc.stdout + proc.stderr)
            return proc.returncode or 1
        if proc.returncode != 0:
            sys.stderr.write(f"[vine corpus dump] hivm exit {proc.returncode} after valid JSON\n")

    comparison_out = Path(args.comparison_out) if args.comparison_out else (
        work_dir / "corpus_comparison.json")
    cmp_cmd = [
        sys.executable, str(HERE / "compare_librw_core.py"),
        "--oracle", str(oracle_json), "--vine", str(vine_json),
        "--report", str(comparison_out),
    ]
    r = subprocess.run(cmp_cmd, cwd=ROOT)
    report = json.loads(comparison_out.read_text())
    summary = {
        "manifest": str(Path(args.manifest).relative_to(ROOT)),
        "work_dir": str(work_dir),
        "assets": [
            {
                "id": a["id"], "category": a.get("category"),
                "features": a.get("features", []),
                "has_dff": "dff" in a, "has_txd": "txd" in a,
            }
            for a in manifest["assets"]
        ],
        "comparison": report["summary"],
        "per_asset": {
            "txds": [{"label": x["label"], "ok": x["ok"], "checks": x["checks"],
                      "mismatch_count": x["mismatch_count"]} for x in report["txds"]],
            "clumps": [{"label": x["label"], "ok": x["ok"], "checks": x["checks"],
                        "mismatch_count": x["mismatch_count"]} for x in report["clumps"]],
        },
        "known_gaps": report["known_gaps"],
        "mismatches": [
            {"kind": "txd", "label": x["label"], "mismatches": x["mismatches"][:10]}
            for x in report["txds"] if not x["ok"]
        ] + [
            {"kind": "clump", "label": x["label"], "mismatches": x["mismatches"][:15]}
            for x in report["clumps"] if not x["ok"]
        ],
    }
    if args.summary_out:
        Path(args.summary_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.summary_out).write_text(json.dumps(summary, indent=2) + "\n")
    print(f"corpus summary: ok={report['summary']['ok']} "
          f"checks={report['summary']['matched']}/{report['summary']['checks']} "
          f"failed_assets={report['summary']['failed_assets']} "
          f"known_gaps={report['summary']['known_gap_count']} -> {comparison_out}")
    return 0 if report["summary"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
