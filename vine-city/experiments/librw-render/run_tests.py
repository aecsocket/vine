#!/usr/bin/env python3
"""Run Vine RenderWare render/immediate tests and validate output images."""
from __future__ import annotations

import json
import math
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
    "vine-city/experiments/librw-render/tests.vi",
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


def font_bit(vgafont: list[int], c: int, x: int, y: int) -> int:
    tx = (c % 28) * 9
    ty = (c // 28) * 16
    return vgafont[(ty + y) * 256 + tx + x]


def check_font(r: Results):
    img = read_ppm(OUT / "font.ppm")
    w, h, _ = img
    vgf_path = find_vgafont()
    if vgf_path is None:
        r.check("font.reference_available", False, "vgafont.inc not found; set LIBRW_SRC")
        return
    vgf = [int(x.strip()) for x in vgf_path.read_text().split(",") if x.strip()]
    blue = (0, 0, 64)
    line1 = "Hello, Vine! 0123"
    fg1 = (255, 255, 255)
    expected = [[blue] * w for _ in range(h)]
    for ci, ch in enumerate(line1):
        for y in range(16):
            for x in range(9):
                px, py = 4 + ci * 9 + x, 4 + y
                if 0 <= px < w and 0 <= py < h:
                    expected[py][px] = fg1 if font_bit(vgf, ord(ch), x, y) else blue
    fg2 = (255, 200, 0)
    bg2 = (0, 0, 0)
    for ci, ch in enumerate("ABC"):
        for y in range(16):
            for x in range(9):
                px, py = 4 + ci * 9 + x, 22 + y
                if 0 <= px < w and 0 <= py < h:
                    expected[py][px] = fg2 if font_bit(vgf, ord(ch), x, y) else bg2
    bad = 0
    first_bad = None
    for y in range(h):
        for x in range(w):
            got = at(img, x, y)
            if got != expected[y][x]:
                bad += 1
                if first_bad is None:
                    first_bad = (x, y, got, expected[y][x])
    r.check("font.vga_bitmap_exact", bad == 0, f"differing_pixels={bad} first={first_bad}")


def check_texture(r: Results):
    img = read_ppm(OUT / "texture.ppm")
    r.check("texture.nearest_red", at(img, 0, 0) == (255, 0, 0), str(at(img, 0, 0)))
    r.check("texture.nearest_green", at(img, 3, 0) == (0, 255, 0), str(at(img, 3, 0)))
    r.check("texture.nearest_blue", at(img, 0, 3) == (0, 0, 255), str(at(img, 0, 3)))
    r.check("texture.nearest_white", at(img, 3, 3) == (255, 255, 255), str(at(img, 3, 3)))
    r.check("texture.wrap_x0", at(img, 0, 8) == (255, 0, 0), str(at(img, 0, 8)))
    r.check("texture.wrap_x1", at(img, 1, 8) == (0, 255, 0), str(at(img, 1, 8)))
    r.check("texture.wrap_x2", at(img, 2, 8) == (255, 0, 0), str(at(img, 2, 8)))
    r.check("texture.wrap_x3", at(img, 3, 8) == (0, 255, 0), str(at(img, 3, 8)))
    r.check("texture.mip_average_128", near(at(img, 8, 8), (128, 128, 128), 1), str(at(img, 8, 8)))
    r.check("texture.nomip_white", at(img, 10, 8) == (255, 255, 255), str(at(img, 10, 8)))

    # Validate bilinear+clamp Panel B (x=8..16, y=0..8, UV 0..2 over 8x8) against
    # the documented integer bilinear sampler.
    tex = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)]  # 2x2 RGBA

    def fetch(ix, iy):
        ix = min(max(ix, 0), 1)
        iy = min(max(iy, 0), 1)
        return tex[iy * 2 + ix]

    def clamp_u8(v):
        return 0 if v <= 0 else 255 if v >= 255 else int(v + 0.5)

    def clampf(v, lo, hi):
        return lo if v < lo else hi if v > hi else v

    def sample_linear_clamp(u, v):
        fx = u * 2.0 - 0.5
        fy = v * 2.0 - 0.5
        ix0 = math.floor(fx)
        iy0 = math.floor(fy)
        wx = clamp_u8((fx - ix0) * 256.0)
        wy = clamp_u8((fy - iy0) * 256.0)
        c = [fetch(ix0, iy0), fetch(ix0 + 1, iy0), fetch(ix0, iy0 + 1), fetch(ix0 + 1, iy0 + 1)]
        out = []
        for ch in range(3):
            val = ((c[0][ch] * (256 - wx) + c[1][ch] * wx) * (256 - wy)
                   + (c[2][ch] * (256 - wx) + c[3][ch] * wx) * wy) >> 16
            out.append(val)
        return tuple(out)

    bad = 0
    maxd = 0
    for py in range(8):
        for px in range(8, 16):
            u = ((px + 0.5 - 8.0) / 8.0) * 2.0
            v = ((py + 0.5) / 8.0) * 2.0
            exp = sample_linear_clamp(u, v)
            got = at(img, px, py)
            d = max(abs(got[i] - exp[i]) for i in range(3))
            maxd = max(maxd, d)
            if d > 2:
                bad += 1
    r.check("texture.bilinear_clamp_panel", bad == 0, f"bad={bad} maxdiff={maxd}")


def check_lighting(r: Results):
    def center(name):
        img = read_ppm(OUT / f"{name}.ppm")
        return at(img, img[0] // 2, img[1] // 2), img

    c, _ = center("light_ambient")
    r.check("lighting.ambient", near(c, (64, 128, 191), 1), str(c))
    c, img = center("light_directional")
    r.check("lighting.directional", near(c, (204, 204, 204), 1), str(c))
    r.check("lighting.directional_corner", near(at(img, 0, 0), (204, 204, 204), 1), str(at(img, 0, 0)))
    c, _ = center("light_surface")
    r.check("lighting.surface_props", near(c, (255, 64, 32), 2), str(c))
    c, _ = center("light_point")
    r.check("lighting.point_attenuation", near(c, (128, 128, 128), 2), str(c))
    c, _ = center("light_spot")
    r.check("lighting.spot_cone", near(c, (179, 179, 179), 3), str(c))
    c, _ = center("fog_linear")
    r.check("fog.linear", near(c, (228, 153, 140), 2), str(c))
    c, _ = center("fog_exp")
    r.check("fog.exp", near(c, (140, 140, 140), 2), str(c))
    c, img = center("specular")
    r.check("lighting.specular", 150 <= c[0] <= 255 and abs(c[0] - c[1]) <= 1 and abs(c[1] - c[2]) <= 1, str(c))
    c, img = center("flat")
    r.check("shading.flat_vertex0", at(img, 5, 10) == (255, 0, 0), str(at(img, 5, 10)))
    r.check("shading.flat_uncovered_bg", at(img, 12, 3) == (0, 0, 0), str(at(img, 12, 3)))

    img = read_ppm(OUT / "gouraud.ppm")
    checks = {
        (1, 1): (207, 24, 24),
        (5, 5): (80, 88, 88),
        (1, 8): (96, 24, 135),
        (8, 1): (96, 135, 24),
    }
    ok = True
    detail = []
    for pos, exp in checks.items():
        got = at(img, pos[0], pos[1])
        good = near(got, exp, 4)
        ok &= good
        detail.append(f"{pos}:{got}")
    r.check("shading.gouraud_interpolation", ok, " ".join(detail))


def check_states(r: Results):
    img = read_ppm(OUT / "states.ppm")
    r.check("state.blend_srcalpha", near(at(img, 2, 2), (100, 0, 100), 2), str(at(img, 2, 2)))
    r.check("state.blend_opaque_right", at(img, 10, 2) == (200, 0, 0), str(at(img, 10, 2)))
    r.check("state.alpha_test_discard", at(img, 18, 2) == (0, 0, 0), str(at(img, 18, 2)))
    r.check("state.alpha_test_pass", at(img, 26, 2) == (0, 255, 0), str(at(img, 26, 2)))
    r.check("state.depth_less_near_wins", at(img, 34, 2) == (0, 0, 200), str(at(img, 34, 2)))
    r.check("state.depth_less_far_rejected", at(img, 44, 2) == (200, 0, 0), str(at(img, 44, 2)))

    img = read_ppm(OUT / "states2.ppm")
    r.check("state.cull_back_culls_cw", at(img, 2, 2) == (0, 0, 0), str(at(img, 2, 2)))
    r.check("state.cull_back_keeps_ccw", at(img, 6, 2) == (0, 200, 0), str(at(img, 6, 2)))
    r.check("state.zwrite_then_less_reject", at(img, 18, 2) == (200, 0, 0), str(at(img, 18, 2)))
    r.check("state.depth_near_overwrite", at(img, 28, 2) == (0, 0, 200), str(at(img, 28, 2)))
    r.check("state.stencil_in_mask", at(img, 35, 2) == (0, 0, 200), str(at(img, 35, 2)))
    r.check("state.stencil_outside_mask", at(img, 44, 2) == (0, 0, 0), str(at(img, 44, 2)))
    r.check("state.blend_additive", near(at(img, 52, 2), (200, 0, 200), 2), str(at(img, 52, 2)))
    r.check("state.blend_additive_other", at(img, 60, 2) == (200, 0, 0), str(at(img, 60, 2)))

    img = read_ppm(OUT / "states3.ppm")
    r.check("state.depth_func_greater", at(img, 3, 2) == (0, 200, 0), str(at(img, 3, 2)))
    r.check("state.zwrite_off_keeps_depth", at(img, 11, 2) == (0, 200, 0), str(at(img, 11, 2)))
    r.check("state.z_bias", at(img, 19, 2) == (0, 200, 0), str(at(img, 19, 2)))
    r.check("state.cull_front_culls_ccw", at(img, 27, 2) == (200, 0, 0), str(at(img, 27, 2)))
    r.check("state.cull_front_no_green", at(img, 29, 4) != (0, 200, 0), str(at(img, 29, 4)))
    r.check("state.blend_destcolor_factor", near(at(img, 35, 2), (100, 50, 25), 2), str(at(img, 35, 2)))
    r.check("state.material_alpha_auto_blend", near(at(img, 43, 2), (100, 0, 128), 2), str(at(img, 43, 2)))


def check_immediate(r: Results):
    img = read_ppm(OUT / "im2d.ppm")
    r.check("im2d.rect", at(img, 5, 5) == (200, 40, 40), str(at(img, 5, 5)))
    r.check("im2d.triangle", at(img, 25, 5) == (0, 255, 0), str(at(img, 25, 5)))
    r.check("im2d.line", at(img, 20, 20) == (255, 255, 0), str(at(img, 20, 20)))
    r.check("im2d.background", at(img, 60, 30) == (10, 10, 20), str(at(img, 60, 30)))

    img = read_ppm(OUT / "im3d.ppm")
    w, h, p = img
    nonbg = sum(1 for i in range(w * h) if p[i * 3:i * 3 + 3] != b"\x00\x00\x00")
    r.check("im3d.triangle_coverage", nonbg > 100, f"nonbg={nonbg}")
    c = at(img, 16, 15)
    r.check("im3d.center_bluish", c[2] > c[0] + 20 and c[2] > c[1] + 20, str(c))
    # line around screen y=11..12 should have yellow-ish pixels
    yellow = 0
    for y in range(8, 16):
        for x in range(w):
            q = at(img, x, y)
            if q[0] > 80 and q[1] > 80 and q[2] < q[0]:
                yellow += 1
    r.check("im3d.line_visible", yellow > 3, f"yellowish={yellow}")


def check_pipelines(r: Results):
    img = read_ppm(OUT / "skin.ppm")
    r.check("skin.center_translated", at(img, 16, 16) == (0, 255, 0), str(at(img, 16, 16)))
    r.check("skin.old_left_empty", at(img, 6, 16) == (0, 0, 0), str(at(img, 6, 16)))
    r.check("skin.right_empty", at(img, 25, 16) == (0, 0, 0), str(at(img, 25, 16)))

    img = read_ppm(OUT / "matfx.ppm")
    r.check("matfx.env_map_formula", near(at(img, 8, 8), (0, 64, 128), 1), str(at(img, 8, 8)))

    img = read_ppm(OUT / "primitives.ppm")
    w, h, p = img
    clear = (16, 16, 24)
    def nonbg_region(x0, x1):
        n = 0
        for y in range(h):
            for x in range(x0, x1):
                if at(img, x, y) != clear:
                    n += 1
        return n
    l, m, rr = nonbg_region(0, 64), nonbg_region(64, 128), nonbg_region(128, 192)
    r.check("primitives.box_visible", l > 200, f"pixels={l}")
    r.check("primitives.sphere_visible", m > 200, f"pixels={m}")
    r.check("primitives.cylinder_visible", rr > 200, f"pixels={rr}")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PATH"] = os.path.expanduser("~/.cargo/bin") + os.pathsep + env.get("PATH", "")
    proc = subprocess.run(CMD, cwd=ROOT, env=env, capture_output=True, text=True)
    print(proc.stdout, end="")
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr)
        print("tests.vi failed", file=sys.stderr)
        return 1
    r = Results()
    r.check("runner.all_rendered", "ALL_TESTS_RENDERED" in proc.stdout)
    r.check("runner.bbox_ok", "bbox_ok=true" in proc.stdout)
    r.check("runner.depth_alpha_stats", "depth_fail=288" in proc.stdout and "alpha_fail=128" in proc.stdout)
    r.check("runner.cull_stats", "cull=1" in proc.stdout)
    r.check("runner.camera_from_rw", "from_rw_diff=0 frustum_inside=2 frustum_outside=0" in proc.stdout)
    check_texture(r)
    check_lighting(r)
    check_states(r)
    check_immediate(r)
    check_pipelines(r)
    check_font(r)
    ok = all(c["ok"] for c in r.checks)
    report = {"ok": ok, "checks": r.checks, "stdout": proc.stdout.splitlines()}
    (OUT / "test_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("TEST REPORT:", "OK" if ok else "FAIL", f"({sum(c['ok'] for c in r.checks)}/{len(r.checks)} checks)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
