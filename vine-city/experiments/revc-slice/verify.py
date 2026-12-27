#!/usr/bin/env python3
"""Independent verification for the reVC V0 vertical slice.

Checks library boundary purity, unit-suite logs, real main.scm / handling.cfg
oracle values, slice state/timeline, rendered PPM frames, determinism hashes,
and writes out/verification.json.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out"
GTVC = ROOT / "vine-city/references/gtavc"
REVC_SRC = ROOT / "vine-city/references/reVC/src"
CLEAR_RGB = (0x9F, 0xC5, 0xE8)


class Results:
    def __init__(self):
        self.checks: dict[str, bool] = {}
        self.details: dict[str, str] = {}

    def check(self, name: str, cond: bool, detail: str = ""):
        self.checks[name] = bool(cond)
        if detail:
            self.details[name] = detail
        print(("PASS " if cond else "FAIL ") + name + ((" :: " + detail) if detail else ""))


def kv_line(text: str, prefix: str) -> dict[str, str]:
    for line in text.splitlines():
        if line.startswith(prefix):
            out = {}
            for tok in line[len(prefix):].strip().split():
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    out[k] = v
            return out
    return {}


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


def ppm_stats(img, clear=CLEAR_RGB):
    w, h, p = img
    non = 0
    colors = set()
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 3
            c = (p[i], p[i + 1], p[i + 2])
            if c != clear:
                non += 1
                if len(colors) < 65536:
                    colors.add(c)
    return {
        "width": w, "height": h,
        "non_background_pixels": non,
        "unique_colors": len(colors),
    }


def check_boundary(r: Results):
    lib_dir = ROOT / "vine-city/revc"
    files = sorted(lib_dir.rglob("*.vi"))
    bad_io, bad_file, bad_caps, bad_conc, bad_rwtext = [], [], [], [], []
    for p in files:
        src = "\n".join(line.split("//", 1)[0] for line in p.read_text().splitlines())
        rel = str(p.relative_to(ROOT))
        if "&IO" in src:
            bad_io.append(rel)
        if re.search(r"(?<![A-Za-z0-9_])from_(?:file|path)\b", src):
            bad_file.append(rel)
        if "#hivm::caps" in src or re.search(r"\bAsset\b", src) or "#kernel" in src:
            bad_caps.append(rel)
        if re.search(r"\b(Arc|Mutex|RwLock|std::thread|thread|spawn)\b", src):
            bad_conc.append(rel)
    r.check("boundary.revc_files_present", len(files) >= 8, f"count={len(files)}")
    r.check("boundary.no_raw_io_or_kernel_in_revc", not bad_io and not bad_caps,
            f"io={bad_io} caps={bad_caps}")
    r.check("boundary.no_host_file_reads_in_revc", not bad_file, f"files={bad_file}")
    r.check("boundary.no_shared_mutable_or_threads", not bad_conc, f"files={bad_conc}")
    # Core test/slice experiments may use host file reads/caps, but the game
    # library must not hide unknown placeholders.
    placeholders = [str(p.relative_to(ROOT)) for p in files if "PLACEHOLDER" in p.read_text()]
    r.check("boundary.no_placeholder_modules", not placeholders, f"files={placeholders}")


def check_unit_logs(r: Results):
    for name, marker in [
        ("tests_core", "ALL_REVC_CORE_TESTS ok=true"),
        ("tests_script", "ALL_REVC_SCRIPT_TESTS ok=true"),
        ("tests_vehicle", "ALL_REVC_VEHICLE_TESTS ok=true"),
        ("slice", "ALL_REVC_SLICE ok=true"),
    ]:
        p = OUT / f"{name}.log"
        text = p.read_text() if p.exists() else ""
        r.check(f"unit.{name}", marker in text, marker)
    text = (OUT / "tests_core.log").read_text() if (OUT / "tests_core.log").exists() else ""
    r.check("unit.core_no_fail", " ok=false" not in text and " FAIL" not in text)
    text = (OUT / "tests_script.log").read_text() if (OUT / "tests_script.log").exists() else ""
    r.check("unit.script_no_fail", " ok=false" not in text and "FAIL" not in text)
    text = (OUT / "tests_vehicle.log").read_text() if (OUT / "tests_vehicle.log").exists() else ""
    r.check("unit.vehicle_no_fail", " ok=false" not in text and " FAIL" not in text)


def main_scm_oracle():
    b = (GTVC / "data/main.scm").read_bytes()
    var_space = struct.unpack_from("<i", b, 3)[0]
    ip = var_space + 8
    used = struct.unpack_from("<H", b, ip)[0]
    ip = var_space + 12
    names = []
    for i in range(used):
        chunk = b[ip + i * 24: ip + (i + 1) * 24]
        names.append(chunk.split(b"\0", 1)[0].decode("latin1"))
    ip = var_space + 3
    obj_size = struct.unpack_from("<i", b, ip)[0]
    ip = obj_size + 8
    main_size, largest, nmiss, nexc = struct.unpack_from("<IIHH", b, ip)
    ip += 12
    offsets = list(struct.unpack_from("<" + "I" * nmiss, b, ip))
    return {
        "bytes": len(b),
        "var_space": var_space,
        "used_objects": used,
        "nonempty_names": sum(1 for n in names if n),
        "main_script_size": main_size,
        "largest_mission_script_size": largest,
        "mission_count": nmiss,
        "exclusive_count": nexc,
        "first_mission_offset": offsets[0] if offsets else 0,
        "last_mission_offset": offsets[-1] if offsets else 0,
        "offsets": offsets,
        "names": names,
    }


def handling_oracle():
    # Independent Python parse of handling.cfg + reVC ConvertDataToGameUnits for
    # INFERNUS/CHEETAH (standard car rows only).
    text = (GTVC / "data/handling.cfg").read_text(errors="ignore")
    rows = {}
    for line in text.splitlines():
        if not line or line[0] in ";!$%":
            continue
        f = line.split()
        if len(f) < 30:
            continue
        name = f[0].upper()
        try:
            row = {
                "mass": float(f[1]),
                "dim_x": float(f[2]),
                "dim_y": float(f[3]),
                "dim_z": float(f[4]),
                "percent_submerged": int(f[8]),
                "n_gears": int(f[12]),
                "max_velocity_raw": float(f[13]),
                "engine_accel_raw": float(f[14]),
                "drive_type": f[15],
                "brake_decel_raw": float(f[17]),
                "steering_lock": float(f[20]),
            }
        except Exception:
            continue
        # reVC tHandlingData parse: field 14 * 0.4, then ConvertDataToGameUnits
        eng = row["engine_accel_raw"] * 0.4
        eng *= 1.0 / (50.0 * 50.0)
        vmax = row["max_velocity_raw"] * 1000.0 / (60.0 * 60.0 * 50.0)
        brake = row["brake_decel_raw"] * (1.0 / (50.0 * 50.0))
        a = 0.0
        b = 100.0
        vel = vmax
        while a < b and vel > 0.0:
            vel -= 0.01
            a = eng / 6.0
            a_drag = 0.5 * (vel * vel) * row["dim_x"] * row["dim_z"] / row["mass"]
            b = -vel * (1.0 / (a_drag + 1.0) - 1.0)
        cruise = vel
        vmax_game = vel * 1.2
        reverse = -0.2
        eng_game = eng / 4.0 if row["drive_type"] == "4" else eng / 2.0
        row.update({
            "engine_accel": eng_game,
            "max_velocity": vmax_game,
            "max_cruise_velocity": cruise,
            "max_reverse_velocity": reverse,
            "brake_deceleration": brake,
        })
        rows[name] = row
    return rows


def check_oracle(r: Results, stats: dict):
    scm = main_scm_oracle()
    pairs = [
        ("script_main_bytes", scm["bytes"]),
        ("script_var_space", scm["var_space"]),
        ("script_used_objects", scm["used_objects"]),
        ("script_nonempty_names", scm["nonempty_names"]),
        ("script_main_script_size", scm["main_script_size"]),
        ("script_largest_mission_script_size", scm["largest_mission_script_size"]),
        ("script_mission_count", scm["mission_count"]),
        ("script_exclusive_count", scm["exclusive_count"]),
        ("script_first_mission_offset", scm["first_mission_offset"]),
        ("script_last_mission_offset", scm["last_mission_offset"]),
    ]
    mismatches = [f"{k}:{stats.get(k)}!={v}" for k, v in pairs if stats.get(k) != v]
    r.check("oracle.main_scm_header", not mismatches, "; ".join(mismatches))
    r.check("oracle.main_scm_offsets", len(scm["offsets"]) == 97
            and scm["offsets"][0] == 204596 and scm["offsets"][-1] == 1261703,
            f"count={len(scm['offsets'])} first={scm['offsets'][0]} last={scm['offsets'][-1]}")
    names = [n for n in scm["names"] if n]
    r.check("oracle.main_scm_object_names", len(names) == 203 and "DTN_STADDOORA" in names,
            f"nonempty={len(names)} first={names[:3]}")

    hrows = handling_oracle()
    r.check("oracle.handling_rows", "INFERNUS" in hrows and "CHEETAH" in hrows,
            f"parsed={len(hrows)}")
    # Flat stats check for INFERNUS/CHEETAH values.
    for car, hk in [("INFERNUS", "infernus"), ("CHEETAH", "cheetah")]:
        if car not in hrows:
            continue
        exp = hrows[car]
        for key in ["engine_accel", "max_velocity", "max_cruise_velocity", "brake_deceleration"]:
            obs = stats.get(f"handling_{hk}_{key}")
            if obs is None:
                r.check(f"oracle.handling_{hk}_{key}", False, "missing")
            else:
                ok = abs(float(obs) - exp[key]) <= 1e-4 * max(1.0, abs(exp[key]))
                r.check(f"oracle.handling_{hk}_{key}", ok, f"obs={obs} exp={exp[key]:.8f} raw={stats.get('handling_'+hk+'_raw')}")


def check_slice(r: Results, stats: dict):
    r.check("slice.schema", stats.get("schema") == "revc-vslice/1")
    r.check("slice.world_placements", stats.get("world_placements") == 666,
            f"placements={stats.get('world_placements')}")
    r.check("slice.world_drawn", int(stats.get("world_drawn_placements", 0)) >= 20
            and int(stats.get("world_instances", 0)) >= 20
            and int(stats.get("world_models_loaded", 0)) >= 5
            and int(stats.get("world_txds_loaded", 0)) >= 5,
            f"drawn={stats.get('world_drawn_placements')} inst={stats.get('world_instances')} "
            f"models={stats.get('world_models_loaded')} txds={stats.get('world_txds_loaded')}")
    r.check("slice.script_started", stats.get("script_started") is True
            and int(stats.get("script_commands_executed", 0)) > 0,
            f"cmds={stats.get('script_commands_executed')} unsupported={stats.get('script_last_unsupported')}")
    r.check("slice.handling_infernus", stats.get("vehicle_handling_name") == "INFERNUS"
            and int(stats.get("handling_vehicles", 0)) >= 90,
            f"rows={stats.get('handling_vehicles')}")
    timeline = stats.get("timeline", [])
    r.check("slice.timeline_len", len(timeline) >= 3, f"len={len(timeline)}")
    if len(timeline) >= 3:
        t0, t1, t2 = timeline[0], timeline[1], timeline[-1]
        p0, p2 = t0["pos"], t2["pos"]
        dist = math.dist(p0, p2)
        r.check("slice.vehicle_moves", dist > 5.0, f"dist={dist:.3f} p0={p0} p2={p2}")
        r.check("slice.vehicle_speed_curve",
                float(t1["speed"]) > float(t0["speed"]) + 0.01
                and float(t2["speed"]) < float(t1["speed"]) - 0.01,
                f"speed0={t0['speed']} speed1={t1['speed']} speed2={t2['speed']}")
        r.check("slice.vehicle_heading_turn",
                abs(float(t2["heading"]) - float(t0["heading"])) > 0.01,
                f"h0={t0['heading']} h2={t2['heading']}")
        r.check("slice.clock_advances", t2["time_ms"] > t0["time_ms"] and t2["clock_seconds"] > 0,
                f"time0={t0['time_ms']} time2={t2['time_ms']} sec={t2['clock_seconds']}")
        r.check("slice.world_sector", int(stats.get("world_car_sector", -1)) >= 0
                and int(stats.get("world_entities", 0)) == 1,
                f"sector={stats.get('world_car_sector')} entities={stats.get('world_entities')}")
    r.check("slice.state_hash", int(stats.get("state_hash", 0)) != 0,
            f"hash={stats.get('state_hash')}")
    frames = stats.get("frames", [])
    r.check("slice.frames_count", len(frames) >= 3, f"count={len(frames)}")
    media = []
    img_hashes = []
    for i, fr in enumerate(frames):
        p = HERE / fr["file"]
        if not p.exists():
            r.check(f"slice.frame_{i}_exists", False, str(p))
            continue
        img = read_ppm(p)
        st = ppm_stats(img)
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        img_hashes.append(h)
        media.append({"file": fr["file"], "sha256": h, **st})
        r.check(f"slice.frame_{i}_nonblank", st["non_background_pixels"] > 1000
                and st["unique_colors"] > 100,
                f"nonbg={st['non_background_pixels']} colors={st['unique_colors']}")
        r.check(f"slice.frame_{i}_dims", st["width"] == stats.get("width")
                and st["height"] == stats.get("height"),
                f"{st['width']}x{st['height']}")
    r.check("slice.frames_distinct", len(set(img_hashes)) == len(img_hashes) and len(img_hashes) >= 3,
            f"distinct={len(set(img_hashes))}/{len(img_hashes)}")
    r.check("slice.golden_hash", int(stats.get("state_hash", 0)) == GOLDEN_STATE_HASH,
            f"obs={stats.get('state_hash')} exp={GOLDEN_STATE_HASH}")
    (OUT / "media_hashes.json").write_text(json.dumps(media, indent=2) + "\n")
    return media


GOLDEN_STATE_HASH = 1848565296  # measured V0 slice state hash


def main() -> int:
    r = Results()
    stats_path = OUT / "slice_stats.json"
    stats = json.loads(stats_path.read_text()) if stats_path.exists() else {}
    check_boundary(r)
    check_unit_logs(r)
    if stats:
        check_oracle(r, stats)
        check_slice(r, stats)
    else:
        r.check("slice.stats_present", False, str(stats_path))
    ok = all(r.checks.values())
    report = {"ok": ok, "checks": r.checks, "details": r.details}
    (OUT / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"wrote {OUT / 'verification.json'} ok={ok} ({sum(r.checks.values())}/{len(r.checks)})")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
