#!/usr/bin/env python3
"""Generate the canonical Vine City benchmark scene and reference render.

This script is the source of truth for `scene.json` and `golden.ppm`.
It implements a minimal right-handed OpenGL-style camera/projection and a
flat-shaded z-buffered triangle rasterizer with no backface culling.
"""
import json
import math
import os
import struct
import sys

WIDTH = 192
HEIGHT = 144
CLEAR = (16, 16, 24)
CAMERA = {
    "eye": [0.0, 1.8, 6.5],
    "target": [0.0, 0.2, 0.0],
    "up": [0.0, 1.0, 0.0],
    "fov_y_deg": 55.0,
    "near": 0.5,
    "far": 100.0,
}
RENDER_STATE = {
    "shading": "flat",
    "cull": "none",
    "depth_test": "less",
    "depth_write": True,
    "blending": False,
    "texture": None,
}


def vsub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def vadd(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def vmul(a, s):
    return [a[0] * s, a[1] * s, a[2] * s]


def vdot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vcross(a, b):
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def vnorm(a):
    l = math.sqrt(vdot(a, a))
    return [a[0] / l, a[1] / l, a[2] / l]


def mat4_mul(a, b):
    out = [[0.0] * 4 for _ in range(4)]
    for r in range(4):
        for c in range(4):
            out[r][c] = sum(a[r][k] * b[k][c] for k in range(4))
    return out


def mat4_vec(m, v):
    x, y, z = v
    return [
        m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
        m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
        m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3],
        m[3][0] * x + m[3][1] * y + m[3][2] * z + m[3][3],
    ]


def look_at(eye, target, up):
    f = vnorm(vsub(target, eye))
    s = vnorm(vcross(f, up))
    u = vcross(s, f)
    return [
        [s[0], s[1], s[2], -vdot(s, eye)],
        [u[0], u[1], u[2], -vdot(u, eye)],
        [-f[0], -f[1], -f[2], vdot(f, eye)],
        [0.0, 0.0, 0.0, 1.0],
    ]


def perspective(fov_y_deg, aspect, near, far):
    f = 1.0 / math.tan(math.radians(fov_y_deg) / 2.0)
    return [
        [f / aspect, 0.0, 0.0, 0.0],
        [0.0, f, 0.0, 0.0],
        [0.0, 0.0, (far + near) / (near - far), 2.0 * far * near / (near - far)],
        [0.0, 0.0, -1.0, 0.0],
    ]


def rot_y(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return [[c, 0.0, s, 0.0], [0.0, 1.0, 0.0, 0.0], [-s, 0.0, c, 0.0], [0.0, 0.0, 0.0, 1.0]]


def rot_x(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return [[1.0, 0.0, 0.0, 0.0], [0.0, c, -s, 0.0], [0.0, s, c, 0.0], [0.0, 0.0, 0.0, 1.0]]


def transform_point(m, p):
    q = mat4_vec(m, p)
    return q[:3]


def make_scene():
    triangles = []

    def add(color, a, b, c):
        triangles.append({"color": list(color), "v": [list(a), list(b), list(c)]})

    # Floor: two large triangles at y = -1.0, partly extending off-screen.
    floor_color = (60, 72, 96)
    f0 = [-4.0, -1.0, -4.0]
    f1 = [4.0, -1.0, -4.0]
    f2 = [4.0, -1.0, 4.0]
    f3 = [-4.0, -1.0, 4.0]
    add(floor_color, f0, f1, f2)
    add(floor_color, f0, f2, f3)

    # Rotated cube, half extent 1.0, centered at origin (bottom rests on floor).
    half = 1.0
    cube_m = mat4_mul(rot_y(35.0), rot_x(-15.0))
    corners = {
        (-1, -1, -1): [-half, -half, -half],
        (1, -1, -1): [half, -half, -half],
        (1, 1, -1): [half, half, -half],
        (-1, 1, -1): [-half, half, -half],
        (-1, -1, 1): [-half, -half, half],
        (1, -1, 1): [half, -half, half],
        (1, 1, 1): [half, half, half],
        (-1, 1, 1): [-half, half, half],
    }
    cube_world = {k: transform_point(cube_m, v) for k, v in corners.items()}

    faces = [
        ((220, 70, 70), [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]),    # +Z red
        ((230, 190, 70), [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)]),  # -Z yellow
        ((80, 125, 230), [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)]),     # +X blue
        ((230, 120, 60), [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)]),  # -X orange
        ((90, 200, 110), [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)]),     # +Y green
        ((120, 90, 180), [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]),  # -Y purple
    ]
    for color, quad in faces:
        p = [cube_world[k] for k in quad]
        add(color, p[0], p[1], p[2])
        add(color, p[0], p[2], p[3])

    # Pyramid to the right, base on the floor.
    cx, cz = 1.9, 0.8
    apex = [cx, 0.5, cz]
    b0 = [cx - 0.7, -1.0, cz - 0.7]
    b1 = [cx + 0.7, -1.0, cz - 0.7]
    b2 = [cx + 0.7, -1.0, cz + 0.7]
    b3 = [cx - 0.7, -1.0, cz + 0.7]
    add((230, 140, 60), b0, b1, apex)
    add((210, 90, 190), b1, b2, apex)
    add((230, 90, 70), b2, b3, apex)
    add((230, 200, 80), b3, b0, apex)

    return {
        "name": "vine-city-bench-v1",
        "width": WIDTH,
        "height": HEIGHT,
        "clear_color": list(CLEAR),
        "camera": CAMERA,
        "render_state": RENDER_STATE,
        "triangles": triangles,
    }


def render(scene):
    w, h = scene["width"], scene["height"]
    cam = scene["camera"]
    aspect = w / h
    view = look_at(cam["eye"], cam["target"], cam["up"])
    proj = perspective(cam["fov_y_deg"], aspect, cam["near"], cam["far"])
    vp = mat4_mul(proj, view)

    color = [list(scene["clear_color"]) for _ in range(w * h)]
    depth = [1.0] * (w * h)

    for tri in scene["triangles"]:
        pts = []
        wpos = []
        for p in tri["v"]:
            c = mat4_vec(vp, p)
            wpos.append(c[3])
            if c[3] <= 1e-9:
                pts = None
                break
            ndc = [c[0] / c[3], c[1] / c[3], c[2] / c[3]]
            sx = (ndc[0] * 0.5 + 0.5) * w
            sy = (0.5 - ndc[1] * 0.5) * h
            sz = ndc[2] * 0.5 + 0.5
            pts.append((sx, sy, sz))
        if pts is None:
            continue
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = pts
        area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
        if abs(area) < 1e-12:
            continue

        minx = max(0, int(math.floor(min(x0, x1, x2))))
        maxx = min(w - 1, int(math.ceil(max(x0, x1, x2))))
        miny = max(0, int(math.floor(min(y0, y1, y2))))
        maxy = min(h - 1, int(math.ceil(max(y0, y1, y2))))
        if minx > maxx or miny > maxy:
            continue

        # Ensure consistent orientation for the inside test.
        if area < 0:
            (x0, y0, z0), (x2, y2, z2) = (x2, y2, z2), (x0, y0, z0)
            area = -area

        col = tri["color"]
        for py in range(miny, maxy + 1):
            fy = py + 0.5
            for px in range(minx, maxx + 1):
                fx = px + 0.5
                e0 = (x2 - x1) * (fy - y1) - (y2 - y1) * (fx - x1)
                e1 = (x0 - x2) * (fy - y2) - (y0 - y2) * (fx - x2)
                e2 = (x1 - x0) * (fy - y0) - (y1 - y0) * (fx - x0)
                if e0 < 0.0 or e1 < 0.0 or e2 < 0.0:
                    continue
                b0 = e0 / area
                b1 = e1 / area
                b2 = e2 / area
                z = b0 * z0 + b1 * z1 + b2 * z2
                idx = py * w + px
                if z < depth[idx]:
                    depth[idx] = z
                    color[idx] = col

    return color


def write_ppm(path, w, h, pixels):
    with open(path, "wb") as f:
        f.write(f"P6\n{w} {h}\n255\n".encode("ascii"))
        for r, g, b in pixels:
            f.write(bytes((r, g, b)))


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    scene = make_scene()
    with open(os.path.join(here, "scene.json"), "w") as f:
        json.dump(scene, f, indent=2)
        f.write("\n")
    pixels = render(scene)
    write_ppm(os.path.join(here, "golden.ppm"), WIDTH, HEIGHT, pixels)
    nonbg = sum(1 for p in pixels if tuple(p) != CLEAR)
    print(f"wrote scene.json and golden.ppm ({WIDTH}x{HEIGHT}, triangles={len(scene['triangles'])}, nonbg={nonbg})")


if __name__ == "__main__":
    main()
