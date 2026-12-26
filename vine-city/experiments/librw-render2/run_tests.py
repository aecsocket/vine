#!/usr/bin/env python3
"""Run exp/librw-render2 parity tests and validate stdout + rendered PPMs."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out"
CMD = [
    "./target/release/hivm",
    "vine-city/experiments/librw-render2/tests.vi",
    "--lib", "vine-city/librw",
    "--lib", "hivm/hivm",
    "--headless",
]


def read_ppm(path: Path):
    data = path.read_bytes()
    m = re.match(rb"P6\n(\d+) (\d+)\n255\n", data)
    if not m:
        raise ValueError(f"{path}: not a P6 PPM")
    w, h = int(m.group(1)), int(m.group(2))
    pix = data[m.end():]
    if len(pix) != w * h * 3:
        raise ValueError(f"{path}: bad pixel count")
    return w, h, pix


def at(img, x, y):
    w, h, p = img
    i = (y * w + x) * 3
    return (p[i], p[i + 1], p[i + 2])


def near(c, exp, tol=2):
    return all(abs(int(a) - int(b)) <= tol for a, b in zip(c, exp))


class Results:
    def __init__(self):
        self.checks = []

    def check(self, name, cond, detail=""):
        self.checks.append({"name": name, "ok": bool(cond), "detail": detail})
        print(("PASS " if cond else "FAIL ") + name + ((" :: " + detail) if detail else ""))


def find_vgafont() -> Path | None:
    candidates = []
    env = os.environ.get("LIBRW_SRC")
    if env:
        candidates.append(Path(env) / "vgafont.inc")
    candidates += [
        ROOT / "vine-city/references/librw/src/vgafont.inc",
        ROOT.parent / "vine-city/references/librw/src/vgafont.inc",
        Path("/var/home/boris/Projects/vine/vine-city/references/librw/src/vgafont.inc"),
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def check_stdout(r: Results, stdout: str):
    r.check("runner.all_rendered", "ALL_RENDER2_TESTS_RENDERED" in stdout)
    r.check("rgba_target.flags",
            all(tok in stdout for tok in [
                "clear_ok=true", "opaque_ok=true", "p1_ok=true", "p2_ok=true",
                "p3_ok=true", "p4_ok=true", "conv_ok=true",
            ]), "")
    r.check("rgba_target.dest_alpha_values",
            all(tok in stdout for tok in ["p1_a=128", "p2_a=127", "p3_a=114", "p4_a=255"]), "")
    r.check("rgb_target.word",
            "rgb_target_word_ok=true" in stdout, "")
    line = next((l for l in stdout.splitlines() if l.startswith("tex_extras ")), "")
    r.check("tex_extras",
            all(tok in line for tok in [
                "border_ok=true", "lod_ok=true", "aniso_ok=true", "volume_ok=true",
                "cube_ok=true", "vbound=true", "cbound=true", "rtt_ok=true",
            ]), line)
    r.check("aniso.raster_helper",
            "raster_ok=true" in stdout, "")
    line = next((l for l in stdout.splitlines() if l.startswith("matfx_ext ")), "")
    r.check("matfx.ext", "dual_ok=true" in line and "uv_ok=true" in line, line)
    r.check("pipeline.registry", "pipeline_registry_ok=true" in stdout, "")
    line = next((l for l in stdout.splitlines() if l.startswith("visibility ")), "")
    expected = [
        "s1_t=3", "s1_d=2", "s1_f=1", "s1_dist=0",
        "s2_t=3", "s2_d=1", "s2_f=1", "s2_dist=1",
        "s3_t=3", "s3_d=1", "s3_list=2",
        "c1_r=200", "c2_r=200", "c3_b=200",
    ]
    r.check("visibility.stats", all(tok in line for tok in expected), line)
    line = next((l for l in stdout.splitlines() if l.startswith("lod ")), "")
    r.check("visibility.lod_stats",
            all(tok in line for tok in [
                "draw_g=200", "draw_r=0", "switched=1", "kept_r=200", "switched_far=0",
            ]), line)
    r.check("immediate.flags", "immediate_ext imm_ok=true" in stdout, "")
    r.check("immediate.im2d_texture", "im2d_tex_ok=true" in stdout, "")
    r.check("immediate.im3d_texture", "im3d_tex_ok=true" in stdout, "")
    r.check("immediate.im3d_line", "im3d_line_ok=true" in stdout, "")


def check_ppm(r: Results):
    img = read_ppm(OUT / "rgba_target.ppm")
    r.check("rgba_target.ppm.destalpha", near(at(img, 4, 4), (100, 0, 0), 2), str(at(img, 4, 4)))
    r.check("rgba_target.ppm.invdestalpha", near(at(img, 12, 4), (0, 100, 0), 2), str(at(img, 12, 4)))
    r.check("rgba_target.ppm.alpha_preserve", near(at(img, 20, 4), (150, 50, 50), 2), str(at(img, 20, 4)))
    r.check("rgba_target.ppm.destalpha_dst", near(at(img, 28, 4), (40, 0, 100), 2), str(at(img, 28, 4)))

    img = read_ppm(OUT / "border.ppm")
    r.check("texture.border_corner", at(img, 0, 0) == (10, 20, 30), str(at(img, 0, 0)))
    r.check("texture.border_inside", at(img, 4, 4) == (255, 255, 255), str(at(img, 4, 4)))

    img = read_ppm(OUT / "aniso_raster.ppm")
    left, right = at(img, 8, 1), at(img, 40, 1)
    r.check("texture.aniso_raster_differs",
            left != right and left != (0, 0, 0) and right != (0, 0, 0),
            f"left={left} right={right}")

    img = read_ppm(OUT / "matfx_ext.ppm")
    r.check("matfx.dual_add", near(at(img, 8, 8), (0, 128, 128), 2), str(at(img, 8, 8)))
    r.check("matfx.dual_srccolor", near(at(img, 24, 8), (10, 10, 10), 2), str(at(img, 24, 8)))
    r.check("matfx.uv_white", at(img, 36, 4) == (255, 255, 255), str(at(img, 36, 4)))
    r.check("matfx.uv_blue", at(img, 44, 4) == (0, 0, 255), str(at(img, 44, 4)))
    r.check("matfx.uv_green", at(img, 36, 12) == (0, 255, 0), str(at(img, 36, 12)))
    r.check("matfx.uv_red", at(img, 44, 12) == (255, 0, 0), str(at(img, 44, 12)))

    img = read_ppm(OUT / "pipeline.ppm")
    r.check("pipeline.custom_draw", near(at(img, 8, 8), (0, 128, 128), 2), str(at(img, 8, 8)))

    for name, exp in [
        ("visibility.ppm", (200, 0, 0)),
        ("visibility_distance.ppm", (200, 0, 0)),
        ("visibility_list.ppm", (0, 0, 200)),
    ]:
        img = read_ppm(OUT / name)
        r.check(f"world.{name}", at(img, 16, 16) == exp, str(at(img, 16, 16)))
    img = read_ppm(OUT / "lod.ppm")
    r.check("world.lod_switched_render", at(img, 16, 16) == (0, 200, 0), str(at(img, 16, 16)))

    img = read_ppm(OUT / "immediate_ext.ppm")
    r.check("im2d.line_width", at(img, 20, 8) == (255, 255, 0) and at(img, 20, 6) == (255, 255, 0)
            and at(img, 20, 2) == (0, 0, 0),
            f"mid={at(img,20,8)} edge={at(img,20,6)} off={at(img,20,2)}")
    r.check("im2d.line_cull_front", at(img, 20, 16) == (255, 0, 0), str(at(img, 20, 16)))
    r.check("im2d.point_size", at(img, 47, 7) == (0, 255, 0), str(at(img, 47, 7)))
    r.check("im2d.winding_cull", at(img, 66, 2) == (255, 0, 255), str(at(img, 66, 2)))

    img = read_ppm(OUT / "im2d_tex.ppm")
    r.check("im2d.texture_binding",
            at(img, 4, 4) == (255, 0, 0) and at(img, 12, 4) == (0, 255, 0)
            and at(img, 4, 12) == (0, 0, 255) and at(img, 12, 12) == (255, 255, 255), "")
    img = read_ppm(OUT / "im3d_tex.ppm")
    r.check("im3d.texture_binding", at(img, 16, 16) == (40, 200, 80), str(at(img, 16, 16)))
    img = read_ppm(OUT / "im3d_line.ppm")
    r.check("im3d.line_width_two_sided",
            at(img, 16, 16) == (255, 255, 0) and at(img, 16, 14) == (255, 255, 0)
            and at(img, 16, 10) == (0, 0, 0),
            f"mid={at(img,16,16)} edge={at(img,16,14)} off={at(img,16,10)}")


def check_font_ext(r: Results):
    vgf_path = find_vgafont()
    if vgf_path is None:
        r.check("font.ext.glyphs", False, "vgafont.inc not found; set LIBRW_SRC")
        return
    vgf = [int(x.strip()) for x in vgf_path.read_text().split(",") if x.strip()]
    img = read_ppm(OUT / "font_ext.ppm")
    w, h, _ = img

    def font_bit(c, x, y):
        tx = (c % 28) * 9
        ty = (c // 28) * 16
        return vgf[(ty + y) * 256 + tx + x]

    bg = (0, 0, 64)
    fg = (255, 255, 255)
    expected = [[bg] * w for _ in range(h)]
    for c, cx in [(128, 2), (200, 11), (254, 20)]:
        for y in range(16):
            for x in range(9):
                px, py = cx + x, 2 + y
                if 0 <= px < w and 0 <= py < h:
                    expected[py][px] = fg if font_bit(c, x, y) else bg
    bad = 0
    first = None
    for y in range(h):
        for x in range(w):
            got = at(img, x, y)
            if got != expected[y][x]:
                bad += 1
                if first is None:
                    first = (x, y, got, expected[y][x])
    r.check("font.ext.glyphs", bad == 0, f"differing_pixels={bad} first={first}")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PATH"] = os.path.expanduser("~/.cargo/bin") + os.pathsep + env.get("PATH", "")
    proc = subprocess.run(CMD, cwd=ROOT, env=env, capture_output=True, text=True)
    print(proc.stdout, end="")
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr)
        print("render2 tests.vi failed", file=sys.stderr)
        return 1
    r = Results()
    check_stdout(r, proc.stdout)
    check_ppm(r)
    check_font_ext(r)
    ok = all(c["ok"] for c in r.checks)
    report = {"ok": ok, "checks": r.checks, "stdout": proc.stdout.splitlines()}
    (OUT / "test_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("TEST REPORT:", "OK" if ok else "FAIL", f"({sum(c['ok'] for c in r.checks)}/{len(r.checks)} checks)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
