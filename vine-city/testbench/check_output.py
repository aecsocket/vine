#!/usr/bin/env python3
"""Compare a rendered PPM against the canonical Vine City golden image.

Usage: check_output.py <candidate.ppm> [--golden <golden.ppm>] [--json]

Outputs image metrics and exits nonzero if the candidate is clearly not the
canonical scene (wrong dimensions, blank, badly different coverage/content).
Edge-pixel differences from fill rules are tolerated; report the exact metrics.
"""
import argparse
import json
import os
import sys


def read_ppm(path):
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(b"P6"):
        raise ValueError(f"{path}: not a binary P6 PPM")
    i = 2
    tokens = []
    while len(tokens) < 3:
        while i < len(data) and data[i : i + 1].isspace():
            i += 1
        if data[i : i + 1] == b"#":
            while i < len(data) and data[i] != 10:
                i += 1
            continue
        start = i
        while i < len(data) and not data[i : i + 1].isspace():
            i += 1
        tokens.append(int(data[start:i]))
    if i < len(data) and data[i : i + 1].isspace():
        i += 1
    w, h, maxval = tokens
    if maxval != 255:
        raise ValueError(f"{path}: expected maxval 255, got {maxval}")
    expect = w * h * 3
    pixels = data[i:]
    if len(pixels) != expect:
        raise ValueError(f"{path}: expected {expect} pixel bytes, got {len(pixels)}")
    return w, h, pixels


def metrics(cand, golden):
    w, h, a = cand
    gw, gh, b = golden
    if (w, h) != (gw, gh):
        return {"error": f"dimensions differ: {w}x{h} vs golden {gw}x{gh}"}
    n = w * h
    total_abs = 0
    max_abs = 0
    diff_gt2 = 0
    diff_gt8 = 0
    diff_pixels = 0
    for i in range(n):
        o = i * 3
        dr = abs(a[o] - b[o])
        dg = abs(a[o + 1] - b[o + 1])
        db = abs(a[o + 2] - b[o + 2])
        d = max(dr, dg, db)
        total_abs += dr + dg + db
        if d > max_abs:
            max_abs = d
        if d > 2:
            diff_gt2 += 1
        if d > 8:
            diff_gt8 += 1
        if dr or dg or db:
            diff_pixels += 1
    # Clear color and non-background counts.
    clear = tuple(b[0:3])  # golden pixel 0 is clear color (corner)
    nonbg_c = 0
    nonbg_g = 0
    for i in range(n):
        o = i * 3
        if (a[o], a[o + 1], a[o + 2]) != clear:
            nonbg_c += 1
        if (b[o], b[o + 1], b[o + 2]) != clear:
            nonbg_g += 1
    nonbg_rel = abs(nonbg_c - nonbg_g) / max(1, nonbg_g)
    # Dominant exact colors in golden (at least 200 pixels), check presence in candidate.
    counts_g = {}
    counts_c = {}
    for i in range(n):
        o = i * 3
        cg = (b[o], b[o + 1], b[o + 2])
        cc = (a[o], a[o + 1], a[o + 2])
        counts_g[cg] = counts_g.get(cg, 0) + 1
        counts_c[cc] = counts_c.get(cc, 0) + 1
    dom = sorted(((cnt, col) for col, cnt in counts_g.items() if cnt >= 200), reverse=True)
    dom_missing = []
    for cnt, col in dom:
        ccnt = counts_c.get(col, 0)
        if ccnt < max(30, int(cnt * 0.25)):
            dom_missing.append({"color": list(col), "golden": cnt, "candidate": ccnt})
    return {
        "width": w,
        "height": h,
        "pixels": n,
        "mean_abs_channel": total_abs / (3.0 * n),
        "mean_abs_per_pixel_rgb_sum": total_abs / n,
        "max_channel_diff": max_abs,
        "pct_pixels_diff_gt2": 100.0 * diff_gt2 / n,
        "pct_pixels_diff_gt8": 100.0 * diff_gt8 / n,
        "pct_pixels_any_diff": 100.0 * diff_pixels / n,
        "nonbg_candidate": nonbg_c,
        "nonbg_golden": nonbg_g,
        "nonbg_relative_error": nonbg_rel,
        "dominant_colors_missing": dom_missing,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidate")
    default_golden = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden.ppm")
    ap.add_argument("--golden", default=default_golden)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        cand = read_ppm(args.candidate)
        golden = read_ppm(args.golden)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)
    m = metrics(cand, golden)
    ok = True
    if "error" in m:
        ok = False
    else:
        # Generous enough for differing triangle fill rules / float rounding,
        # strict enough that the geometry/projection/colors must be the same.
        if m["pct_pixels_diff_gt8"] > 6.0:
            ok = False
        if m["mean_abs_channel"] > 4.0:
            ok = False
        if m["nonbg_relative_error"] > 0.03:
            ok = False
        if m["dominant_colors_missing"]:
            ok = False
    m["ok"] = ok
    if args.json:
        print(json.dumps(m, indent=2, sort_keys=True))
    else:
        print(json.dumps(m, indent=2, sort_keys=True))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
