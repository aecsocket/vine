#!/usr/bin/env python3
"""Run librw core↔plugins/writers experiment, then verify with librw oracle.

Usage:
  python3 vine-city/experiments/librw-wire/run.py [--bin path/to/hivm]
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
MAIN = HERE / "main.vi"
OUT_DIR = Path("/tmp/opencode/librw-wire")


def resolve_bin(explicit: str | None) -> Path:
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    if os.environ.get("HIVM_BIN"):
        candidates.append(Path(os.environ["HIVM_BIN"]))
    candidates.append(ROOT / "target/release/hivm")
    for c in candidates:
        if c.exists():
            return c
    env = os.environ.copy()
    env["PATH"] = os.path.expanduser("~/.cargo/bin") + os.pathsep + env.get("PATH", "")
    subprocess.run(["cargo", "build", "-q", "--release", "--bin", "hivm"], cwd=ROOT, env=env, check=True)
    return ROOT / "target/release/hivm"


def find_oracle() -> Path | None:
    cands = [
        Path("/tmp/opencode/librw-oracle-build/bin/librw_dump"),
        ROOT / "vine-city/testbench/librw/bin/librw_dump",
    ]
    for c in cands:
        if c.exists():
            return c
    return None


def simplify_clump(c: dict) -> dict:
    out = {}
    for k in ("version", "build", "num_frames", "num_atomics", "num_lights",
              "num_cameras", "totals", "world_bounds", "loaded"):
        if k in c:
            out[k] = c[k]
    out["frames"] = [
        (f.get("name"), f.get("parent"), f.get("local_matrix_hash"),
         f.get("ltm_hash"), f.get("hanim"), f.get("user_data"))
        for f in c.get("frames", [])
    ]
    out["atomics"] = [
        (a.get("frame"), a.get("geometry"), a.get("flags"),
         a.get("matfx_effects"), a.get("pipeline"),
         a.get("legacy_skin_hierarchy"), a.get("bounding_sphere"),
         a.get("world_bounding_sphere"))
        for a in c.get("atomics", [])
    ]
    out["geometries"] = [
        (g.get("flags"), g.get("num_vertices"), g.get("num_triangles"),
         g.get("num_morph_targets"), g.get("num_texcoord_sets"),
         g.get("has_colors"), g.get("has_mesh_header"), g.get("native"),
         g.get("bounding_sphere"), g.get("local_bounds"),
         g.get("positions"), g.get("normals"), g.get("uv_sets"),
         g.get("colors"), g.get("triangles"), g.get("mesh"),
         g.get("skin"), g.get("user_data"), g.get("materials"))
        for g in c.get("geometries", [])
    ]
    out["hanim_hierarchies"] = c.get("hanim_hierarchies")
    return out


def strip_source(x):
    if isinstance(x, dict):
        return {k: strip_source(v) for k, v in x.items() if k != "source"}
    if isinstance(x, list):
        return [strip_source(v) for v in x]
    return x


def simplify_txd(t: dict) -> dict:
    out = {k: t.get(k) for k in ("version", "build", "header_num_textures",
                                 "device", "texture_count")}
    out["textures"] = []
    for tex in t.get("textures", []):
        item = {k: v for k, v in tex.items() if k not in ("raw_extensions",)}
        out["textures"].append(strip_source(item))
    return out


def run_oracle(oracle: Path, args: list[str], out_path: Path) -> dict | None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [str(oracle), *args, "--compact", "--out", str(out_path)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0 or not out_path.exists():
        print(f"oracle failed: {proc.returncode} {proc.stderr[:300]}")
        return None
    try:
        return json.loads(out_path.read_text())
    except Exception as e:
        print(f"oracle json parse failed: {e}")
        return None


def compare_oracle_pair(oracle: Path, name: str, dff: Path, txd: Path,
                        orig_dff: Path, orig_txd: Path) -> dict:
    res: dict = {"ok": True, "checks": {}}
    ow = OUT_DIR / f"oracle_{name}_written.json"
    oo = OUT_DIR / f"oracle_{name}_orig.json"
    written = run_oracle(oracle, ["--pair", f"{dff},{txd}"], ow)
    original = run_oracle(oracle, ["--pair", f"{orig_dff},{orig_txd}"], oo)
    if written is None:
        res["checks"]["written_loads"] = False
        res["ok"] = False
        return res
    res["checks"]["written_loads"] = bool(written.get("clumps")) and bool(written.get("txds"))
    if original is not None:
        wc = written["clumps"][0]
        oc = original["clumps"][0]
        clump_match = simplify_clump(wc) == simplify_clump(oc)
        res["checks"]["clump_semantic_match"] = clump_match
        wt = written["txds"][0]
        ot = original["txds"][0]
        txd_match = simplify_txd(wt) == simplify_txd(ot)
        res["checks"]["txd_semantic_match"] = txd_match
        if not clump_match:
            a, b = simplify_clump(oc), simplify_clump(wc)
            for k in a:
                if a[k] != b.get(k):
                    res[f"clump_diff_{k}"] = True
        if not txd_match:
            res["txd_match_detail"] = "see oracle json"
        res["ok"] = res["ok"] and clump_match and txd_match
    else:
        res["checks"]["orig_parse"] = False
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", help="path to hivm executable")
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args()
    hivm = resolve_bin(args.bin)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(hivm), str(MAIN),
        "--lib", str(ROOT / "hivm/hivm"),
        "--lib", str(ROOT / "vine-city/librw"),
        "--headless", "--workers", str(args.workers),
    ]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    (HERE / "run.log").write_text(proc.stdout + proc.stderr)
    sys.stdout.write(proc.stdout[-6000:])
    sys.stderr.write(proc.stderr[-2000:])
    passes = len(re.findall(r"^PASS ", proc.stdout, re.M))
    fails = len(re.findall(r"^FAIL ", proc.stdout, re.M))
    ok = proc.returncode == 0 and fails == 0 and "fails=0" in proc.stdout

    # Parse key summary lines and independently validate them.
    checks: dict = {"hivm_ok": ok, "passes": passes, "fails": fails}
    for m in re.finditer(r"^wirewrite (\S+) .*frames_ok=(\w+) geoms_ok=(\w+) atomics_ok=(\w+) resolved_ok=(\w+)",
                         proc.stdout, re.M):
        name, fr, ge, at, re_ = m.groups()
        checks[f"write_{name}"] = all(x == "true" for x in (fr, ge, at, re_))
    for m in re.finditer(r"^wiretxd (\S+) textures=(\d+) .*meta_ok=(\w+) pixels_ok=(\w+)",
                         proc.stdout, re.M):
        name, nt, meta, px = m.groups()
        checks[f"txd_{name}"] = meta == "true" and px == "true" and int(nt) > 0
    for m in re.finditer(r"^wirereal (\S+) frames=(\d+) frame_names=(\d+) geoms=(\d+) mats=(\d+) atomics=(\d+) hanim=(\d+) hanim_nodes=(\d+) binmesh=(\d+) matfx=(\d+) matfx_env=(\d+) .* skin=(\d+)",
                         proc.stdout, re.M):
        name, fr, fn, ge, ma, at, ha, hn, bm, mf, me, sk = m.groups()
        expected_ok = int(fr) > 0 and int(fn) == int(fr) and int(bm) == int(ge)
        checks[f"real_{name}"] = expected_ok
        if name == "infernus":
            checks["real_infernus_plugins"] = (
                int(ha) == int(fr) and int(mf) > 0 and int(me) > 0 and int(sk) == 0)
        if name == "player":
            checks["real_player_skin_hanim"] = int(sk) == 1 and int(hn) == 24
    for m in re.finditer(r"^wirelc (\S+) lights=(\d+) cameras=(\d+)", proc.stdout, re.M):
        label, li, ca = m.groups()
        checks[f"lc_{label}"] = int(li) == 1 and int(ca) == 1
    for m in re.finditer(r"^wiregl3 size=(\d+) rt_size=(\d+) hash=(\d+) rt_hash=(\d+)", proc.stdout, re.M):
        sz, rsz, h, rh = m.groups()
        checks["gl3_roundtrip"] = int(sz) > 0 and int(rsz) > 0 and h == rh and int(h) != 0
    for m in re.finditer(r"^wired9 size=(\d+) rt_size=(\d+) hash=(\d+) rt_hash=(\d+)", proc.stdout, re.M):
        sz, rsz, h, rh = m.groups()
        checks["d3d9_roundtrip"] = int(sz) > 0 and int(rsz) > 0 and h == rh and int(h) != 0

    oracle = find_oracle()
    oracle_report = {"available": oracle is not None}
    if oracle is not None:
        pairs = [
            ("infernus",
             ROOT / "vine-city/references/gtavc/extracted/infernus.dff",
             ROOT / "vine-city/references/gtavc/extracted/infernus.txd"),
            ("wheels",
             ROOT / "vine-city/references/gtavc/models/generic/wheels.DFF",
             ROOT / "vine-city/references/gtavc/models/generic/wheels.TXD"),
            ("admiral", Path("/tmp/opencode/librw_corpus/admiral.dff"),
             Path("/tmp/opencode/librw_corpus/admiral.txd")),
            ("banshee", Path("/tmp/opencode/librw_corpus/banshee.dff"),
             Path("/tmp/opencode/librw_corpus/banshee.txd")),
            ("player", Path("/tmp/opencode/librw_corpus/player.dff"),
             Path("/tmp/opencode/librw_corpus/player.txd")),
        ]
        for name, odff, otxd in pairs:
            wdff = OUT_DIR / f"{name}.dff"
            wtxd = OUT_DIR / f"{name}.txd"
            if not (wdff.exists() and wtxd.exists() and odff.exists() and otxd.exists()):
                oracle_report[name] = {"skipped": True}
                continue
            r = compare_oracle_pair(oracle, name, wdff, wtxd, odff, otxd)
            oracle_report[name] = r
            checks[f"oracle_{name}"] = bool(r.get("ok"))
        lc = OUT_DIR / "lights_cameras.dff"
        if lc.exists():
            data = run_oracle(oracle, ["--dff", str(lc)], OUT_DIR / "oracle_lc.json")
            if data and data.get("clumps"):
                c = data["clumps"][0]
                lc_ok = (len(c.get("lights", [])) == 1 and len(c.get("cameras", [])) == 1
                         and c.get("num_lights") == 1 and c.get("num_cameras") == 1)
                oracle_report["lights_cameras"] = {"ok": lc_ok}
                checks["oracle_lights_cameras"] = lc_ok
            else:
                oracle_report["lights_cameras"] = {"ok": False}
                checks["oracle_lights_cameras"] = False
    else:
        print("oracle librw_dump missing; skipping oracle checks")

    all_ok = all(bool(v) for k, v in checks.items() if isinstance(v, bool))
    report = {"ok": all_ok, "checks": checks, "oracle": oracle_report}
    (HERE / "verification.json").write_text(json.dumps(report, indent=2))
    print(f"summary: {passes} passed, {fails} failed, returncode={proc.returncode}, ok={all_ok}")
    if not all_ok:
        for k, v in checks.items():
            if isinstance(v, bool) and not v:
                print(f"CHECK FAILED: {k}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
